from __future__ import annotations

from typing import Any

from offerpilot.schemas import ResumeJSON
from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class ResumeDiagnoseSkill(SkillSubgraph):
    name = "resume_diagnose"
    description = "当用户要诊断/点评简历、检查 STAR/量化/关键词时使用"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        parsed = state.get("resume_parsed")
        if not parsed:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["简历未解析成功，请先上传简历"],
            )
        try:
            ResumeJSON.model_validate(parsed)
        except Exception as exc:  # noqa: BLE001
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[f"ResumeJSON 无效: {exc}"],
            )
        out = run_tool(
            "diagnose_resume",
            {"parsed": parsed, "jd_text": state.get("jd_text")},
        )
        if not out.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[str(out.get("error") or "diagnose_resume failed")],
            )
        payload = out.get("result") or {}
        return SkillResult(
            ok=bool(payload.get("ok", True)),
            skill_name=self.name,
            output={"diagnosis": payload, **payload, "via": "tool:diagnose_resume"},
            evidence=["tool:diagnose_resume"],
            warnings=list(payload.get("warnings") or [])
            if isinstance(payload.get("warnings"), list)
            else [],
        )
