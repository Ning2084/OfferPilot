from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from offerpilot.db import get_db
from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import JobDescription, Resume, User
from offerpilot.rag.store import resume_chunk_store
from offerpilot.schemas import (
    JdCreateRequest,
    JdDetail,
    JdGenQuestionsRequest,
    JdGenQuestionsResponse,
    JdListItem,
    JdMatchRequest,
    JdMatchResponse,
    JdSuggestItem,
    JdSuggestResponse,
)
from offerpilot.security import get_current_user
from offerpilot.services.job_questions import gen_job_questions
from offerpilot.services.jd_analyze import (
    analyze_jd,
    extract_job_title,
    match_resume_jd,
    suggest_roles_for_resume,
)
from offerpilot.services.workspace import attach_match_snapshot, extract_match_snapshot, matched_resume_id
from offerpilot.tools.internal import run_tool


def _tool_analyze_jd(raw_text: str) -> dict:
    """CRUD/parse helper (create JD). Match path uses invoke_task instead."""
    out = run_tool("analyze_jd", {"raw_text": raw_text})
    if not out.get("ok"):
        raise HTTPException(
            status_code=500,
            detail={"code": "E_TOOL", "message": out.get("error") or "analyze_jd failed"},
        )
    return out.get("result") or {}


def _graph_analyze_and_match(
    *, user_id: str, resume_parsed: dict, jd_text: str
) -> tuple[dict, dict, str]:
    """Business match via LangGraph skill_jd_analyze subgraph."""
    from offerpilot.resilience.fallback import allow_service_fallback

    result = invoke_task(
        user_id=str(user_id),
        skill_name="jd_analyze",
        user_input="请解析岗位并匹配我的简历",
        resume_parsed=resume_parsed,
        jd_text=jd_text,
    )
    payload = skill_payload(result)
    parsed = payload.get("parsed") if isinstance(payload.get("parsed"), dict) else {}
    match = payload.get("match") if isinstance(payload.get("match"), dict) else {}
    if parsed:
        return parsed, match, str(result.get("via") or "graph:skill_jd_analyze")
    if allow_service_fallback():
        parsed = _tool_analyze_jd(jd_text)
        from offerpilot.tools.internal import run_tool as _rt

        m = _rt("match_resume_jd", {"parsed_resume": resume_parsed, "parsed_jd": parsed})
        match = (m.get("result") or {}) if m.get("ok") else {}
        return parsed, match, "fallback:tool"
    raise HTTPException(
        status_code=503,
        detail={
            "code": "E_GRAPH",
            "message": result.get("degraded_reason")
            or result.get("error")
            or "岗位匹配图执行失败（可设 OP_ALLOW_SERVICE_FALLBACK=1 启用工具兜底）",
            "degraded": True,
            "via": "graph:failed",
        },
    )

router = APIRouter(prefix="/api/jd", tags=["jd"])


def _latest_resume(db: Session, user_id: uuid.UUID) -> Resume | None:
    return (
        db.query(Resume)
        .filter(Resume.user_id == user_id)
        .order_by(Resume.version.desc())
        .first()
    )


def _save_jd_chunks(user_id: str, jd_id: str, parsed: dict, raw_text: str) -> None:
    resume_chunk_store.upsert_jd_sections(user_id, jd_id, parsed, raw_text)


def _resolve_resume(db: Session, user: User, resume_id: uuid.UUID | None) -> Resume:
    if resume_id:
        resume = db.get(Resume, resume_id)
        if not resume or resume.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
        return resume
    resume = _latest_resume(db, user.id)
    if not resume:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "请先上传简历后再匹配"},
        )
    return resume


def _norm_title_key(title: str | None) -> str:
    """Dedupe key: 后端工程师（Python） == 后端工程师(Python)."""
    s = (title or "").strip()
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"\s+", "", s)
    return s.casefold()


def _display_title(title: str | None, raw_text: str | None = None) -> str:
    t = (title or "").strip()
    if not t or t in {"粘贴 JD", "粘贴JD", "JD", "未命名"}:
        t = extract_job_title(raw_text or "")
    return t.replace("（", "(").replace("）", ")")[:48]


def _resolve_title(title: str | None, raw_text: str) -> str:
    t = (title or "").strip()
    if t and t not in {"粘贴 JD", "粘贴JD", "JD", "未命名"}:
        return _display_title(t)
    return _display_title(extract_job_title(raw_text))


