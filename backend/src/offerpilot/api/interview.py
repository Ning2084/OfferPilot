from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import Interview, JobDescription, Resume, User
from offerpilot.security import get_current_user
from offerpilot.services.jd_analyze import analyze_jd
from offerpilot.services.mock_interview import (
    apply_answer,
    build_question_plan,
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
        return row.parsed or analyze_jd(row.raw_text), row.id, row.title
    latest = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user.id)
        .order_by(JobDescription.created_at.desc())
        .first()
    )
    if not latest:
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": "请先在 JD 模块保存岗位"})
    return latest.parsed or analyze_jd(latest.raw_text), latest.id, latest.title


def _owned(db: Session, user: User, interview_id: uuid.UUID) -> Interview:
    row = db.get(Interview, interview_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "面试不存在"})
    return row


def _public(row: Interview) -> dict:
    rounds = row.rounds or []
    idx = row.current_index or 0
    awaiting = bool(row.awaiting_followup)
    current_q = None
    followup = None
    if row.status != "finished" and rounds:
        if 0 <= idx < len(rounds):
            current_q = rounds[idx].get("q")
            if awaiting:
                followup = rounds[idx].get("followup")
    return {
        "interview_id": str(row.id),
        "resume_id": str(row.resume_id) if row.resume_id else None,
        "jd_id": str(row.jd_id) if row.jd_id else None,
        "difficulty": row.difficulty,
        "status": row.status,
        "current_index": row.current_index,
        "awaiting_followup": row.awaiting_followup,
        "question": current_q,
        "followup": followup,
        "total_questions": len(rounds),
        "rounds": rounds,
        "summary": row.summary,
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
            or len([x for x in (r.rounds or []) if x.get("scores")]),
            "total": len(r.rounds or []),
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
    resume = _resume(db, user, body.resume_id)
    jd_parsed, jd_id, title = _jd(db, user, body.jd_id)
    graph_out = invoke_task(
        user_id=str(user.id),
        skill_name="mock_interview",
        user_input="开始模拟面试，按我的简历和目标岗位出题",
        resume_parsed=resume.parsed or {},
        resume_id=str(resume.id),
        jd_parsed=jd_parsed,
        role_hint=title or "目标岗位",
        difficulty=body.difficulty,
    )
    payload_skill = skill_payload(graph_out)
    qs = payload_skill.get("questions") or []
    if qs:
        plan = [
            {
                "index": q.get("index") or i,
                "track": q.get("track") or "tech",
                "q": q.get("q") or "",
                "keywords": q.get("keywords") or [],
            }
            for i, q in enumerate(qs, 1)
            if isinstance(q, dict) and q.get("q")
        ]
    else:
        plan = build_question_plan(
            resume.parsed or {},
            jd_parsed,
            difficulty=body.difficulty,
            role_hint=title or "目标岗位",
        )
    row = Interview(
        user_id=user.id,
        resume_id=resume.id,
        jd_id=jd_id,
        difficulty=body.difficulty,
        status="in_progress",
        rounds=plan,
        current_index=0,
        awaiting_followup=False,
        summary={},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    payload = _public(row)
    payload["degraded"] = bool(
        graph_out.get("degraded") or payload_skill.get("degraded", not graph_out.get("ok"))
    )
    payload["provider"] = payload_skill.get("provider") or "graph"
    payload["via"] = graph_out.get("via")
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
    result = apply_answer(
        list(row.rounds or []),
        body.answer,
        awaiting_followup=bool(row.awaiting_followup),
        current_index=int(row.current_index or 0),
    )
    if result.get("error"):
        raise HTTPException(400, detail={"code": "E_VALIDATION", "message": result["error"]})
    row.rounds = result["rounds"]
    row.current_index = result["current_index"]
    row.awaiting_followup = result["awaiting_followup"]
    row.updated_at = datetime.now(timezone.utc)
    if result.get("phase") == "finished_questions":
        row.summary = summarize_rounds(row.rounds)
    db.add(row)
    db.commit()
    db.refresh(row)
    out = _public(row)
    out["last_scores"] = result.get("last_scores")
    out["last_advice"] = result.get("last_advice")
    out["phase"] = result.get("phase")
    return out


@router.post("/{interview_id}/finish")
def finish_interview(
    interview_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, user, interview_id)
    summary = summarize_rounds(list(row.rounds or []))
    row.summary = summary
    row.status = "finished"
    row.updated_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _public(row)
