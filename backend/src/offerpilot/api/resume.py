from __future__ import annotations

import logging
import re
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from offerpilot.config import get_settings
from offerpilot.db import SessionLocal, get_db
from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import Application, Interview, JobDescription, Profile, Resume, User
from offerpilot.rag.store import resume_chunk_store
from offerpilot.schemas import Diagnosis, ResumeDetail, ResumeListItem, UploadResponse
from offerpilot.security import get_current_user
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.services.parse_resume import parse_resume_file


def _bg_full_diagnose(user_id: str, resume_id: str, parsed: dict) -> None:
    """上传后异步跑完整诊断，不阻塞结构化预览返回。"""
    log = logging.getLogger("offerpilot.resume")
    db = SessionLocal()
    try:
        diagnosis_data = _diagnosis_via_graph(str(user_id), parsed, str(resume_id))
        if not isinstance(diagnosis_data, dict) or not isinstance(diagnosis_data.get("issues"), list):
            diagnosis_data = diagnose_resume(parsed).model_dump()
            diagnosis_data["via"] = "service:diagnose_resume:bg"
        stored = Diagnosis.model_validate(
            {
                "ok": diagnosis_data.get("ok", True),
                "issues": diagnosis_data.get("issues") or [],
                "coverage": diagnosis_data.get("coverage") or {},
                "degraded": bool(diagnosis_data.get("degraded")),
                "degraded_reason": diagnosis_data.get("degraded_reason"),
            }
        ).model_dump()
        stored["via"] = diagnosis_data.get("via") or "graph:bg"
        row = db.get(Resume, uuid.UUID(str(resume_id)))
        if row and str(row.user_id) == str(user_id):
            row.diagnosis = stored
            db.commit()
    except Exception as exc:  # noqa: BLE001
        log.warning("background diagnose failed for %s: %s", resume_id, exc)
        db.rollback()
    finally:
        db.close()


def _diagnosis_via_graph(user_id: str, parsed: dict, resume_id: str | None = None) -> dict:
    """Run resume_diagnose skill subgraph; service fallback only if OP_ALLOW_SERVICE_FALLBACK=1."""
    from offerpilot.resilience.fallback import allow_service_fallback, graph_failed_payload

    result = invoke_task(
        user_id=str(user_id),
        skill_name="resume_diagnose",
        user_input="请诊断我的简历",
        resume_parsed=parsed,
        resume_id=resume_id,
    )
    payload = skill_payload(result)
    diagnosis = payload.get("diagnosis") if isinstance(payload.get("diagnosis"), dict) else payload
    if result.get("ok") and isinstance(diagnosis, dict) and (
        "issues" in diagnosis or diagnosis.get("ok") is not None
    ):
        diagnosis = {**diagnosis, "via": result.get("via")}
        return diagnosis
    if allow_service_fallback():
        fallback = diagnose_resume(parsed).model_dump()
        fallback["degraded"] = True
        fallback["degraded_reason"] = (
            result.get("degraded_reason") or result.get("error") or "graph_diagnose_fallback"
        )
        fallback["via"] = "service:diagnose_resume"
        return fallback
    return graph_failed_payload(
        result=result,
        reason="graph_diagnose_failed",
        via="graph:failed",
        extra={"issues": [], "coverage": {}},
    )

router = APIRouter(prefix="/api/resume", tags=["resume"])

# Product rule: at most one resume history (empty or latest only).
RESUME_HISTORY_LIMIT = 1


def _detach_resume_fks(db: Session, resume_ids: list[uuid.UUID]) -> None:
    """Nullify FKs so resume rows can be deleted (interviews/applications keep history)."""
    if not resume_ids:
        return
    (
        db.query(Interview)
        .filter(Interview.resume_id.in_(resume_ids))
        .update({Interview.resume_id: None}, synchronize_session=False)
    )
    (
        db.query(Application)
        .filter(Application.resume_id.in_(resume_ids))
        .update({Application.resume_id: None}, synchronize_session=False)
    )


def _clear_user_jds(db: Session, user_id: uuid.UUID) -> int:
    """Drop all JDs for user (match facts invalidated when resume is replaced)."""
    rows = db.query(JobDescription).filter(JobDescription.user_id == user_id).all()
    if not rows:
        return 0
    (
        db.query(Application)
        .filter(Application.user_id == user_id, Application.jd_id.isnot(None))
        .update({Application.jd_id: None}, synchronize_session=False)
    )
    (
        db.query(Interview)
        .filter(Interview.user_id == user_id, Interview.jd_id.isnot(None))
        .update({Interview.jd_id: None}, synchronize_session=False)
    )
    n = len(rows)
    for r in rows:
        db.delete(r)
    db.commit()
    try:
        resume_chunk_store.clear_user_jds(str(user_id))
    except Exception:  # noqa: BLE001
        pass
    return n


