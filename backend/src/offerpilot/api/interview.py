from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.models import Interview, JobDescription, Resume, User
from offerpilot.security import get_current_user
from offerpilot.services.jd_analyze import analyze_jd
from offerpilot.services.mock_interview import (
    MAX_ROUNDS,
    apply_answer,
    gen_opening_question,
    summarize_rounds,
)

router = APIRouter(prefix="/api/interview", tags=["interview"])


class StartRequest(BaseModel):
    resume_id: uuid.UUID | None = None
    jd_id: uuid.UUID | None = None
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")


class AnswerRequest(BaseModel):
    answer: str = Field(min_length=1)


def _resume(db: Session, user: User, resume_id: uuid.UUID | None) -> Resume:
    if resume_id:
        row = db.get(Resume, resume_id)
        if not row or row.user_id != user.id:
            raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
        return row
    row = (
        db.query(Resume)
        .filter(Resume.user_id == user.id)
        .order_by(Resume.version.desc())
        .first()
    )
    if not row:
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "请先上传简历"})
    return row


def _jd(db: Session, user: User, jd_id: uuid.UUID | None) -> tuple[dict, uuid.UUID | None, str | None]:
    if jd_id:
        row = db.get(JobDescription, jd_id)
        if not row or row.user_id != user.id:
            raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        parsed = row.parsed if isinstance(row.parsed, dict) else {}
        clean = {k: v for k, v in parsed.items() if not str(k).startswith("_")}
        return clean or analyze_jd(row.raw_text), row.id, row.title
    latest = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user.id)
        .order_by(JobDescription.created_at.desc())
        .first()
    )
    if not latest:
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "请先在 JD 模块保存岗位"})
    parsed = latest.parsed if isinstance(latest.parsed, dict) else {}
    clean = {k: v for k, v in parsed.items() if not str(k).startswith("_")}
    return clean or analyze_jd(latest.raw_text), latest.id, latest.title


def _owned(db: Session, user: User, interview_id: uuid.UUID) -> Interview:
    row = db.get(Interview, interview_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "面试不存在"})
    return row


def _target_rounds(row: Interview) -> int:
    meta = row.summary if isinstance(row.summary, dict) else {}
    try:
        n = int(meta.get("target_rounds") or MAX_ROUNDS)
    except (TypeError, ValueError):
        n = MAX_ROUNDS
    return max(1, min(n, 8))


def _public(row: Interview) -> dict:
    rounds = row.rounds or []
    idx = row.current_index or 0
    current_q = None
    if row.status != "finished" and rounds and 0 <= idx < len(rounds):
        current_q = rounds[idx].get("q")
    target = _target_rounds(row)
    return {
        "interview_id": str(row.id),
        "resume_id": str(row.resume_id) if row.resume_id else None,
        "jd_id": str(row.jd_id) if row.jd_id else None,
        "difficulty": row.difficulty,
        "status": row.status,
        "current_index": row.current_index,
        "awaiting_followup": False,
        "question": current_q,
        "followup": None,
        "total_questions": target,
        "rounds": rounds,
        "summary": row.summary,
        "mode": "adaptive",
        "degraded": bool(
            (row.summary or {}).get("degraded")
            or any(isinstance(r, dict) and r.get("degraded") for r in rounds)
        ),
        "degraded_reason": (row.summary or {}).get("degraded_reason"),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("")
def list_interviews(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Interview)
        .filter(Interview.user_id == user.id)
        .order_by(Interview.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "interview_id": str(r.id),
            "status": r.status,
            "difficulty": r.difficulty,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "overall": (r.summary or {}).get("overall"),
            "answered": (r.summary or {}).get("answered")
            or len([x for x in (r.rounds or []) if x.get("a")]),
            "total": int((r.summary or {}).get("target_rounds") or MAX_ROUNDS),
        }
        for r in rows
    ]


