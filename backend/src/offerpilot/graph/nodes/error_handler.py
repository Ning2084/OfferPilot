from __future__ import annotations

from offerpilot.graph.state import GraphState


def error_handler_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    err = state.get("error_info") or {}
    reason = f"tool_fatal:{err.get('msg', 'unknown')}"
    trace.append({"node": "error_handler", "event": "end", "reason": reason})
    return {
        "degraded": True,
        "degraded_reason": reason,
        "answer": f"工具执行失败，已降级。缺口：{reason}。请稍后重试或检查简历是否已上传。",
        "node_trace": trace,
    }
