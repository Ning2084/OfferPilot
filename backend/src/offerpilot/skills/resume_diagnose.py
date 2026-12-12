from __future__ import annotations

from typing import Any

from offerpilot.schemas import ResumeJSON
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.skills.base import SkillResult


class ResumeDiagnoseSkill:
    name = "resume_diagnose"
    description = "当用户要诊断/点评简历、检查 STAR/量化/关键词时使用"

    def run(self, state: dict[str, Any]) -> SkillResult:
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
        diag = diagnose_resume(parsed, state.get("jd_text"))
        return SkillResult(ok=diag.ok, skill_name=self.name, output=diag.model_dump())
