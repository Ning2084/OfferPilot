from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from offerpilot.config import get_settings
from offerpilot.db import get_db
from offerpilot.models import Resume, User
from offerpilot.rag.store import resume_chunk_store
from offerpilot.schemas import Diagnosis, ResumeDetail, ResumeListItem, UploadResponse
from offerpilot.security import get_current_user
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.services.parse_resume import parse_resume_file

router = APIRouter(prefix="/api/resume", tags=["resume"])


@router.post("/upload", response_model=UploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadResponse:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".docx", ".doc"}:
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": "仅支持 PDF/DOCX"})

    settings = get_settings()
    resume_id = uuid.uuid4()
    user_dir = Path(settings.raw_dir) / "pdf" / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    dest = user_dir / f"{resume_id}{suffix}"

    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    max_version = db.query(func.max(Resume.version)).filter(Resume.user_id == user.id).scalar() or 0
    version = int(max_version) + 1

    try:
        parsed = parse_resume_file(dest, user_id=str(user.id), version=version)
    except ValueError as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": str(exc)}) from exc

    diagnosis = diagnose_resume(parsed)
    row = Resume(
        id=resume_id,
        user_id=user.id,
        version=version,
        file_path=str(dest),
        parsed=parsed.model_dump(),
        diagnosis=diagnosis.model_dump(),
    )
    db.add(row)
    db.commit()

    resume_chunk_store.upsert_resume_sections(str(user.id), version, parsed.model_dump())

    return UploadResponse(
        resume_id=resume_id,
        user_id=user.id,
        version=version,
        parsed=parsed.model_dump(),
        diagnosis=diagnosis.model_dump(),
    )


@router.get("", response_model=list[ResumeListItem])
def list_resumes(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ResumeListItem]:
    rows = (
        db.query(Resume)
        .filter(Resume.user_id == user.id)
        .order_by(Resume.version.desc())
        .all()
    )
    items: list[ResumeListItem] = []
    for r in rows:
        parsed = r.parsed or {}
        diagnosis = r.diagnosis or {}
        items.append(
            ResumeListItem(
                resume_id=r.id,
                version=r.version,
                created_at=r.created_at,
                name=parsed.get("name"),
                parse_warning_count=len(parsed.get("parse_warnings") or []),
                issue_count=len(diagnosis.get("issues") or []),
            )
        )
    return items


@router.get("/{resume_id}", response_model=ResumeDetail)
def get_resume(
    resume_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeDetail:
    row = db.get(Resume, resume_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
    return ResumeDetail(
        resume_id=row.id,
        user_id=row.user_id,
        version=row.version,
        source_file=row.file_path,
        parsed=row.parsed or {},
        diagnosis=row.diagnosis or {},
        created_at=row.created_at,
    )


@router.post("/{resume_id}/diagnose", response_model=Diagnosis)
def rediagnose(
    resume_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Diagnosis:
    row = db.get(Resume, resume_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
    if not row.parsed:
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": "无有效解析结果"})
    diagnosis = diagnose_resume(row.parsed)
    row.diagnosis = diagnosis.model_dump()
    db.commit()
    return diagnosis
