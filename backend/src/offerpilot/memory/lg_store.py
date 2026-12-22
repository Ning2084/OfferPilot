"""LangGraph Store helpers for profile / events (SOP namespaces)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def profile_ns(user_id: str) -> tuple[str, str, str]:
    return ("users", str(user_id), "profile")


def events_ns(user_id: str) -> tuple[str, str, str]:
    return ("users", str(user_id), "events")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def store_get_profile(store: Any, user_id: str) -> tuple[dict[str, Any], str]:
    if store is None or not user_id:
        return {}, "暂无画像摘要。"
    try:
        core = store.get(profile_ns(user_id), "core")
        summary_item = store.get(profile_ns(user_id), "summary")
    except Exception:  # noqa: BLE001
        return {}, "暂无画像摘要。"
    payload = dict(core.value) if core and isinstance(core.value, dict) else {}
    summary = ""
    if summary_item and isinstance(summary_item.value, str):
        summary = summary_item.value
    elif summary_item and isinstance(summary_item.value, dict):
        summary = str(summary_item.value.get("text") or "")
    if not summary:
        summary = "暂无画像摘要。" if not payload else "画像已加载（无摘要）。"
    return payload, summary


def store_put_profile(
    store: Any,
    user_id: str,
    payload: dict[str, Any],
    summary: str | None = None,
) -> None:
    if store is None or not user_id:
        return
    from offerpilot.memory.profile_schema import normalize_profile
    from offerpilot.memory.profile_store import build_user_summary, recompress_summary

    data = normalize_profile(dict(payload or {}), user_id=str(user_id))
    data["updated_at"] = _now()
    store.put(profile_ns(user_id), "core", data)
    if summary is not None:
        text = (summary or "").strip() or build_user_summary(data)
        if "【求职画像】" not in text:
            text = build_user_summary(data)
        text = recompress_summary(text, data)
        # PostgresStore values must be mappings
        store.put(profile_ns(user_id), "summary", {"text": text})


def store_append_event(store: Any, user_id: str, event: dict[str, Any]) -> None:
    if store is None or not user_id:
        return
    key = f"evt:{_now()}:{event.get('kind') or 'note'}"
    store.put(events_ns(user_id), key, {**event, "ts": _now()})
