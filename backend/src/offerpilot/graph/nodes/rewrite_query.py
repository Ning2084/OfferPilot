from __future__ import annotations

from offerpilot.graph.state import GraphState


def rewrite_query_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    round_n = int(state.get("rewrite_round") or 0) + 1
    trace.append({"node": "rewrite_query", "event": "start", "round": round_n})
    original = state.get("user_input") or ""
    rewritten = f"{original} 简历 技能 项目 经历"
    return {
        "user_input": rewritten,
        "rewrite_round": round_n,
        "node_trace": trace + [{"node": "rewrite_query", "event": "end", "round": round_n}],
    }
