from __future__ import annotations

from typing import Any

from offerpilot.services.jd_analyze import analyze_jd, match_resume_jd
from offerpilot.skills.base import SkillResult


class JdAnalyzeSkill:
    name = "jd_analyze"
    description = "当用户粘贴 JD、询问岗位匹配度、解析任职要求时使用"

    def run(self, state: dict[str, Any]) -> SkillResult:
        jd_text = state.get("jd_text") or state.get("user_input") or ""
        if len(jd_text.strip()) < 20:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["请提供更完整的 JD 文本"],
            )
        parsed = analyze_jd(jd_text)
        output: dict[str, Any] = {"parsed": parsed}
        resume = state.get("resume_parsed")
        if resume:
            output["match"] = match_resume_jd(resume, parsed)
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=output,
            warnings=list(parsed.get("warnings") or []),
        )
