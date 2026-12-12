from __future__ import annotations

from offerpilot.graph.state import GraphState


def after_route(state: GraphState) -> str:
    if state.get("intent") == "chitchat":
        return "generate"
    if state.get("skill_name"):
        return "run_skill"
    return "retrieve"


def after_grade(state: GraphState) -> str:
    grade = float(state.get("doc_grade") or 0)
    if grade >= 0.6:
        return "plan"
    if int(state.get("rewrite_round") or 0) < 2:
        return "rewrite_query"
    return "plan"  # degraded retrieve already attempted via rewrite; proceed


def after_tools(state: GraphState) -> str:
    err = state.get("error_info") or {}
    if err.get("type") == "fatal":
        return "error_handler"
    if state.get("needs_more_tools"):
        return "execute_tools"
    return "compress"
