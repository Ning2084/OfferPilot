from __future__ import annotations

from typing import Any

from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class ApplicationReviewSkill(SkillSubgraph):
    name = "application_review"
    description = "按投递事件流聚合方向进展并给出策略建议"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        user_id = state.get("user_id")
        if not user_id:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["缺少用户，无法复盘投递"],
            )
        out = run_tool("review_applications", {"user_id": str(user_id)})
        if not out.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[str(out.get("error") or "review_applications failed")],
            )
        result = out.get("result") or {}
        result = {**result, "via": "graph:skill_application_review"}
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=result,
            evidence=["tool:review_applications"],
        )
