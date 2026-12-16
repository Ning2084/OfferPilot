"""Workspace facts for sequential module gates (resume → JD → gap/interview)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from offerpilot.models import JobDescription, Resume


MATCH_KEY = "_match"
MATCHED_RESUME_KEY = "_matched_resume_id"


def attach_match_snapshot(parsed: dict | None, match: dict | None, resume_id: uuid.UUID | str) -> dict:
    """Embed lightweight match snapshot into JD.parsed (no schema migration)."""
    out = dict(parsed or {})
    m = dict(match or {})
    rid = str(resume_id)
    out[MATCHED_RESUME_KEY] = rid
    out[MATCH_KEY] = {
        "resume_id": rid,
        "score": m.get("score"),
        "breakdown": m.get("breakdown") if isinstance(m.get("breakdown"), dict) else {},
        "gaps": m.get("gaps") if isinstance(m.get("gaps"), list) else [],
        "via": m.get("via"),
    }
    return out


def extract_match_snapshot(parsed: dict | None) -> dict | None:
    data = parsed or {}
    snap = data.get(MATCH_KEY)
    if isinstance(snap, dict) and snap:
        return snap
    return None


def matched_resume_id(parsed: dict | None) -> str | None:
    data = parsed or {}
    rid = data.get(MATCHED_RESUME_KEY)
    if rid:
        return str(rid)
    snap = extract_match_snapshot(data)
    if snap and snap.get("resume_id"):
        return str(snap["resume_id"])
    return None


def jd_is_matched_for_resume(parsed: dict | None, resume_id: str | None) -> bool:
    """True if JD has usable parsed content tied to current resume (or legacy unmatched tag)."""
    data = parsed or {}
    has_body = bool(data.get("stack") or data.get("must") or data.get("plus") or extract_match_snapshot(data))
    if not has_body:
        return False
    if not resume_id:
        return False
    tagged = matched_resume_id(data)
    # Legacy rows (pre-tag): count as matched for current resume so history unlocks gap.
    if not tagged:
        return True
    return tagged == resume_id


def resume_label(parsed: dict | None, file_path: str | None = None) -> str:
    data = parsed or {}
    name = str(data.get("name") or "").strip() or "简历"
    stem = str(data.get("original_filename") or data.get("source_file") or "").strip()
    if stem:
        from pathlib import Path

        stem = Path(stem).stem[:40]
        return f"{name}_{stem}" if name != "简历" else stem
    return name


def build_workspace(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    resume = (
        db.query(Resume)
        .filter(Resume.user_id == user_id)
        .order_by(Resume.version.desc(), Resume.created_at.desc())
        .first()
    )
    resume_out: dict[str, Any] | None = None
    resume_id_str: str | None = None
    has_resume = False
    if resume and isinstance(resume.parsed, dict) and resume.parsed:
        resume_id_str = str(resume.id)
        has_resume = True
        issues = (resume.diagnosis or {}).get("issues") if isinstance(resume.diagnosis, dict) else []
        resume_out = {
            "resume_id": resume_id_str,
            "label": resume_label(resume.parsed, resume.file_path),
            "version": resume.version,
            "issue_count": len(issues) if isinstance(issues, list) else 0,
            "created_at": resume.created_at.isoformat() if resume.created_at else None,
        }

    rows = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user_id)
        .order_by(JobDescription.created_at.desc())
        .all()
    )
    jobs: list[dict[str, Any]] = []
    for r in rows:
        parsed = r.parsed or {}
        if not jd_is_matched_for_resume(parsed, resume_id_str):
            continue
        snap = extract_match_snapshot(parsed) or {}
        title = (r.title or "").strip() or "未命名岗位"
        jobs.append(
            {
                "jd_id": str(r.id),
                "title": title,
                "company": r.company,
                "match_score": snap.get("score"),
                "matched_resume_id": matched_resume_id(parsed) or resume_id_str,
                "gap_count": len(snap.get("gaps") or []) if isinstance(snap.get("gaps"), list) else 0,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "match": snap or None,
                "parsed": {k: v for k, v in parsed.items() if not str(k).startswith("_")},
            }
        )

    has_match = has_resume and len(jobs) > 0
    return {
        "resume": resume_out,
        "jobs": jobs,
        "gates": {
            "has_resume": has_resume,
            "has_match": has_match,
            "can_resume": True,
            "can_jd": has_resume,
            "can_gap": has_match,
            "can_interview": has_match,
        },
    }
