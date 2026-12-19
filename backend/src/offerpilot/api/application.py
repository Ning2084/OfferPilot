from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import Application, User
from offerpilot.security import get_current_user
from offerpilot.services.application_review import STATUSES, review_applications

router = APIRouter(prefix="/api/application", tags=["application"])


class CreateBody(BaseModel):
    company: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=255)
    direction: str = Field(default="未分类", max_length=64)
    status: str = Field(default="applied")
    note: str | None = None
    jd_id: uuid.UUID | None = None
    resume_id: uuid.UUID | None = None


class PatchBody(BaseModel):
    status: str | None = None
    note: str | None = None
    direction: str | None = None
    company: str | None = None
    role: str | None = None


def _public(row: Application) -> dict:
    return {
        "id": str(row.id),
        "company": row.company,
        "role": row.role,
        "direction": row.direction,
        "status": row.status,
        "note": row.note,
        "jd_id": str(row.jd_id) if row.jd_id else None,
        "resume_id": str(row.resume_id) if row.resume_id else None,
        "events": row.events or [],
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _owned(db: Session, user: User, app_id: uuid.UUID) -> Application:
    row = db.get(Application, app_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "投递记录不存在"})
    return row


def _rows_as_dicts(rows: list[Application]) -> list[dict]:
    out = []
    for r in rows:
        out.append(
            {
                "id": str(r.id),
                "company": r.company,
                "role": r.role,
                "direction": r.direction,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "updated_at": r.updated_at.isoformat() if r.updated_at else "",
            }
        )
    return out


@router.get("/list")
def list_applications(
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Application).filter(Application.user_id == user.id)
    if status:
        if status not in STATUSES:
            raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "无效状态"})
        q = q.filter(Application.status == status)
    rows = q.order_by(Application.updated_at.desc()).limit(100).all()
    review = review_applications(_rows_as_dicts(rows))
    return {
        "items": [_public(r) for r in rows],
        "stats": {
            "total": review["total"],
            "by_status": review["by_status"],
        },
    }


@router.get("/review")
def get_review(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ = db  # CRUD list still uses db; review goes through graph skill
    result = invoke_task(
        user_id=str(user.id),
        skill_name="application_review",
        user_input="请复盘我的投递进度与方向策略",
    )
    from offerpilot.resilience.fallback import allow_service_fallback, graph_failed_payload

    payload = skill_payload(result)
    if result.get("ok") and (payload.get("by_direction") is not None or payload.get("total") is not None):
        return {**payload, "via": result.get("via")}
    if allow_service_fallback():
        rows = (
            db.query(Application)
            .filter(Application.user_id == user.id)
            .order_by(Application.updated_at.desc())
            .all()
        )
        fallback = review_applications(_rows_as_dicts(rows))
        fallback["degraded"] = True
        fallback["degraded_reason"] = (
            result.get("degraded_reason") or result.get("error") or "graph_review_fallback"
        )
        fallback["via"] = "service:review_applications"
        return fallback
    return graph_failed_payload(
        result=result,
        reason="graph_review_failed",
        via="graph:failed",
        extra={"total": 0, "by_direction": {}, "actions": []},
    )


@router.post("")
def create_application(
    body: CreateBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.status not in STATUSES:
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "无效状态"})
    now = datetime.now(timezone.utc).isoformat()
    row = Application(
        user_id=user.id,
        company=body.company.strip(),
        role=body.role.strip(),
        direction=(body.direction or "未分类").strip() or "未分类",
        status=body.status,
        note=body.note,
        jd_id=body.jd_id,
        resume_id=body.resume_id,
        events=[{"at": now, "status": body.status, "note": "创建"}],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _public(row)


@router.patch("/{application_id}")
def patch_application(
    application_id: uuid.UUID,
    body: PatchBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, application_id)
    if body.status is not None:
        if body.status not in STATUSES:
            raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "无效状态"})
        row.status = body.status
    if body.note is not None:
        row.note = body.note
    if body.direction is not None:
        row.direction = body.direction.strip() or row.direction
    if body.company is not None:
        row.company = body.company.strip() or row.company
    if body.role is not None:
        row.role = body.role.strip() or row.role
    events = list(row.events or [])
    events.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "status": row.status,
            "note": body.note or "更新",
        }
    )
    row.events = events[-50:]
    row.updated_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _public(row)
