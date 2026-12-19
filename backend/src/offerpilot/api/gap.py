from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import JobDescription, Resume, User
from offerpilot.security import get_current_user
from offerpilot.services.workspace import extract_match_snapshot
from offerpilot.tools.internal import run_tool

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


def _resolve_jd(
    db: Session, user: User, jd_id: uuid.UUID | None, raw_text: str | None
) -> tuple[dict, str, uuid.UUID | None, str | None]:
    """Return (jd_parsed, jd_text, jd_id, title)."""
    if jd_id:
        row = db.get(JobDescription, jd_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        parsed = row.parsed
        if not parsed:
            out = run_tool("analyze_jd", {"raw_text": row.raw_text or ""})
            parsed = (out.get("result") or {}) if out.get("ok") else {}
        return parsed or {}, row.raw_text or "", row.id, row.title
    if raw_text and raw_text.strip():
        return {}, raw_text, None, None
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
    parsed = latest.parsed or {}
    return parsed, latest.raw_text or "", latest.id, latest.title


def _build_via_graph(
    *,
    user_id: str,
    resume: dict,
    jd_parsed: dict,
    jd_text: str,
    role_hint: str | None,
) -> dict:
    snap = extract_match_snapshot(jd_parsed) or {}
    result = invoke_task(
        user_id=str(user_id),
        skill_name="gap_graph",
        user_input="请生成技能差距图谱与补齐顺序",
        resume_parsed=resume,
        jd_parsed=jd_parsed or None,
        jd_text=jd_text or None,
        match=snap or None,
        role_hint=role_hint or "目标岗位",
    )
    graph = skill_payload(result)
    if not result.get("ok") and not (graph.get("nodes") or graph.get("gaps") is not None):
        raise HTTPException(
            status_code=500,
            detail={
                "code": "E_GRAPH",
                "message": result.get("error")
                or ";".join(result.get("warnings") or [])
                or "gap_graph skill failed",
            },
        )
    return {
        **graph,
        "via": result.get("via") or "graph:skill_gap_graph",
        "node_trace": result.get("node_trace") or [],
        "degraded": bool(result.get("degraded") or graph.get("degraded")),
        "degraded_reason": result.get("degraded_reason") or graph.get("degraded_reason"),
    }


@router.get("")
def get_gap_graph(
    resume_id: uuid.UUID | None = Query(default=None),
    jd_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = _resolve_resume(db, user, resume_id)
    jd_parsed, jd_text, resolved_jd_id, title = _resolve_jd(db, user, jd_id, None)
    graph = _build_via_graph(
        user_id=str(user.id),
        resume=resume.parsed or {},
        jd_parsed=jd_parsed,
        jd_text=jd_text,
        role_hint=title or "目标岗位",
    )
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
    jd_parsed, jd_text, resolved_jd_id, title = _resolve_jd(db, user, body.jd_id, body.raw_text)
    graph = _build_via_graph(
        user_id=str(user.id),
        resume=resume.parsed or {},
        jd_parsed=jd_parsed,
        jd_text=jd_text,
        role_hint=title or "目标岗位",
    )
    return {
        "resume_id": str(resume.id),
        "jd_id": str(resolved_jd_id) if resolved_jd_id else None,
        **graph,
    }
