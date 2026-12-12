from __future__ import annotations

from offerpilot.db import SessionLocal
from offerpilot.graph.state import GraphState
from offerpilot.memory.profile_store import load_profile
from uuid import UUID


def load_profile_node(state: GraphState) -> dict:
    user_id = state.get("user_id")
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "load_profile", "event": "start"})
    if not user_id:
        return {
            "profile": {},
            "profile_summary": "匿名会话，无画像。",
            "node_trace": trace + [{"node": "load_profile", "event": "end"}],
        }
    db = SessionLocal()
    try:
        profile, summary = load_profile(db, UUID(user_id))
    finally:
        db.close()
    return {
        "profile": profile,
        "profile_summary": summary,
        "node_trace": trace + [{"node": "load_profile", "event": "end"}],
    }
