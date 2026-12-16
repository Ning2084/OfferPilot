from __future__ import annotations

from typing import Any

from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class GapGraphSkill(SkillSubgraph):
    name = "gap_graph"
    description = "当用户询问技能差距、补齐顺序、差距图谱、先学什么时使用"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        resume = state.get("resume_parsed")
        if not resume:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["请先上传简历"],
            )
        jd = state.get("jd_parsed")
        evidence: list[str] = []
        if not jd:
            jd_text = (state.get("jd_text") or "").strip()
            if len(jd_text) < 20:
                user_q = (state.get("user_input") or "").strip()
                if len(user_q) >= 8:
                    jd_text = "目标方向/岗位要求（由用户问题提炼，非完整 JD）：\n" + user_q
                else:
                    return SkillResult(
                        ok=False,
                        skill_name=self.name,
                        output={},
                        warnings=["请先选择或粘贴 JD，或在问题里写明目标岗位/要求"],
                    )
            analyzed = run_tool("analyze_jd", {"raw_text": jd_text})
            if not analyzed.get("ok"):
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output={},
                    warnings=[str(analyzed.get("error") or "analyze_jd failed")],
                )
            jd = analyzed.get("result") or {}
            evidence.append("tool:analyze_jd")

        built = run_tool(
            "build_gap_graph",
            {
                "parsed_resume": resume,
                "parsed_jd": jd,
                "role_hint": state.get("role_hint") or "目标岗位",
            },
        )
        if not built.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[str(built.get("error") or "build_gap_graph failed")],
                evidence=evidence,
            )
        graph = built.get("result") or {}
        evidence.append("tool:build_gap_graph")
        graph = {**graph, "via": "graph:skill_gap_graph"}
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=graph,
            warnings=list(graph.get("warnings") or []),
            evidence=evidence,
        )
