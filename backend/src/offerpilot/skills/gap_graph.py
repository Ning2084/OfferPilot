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

        # 复用岗位匹配快照 / 上游传入的 match，避免二次 match_resume_jd
        match = state.get("match") if isinstance(state.get("match"), dict) else None
        if not match and isinstance(jd, dict):
            snap = jd.get("_match")
            if isinstance(snap, dict) and snap:
                match = snap
                evidence.append("reuse:jd._match")
        match_gaps = match.get("gaps") if isinstance(match, dict) else None
        if not isinstance(match_gaps, list):
            match_gaps = None
            matched = run_tool(
                "match_resume_jd",
                {
                    "parsed_resume": resume,
                    "parsed_jd": jd,
                    "polish": False,
                    "retrieve": False,
                },
            )
            if matched.get("ok"):
                evidence.append("tool:match_resume_jd:fast")
                match = matched.get("result") or {}
                match_gaps = match.get("gaps") if isinstance(match, dict) else None

        built = run_tool(
            "build_gap_graph",
            {
                "parsed_resume": resume,
                "parsed_jd": jd,
                "role_hint": state.get("role_hint") or "目标岗位",
                "user_id": str(state.get("user_id") or "") or None,
                "match_gaps": match_gaps if isinstance(match_gaps, list) else None,
                "match_preview": match if isinstance(match, dict) else None,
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
