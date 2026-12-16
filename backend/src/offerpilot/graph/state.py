from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class GraphState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    user_id: str
    thread_id: str
    user_input: str
    resume_id: str | None
    resume_parsed: dict[str, Any]
    jd_text: str | None
    jd_parsed: dict[str, Any]

    intent: str
    skill_name: str | None
    role_hint: str | None
    difficulty: str | None
    # salary module explicit args (invoke_task)
    salary_role: str | None
    salary_city: str | None
    salary_years: float | None
    salary_expect: float | None
    salary_level: str | None

    docs: list[dict]
    doc_grade: float
    rewrite_round: int

    plan: list[dict]
    tool_results: list[dict]
    tool_attempt: int
    tool_round: int
    needs_more_tools: bool
    pending_rewrite: dict | None

    profile: dict
    profile_summary: str
    retrieval_hint: dict

    degraded: bool
    degraded_reason: str
    error_info: dict
    circuit_state: str

    skill_output: dict
    answer: str
    compressed_context: str
    node_trace: list[dict]
    token_usage: dict
