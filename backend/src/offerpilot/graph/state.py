from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class GraphState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    user_id: str
    thread_id: str
    user_input: str
    resume_parsed: dict[str, Any]
    jd_text: str | None
    jd_parsed: dict[str, Any]

    intent: str
    skill_name: str | None

    docs: list[dict]
    doc_grade: float
    rewrite_round: int

    plan: list[dict]
    tool_results: list[dict]
    tool_attempt: int
    needs_more_tools: bool

    profile: dict
    profile_summary: str

    degraded: bool
    degraded_reason: str
    error_info: dict
    circuit_state: str

    skill_output: dict
    answer: str
    node_trace: list[dict]
