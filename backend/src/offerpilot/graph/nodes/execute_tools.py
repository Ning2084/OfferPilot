from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout

from offerpilot.config import get_settings
from offerpilot.graph.state import GraphState
from offerpilot.mcp_servers.client import get_mcp_client
from offerpilot.resilience.circuit import circuit_breaker
from offerpilot.resilience.retry import with_retry_sync
from offerpilot.tools.internal import TOOLS, run_tool


def _dispatch_tool(tool: str, args: dict) -> dict:
    """Prefer MCP client (Headroom + offerpilot catalog); fall back to internal TOOLS."""
    client = get_mcp_client()
    if client.has_tool(tool) and tool not in TOOLS:
        return client.call_tool(tool, args)
    if tool.startswith("headroom_") or tool in {
        "search_faq",
        "query_jd",
        "record_application",
        "get_salary_range",
    }:
        return client.call_tool(tool, args)
    if tool in TOOLS:
        return run_tool(tool, args)
    # last resort: MCP host may know internal aliases
    if client.has_tool(tool):
        return client.call_tool(tool, args)
    return run_tool(tool, args)


def _invoke_tool(tool: str, args: dict) -> dict:
    settings = get_settings()
    timeout = float(settings.tool_timeout_sec or 20)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(_dispatch_tool, tool, args)
        return fut.result(timeout=timeout)


def _run_one(step: dict) -> dict:
    tool = step.get("tool", "")
    settings = get_settings()
    if not circuit_breaker.allow(tool):
        return {
            "tool": tool,
            "ok": False,
            "fatal": False,
            "error": "circuit_open",
            "circuit_state": "open",
            "degraded": True,
            "degraded_reason": f"circuit_open:{tool}",
        }

    retries = max(int(settings.tool_retry_max or 0), 0)
    base_delay = float(settings.tool_retry_base_delay_sec or 0.35)
    attempts: list[dict] = []
    try:
        result, attempts = with_retry_sync(
            lambda: _invoke_tool(tool, step.get("args") or {}),
            retries=retries,
            base_delay=base_delay,
            retry_on=(FuturesTimeout, TimeoutError, ConnectionError, OSError),
        )
        if result.get("ok"):
            circuit_breaker.record_success(tool)
        else:
            circuit_breaker.record_failure(tool)
        out = {"tool": tool, **result, "circuit_state": circuit_breaker.state(tool), "attempts": attempts}
        if attempts and len(attempts) > 1:
            out["retried"] = True
            out["retry_count"] = len(attempts) - 1
        return out
    except (FuturesTimeout, TimeoutError, ConnectionError, OSError):
        # Propagate so node-level RetryPolicy can retry (SOP §6.4)
        circuit_breaker.record_failure(tool)
        raise
    except Exception as exc:  # noqa: BLE001
        circuit_breaker.record_failure(tool)
        return {
            "tool": tool,
            "ok": False,
            "fatal": True,
            "error": str(exc),
            "circuit_state": circuit_breaker.state(tool),
            "attempts": attempts,
            "degraded": True,
            "degraded_reason": f"tool_error:{tool}",
        }


def execute_tools_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "execute_tools", "event": "start"})
    plan = list(state.get("plan") or [])
    # Accumulate across tool rounds (follow-up plan → execute)
    results = list(state.get("tool_results") or [])
    latest_jd = (state.get("skill_output") or {}).get("parsed")
    for prev in results:
        if prev.get("tool") == "analyze_jd" and prev.get("ok") and isinstance(prev.get("result"), dict):
            latest_jd = prev["result"]
    any_degraded = bool(state.get("degraded"))
    degraded_reason = state.get("degraded_reason") or ""
    new_count = 0
    for step in plan:
        step = dict(step)
        if step.get("tool") == "match_resume_jd" and latest_jd:
            args = dict(step.get("args") or {})
            args["parsed_jd"] = latest_jd
            step["args"] = args
        result = _run_one(step)
        results.append(result)
        new_count += 1
        if result.get("degraded"):
            any_degraded = True
            degraded_reason = result.get("degraded_reason") or degraded_reason
        if step.get("tool") == "analyze_jd" and result.get("ok"):
            latest_jd = result.get("result")
    fatal = next((r for r in results if r.get("fatal")), None)
    error_info = {"node": "execute_tools", "type": "fatal", "msg": fatal.get("error")} if fatal else {}
    circuit_state = results[-1].get("circuit_state", "closed") if results else "closed"
    retried = sum(1 for r in results if r.get("retried"))
    tool_round = int(state.get("tool_round") or 0) + (1 if plan else 0)
    return {
        "tool_results": results,
        "error_info": error_info,
        "circuit_state": circuit_state,
        "degraded": any_degraded,
        "degraded_reason": degraded_reason,
        "tool_attempt": int(state.get("tool_attempt") or 0) + 1,
        "tool_round": tool_round,
        "node_trace": trace
        + [
            {
                "node": "execute_tools",
                "event": "end",
                "count": new_count,
                "total_results": len(results),
                "tool_round": tool_round,
                "retried_tools": retried,
                "circuit_state": circuit_state,
            }
        ],
    }