@router.delete("")
def clear_interviews(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = db.query(Interview).filter(Interview.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "deleted_count": n, "message": "已清空历史面试"}


@router.delete("/{interview_id}")
def delete_interview(
    interview_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, interview_id)
    db.delete(row)
    db.commit()
    return {"ok": True, "deleted_interview_id": str(interview_id)}


@router.post("/start")
def start_interview(
    body: StartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """自适应开场：只精出第一题，后续题在作答后按上下文生成。"""
    resume = _resume(db, user, body.resume_id)
    jd_parsed, jd_id, title = _jd(db, user, body.jd_id)
    role = title or "目标岗位"
    opening = gen_opening_question(
        resume.parsed or {},
        jd_parsed,
        role_hint=role,
        difficulty=body.difficulty,
    )
    first = {
        "index": 1,
        "track": opening.get("track") or "project",
        "q": opening.get("q") or "",
        "keywords": opening.get("keywords") or [],
        "rationale": opening.get("rationale") or "",
        "degraded": bool(opening.get("degraded")),
        "provider": opening.get("provider"),
    }
    if not first["q"]:
        raise HTTPException(500, detail={"code": "E_GEN", "message": "开场题生成失败"})

    row = Interview(
        user_id=user.id,
        resume_id=resume.id,
        jd_id=jd_id,
        difficulty=body.difficulty,
        status="in_progress",
        rounds=[first],
        current_index=0,
        awaiting_followup=False,
        summary={
            "target_rounds": MAX_ROUNDS,
            "mode": "adaptive",
            "role": role,
            "degraded": bool(opening.get("degraded")),
            "provider": opening.get("provider"),
        },
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    payload = _public(row)
    payload["degraded"] = bool(opening.get("degraded"))
    payload["provider"] = opening.get("provider")
    payload["via"] = "adaptive:opening"
    return payload


@router.get("/{interview_id}")
def get_interview(
    interview_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _public(_owned(db, user, interview_id))


@router.post("/{interview_id}/answer")
def answer_interview(
    interview_id: uuid.UUID,
    body: AnswerRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, interview_id)
    if row.status == "finished":
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "面试已结束"})

    resume = db.get(Resume, row.resume_id) if row.resume_id else None
    jd_parsed, _, title = _jd(db, user, row.jd_id)
    role = (row.summary or {}).get("role") if isinstance(row.summary, dict) else None
    role = role or title or "目标岗位"

    result = apply_answer(
        list(row.rounds or []),
        body.answer,
        current_index=int(row.current_index or 0),
        resume=(resume.parsed if resume else {}) or {},
        jd=jd_parsed,
        role_hint=str(role),
        difficulty=row.difficulty or "medium",
        max_rounds=_target_rounds(row),
    )
    if result.get("error"):
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": result["error"]})

    row.rounds = result["rounds"]
    row.current_index = result["current_index"]
    row.awaiting_followup = False
    row.updated_at = datetime.now(timezone.utc)
    meta = dict(row.summary or {}) if isinstance(row.summary, dict) else {}
    if result.get("degraded"):
        meta["degraded"] = True
    row.summary = meta

    if result.get("phase") == "finished_questions":
        summary = summarize_rounds(row.rounds)
        summary["target_rounds"] = _target_rounds(row)
        summary["mode"] = "adaptive"
        summary["role"] = role
        row.summary = summary
        row.status = "finished"

    db.add(row)
    db.commit()
    db.refresh(row)
    out = _public(row)
    out["last_scores"] = result.get("last_scores")
    out["last_advice"] = result.get("last_advice")
    out["phase"] = result.get("phase")
    out["next_provider"] = result.get("next_provider")
    return out


@router.post("/{interview_id}/finish")
def finish_interview(
    interview_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, interview_id)
    summary = summarize_rounds(list(row.rounds or []))
    summary["target_rounds"] = _target_rounds(row)
    summary["mode"] = "adaptive"
    if isinstance(row.summary, dict) and row.summary.get("role"):
        summary["role"] = row.summary.get("role")
    row.summary = summary
    row.status = "finished"
    row.updated_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _public(row)