def _prune_resumes_keep_only(
    db: Session, user_id: uuid.UUID, keep_id: uuid.UUID, *, clear_jds: bool = False
) -> int:
    """Delete all resume rows for user except keep_id. Returns deleted count."""
    keep = db.query(Resume).filter(Resume.id == keep_id, Resume.user_id == user_id).first()
    keep_path = keep.file_path if keep else None
    older = (
        db.query(Resume)
        .filter(Resume.user_id == user_id, Resume.id != keep_id)
        .all()
    )
    if not older:
        if clear_jds:
            _clear_user_jds(db, user_id)
        return 0
    drop_ids = [r.id for r in older]
    _detach_resume_fks(db, drop_ids)
    n = 0
    for r in older:
        try:
            resume_chunk_store.delete_resume_version(str(user_id), r.version)
        except Exception:  # noqa: BLE001
            pass
        if r.file_path and r.file_path != keep_path:
            Path(r.file_path).unlink(missing_ok=True)
        db.delete(r)
        n += 1
    if n:
        db.commit()
    if clear_jds:
        _clear_user_jds(db, user_id)
    return n


def _filename_stem(filename: str | None) -> str:
    raw = (filename or "").strip()
    if not raw:
        return ""
    stem = Path(raw).stem.strip()
    return stem or ""


def _resume_file_stem(parsed: dict | None, file_path: str | None = None) -> str:
    data = parsed or {}
    stem = _filename_stem(data.get("original_filename"))
    if stem:
        return stem
    stem = _filename_stem(data.get("source_file"))
    if stem and len(stem) < 48 and "-" not in stem:
        return stem
    stem = _filename_stem(Path(file_path).name if file_path else None)
    if stem and len(stem) < 48 and "-" not in stem:
        return stem
    return "未命名"


def _resume_base_name(parsed: dict | None, file_path: str | None = None) -> str:
    """Display: 解析姓名_上传文件名."""
    data = parsed or {}
    person = str(data.get("name") or "").strip() or "简历"
    # strip path-ish / overly long names
    person = re.sub(r"[\\/]+", "", person)[:32]
    file_stem = _resume_file_stem(data, file_path)
    return f"{person}_{file_stem}"


def _assign_version_labels(rows: list[Resume]) -> dict[uuid.UUID, str]:
    """Same 姓名_文件名 → first keeps label, later get _v2 / _v3 … (by version asc)."""
    counts: dict[str, int] = {}
    labels: dict[uuid.UUID, str] = {}
    for row in sorted(rows, key=lambda r: (r.version, r.created_at)):
        base = _resume_base_name(row.parsed, row.file_path)
        n = counts.get(base, 0) + 1
        counts[base] = n
        labels[row.id] = base if n == 1 else f"{base}_v{n}"
    return labels


def _unlink_file(path: str | None) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _scrub_resume_profile(db: Session, user_id: uuid.UUID) -> None:
    """Drop resume-derived hints from profile so old diagnosis does not linger."""
    profile = db.get(Profile, user_id)
    if not profile:
        return
    payload = dict(profile.payload or {})
    for key in (
        "last_skill",
        "resume_version",
        "resume_id",
        "diagnosis_issue_types",
        "priority_gaps",
        "target_stack",
    ):
        payload.pop(key, None)
    profile.payload = payload
    # Keep city/salary if user set them; clear summary if it looks resume-bound
    if profile.summary and ("简历" in profile.summary or "诊断" in profile.summary):
        profile.summary = ""



