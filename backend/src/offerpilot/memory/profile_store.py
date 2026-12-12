from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from offerpilot.models import Profile


def load_profile(db: Session, user_id: UUID) -> tuple[dict[str, Any], str]:
    row = db.get(Profile, user_id)
    if not row:
        return {}, "暂无画像摘要。"
    return dict(row.payload or {}), row.summary or "暂无画像摘要。"


def reflect_write(db: Session, user_id: UUID, delta: dict[str, Any], summary: str | None = None) -> None:
    row = db.get(Profile, user_id)
    if not row:
        row = Profile(user_id=user_id, payload={}, summary="")
        db.add(row)
    payload = dict(row.payload or {})
    payload.update(delta)
    row.payload = payload
    if summary:
        row.summary = summary
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
