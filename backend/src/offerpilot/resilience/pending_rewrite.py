"""Pending rewrite store (LangGraph interrupt substitute).

Stores preview diff until user confirms via rewrite/confirm or chat/resume.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from offerpilot.config import get_settings


def _root() -> Path:
    settings = get_settings()
    raw = Path(settings.raw_dir).resolve().parent
    d = raw / "pending_rewrite"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(thread_id: str) -> Path:
    safe = thread_id.replace(":", "_").replace("/", "_")[:180]
    return _root() / f"{safe}.json"


def save_pending(thread_id: str, payload: dict[str, Any]) -> None:
    data = {
        **payload,
        "thread_id": thread_id,
        "saved_at": time.time(),
    }
    _path(thread_id).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_pending(thread_id: str) -> dict[str, Any] | None:
    path = _path(thread_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def clear_pending(thread_id: str) -> None:
    path = _path(thread_id)
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass


def save_pending_by_resume(user_id: str, resume_id: str, payload: dict[str, Any]) -> str:
    """REST rewrite preview: key by user+resume (no chat thread yet)."""
    thread_id = f"rewrite:{user_id}:{resume_id}"
    save_pending(thread_id, {**payload, "resume_id": resume_id, "user_id": user_id})
    return thread_id
