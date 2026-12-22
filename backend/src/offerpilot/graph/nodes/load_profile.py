from __future__ import annotations

from uuid import UUID

from offerpilot.db import SessionLocal
from offerpilot.graph.state import GraphState
from offerpilot.memory.lg_store import store_get_profile, store_put_profile
from offerpilot.memory.profile_store import build_user_summary, format_profile_summary, load_profile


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

    profile: dict = {}
    summary = "暂无画像摘要。"
    source = "empty"
    # Module invoke_task already sets skill_name: compact summary (faster prompt, SOP path intact)
    compact = bool(state.get("skill_name") and state.get("intent") == "task")

    # P2: prefer LangGraph Store
    try:
        from langgraph.config import get_store

        store = get_store()
        profile, summary = store_get_profile(store, str(user_id))
        if profile:
            source = "lg_store"
            if compact:
                summary = build_user_summary(profile)
            else:
                summary = format_profile_summary(
                    profile, summary if summary != "暂无画像摘要。" else ""
                )
    except Exception:  # noqa: BLE001
        store = None
        profile, summary = {}, "暂无画像摘要。"

    # Seed from SQLAlchemy Profile if Store empty (migration / first read)
    if not profile:
        db = SessionLocal()
        try:
            profile, summary = load_profile(db, UUID(str(user_id)))
            source = "sqlalchemy"
            if compact and profile:
                summary = build_user_summary(profile)
            if profile:
                try:
                    from langgraph.config import get_store

                    store = get_store()
                    store_put_profile(store, str(user_id), profile, build_user_summary(profile))
                    source = "sqlalchemy->lg_store"
                except Exception:  # noqa: BLE001
                    pass
        finally:
            db.close()

    return {
        "profile": profile,
        "profile_summary": summary,
        "node_trace": trace
        + [{"node": "load_profile", "event": "end", "source": source, "compact": compact}],
    }
