from __future__ import annotations

from typing import Any

from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class MockInterviewSkill(SkillSubgraph):
    name = "mock_interview"
    description = "按 JD+简历定制出题、追问提示与复盘摘要"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        resume = state.get("resume_parsed") or {}
        if not resume:
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=["缺少简历，请先上传"],
            )
        jd = state.get("jd_parsed")
        evidence: list[str] = []
        if not jd:
            jd_text = (state.get("jd_text") or "").strip()
            if jd_text:
                analyzed = run_tool("analyze_jd", {"raw_text": jd_text})
                if analyzed.get("ok"):
                    jd = analyzed.get("result") or {"stack": [], "must": []}
                    evidence.append("tool:analyze_jd")
                else:
                    jd = {"stack": [], "must": []}
            else:
                jd = {"stack": [], "must": []}

        difficulty = str(state.get("difficulty") or "medium")
        out = run_tool(
            "plan_mock_interview",
            {
                "parsed_resume": resume,
                "parsed_jd": jd,
                "difficulty": difficulty,
            },
        )
        if not out.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[str(out.get("error") or "plan_mock_interview failed")],
                evidence=evidence,
            )
        plan = out.get("result") or {}
        evidence.append("tool:plan_mock_interview")
        questions = plan.get("questions") or plan
        if isinstance(questions, dict):
            qs = questions.get("questions") or []
            payload = {**questions, "via": "graph:skill_mock_interview"}
        else:
            qs = questions if isinstance(questions, list) else []
            payload = {
                "questions": qs,
                "via": "graph:skill_mock_interview",
                "degraded": bool(plan.get("degraded")),
            }
        if isinstance(plan, dict) and plan.get("degraded") is not None:
            payload["degraded"] = plan.get("degraded")
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=payload,
            evidence=evidence,
        )
