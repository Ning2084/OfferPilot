from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.models import JobDescription, Resume, User
from offerpilot.rag.store import resume_chunk_store
from offerpilot.schemas import (
    JdCreateRequest,
    JdDetail,
    JdListItem,
    JdMatchRequest,
    JdMatchResponse,
)
from offerpilot.security import get_current_user
from offerpilot.services.jd_analyze import analyze_jd, match_resume_jd

router = APIRouter(prefix="/api/jd", tags=["jd"])


def _latest_resume(db: Session, user_id: uuid.UUID) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.user_id == user_id)
        .order_by(Resume.version.desc())
        .first()
    )


def _save_jd_chunks(user_id: str, jd_id: str, parsed: dict, raw_text: str) -> None:
    # reuse file-backed store namespace via synthetic sections
    payload = {
        "must": parsed.get("must") or [],
        "plus": parsed.get("plus") or [],
        "implicit": parsed.get("implicit") or [],
        "stack": parsed.get("stack") or [],
        "raw_preview": raw_text[:2000],
        "doc_type": "jd",
        "jd_id": jd_id,
    }
    resume_chunk_store.upsert_resume_sections(f"jd:{user_id}", 1, payload)


@router.post("", response_model=JdDetail)
def create_jd(
    body: JdCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdDetail:
    parsed = analyze_jd(body.raw_text)
    row = JobDescription(
        user_id=user.id,
        title=body.title,
        company=body.company,
        raw_text=body.raw_text,
        parsed=parsed,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    _save_jd_chunks(str(user.id), str(row.id), parsed, body.raw_text)
    return JdDetail(
        jd_id=row.id,
        user_id=row.user_id,
        title=row.title,
        company=row.company,
        raw_text=row.raw_text,
        parsed=row.parsed or {},
        created_at=row.created_at,
    )


@router.get("", response_model=list[JdListItem])
def list_jds(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[JdListItem]:
    rows = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user.id)
        .order_by(JobDescription.created_at.desc())
        .all()
    )
    items: list[JdListItem] = []
    for r in rows:
        parsed = r.parsed or {}
        items.append(
            JdListItem(
                jd_id=r.id,
                title=r.title,
                company=r.company,
                created_at=r.created_at,
                low_confidence=bool(parsed.get("low_confidence")),
                stack_count=len(parsed.get("stack") or []),
            )
        )
    return items


@router.post("/match", response_model=JdMatchResponse)
def match_jd(
    body: JdMatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdMatchResponse:
    resume: Resume | None
    if body.resume_id:
        resume = db.get(Resume, body.resume_id)
        if not resume or resume.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
    else:
        resume = _latest_resume(db, user.id)
        if not resume:
            raise HTTPException(
                status_code=400,
                detail={"code": "E_VALIDATION", "message": "请先上传简历后再匹配"},
            )

    jd_id: uuid.UUID | None = None
    parsed: dict
    if body.jd_id:
        row = db.get(JobDescription, body.jd_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        jd_id = row.id
        parsed = row.parsed or analyze_jd(row.raw_text)
    elif body.raw_text:
        parsed = analyze_jd(body.raw_text)
        row = JobDescription(
            user_id=user.id,
            title=body.title,
            company=body.company,
            raw_text=body.raw_text,
            parsed=parsed,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        jd_id = row.id
        _save_jd_chunks(str(user.id), str(row.id), parsed, body.raw_text)
    else:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "请提供 jd_id 或 raw_text"},
        )

    match = match_resume_jd(resume.parsed or {}, parsed)
    match["resume_id"] = str(resume.id)
    match["jd_id"] = str(jd_id) if jd_id else None
    return JdMatchResponse(jd_id=jd_id, resume_id=resume.id, parsed=parsed, match=match)


@router.get("/{jd_id}", response_model=JdDetail)
def get_jd(
    jd_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdDetail:
    row = db.get(JobDescription, jd_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
    return JdDetail(
        jd_id=row.id,
        user_id=row.user_id,
        title=row.title,
        company=row.company,
        raw_text=row.raw_text,
        parsed=row.parsed or {},
        created_at=row.created_at,
    )
