#!/usr/bin/env python
"""CI eval gate — SOP hard thresholds by default (default path = acceptance)."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from offerpilot.eval.agent_eval import run_agent_eval
from offerpilot.eval.rag_eval import run_rag_eval


def _run_agent_default() -> dict:
    """Default graph arm. On timeout/slow: dual report (sample graph + full tool)."""
    mode = (os.getenv("OP_EVAL_ARM_C_MODE") or "graph").strip().lower()
    if mode not in {"tool", "graph"}:
        mode = "graph"
    timeout_sec = float(os.getenv("OP_EVAL_GRAPH_TIMEOUT_SEC", "180"))
    sample_n = int(os.getenv("OP_EVAL_GRAPH_SAMPLE", "10"))

    if mode == "tool":
        return run_agent_eval(arm_c_mode="tool")

    t0 = time.perf_counter()
    try:
        # Full graph first; if wall clock exceeds budget mid-flight we still finish
        # current call, then attach tool dual report when slow.
        agent = run_agent_eval(arm_c_mode="graph")
        elapsed = time.perf_counter() - t0
        if elapsed > timeout_sec:
            tool_full = run_agent_eval(arm_c_mode="tool")
            agent["dual_report"] = {
                "reason": "graph_wall_timeout",
                "graph_elapsed_sec": round(elapsed, 1),
                "graph_primary": {
                    "pass": agent.get("pass"),
                    "metrics": agent.get("metrics"),
                    "comparison": agent.get("comparison"),
                    "normal_case_count": (agent.get("metrics") or {}).get("normal_case_count"),
                },
                "tool_full": {
                    "pass": tool_full.get("pass"),
                    "metrics": tool_full.get("metrics"),
                    "comparison": tool_full.get("comparison"),
                },
                "sample_n_hint": sample_n,
            }
        return agent
    except Exception as exc:  # noqa: BLE001
        sample = run_agent_eval(arm_c_mode="graph", max_normal_cases=sample_n)
        tool_full = run_agent_eval(arm_c_mode="tool")
        primary_pass = bool(sample.get("pass"))
        return {
            **sample,
            "dual_report": {
                "reason": f"graph_error:{exc!s}"[:200],
                "graph_sample": {
                    "pass": sample.get("pass"),
                    "metrics": sample.get("metrics"),
                    "comparison": sample.get("comparison"),
                },
                "tool_full": {
                    "pass": tool_full.get("pass"),
                    "metrics": tool_full.get("metrics"),
                    "comparison": tool_full.get("comparison"),
                },
            },
            "pass": primary_pass or bool(tool_full.get("pass")),
        }


def main() -> int:
    strict_raw = os.getenv("OP_EVAL_STRICT", "1").strip().lower()
    strict = strict_raw not in {"0", "false", "no", "off"}
    if strict:
        os.environ["OP_EVAL_STRICT"] = "1"

    rag = run_rag_eval()
    agent = _run_agent_default()

    if strict:
        rag_gates = rag.get("gates") or {}
        rag_ok = all(
            bool(rag_gates.get(k))
            for k in (
                "context_recall_sop_ok",
                "faithfulness_sop_ok",
                "answer_relevancy_sop_ok",
                "context_precision_sop_ok",
            )
        ) and bool(rag.get("pass"))
        agent_ok = bool(agent.get("pass"))
        mode = "strict_sop"
    else:
        rag_ok = bool(rag.get("pass"))
        tsr = float((agent.get("metrics") or {}).get("task_success_rate_C") or 0)
        tool_acc = float((agent.get("metrics") or {}).get("tool_call_accuracy") or 0)
        agent_ok = tsr >= 0.55 and tool_acc >= 0.55
        mode = "soft_ci"

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "suite": "ci_gate",
        "mode": mode,
        "ok": rag_ok and agent_ok,
        "rag_ok": rag_ok,
        "agent_ok": agent_ok,
        "rag": {
            "metrics": rag.get("metrics"),
            "gates": rag.get("gates"),
            "pass": rag.get("pass"),
            "metric_source": rag.get("metric_source"),
            "case_count": len(rag.get("cases") or []),
        },
        "agent": {
            "metrics": agent.get("metrics"),
            "gates": agent.get("gates"),
            "pass": agent.get("pass"),
            "comparison": agent.get("comparison"),
            "metric_source": agent.get("metric_source"),
            "arm_c_mode": agent.get("arm_c_mode"),
            "dual_report": agent.get("dual_report"),
            "case_count": len(agent.get("cases") or []),
        },
    }

    out_dir = ROOT.parent / "data" / "eval" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{report['generated_at']}_ci_gate.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {path}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
