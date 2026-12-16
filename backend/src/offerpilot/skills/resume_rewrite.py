from __future__ import annotations

import uuid
from typing import Any

from langgraph.types import interrupt

from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


def _confirmed(decision: Any) -> bool:
    if decision is True:
        return True
    if decision is False or decision is None:
        return False
    if isinstance(decision, dict):
        if "confirmed" in decision:
            return bool(decision.get("confirmed"))
        if decision.get("cancelled") or decision.get("cancel"):
            return False
    if isinstance(decision, str):
        return decision.strip().lower() in {"1", "true", "yes", "y", "confirm", "confirmed"}
    return bool(decision)


def _apply_confirmed_rewrite(
    *,
    user_id: str,
    resume_id: str,
    diff: list[dict[str, Any]],
) -> dict[str, Any]:
    from sqlalchemy import func

    from offerpilot.db import SessionLocal
    from offerpilot.models import Resume
    from offerpilot.rag.store import resume_chunk_store
    from offerpilot.services.diagnose import diagnose_resume
    from offerpilot.services.resume_rewrite import apply_diff_to_resume

    db = SessionLocal()
    try:
        row = db.get(Resume, uuid.UUID(str(resume_id)))
        if not row or str(row.user_id) != str(user_id):
            return {"ok": False, "error": "resume_not_found"}
        new_parsed = apply_diff_to_resume(row.parsed or {}, diff)
        if isinstance(new_parsed, dict):
            src = row.parsed or {}
            if src.get("original_filename") and not new_parsed.get("original_filename"):
                new_parsed["original_filename"] = src["original_filename"]
            if src.get("source_file") and not new_parsed.get("source_file"):
                new_parsed["source_file"] = src["source_file"]
        max_version = db.query(func.max(Resume.version)).filter(Resume.user_id == row.user_id).scalar() or 0
        version = int(max_version) + 1
        diagnosis = diagnose_resume(new_parsed)
        new_row = Resume(
            user_id=row.user_id,
            version=version,
            file_path=row.file_path,
            parsed=new_parsed,
            diagnosis=diagnosis.model_dump(),
        )
        db.add(new_row)
        db.commit()
        db.refresh(new_row)
        # Keep only this resume as the single history
        from offerpilot.api.resume import _prune_resumes_keep_only

        _prune_resumes_keep_only(db, row.user_id, new_row.id)
        try:
            resume_chunk_store.upsert_resume_sections(str(user_id), new_row.version, new_row.parsed or {})
        except Exception:  # noqa: BLE001
            pass
        return {
            "ok": True,
            "resume_id": str(new_row.id),
            "version": new_row.version,
            "parsed": new_row.parsed,
            "diagnosis": new_row.diagnosis,
        }
    finally:
        db.close()


class ResumeRewriteSkill(SkillSubgraph):
    name = "resume_rewrite"
    description = "改写简历句子（不编造事实），需用户确认后落库"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        resume = state.get("resume_parsed") or {}
        if not resume:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["缺少简历，无法改写"],
            )

        thread_id = state.get("thread_id") or ""
        user_id = str(state.get("user_id") or "")
        resume_id = str(state.get("resume_id") or "")

        from offerpilot.memory.pending_rewrite import clear_pending, load_pending, save_pending

        # After Command(resume=...), this node restarts; reuse cached diff to avoid re-LLM
        pending = load_pending(thread_id) if thread_id else None
        result: dict[str, Any]
        if pending and pending.get("diff") and (
            not user_id or str(pending.get("user_id")) == user_id
        ):
            result = {
                "ok": True,
                "diff": pending.get("diff") or [],
                "bullets": (pending.get("preview") or {}).get("bullets"),
                "warnings": list((pending.get("preview") or {}).get("warnings") or []),
                "needs_confirm": True,
                "via": "pending_cache",
            }
            if not resume_id:
                resume_id = str(pending.get("resume_id") or "")
        else:
            skill_out = state.get("skill_output") or {}
            gaps: list[Any] = []
            if isinstance(skill_out.get("gaps"), list):
                gaps = skill_out["gaps"]
            elif isinstance(skill_out.get("output"), dict) and isinstance(
                skill_out["output"].get("gaps"), list
            ):
                gaps = skill_out["output"]["gaps"]
            jd = state.get("jd_parsed") or {}
            keywords = list(jd.get("stack") or [])[:20]
            out = run_tool(
                "rewrite_resume",
                {
                    "parsed_resume": resume,
                    "gaps": gaps[:8],
                    "jd_keywords": keywords,
                },
            )
            if not out.get("ok"):
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output={},
                    warnings=[str(out.get("error") or "rewrite_resume failed")],
                )
            result = dict(out.get("result") or {})
            result["needs_confirm"] = True
            result["hint"] = "请确认后再写入新版本，系统不会自动覆盖。"
            result["via"] = "tool:rewrite_resume"
            diff = result.get("diff") or []
            if thread_id and user_id and resume_id and isinstance(diff, list) and diff:
                save_pending(
                    thread_id=thread_id,
                    user_id=user_id,
                    resume_id=resume_id,
                    diff=diff,
                    preview={
                        "bullets": result.get("bullets") or result.get("new_bullets"),
                        "warnings": result.get("warnings") or result.get("risk_flags"),
                    },
                )

        diff = result.get("diff") or []
        # Official LangGraph interrupt — pauses until Command(resume=...)
        decision = interrupt(
            {
                "type": "pending_rewrite",
                "resume_id": resume_id,
                "thread_id": thread_id,
                "diff_count": len(diff) if isinstance(diff, list) else 0,
                "message": "改写需确认后落库；请 POST /api/chat/resume 或 rewrite/confirm",
            }
        )

        if not _confirmed(decision):
            if thread_id:
                clear_pending(thread_id)
            return SkillResult(
                ok=True,
                skill_name=self.name,
                output={
                    **result,
                    "confirmed": False,
                    "cancelled": True,
                    "needs_confirm": False,
                },
                evidence=["interrupt:cancelled"],
            )

        applied: dict[str, Any] = {}
        if user_id and resume_id and isinstance(diff, list) and diff:
            applied = _apply_confirmed_rewrite(
                user_id=user_id, resume_id=resume_id, diff=diff
            )
        if thread_id:
            clear_pending(thread_id)

        if not applied.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={**result, "confirmed": True, "apply": applied},
                warnings=[str(applied.get("error") or "confirm_apply_failed")],
            )

        return SkillResult(
            ok=True,
            skill_name=self.name,
            output={
                **result,
                "confirmed": True,
                "needs_confirm": False,
                "resume_id": applied.get("resume_id"),
                "version": applied.get("version"),
                "parsed": applied.get("parsed"),
                "diagnosis": applied.get("diagnosis"),
                "applied": True,
            },
            evidence=["interrupt:confirmed", "tool:rewrite_resume"],
            warnings=list(result.get("warnings") or [])
            if isinstance(result.get("warnings"), list)
            else [],
        )
