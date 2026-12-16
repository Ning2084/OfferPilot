from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.skills.registry import SKILL_REGISTRY, skill_node_name


def after_route(state: GraphState) -> str:
    if state.get("intent") == "chitchat":
        return "generate"
    skill = state.get("skill_name")
    if skill and skill in SKILL_REGISTRY:
        return skill_node_name(skill)
    if skill:
        return "error_handler"
    return "retrieve"


def after_route_path_map() -> dict[str, str]:
    paths = {
        "generate": "generate",
        "retrieve": "retrieve",
        "error_handler": "error_handler",
    }
    for name in SKILL_REGISTRY:
        node = skill_node_name(name)
        paths[node] = node
    return paths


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
    # Re-enter plan for follow-up tools (bounded by max_tool_rounds / tool_round)
    if state.get("needs_more_tools"):
        from offerpilot.config import get_settings

        max_rounds = max(int(get_settings().max_tool_rounds or 2), 1)
        if int(state.get("tool_round") or 0) < max_rounds:
            return "plan"
    return "compress"