def _upsert_job(
    db: Session,
    *,
    user_id: uuid.UUID,
    title: str,
    raw_text: str,
    parsed: dict,
    company: str | None = None,
    write_rag: bool = False,
) -> JobDescription:
    """Create or update by normalized title; remove older duplicates."""
    display = _display_title(title, raw_text)
    key = _norm_title_key(display)
    rows = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user_id)
        .order_by(JobDescription.created_at.desc())
        .all()
    )
    same = [
        r
        for r in rows
        if _norm_title_key(_display_title(r.title, r.raw_text)) == key
    ]
    if same:
        row = same[0]
        row.title = display
        row.company = company
        row.raw_text = raw_text
        row.parsed = parsed
        for dup in same[1:]:
            db.delete(dup)
        db.commit()
        db.refresh(row)
    else:
        row = JobDescription(
            user_id=user_id,
            title=display,
            company=company,
            raw_text=raw_text,
            parsed=parsed,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    if write_rag:
        _save_jd_chunks(str(user_id), str(row.id), parsed, raw_text)
    return row


@router.post("", response_model=JdDetail)
def create_jd(
    body: JdCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdDetail:
    parsed = _tool_analyze_jd(body.raw_text)
    title = _resolve_title(body.title, body.raw_text)
    row = _upsert_job(
        db,
        user_id=user.id,
        title=title,
        raw_text=body.raw_text,
        parsed=parsed,
        company=body.company,
        write_rag=True,
    )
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
    seen: set[str] = set()
    dups: list[JobDescription] = []
    for r in rows:
        display_title = _display_title(r.title, r.raw_text)
        key = _norm_title_key(display_title)
        if key in seen:
            dups.append(r)
            continue
        seen.add(key)
        parsed = r.parsed or {}
        snap = extract_match_snapshot(parsed) or {}
        rid = matched_resume_id(parsed)
        items.append(
            JdListItem(
                jd_id=r.id,
                title=display_title,
                company=r.company,
                created_at=r.created_at,
                low_confidence=bool(parsed.get("low_confidence")),
                stack_count=len(parsed.get("stack") or []),
                match_score=snap.get("score"),
                matched_resume_id=rid,
                gap_count=len(snap.get("gaps") or []) if isinstance(snap.get("gaps"), list) else 0,
            )
        )
    if dups:
        for row in dups:
            db.delete(row)
        db.commit()
    return items


@router.post("/gen-questions", response_model=JdGenQuestionsResponse)
def gen_questions_for_job(
    body: JdGenQuestionsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdGenQuestionsResponse:
    """岗位出题：仅依据 JD 生成题目（LLM / 检索增强 / 规则），不使用简历。"""
    row = db.get(JobDescription, body.jd_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, detail={"code": "E_NOT_FOUND", "message": "岗位不存在"})
    parsed = row.parsed if isinstance(row.parsed, dict) and row.parsed else analyze_jd(row.raw_text or "")
    # 去掉匹配快照等非 JD 字段，避免泄露简历侧信息进 prompt
    clean = {
        k: v
        for k, v in (parsed or {}).items()
        if not str(k).startswith("_") and k not in ("match",)
    }
    out = gen_job_questions(
        clean,
        role_hint=row.title or extract_job_title(row.raw_text or "") or "目标岗位",
        difficulty=body.difficulty,
        n=body.n,
        user_id=str(user.id),
    )
    return JdGenQuestionsResponse(
        jd_id=row.id,
        role=out.get("role"),
        questions=list(out.get("questions") or []),
        total=int(out.get("total") or 0),
        degraded=bool(out.get("degraded")),
        provider=out.get("provider"),
        evidence=list(out.get("evidence") or []),
    )


@router.post("/suggest-match", response_model=JdSuggestResponse)
def suggest_match(
    body: JdMatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdSuggestResponse:
    """根据简历推荐匹配岗位并计算匹配分（同名岗位覆盖更新，不堆重复）。"""
    resume = _resolve_resume(db, user, body.resume_id)
    roles = suggest_roles_for_resume(resume.parsed or {})
    suggestions: list[JdSuggestItem] = []
    # 推荐路径：直接 analyze+match，避免每个岗位各跑一遍完整 LangGraph
    for role in roles:
        title = _display_title(str(role.get("title") or "推荐岗位"))
        raw_text = str(role.get("requirements") or "").strip()
        if not raw_text:
            continue
        if not raw_text.startswith("岗位"):
            raw_text = f"岗位：{title}\n{raw_text}"
        parsed = analyze_jd(raw_text)
        match = match_resume_jd(resume.parsed or {}, parsed)
        via = "direct:analyze+match"
        match["resume_id"] = str(resume.id)
        match["via"] = via
        parsed_with_match = attach_match_snapshot(parsed, match, resume.id)
        row = _upsert_job(
            db,
            user_id=user.id,
            title=title,
            raw_text=raw_text,
            parsed=parsed_with_match,
            write_rag=True,
        )
        match["jd_id"] = str(row.id)
        suggestions.append(
            JdSuggestItem(
                title=row.title or title,
                jd_id=row.id,
                raw_text=raw_text,
                parsed=parsed,
                match=match,
            )
        )
    if not suggestions:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "未能根据简历生成可匹配岗位，请改用粘贴岗位"},
        )
    return JdSuggestResponse(resume_id=resume.id, suggestions=suggestions)


@router.post("/match", response_model=JdMatchResponse)
def match_jd(
    body: JdMatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdMatchResponse:
    resume = _resolve_resume(db, user, body.resume_id)

    jd_id: uuid.UUID | None = None
    parsed: dict
    title: str | None = None
    match: dict
    via: str

    if body.jd_id:
        row = db.get(JobDescription, body.jd_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "岗位不存在"})
        jd_id = row.id
        title = _display_title(row.title, row.raw_text)
        existing = row.parsed if isinstance(row.parsed, dict) else {}
        has_body = bool(existing.get("stack") or existing.get("must"))
        if has_body:
            # 已解析岗位：只重算匹配，跳过 analyze_jd + 完整 LangGraph
            clean = {
                k: v
                for k, v in existing.items()
                if not str(k).startswith("_") and k not in ("match",)
            }
            parsed = clean
            match = match_resume_jd(resume.parsed or {}, dict(clean))
            via = "direct:rematch"
        else:
            parsed, match, via = _graph_analyze_and_match(
                user_id=str(user.id),
                resume_parsed=resume.parsed or {},
                jd_text=row.raw_text or "",
            )
    elif body.raw_text:
        title = _resolve_title(body.title, body.raw_text)
        jd_id = None
        parsed, match, via = _graph_analyze_and_match(
            user_id=str(user.id),
            resume_parsed=resume.parsed or {},
            jd_text=body.raw_text,
        )
    else:
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "请提供岗位 id 或岗位要求文本"},
        )

    match["resume_id"] = str(resume.id)
    match["via"] = via
    parsed_with_match = attach_match_snapshot(parsed, match, resume.id)
    if body.raw_text and not body.jd_id:
        row = _upsert_job(
            db,
            user_id=user.id,
            title=title or _resolve_title(None, body.raw_text),
            raw_text=body.raw_text,
            parsed=parsed_with_match,
            company=body.company,
            write_rag=True,
        )
        jd_id = row.id
        title = row.title
    elif body.jd_id and jd_id:
        row = db.get(JobDescription, jd_id)
        if row:
            row.parsed = parsed_with_match
            row.title = title or row.title
            db.commit()
            db.refresh(row)

    match["jd_id"] = str(jd_id) if jd_id else None
    return JdMatchResponse(
        jd_id=jd_id,
        resume_id=resume.id,
        parsed=parsed,
        match=match,
        title=title,
    )


