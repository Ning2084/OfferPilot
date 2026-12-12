from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.models import JobDescription, Resume, User
from offerpilot.security import get_current_user
from offerpilot.services.gap_graph import build_gap_graph
from offerpilot.services.jd_analyze import analyze_jd

router = APIRouter(prefix="/api/gap-graph", tags=["gap"])


class GapGraphRequest(BaseModel):
    resume_id: uuid.UUID | None = None
    jd_id: uuid.UUID | None = None
    raw_text: str | None = Field(default=None, description="可选：内联 JD 文本")


def _resolve_resume(db: Session, user: User, resume_id: uuid.UUID | None) -> Resume:
    if resume_id:
        row = db.get(Resume, resume_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
        return row
    row = (
        db.query(Resume)
        .filter(Resume.user_id == user.id)
        .order_by(Resume.version.desc())
        .first()
    )
    if not row:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "请先上传简历"},
        )
    return row


def _resolve_jd_parsed(
    db: Session, user: User, jd_id: uuid.UUID | None, raw_text: str | None
) -> tuple[dict, uuid.UUID | None, str | None]:
    if jd_id:
        row = db.get(JobDescription, jd_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        return row.parsed or analyze_jd(row.raw_text), row.id, row.title
    if raw_text and raw_text.strip():
        return analyze_jd(raw_text), None, None
    latest = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user.id)
        .order_by(JobDescription.created_at.desc())
        .first()
    )
    if not latest:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "请先在 JD 匹配模块保存或粘贴 JD"},
        )
    return latest.parsed or analyze_jd(latest.raw_text), latest.id, latest.title


@router.get("")
def get_gap_graph(
    resume_id: uuid.UUID | None = Query(default=None),
    jd_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = _resolve_resume(db, user, resume_id)
    jd_parsed, resolved_jd_id, title = _resolve_jd_parsed(db, user, jd_id, None)
    graph = build_gap_graph(db, resume.parsed or {}, jd_parsed, role_hint=title or "目标岗位")
    return {
        "resume_id": str(resume.id),
        "jd_id": str(resolved_jd_id) if resolved_jd_id else None,
        **graph,
    }


@router.post("")
def post_gap_graph(
    body: GapGraphRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = _resolve_resume(db, user, body.resume_id)
    jd_parsed, resolved_jd_id, title = _resolve_jd_parsed(db, user, body.jd_id, body.raw_text)
    graph = build_gap_graph(db, resume.parsed or {}, jd_parsed, role_hint=title or "目标岗位")
    return {
        "resume_id": str(resume.id),
        "jd_id": str(resolved_jd_id) if resolved_jd_id else None,
        **graph,
    }