@router.post("/upload", response_model=UploadResponse)
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadResponse:
    log = logging.getLogger("offerpilot.resume")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix != ".pdf":
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VALIDATION", "message": "格式错误：仅支持 PDF 文件"},
        )

    settings = get_settings()
    resume_id = uuid.uuid4()
    user_dir = Path(settings.raw_dir) / "pdf" / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    dest = user_dir / f"{resume_id}{suffix}"

    try:
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail={"code": "E_IO", "message": f"保存文件失败：{exc}"},
        ) from exc

    max_version = db.query(func.max(Resume.version)).filter(Resume.user_id == user.id).scalar() or 0
    version = int(max_version) + 1

    try:
        parsed = parse_resume_file(dest, user_id=str(user.id), version=version)
    except ValueError as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": str(exc)}) from exc
    except Exception as exc:  # noqa: BLE001
        dest.unlink(missing_ok=True)
        log.exception("resume parse crashed")
        raise HTTPException(
            status_code=500,
            detail={"code": "E_PARSE", "message": f"解析失败，请换 PDF/DOCX 重试：{exc}"},
        ) from exc

    original_filename = Path(file.filename or f"resume{suffix}").name
    parsed_data = parsed.model_dump()
    parsed_data["original_filename"] = original_filename
    # Keep human-facing source name; disk path stays on Resume.file_path
    parsed_data["source_file"] = original_filename

    # 上传关键路径：规则快诊 → 立即返回结构化预览；完整图诊断后台补齐
    try:
        diagnosis_data = diagnose_resume(parsed_data, use_llm=False).model_dump()
        diagnosis_data["via"] = "service:diagnose_resume:rules_fast"
        diagnosis_data["pending_full"] = True
    except Exception as exc:  # noqa: BLE001
        log.warning("fast diagnose failed on upload: %s", exc)
        diagnosis_data = {
            "ok": True,
            "issues": [],
            "coverage": {},
            "degraded": True,
            "degraded_reason": f"快诊降级：{exc}",
            "via": "service:diagnose_resume:empty",
            "pending_full": True,
        }

    stored_diagnosis = Diagnosis.model_validate(
        {
            "ok": diagnosis_data.get("ok", True),
            "issues": diagnosis_data.get("issues") or [],
            "coverage": diagnosis_data.get("coverage") or {},
            "degraded": bool(diagnosis_data.get("degraded")),
            "degraded_reason": diagnosis_data.get("degraded_reason"),
        }
    ).model_dump()
    stored_diagnosis["via"] = diagnosis_data.get("via")
    if diagnosis_data.get("pending_full"):
        stored_diagnosis["pending_full"] = True

    row = Resume(
        id=resume_id,
        user_id=user.id,
        version=version,
        file_path=str(dest),
        parsed=parsed_data,
        diagnosis=stored_diagnosis,
    )
    db.add(row)
    db.commit()

    # 始终只保留一份简历；新上传覆盖旧简历时同步清空岗位匹配（须重新匹配）
    try:
        _prune_resumes_keep_only(db, user.id, resume_id, clear_jds=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("prune older resumes skipped after upload: %s", exc)
        db.rollback()

    # RAG must never kill upload (Chroma upsert failure → still return upload OK)
    try:
        resume_chunk_store.upsert_resume_sections(str(user.id), version, parsed_data)
    except Exception as exc:  # noqa: BLE001
        log.warning("RAG upsert skipped after upload: %s", exc)

    background_tasks.add_task(
        _bg_full_diagnose,
        str(user.id),
        str(resume_id),
        parsed_data,
    )

    return UploadResponse(
        resume_id=resume_id,
        user_id=user.id,
        version=version,
        parsed=parsed_data,
        diagnosis=stored_diagnosis,
    )


@router.get("", response_model=list[ResumeListItem])
def list_resumes(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ResumeListItem]:
    rows = (
        db.query(Resume)
        .filter(Resume.user_id == user.id)
        .order_by(Resume.version.desc())
        .all()
    )
    labels = _assign_version_labels(rows)
    items: list[ResumeListItem] = []
    for r in rows[:RESUME_HISTORY_LIMIT]:
        parsed = r.parsed or {}
        diagnosis = r.diagnosis or {}
        edu_summary = None
        edus = parsed.get("educations") or []
        if isinstance(edus, list) and edus:
            top = edus[0] if isinstance(edus[0], dict) else {}
            degree = str(top.get("degree") or "").strip()
            major = str(top.get("major") or "").strip()
            school = str(top.get("school") or "").strip()
            bits = [x for x in (degree, major, school) if x]
            edu_summary = " · ".join(bits) if bits else None
        age_val = parsed.get("age")
        age_int = int(age_val) if isinstance(age_val, (int, float)) else None
        items.append(
            ResumeListItem(
                resume_id=r.id,
                version=r.version,
                created_at=r.created_at,
                name=parsed.get("name"),
                label=labels.get(r.id) or _resume_base_name(parsed, r.file_path),
                original_filename=parsed.get("original_filename"),
                age=age_int,
                education_summary=edu_summary,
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
    raw = _diagnosis_via_graph(str(user.id), row.parsed, str(row.id))
    # strip non-schema keys for response_model
    diagnosis = Diagnosis.model_validate(
        {
            "ok": raw.get("ok", True),
            "issues": raw.get("issues") or [],
            "coverage": raw.get("coverage") or {},
            "degraded": bool(raw.get("degraded")),
            "degraded_reason": raw.get("degraded_reason"),
        }
    )
    stored = diagnosis.model_dump()
    stored["via"] = raw.get("via")
    row.diagnosis = stored
    db.commit()
    return diagnosis


@router.delete("/{resume_id}")
def delete_resume(
    resume_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete one resume version (DB row + raw file + RAG chunks for that version)."""
    row = db.get(Resume, resume_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
    version = row.version
    file_path = row.file_path
    _detach_resume_fks(db, [resume_id])
    db.delete(row)
    db.commit()
    _unlink_file(file_path)
    removed = resume_chunk_store.delete_resume_version(str(user.id), version)
    remaining = db.query(Resume).filter(Resume.user_id == user.id).count()
    if remaining == 0:
        _scrub_resume_profile(db, user.id)
        db.commit()
    return {
        "ok": True,
        "deleted_resume_id": str(resume_id),
        "deleted_version": version,
        "rag_chunks_removed": removed,
        "remaining": remaining,
    }


@router.delete("")
def clear_all_resumes(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Clear all resume versions for current user so a later return is not polluted by history."""
    rows = db.query(Resume).filter(Resume.user_id == user.id).all()
    count = len(rows)
    paths = [r.file_path for r in rows]
    _detach_resume_fks(db, [r.id for r in rows])
    for r in rows:
        db.delete(r)
    _scrub_resume_profile(db, user.id)
    db.commit()
    jds_n = _clear_user_jds(db, user.id)
    for p in paths:
        _unlink_file(p)
    # also wipe user raw dir leftovers
    settings = get_settings()
    user_dir = Path(settings.raw_dir) / "pdf" / str(user.id)
    if user_dir.exists():
        shutil.rmtree(user_dir, ignore_errors=True)
    rag_n = resume_chunk_store.clear_user_resumes(str(user.id))
    return {
        "ok": True,
        "deleted_count": count,
        "jds_cleared": jds_n,
        "rag_chunks_removed": rag_n,
        "message": "已清空本账号简历、关联岗位匹配与简历向量块；投递记录仍保留。",
    }


@router.post("/{resume_id}/rewrite")
def rewrite_preview(
    resume_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.get(Resume, resume_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
    if not row.parsed:
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": "无有效解析结果"})
    tid = f"rewrite:{user.id}:{resume_id}"
    graph_out = invoke_task(
        user_id=str(user.id),
        skill_name="resume_rewrite",
        user_input="请改写优化我的简历要点",
        resume_parsed=row.parsed,
        resume_id=str(row.id),
        thread_id=tid,
    )
    result = skill_payload(graph_out)
    # interrupt path: pending file holds diff; graph paused on thread
    from offerpilot.memory.pending_rewrite import load_pending

    pending = load_pending(tid)
    if graph_out.get("interrupted") or pending:
        if pending and isinstance(pending.get("diff"), list):
            result = {
                **result,
                "diff": pending["diff"],
                "warnings": list((pending.get("preview") or {}).get("warnings") or result.get("warnings") or []),
                "bullets": (pending.get("preview") or {}).get("bullets"),
            }
        result["resume_id"] = str(row.id)
        result["needs_confirm"] = True
        result["via"] = graph_out.get("via")
        result["pending_thread_id"] = tid
        result["interrupt"] = graph_out.get("interrupt") or {
            "type": "pending_rewrite",
            "thread_id": tid,
            "message": "改写需确认；POST /api/resume/{id}/rewrite/confirm 或 /api/chat/resume",
        }
        return result

    if not graph_out.get("ok") and not result.get("diff"):
        raise HTTPException(
            status_code=500,
            detail={
                "code": "E_GRAPH",
                "message": graph_out.get("error")
                or ";".join(graph_out.get("warnings") or [])
                or "rewrite skill failed",
            },
        )
    result["resume_id"] = str(row.id)
    result["needs_confirm"] = True
    result["via"] = graph_out.get("via")
    result["pending_thread_id"] = tid
    return result


@router.post("/{resume_id}/rewrite/confirm")
def rewrite_confirm(
    resume_id: uuid.UUID,
    body: dict,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """User-confirmed write: prefer Command(resume) on interrupted graph thread."""
    from langgraph.types import Command
    from sqlalchemy import func

    from offerpilot.graph.build import get_graph
    from offerpilot.memory.pending_rewrite import clear_pending, load_pending
    from offerpilot.services.diagnose import diagnose_resume
    from offerpilot.services.resume_rewrite import apply_diff_to_resume

    row = db.get(Resume, resume_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})

    tid = str(body.get("thread_id") or f"rewrite:{user.id}:{resume_id}")
    confirmed = body.get("confirmed", True)
    if confirmed is False or body.get("cancel"):
        clear_pending(tid)
        try:
            from offerpilot.observability.langsmith_setup import graph_run_config

            graph = get_graph()
            cfg = graph_run_config(
                tid,
                run_name="rewrite_cancel",
                tags=["offerpilot", "resume", "rewrite"],
                metadata={"user_id": str(user.id), "resume_id": str(resume_id)},
            )
            snap = graph.get_state(cfg)
            if getattr(snap, "interrupts", None):
                graph.invoke(Command(resume={"confirmed": False, "cancelled": True}), cfg)
        except Exception:  # noqa: BLE001
            logging.getLogger("offerpilot.resume").warning("interrupt cancel failed", exc_info=True)
        return {"pending_rewrite": False, "cancelled": True}

    # Official: resume interrupted skill (applies inside graph)
    try:
        from offerpilot.observability.langsmith_setup import graph_run_config

        graph = get_graph()
        config = graph_run_config(
            tid,
            run_name="rewrite_confirm",
            tags=["offerpilot", "resume", "rewrite"],
            metadata={"user_id": str(user.id), "resume_id": str(resume_id)},
        )
        snap = graph.get_state(config)
        if getattr(snap, "interrupts", None):
            final = graph.invoke(Command(resume={"confirmed": True}), config)
            skill_out = (final or {}).get("skill_output") or {}
            nested = skill_out.get("output") if isinstance(skill_out.get("output"), dict) else {}
            if nested.get("applied") or nested.get("version"):
                return {
                    "resume_id": nested.get("resume_id"),
                    "version": nested.get("version"),
                    "parsed": nested.get("parsed"),
                    "diagnosis": nested.get("diagnosis"),
                    "pending_rewrite": False,
                    "via": "graph:Command(resume)",
                }
    except Exception:  # noqa: BLE001
        logging.getLogger("offerpilot.resume").warning(
            "Command(resume) apply failed; falling back to REST apply", exc_info=True
        )

    diff = body.get("diff") or []
    if not isinstance(diff, list) or not diff:
        pending = load_pending(tid)
        if pending and isinstance(pending.get("diff"), list):
            diff = pending["diff"]
    if not isinstance(diff, list) or not diff:
        raise HTTPException(status_code=400, detail={"code": "E_VALIDATION", "message": "缺少改写 diff"})
    new_parsed = apply_diff_to_resume(row.parsed or {}, diff)
    if isinstance(new_parsed, dict):
        src = row.parsed or {}
        if src.get("original_filename") and not new_parsed.get("original_filename"):
            new_parsed["original_filename"] = src["original_filename"]
        if src.get("source_file") and not new_parsed.get("source_file"):
            new_parsed["source_file"] = src["source_file"]
    max_version = db.query(func.max(Resume.version)).filter(Resume.user_id == user.id).scalar() or 0
    version = int(max_version) + 1
    diagnosis = diagnose_resume(new_parsed)
    new_row = Resume(
        user_id=user.id,
        version=version,
        file_path=row.file_path,
        parsed=new_parsed,
        diagnosis=diagnosis.model_dump(),
    )
    db.add(new_row)
    clear_pending(tid)
    db.commit()
    db.refresh(new_row)
    _prune_resumes_keep_only(db, user.id, new_row.id)
    try:
        resume_chunk_store.upsert_resume_sections(str(user.id), new_row.version, new_row.parsed or {})
    except Exception:  # noqa: BLE001
        logging.getLogger("offerpilot.resume").warning(
            "RAG upsert skipped after rewrite confirm", exc_info=True
        )
    return {
        "resume_id": str(new_row.id),
        "version": new_row.version,
        "parsed": new_row.parsed,
        "diagnosis": new_row.diagnosis,
        "pending_rewrite": False,
        "via": "rest:fallback",
    }
