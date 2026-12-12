from __future__ import annotations

from uuid import UUID

from offerpilot.db import SessionLocal
from offerpilot.graph.state import GraphState
from offerpilot.memory.profile_store import reflect_write


def reflect_write_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "reflect_write", "event": "start"})
    user_id = state.get("user_id")
    if not user_id:
        return {"node_trace": trace + [{"node": "reflect_write", "event": "end", "skipped": True}]}

    diag = (state.get("skill_output") or {}).get("diagnosis") or {}
    issue_count = len(diag.get("issues") or [])
    delta = {
        "last_intent": state.get("intent"),
        "last_skill": state.get("skill_name"),
        "last_issue_count": issue_count,
    }
    summary = f"最近一次简历相关会话：intent={state.get('intent')}，问题数={issue_count}。"
    db = SessionLocal()
    try:
        reflect_write(db, UUID(user_id), delta, summary=summary)
    finally:
        db.close()
    return {
        "profile_summary": summary,
        "node_trace": trace + [{"node": "reflect_write", "event": "end"}],
    }
