from __future__ import annotations

from typing import Any
from uuid import uuid4

from offerpilot.graph.build import get_graph
from offerpilot.skills.registry import SKILL_REGISTRY


def invoke_task(
    *,
    user_id: str,
    skill_name: str,
    user_input: str | None = None,
    resume_parsed: dict[str, Any] | None = None,
    resume_id: str | None = None,
    jd_text: str | None = None,
    jd_parsed: dict[str, Any] | None = None,
    match: dict[str, Any] | None = None,
    role_hint: str | None = None,
    difficulty: str | None = None,
    thread_id: str | None = None,
    salary_role: str | None = None,
    salary_city: str | None = None,
    salary_years: float | None = None,
    salary_expect: float | None = None,
    salary_level: str | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run main graph for a module business action (sync; PostgresSaver-compatible)."""
    if skill_name not in SKILL_REGISTRY:
        return {
            "ok": False,
            "error": f"unknown_skill:{skill_name}",
            "skill_output": {},
            "tool_results": [],
            "node_trace": [],
            "degraded": True,
            "degraded_reason": f"unknown_skill:{skill_name}",
            "via": "graph:invoke_task",
        }

    tid = thread_id or f"task:{user_id}:{skill_name}:{uuid4().hex[:12]}"
    state: dict[str, Any] = {
        "user_id": str(user_id),
        "thread_id": tid,
        "user_input": user_input or f"执行技能 {skill_name}",
        "intent": "task",
        "skill_name": skill_name,
        "resume_parsed": resume_parsed or {},
        "resume_id": resume_id,
        "jd_text": jd_text,
        "jd_parsed": jd_parsed or {},
        "match": match or {},
        "role_hint": role_hint,
        "difficulty": difficulty or "medium",
        "salary_role": salary_role,
        "salary_city": salary_city,
        "salary_years": salary_years,
        "salary_expect": salary_expect,
        "salary_level": salary_level,
        "profile": profile or {},
        "rewrite_round": 0,
        "tool_round": 0,
        "tool_attempt": 0,
        "needs_more_tools": False,
        "degraded": False,
        "degraded_reason": None,
        "node_trace": [],
        "plan": [],
        "tool_results": [],
        "docs": [],
    }
    from offerpilot.observability.langsmith_setup import graph_run_config

    config = graph_run_config(
        tid,
        run_name=f"task:{skill_name}",
        tags=["offerpilot", "task", skill_name],
        metadata={"user_id": str(user_id), "skill_name": skill_name},
    )
    try:
        final = get_graph().invoke(state, config)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": str(exc),
            "skill_output": {},
            "tool_results": [],
            "node_trace": [],
            "degraded": True,
            "degraded_reason": f"invoke_failed:{exc}",
            "via": "graph:invoke_task",
            "thread_id": tid,
        }

    if not isinstance(final, dict):
        final = {}

    # Official interrupt: invoke returns {"__interrupt__": [...]} without finishing
    raw_interrupt = final.get("__interrupt__")
    if raw_interrupt:
        value: dict[str, Any] = {}
        first = raw_interrupt[0] if isinstance(raw_interrupt, (list, tuple)) and raw_interrupt else None
        if first is not None:
            v = getattr(first, "value", None)
            if isinstance(v, dict):
                value = v
        return {
            "ok": True,
            "interrupted": True,
            "interrupt": value
            or {
                "type": "pending_rewrite",
                "thread_id": tid,
                "message": "改写需确认后落库",
            },
            "answer": (value or {}).get("message") or "改写待确认",
            "skill_output": {
                "ok": True,
                "skill_name": skill_name,
                "output": {"needs_confirm": True, "interrupted": True},
            },
            "output": {"needs_confirm": True, "interrupted": True},
            "tool_results": [],
            "node_trace": [],
            "degraded": False,
            "degraded_reason": None,
            "via": f"graph:skill_{skill_name}:interrupt",
            "thread_id": tid,
            "warnings": [],
            "evidence": ["interrupt"],
        }

    skill_out = final.get("skill_output") if isinstance(final, dict) else {}
    if not isinstance(skill_out, dict):
        skill_out = {}
    nested = skill_out.get("output") if isinstance(skill_out.get("output"), dict) else {}
    ok = bool(skill_out.get("ok", True))
    if final.get("degraded") and skill_out.get("ok") is False:
        ok = False

    return {
        "ok": ok,
        "answer": final.get("answer"),
        "skill_output": skill_out,
        "output": nested or {k: v for k, v in skill_out.items() if k not in {"ok", "skill_name", "warnings", "evidence"}},
        "tool_results": final.get("tool_results") or [],
        "node_trace": final.get("node_trace") or [],
        "degraded": bool(final.get("degraded")),
        "degraded_reason": final.get("degraded_reason"),
        "via": f"graph:skill_{skill_name}",
        "thread_id": tid,
        "warnings": list(skill_out.get("warnings") or []),
        "evidence": list(skill_out.get("evidence") or []),
    }


def skill_payload(result: dict[str, Any]) -> dict[str, Any]:
    """Business dict from invoke_task result."""
    out = result.get("output")
    if isinstance(out, dict) and out:
        return out
    skill_out = result.get("skill_output") or {}
    nested = skill_out.get("output")
    if isinstance(nested, dict):
        return nested
    return skill_out if isinstance(skill_out, dict) else {}
