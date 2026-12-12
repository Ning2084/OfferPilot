from __future__ import annotations

from typing import Any

from offerpilot.skills.base import SkillResult
from offerpilot.skills.gap_graph import GapGraphSkill
from offerpilot.skills.jd_analyze import JdAnalyzeSkill
from offerpilot.skills.mock_interview import MockInterviewSkill
from offerpilot.skills.resume_diagnose import ResumeDiagnoseSkill


class StubSkill:
    def __init__(self, name: str, description: str) -> None:
        self.name = name
        self.description = description

    def run(self, state: dict[str, Any]) -> SkillResult:
        return SkillResult(
            ok=False,
            skill_name=self.name,
            output={},
            warnings=[f"Skill {self.name} 为注册表预留空壳，本模块未实现业务逻辑"],
        )


SKILL_REGISTRY: dict[str, Any] = {
    "resume_diagnose": ResumeDiagnoseSkill(),
    "jd_analyze": JdAnalyzeSkill(),
    "gap_graph": GapGraphSkill(),
    "resume_rewrite": StubSkill("resume_rewrite", "简历改写（预留）"),
    "mock_interview": MockInterviewSkill(),
    "salary_plan": StubSkill("salary_plan", "薪资测算（预留）"),
    "application_review": StubSkill("application_review", "投递复盘（预留）"),
}


def get_skill(name: str | None) -> Any | None:
    if not name:
        return None
    return SKILL_REGISTRY.get(name)
