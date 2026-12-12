from __future__ import annotations

from typing import Any

from offerpilot.db import SessionLocal
from offerpilot.services.jd_analyze import analyze_jd
from offerpilot.services.mock_interview import build_question_plan, summarize_rounds
from offerpilot.skills.base import SkillResult


class MockInterviewSkill:
    name = "mock_interview"
    description = "按 JD+简历定制出题、追问提示与复盘摘要"

    def run(self, state: dict[str, Any]) -> SkillResult:
        resume = state.get("resume_parsed") or {}
        jd = state.get("jd_parsed")
        if not jd:
            jd_text = state.get("jd_text") or ""
            jd = analyze_jd(jd_text) if jd_text.strip() else {"stack": [], "must": []}
        if not resume:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["缺少简历，请先上传"],
            )
        plan = build_question_plan(
            resume,
            jd,
            difficulty="medium",
            role_hint=(jd.get("title") if isinstance(jd, dict) else None) or "目标岗位",
        )
        preview = {
            "questions": [{"index": q["index"], "track": q["track"], "q": q["q"]} for q in plan],
            "summary_preview": summarize_rounds([]),
            "degraded": True,
            "hint": "完整作答请走 /api/interview/start 会话，或在模块页逐题提交",
        }
        # optional: no DB write from skill alone
        _ = SessionLocal  # keep import for future persistence hooks
        return SkillResult(ok=True, skill_name=self.name, output=preview)
