from __future__ import annotations

import asyncio

from offerpilot.graph.state import GraphState
from offerpilot.resilience.circuit import circuit_breaker
from offerpilot.tools.internal import run_tool


async def _run_one(step: dict) -> dict:
    tool = step.get("tool", "")
    if not circuit_breaker.allow(tool):
        return {
            "tool": tool,
            "ok": False,
            "fatal": False,
            "error": "circuit_open",
            "circuit_state": "open",
        }
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(run_tool, tool, step.get("args") or {}),
            timeout=20,
        )
        if result.get("ok"):
            circuit_breaker.record_success(tool)
        else:
            circuit_breaker.record_failure(tool)
        return {"tool": tool, **result, "circuit_state": circuit_breaker.state(tool)}
    except Exception as exc:  # noqa: BLE001
        circuit_breaker.record_failure(tool)
        return {
            "tool": tool,
            "ok": False,
            "fatal": True,
            "error": str(exc),
            "circuit_state": circuit_breaker.state(tool),
        }


async def execute_tools_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "execute_tools", "event": "start"})
    plan = list(state.get("plan") or [])
    results = []
    latest_jd = (state.get("skill_output") or {}).get("parsed")
    for step in plan:
        step = dict(step)
        if step.get("tool") == "match_resume_jd" and latest_jd:
            args = dict(step.get("args") or {})
            args["parsed_jd"] = latest_jd
            step["args"] = args
        result = await _run_one(step)
        results.append(result)
        if step.get("tool") == "analyze_jd" and result.get("ok"):
            latest_jd = result.get("result")
    fatal = next((r for r in results if r.get("fatal")), None)
    error_info = {"node": "execute_tools", "type": "fatal", "msg": fatal.get("error")} if fatal else {}
    circuit_state = results[-1].get("circuit_state", "closed") if results else "closed"
    return {
        "tool_results": results,
        "error_info": error_info,
        "circuit_state": circuit_state,
        "tool_attempt": int(state.get("tool_attempt") or 0) + 1,
        "node_trace": trace + [{"node": "execute_tools", "event": "end", "count": len(results)}],
    }