@router.delete("")
def clear_jds(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Clear all matched JDs for current user (keeps resume)."""
    from offerpilot.models import Application, Interview

    rows = db.query(JobDescription).filter(JobDescription.user_id == user.id).all()
    n = len(rows)
    if n:
        (
            db.query(Application)
            .filter(Application.user_id == user.id, Application.jd_id.isnot(None))
            .update({Application.jd_id: None}, synchronize_session=False)
        )
        (
            db.query(Interview)
            .filter(Interview.user_id == user.id, Interview.jd_id.isnot(None))
            .update({Interview.jd_id: None}, synchronize_session=False)
        )
        for r in rows:
            db.delete(r)
        db.commit()
        resume_chunk_store.clear_user_jds(str(user.id))
    return {"ok": True, "deleted_count": n, "message": "已清空岗位匹配记录"}


@router.get("/{jd_id}", response_model=JdDetail)
def get_jd(
    jd_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JdDetail:
    row = db.get(JobDescription, jd_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "岗位不存在"})
    title = _display_title(row.title, row.raw_text)
    return JdDetail(
        jd_id=row.id,
        user_id=row.user_id,
        title=title,
        company=row.company,
        raw_text=row.raw_text,
        parsed=row.parsed or {},
        created_at=row.created_at,
    )
