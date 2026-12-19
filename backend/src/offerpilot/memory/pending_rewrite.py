"""Pending rewrite diff cache for interrupt resume.

Official confirmation uses LangGraph interrupt() + Command(resume=...).
This file cache avoids re-calling the LLM when the skill node restarts after resume,
and backs REST rewrite/confirm when the graph interrupt is unavailable.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from offerpilot.config import get_settings


def _root() -> Path:
    raw = Path(get_settings().raw_dir).resolve().parent
    d = raw / "pending_rewrite"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(thread_id: str) -> Path:
    safe = thread_id.replace(":", "_").replace("/", "_")
    return _root() / f"{safe}.json"


def save_pending(
    *,
    thread_id: str,
    user_id: str,
    resume_id: str,
    diff: list[dict[str, Any]],
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "thread_id": thread_id,
        "user_id": str(user_id),
        "resume_id": str(resume_id),
        "diff": diff,
        "preview": preview or {},
        "created_at": time.time(),
        "status": "pending_rewrite",
    }
    _path(thread_id).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def load_pending(thread_id: str) -> dict[str, Any] | None:
    path = _path(thread_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if data.get("status") != "pending_rewrite":
        return None
    return data


def clear_pending(thread_id: str) -> bool:
    path = _path(thread_id)
    if path.exists():
        try:
            path.unlink()
            return True
        except OSError:
            return False
    return False


def save_pending_by_resume(
    *,
    user_id: str,
    resume_id: str,
    diff: list[dict[str, Any]],
    preview: dict[str, Any] | None = None,
    thread_id: str | None = None,
) -> dict[str, Any]:
    tid = thread_id or f"rewrite:{user_id}:{resume_id}"
    return save_pending(
        thread_id=tid,
        user_id=user_id,
        resume_id=resume_id,
        diff=diff,
        preview=preview,
    )
