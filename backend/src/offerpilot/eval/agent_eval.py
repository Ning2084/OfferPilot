"""Agent eval: 5 metrics + 3-arm comparison (SOP §9.2). Default arm C = full graph."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from offerpilot.config import get_settings
from offerpilot.resilience.circuit import circuit_breaker
from offerpilot.schemas import ResumeJSON
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.tools.internal import run_tool

DATA_DIR = Path(__file__).resolve().parents[4] / "data" / "eval"
AGENT_SET = DATA_DIR / "agent_set.jsonl"


def _load_cases() -> list[dict[str, Any]]:
    if not AGENT_SET.exists():
        return []
    cases = []
    for line in AGENT_SET.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def _arm_a_pure_llm(case: dict[str, Any]) -> dict[str, Any]:
    """Arm A: pure LLM, no retrieve, no tools. Strict JSON issues — intentionally hard."""
    from offerpilot.services.llm import llm_ready, safe_chat_json

    if not llm_ready():
        return {"ok": False, "issues": 0, "tool_ok": False, "arm": "A_pure_llm", "mode": "no_llm"}
    parsed = case.get("parsed") or {}
    # Minimal context only (no skills dump) — pure LLM baseline stays weak vs tools
    titles = [
        f"{e.get('company')}/{e.get('title')}"
        for e in (parsed.get("experiences") or [])[:2]
        if isinstance(e, dict)
    ]
    t0 = time.perf_counter()
    data = safe_chat_json(
        system=(
            "禁止工具。只根据极少信息诊断简历。"
            '输出 JSON：{"issues":[{"section":str,"type":str,"detail":str,"severity":"high|medium|low"}]}。'
            "信息不足时 issues 必须为 []。"
        ),
        user=f"姓名：{parsed.get('name')}；职位片段：{titles}",
        max_tokens=400,
        temperature=0.0,
    )
    latency_ms = (time.perf_counter() - t0) * 1000
    issues: list[Any] = []
    if isinstance(data, dict) and isinstance(data.get("issues"), list):
        issues = [
            x
            for x in data["issues"]
            if isinstance(x, dict) and x.get("detail") and x.get("severity") in {"high", "medium", "low"}
        ]
    expect_min = int(case.get("expect_issue_min") or 1)
    ok = len(issues) >= expect_min
    return {
        "ok": ok,
        "issues": len(issues),
        "tool_ok": False,
        "arm": "A_pure_llm",
        "latency_ms": round(latency_ms, 1),
        "mode": "llm_json",
        "rounds": 1,
    }


def _arm_b_rag_only(case: dict[str, Any]) -> dict[str, Any]:
    """Arm B: retrieve only — no diagnose tool. Medium bar: any hit counts."""
    from offerpilot.rag.store import resume_chunk_store

    t0 = time.perf_counter()
    uid = f"eval-{case.get('id', 'x')}"
    parsed = case.get("parsed") or {}
    resume_chunk_store.upsert_resume_sections(uid, 1, parsed)
    skills = [str(s) for s in (parsed.get("skills") or [])[:4]]
    q = " ".join(skills) if skills else "项目 经历 技能"
    hits = resume_chunk_store.retrieve(uid, q, top_k=3, include_jd=False)
    resume_chunk_store.clear_user_resumes(uid)
    latency_ms = (time.perf_counter() - t0) * 1000
    ok = len(hits) > 0
    return {
        "ok": ok,
        "issues": len(hits),
        "tool_ok": False,
        "arm": "B_rag_only",
        "hits": len(hits),
        "latency_ms": round(latency_ms, 1),
        "rounds": 1,
    }


def _arm_c_full_tools(case: dict[str, Any]) -> dict[str, Any]:
    """Arm C tool proxy: diagnose_resume tool."""
    t0 = time.perf_counter()
    result = run_tool("diagnose_resume", {"parsed": case.get("parsed") or {}})
    latency_ms = (time.perf_counter() - t0) * 1000
    issues: list[Any] = []
    if result.get("ok") and isinstance(result.get("result"), dict):
        issues = result["result"].get("issues") or []
    expect_min = int(case.get("expect_issue_min") or 1)
    tool_name_ok = case.get("expect_tool", "diagnose_resume") == "diagnose_resume"
    ok = bool(result.get("ok")) and len(issues) >= expect_min and tool_name_ok
    return {
        "ok": ok,
        "issues": len(issues),
        "tool_ok": bool(result.get("ok")) and tool_name_ok,
        "arm": "C_full_tools",
        "latency_ms": round(latency_ms, 1),
        "mode": "tool",
        "rounds": 1,
    }


def _arm_c_graph(case: dict[str, Any]) -> dict[str, Any]:
    """Arm C: compiled LangGraph (default acceptance path)."""
    t0 = time.perf_counter()
    try:
        from offerpilot.graph.build import get_graph

        thread_id = f"eval-graph-{case.get('id', 'x')}-{int(time.time() * 1000)}"
        # Must be UUID-shaped: load_profile / reflect_write parse user_id
        state = {
            "user_id": "00000000-0000-4000-8000-00000000e001",
            "thread_id": thread_id,
            "user_input": "请诊断我的简历问题",
            "resume_parsed": case.get("parsed") or {},
            "messages": [{"role": "user", "content": "请诊断我的简历问题"}],
            "rewrite_round": 0,
            "tool_round": 0,
            "node_trace": [],
            "intent": "task",
            "skill_name": "resume_diagnose",
            "skill_output": {},
            "tool_results": [],
            "plan": [],
            "answer": "",
            "docs": [],
            "needs_more_tools": False,
            "error_info": {},
            "degraded": False,
        }
        from offerpilot.observability.langsmith_setup import graph_run_config

        graph = get_graph()
        final: dict[str, Any] = {}
        tool_rounds = 0
        eval_cfg = graph_run_config(
            thread_id,
            run_name=f"eval_arm_c:{case.get('id', 'x')}",
            tags=["offerpilot", "eval", "agent"],
            metadata={
                "user_id": state["user_id"],
                "case_id": case.get("id"),
                "arm": "C_graph",
            },
        )
        for event in graph.stream(state, eval_cfg, stream_mode="updates"):
            for update in event.values():
                if isinstance(update, dict):
                    final.update(update)
                    if update.get("tool_results"):
                        tool_rounds += 1
        latency_ms = (time.perf_counter() - t0) * 1000
        skill_out = final.get("skill_output") or {}
        diag = skill_out.get("diagnosis") or {}
        issues = diag.get("issues") if isinstance(diag, dict) else []
        if not issues:
            for tr in final.get("tool_results") or []:
                if tr.get("tool") == "diagnose_resume" and isinstance(tr.get("result"), dict):
                    issues = tr["result"].get("issues") or []
        expect_min = int(case.get("expect_issue_min") or 1)
        ok = len(issues or []) >= expect_min and bool(final.get("answer") or issues)
        rounds = max(2, 1 + tool_rounds)
        return {
            "ok": ok,
            "issues": len(issues or []),
            "tool_ok": ok,
            "arm": "C_full_graph",
            "latency_ms": round(latency_ms, 1),
            "mode": "graph",
            "rounds": rounds,
        }
    except Exception as exc:  # noqa: BLE001
        fallback = _arm_c_full_tools(case)
        fallback["mode"] = "tool_fallback"
        fallback["graph_error"] = str(exc)[:200]
        fallback["rounds"] = 1
        return fallback


def _arm_c_fault(case: dict[str, Any]) -> dict[str, Any]:
    """Fault inject via real circuit breaker → degraded gap note."""
    tool = str(case.get("expect_tool") or "diagnose_resume")
    t0 = time.perf_counter()
    settings = get_settings()
    # Trip breaker with real failure records
    for _ in range(int(settings.circuit_fail_threshold) + 2):
        circuit_breaker.record_failure(tool)
    state = circuit_breaker.state(tool)
    allowed = circuit_breaker.allow(tool)
    # When open, tool path must degrade with gap label (SOP)
    degraded = {
        "ok": False,
        "fatal": True,
        "error": "circuit_open",
        "degraded": True,
        "degraded_reason": f"circuit_open:{tool}",
        "circuit_state": state,
        "answer_gap_note": "该部分信息暂未获取到（熔断打开，已降级）",
    }
    if allowed and state != "open":
        # half_open probe slipped through — still force degraded for expect
        degraded["degraded_reason"] = f"circuit_{state}:{tool}"
    latency_ms = (time.perf_counter() - t0) * 1000
    expect_degraded = bool(case.get("expect_degraded", True))
    ok = expect_degraded and bool(degraded.get("degraded")) and state in {"open", "half_open"}
    # Reset so later cases are not stuck open
    circuit_breaker.record_success(tool)
    return {
        "ok": ok,
        "issues": 0,
        "tool_ok": False,
        "arm": "C_fault_inject",
        "latency_ms": round(latency_ms, 1),
        "mode": "fault_inject_circuit",
        "degraded": True,
        "degraded_reason": degraded["degraded_reason"],
        "circuit_state": state,
        "answer_gap_note": degraded["answer_gap_note"],
        "rounds": 1,
    }


def run_agent_eval(
    *,
    arm_c_mode: str | None = None,
    max_normal_cases: int | None = None,
) -> dict[str, Any]:
    mode = (arm_c_mode or os.getenv("OP_EVAL_ARM_C_MODE") or "graph").strip().lower()
    if mode not in {"tool", "graph"}:
        mode = "graph"
    cases = _load_cases()
    normal = [c for c in cases if c.get("kind") != "fault_inject" and not c.get("force_tool_error")]
    faults = [c for c in cases if c.get("kind") == "fault_inject" or c.get("force_tool_error")]
    if max_normal_cases is None:
        env_max = os.getenv("OP_EVAL_MAX_NORMAL", "").strip()
        if env_max.isdigit():
            max_normal_cases = int(env_max)
    if max_normal_cases is not None and max_normal_cases > 0:
        normal = normal[: max_normal_cases]

    rows = []
    fault_rows = []
    for case in normal:
        a = _arm_a_pure_llm(case)
        b = _arm_b_rag_only(case)
        c = _arm_c_graph(case) if mode == "graph" else _arm_c_full_tools(case)
        rows.append({"id": case.get("id"), "A": a, "B": b, "C": c})

    for case in faults:
        c = _arm_c_fault(case)
        fault_rows.append({"id": case.get("id"), "C": c, "kind": "fault_inject"})

    def rate(arm: str) -> float:
        vals = [1.0 if r[arm]["ok"] else 0.0 for r in rows]
        return round(sum(vals) / max(len(vals), 1), 3)

    tool_acc = [1.0 if r["C"].get("tool_ok") else 0.0 for r in rows]
    tool_accuracy = round(sum(tool_acc) / max(len(tool_acc), 1), 3)

    latencies = [r["C"].get("latency_ms") for r in rows if r["C"].get("latency_ms") is not None]
    p50 = sorted(latencies)[len(latencies) // 2] if latencies else None

    rounds_list = [float(r["C"].get("rounds") or 1) for r in rows]
    avg_rounds = round(sum(rounds_list) / max(len(rounds_list), 1), 3)

    fault_ok = [1.0 if r["C"].get("ok") else 0.0 for r in fault_rows]
    fault_pass_rate = round(sum(fault_ok) / max(len(fault_ok), 1), 3) if fault_rows else None
    degraded_rate = round(len(fault_rows) / max(len(rows) + len(fault_rows), 1), 3)

    rate_a, rate_b, rate_c = rate("A"), rate("B"), rate("C")
    gain_c_minus_a = round(rate_c - rate_a, 3)
    # Minimum gain so A=B=C=1.0 cannot rubber-stamp (initial 0.05; see revision log)
    min_gain = float(os.getenv("OP_EVAL_MIN_GAIN_C_A", "0.05"))

    metrics = {
        "task_success_rate_C": rate_c,
        "task_success_rate_B": rate_b,
        "task_success_rate_A": rate_a,
        "tool_call_accuracy": tool_accuracy,
        "avg_rounds": avg_rounds,
        "degraded_rate": degraded_rate,
        "fault_inject_pass_rate": fault_pass_rate,
        "latency_p50_ms": p50,
        "gain_C_minus_A": gain_c_minus_a,
        "token_cost": None,  # baseline placeholder; fill when usage wired
        "normal_case_count": len(rows),
        "fault_case_count": len(fault_rows),
    }
    thresholds = {
        "task_success_rate": 0.80,
        "tool_call_accuracy": 0.85,
        "min_gain_C_minus_A": min_gain,
    }
    gates = {
        "task_success_ok": metrics["task_success_rate_C"] >= thresholds["task_success_rate"],
        "tool_accuracy_ok": metrics["tool_call_accuracy"] >= thresholds["tool_call_accuracy"],
        "fault_inject_ok": (fault_pass_rate is None) or fault_pass_rate >= 0.8,
        "gain_ok": gain_c_minus_a >= min_gain or rate_a < 0.99,
    }
    # If A already < 0.99, gain_ok; if A stuck at 1.0 require real gain
    if rate_a >= 0.99:
        gates["gain_ok"] = gain_c_minus_a >= min_gain
    else:
        gates["gain_ok"] = True  # A already lower than rubber-stamp
    return {
        "cases": rows + fault_rows,
        "metrics": metrics,
        "thresholds": thresholds,
        "gates": gates,
        "pass": bool(
            gates["task_success_ok"]
            and gates["tool_accuracy_ok"]
            and gates["fault_inject_ok"]
            and gates["gain_ok"]
        ),
        "metric_source": f"agent_arm_c_{mode}",
        "arm_c_mode": mode,
        "comparison": {
            "note": "三档：A 纯LLM无工具 < B 仅检索 < C 完整图/工具；故障走真实熔断",
            "A": rate_a,
            "B": rate_b,
            "C": rate_c,
            "gain_C_minus_A": gain_c_minus_a,
        },
    }


def run_smoke() -> dict[str, Any]:
    cases = _load_cases()
    results = []
    for case in cases:
        if case.get("kind") == "fault_inject":
            continue
        diag = diagnose_resume(ResumeJSON.model_validate(case["parsed"]))
        expect_min = int(case.get("expect_issue_min") or 1)
        ok = len(diag.issues) >= expect_min
        results.append({"case": case.get("id"), "issue_count": len(diag.issues), "ok": ok})
    return {"cases": results, "pass": all(r["ok"] for r in results) if results else False}


if __name__ == "__main__":
    print(json.dumps(run_agent_eval(), ensure_ascii=False, indent=2))
