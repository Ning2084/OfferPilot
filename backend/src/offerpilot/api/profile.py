import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from offerpilot.config import get_settings
from offerpilot.db import get_db
from offerpilot.memory.profile_schema import normalize_profile
from offerpilot.memory.profile_store import build_user_summary, load_profile_for_api, public_memories
from offerpilot.models import Application, Interview, JobDescription, Profile, Resume, SessionRecord, TraceEvent, User
from offerpilot.rag.store import resume_chunk_store
from offerpilot.schemas import ProfileOut, ProfilePatch
from offerpilot.security import get_current_user


def _sync_lg_store(user_id: str, payload: dict, summary: str) -> None:
    """Best-effort mirror into LangGraph Store (same backend as graph)."""
    try:
        from offerpilot.graph.checkpoint import get_store
        from offerpilot.memory.lg_store import store_put_profile

        store = get_store()
        if store is not None:
            store_put_profile(store, user_id, payload, summary)
    except Exception:  # noqa: BLE001
        pass

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileOut:
    payload, summary, memories = load_profile_for_api(db, user.id)
    return ProfileOut(payload=payload, summary=summary, memories=memories)


@router.patch("", response_model=ProfileOut)
def patch_profile(
    body: ProfilePatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileOut:
    row = db.get(Profile, user.id)
    if not row:
        row = Profile(user_id=user.id, payload={}, summary="")
        db.add(row)
    payload = dict(row.payload or {})
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        if v is None:
            payload.pop(k, None)
        else:
            payload[k] = v
    # Keep legacy mirrors for UI that still posts target_role / salary_city
    if data.get("target_role") and not data.get("target_roles"):
        payload["target_roles"] = [str(data["target_role"])]
    if data.get("salary_city") and not data.get("location_pref"):
        payload["location_pref"] = [str(data["salary_city"])]
    payload = normalize_profile(payload, user_id=str(user.id))
    row.payload = payload
    row.summary = build_user_summary(payload)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    payload_out = dict(row.payload or {})
    summary_out = row.summary or ""
    _sync_lg_store(str(user.id), payload_out, summary_out)
    return ProfileOut(
        payload=payload_out,
        summary=summary_out,
        memories=public_memories(payload_out),
    )


@router.delete("/workspace")
def clear_workspace(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Clear resumes, JDs, chat sessions/traces, interviews for current user.

    Keeps account, profile preferences, and application tracking rows.
    """
    from offerpilot.api.resume import _detach_resume_fks

    settings = get_settings()
    # Sessions + traces
    sessions = db.query(SessionRecord).filter(SessionRecord.user_id == user.id).all()
    thread_ids = [s.thread_id for s in sessions]
    traces_n = 0
    if thread_ids:
        traces_n = (
            db.query(TraceEvent)
            .filter(TraceEvent.thread_id.in_(thread_ids))
            .delete(synchronize_session=False)
        )
    sessions_n = (
        db.query(SessionRecord).filter(SessionRecord.user_id == user.id).delete(synchronize_session=False)
    )

    # Interviews (before JD/resume deletes to avoid FK issues)
    interviews_n = (
        db.query(Interview).filter(Interview.user_id == user.id).delete(synchronize_session=False)
    )

    # Resumes
    resumes = db.query(Resume).filter(Resume.user_id == user.id).all()
    resume_ids = [r.id for r in resumes]
    paths = [r.file_path for r in resumes if r.file_path]
    if resume_ids:
        _detach_resume_fks(db, resume_ids)
    resumes_n = db.query(Resume).filter(Resume.user_id == user.id).delete(synchronize_session=False)

    # JDs
    jds = db.query(JobDescription).filter(JobDescription.user_id == user.id).all()
    jd_ids = [str(j.id) for j in jds]
    if jds:
        db.query(Application).filter(Application.user_id == user.id, Application.jd_id.isnot(None)).update(
            {Application.jd_id: None}, synchronize_session=False
        )
    jds_n = db.query(JobDescription).filter(JobDescription.user_id == user.id).delete(synchronize_session=False)

    # Trim episodic memories from profile (keep preference fields)
    profile = db.get(Profile, user.id)
    if profile:
        payload = dict(profile.payload or {})
        payload.pop("memories", None)
        profile.payload = payload
        profile.summary = build_user_summary(payload)

    db.commit()

    for p in paths:
        try:
            Path(p).unlink(missing_ok=True)
        except OSError:
            pass
    user_dir = Path(settings.raw_dir) / "pdf" / str(user.id)
    if user_dir.exists():
        shutil.rmtree(user_dir, ignore_errors=True)

    rag_resume = resume_chunk_store.clear_user_resumes(str(user.id))
    rag_jd = resume_chunk_store.clear_user_jds(str(user.id))
    _ = jd_ids  # cleared via clear_user_jds

    return {
        "ok": True,
        "resumes": resumes_n,
        "jds": jds_n,
        "sessions": sessions_n,
        "traces": traces_n,
        "interviews": interviews_n,
        "rag_chunks_removed": rag_resume + rag_jd,
        "message": "已清空简历、岗位、历史会话与历史面试；投递跟踪与账号偏好仍保留。",
    }
