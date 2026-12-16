from __future__ import annotations

from typing import Any

from langgraph.graph import StateGraph

from offerpilot.skills.application_review import ApplicationReviewSkill
from offerpilot.skills.gap_graph import GapGraphSkill
from offerpilot.skills.jd_analyze import JdAnalyzeSkill
from offerpilot.skills.mock_interview import MockInterviewSkill
from offerpilot.skills.resume_diagnose import ResumeDiagnoseSkill
from offerpilot.skills.resume_rewrite import ResumeRewriteSkill
from offerpilot.skills.salary_plan import SalaryPlanSkill

SKILL_REGISTRY: dict[str, Any] = {
    "resume_diagnose": ResumeDiagnoseSkill(),
    "jd_analyze": JdAnalyzeSkill(),
    "gap_graph": GapGraphSkill(),
    "resume_rewrite": ResumeRewriteSkill(),
    "mock_interview": MockInterviewSkill(),
    "salary_plan": SalaryPlanSkill(),
    "application_review": ApplicationReviewSkill(),
}


def get_skill(name: str | None) -> Any | None:
    if not name:
        return None
    return SKILL_REGISTRY.get(name)


def skill_node_name(name: str) -> str:
    return f"skill_{name}"


def register_skills(builder: StateGraph) -> list[str]:
    """Attach compiled skill subgraphs. Returns node names added."""
    names: list[str] = []
    for name, skill in SKILL_REGISTRY.items():
        node = skill_node_name(name)
        builder.add_node(node, skill.build().compile())
        names.append(node)
    return names
