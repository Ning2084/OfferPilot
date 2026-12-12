from __future__ import annotations

from typing import Any

from offerpilot.db import SessionLocal
from offerpilot.services.gap_graph import build_gap_graph
from offerpilot.services.jd_analyze import analyze_jd
from offerpilot.skills.base import SkillResult


class GapGraphSkill:
    name = "gap_graph"
    description = "当用户询问技能差距、补齐顺序、差距图谱、先学什么时使用"

    def run(self, state: dict[str, Any]) -> SkillResult:
        resume = state.get("resume_parsed")
        if not resume:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["请先上传简历"],
            )
        jd = state.get("jd_parsed")
        if not jd:
            jd_text = state.get("jd_text") or ""
            if len(jd_text.strip()) < 20:
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output={},
                    warnings=["请先选择或粘贴 JD"],
                )
            jd = analyze_jd(jd_text)
        db = SessionLocal()
        try:
            graph = build_gap_graph(db, resume, jd)
        finally:
            db.close()
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=graph,
            warnings=list(graph.get("warnings") or []),
        )
