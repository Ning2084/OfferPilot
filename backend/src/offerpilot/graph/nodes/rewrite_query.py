from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.services.llm import llm_ready, safe_chat_json


def rewrite_query_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    round_n = int(state.get("rewrite_round") or 0) + 1
    trace.append({"node": "rewrite_query", "event": "start", "round": round_n})
    original = state.get("user_input") or ""
    rewritten = f"{original} 简历 技能 项目 经历"
    if llm_ready():
        data = safe_chat_json(
            system=(
                "把用户检索 query 改写得更利于检索简历/技能/项目。"
                '输出 JSON：{"query":str}。保持中文，不要改变意图。'
            ),
            user=original[:2000],
        )
        if isinstance(data, dict) and data.get("query"):
            rewritten = str(data["query"]).strip() or rewritten
    return {
        "user_input": rewritten,
        "rewrite_round": round_n,
        "node_trace": trace + [{"node": "rewrite_query", "event": "end", "round": round_n}],
    }
