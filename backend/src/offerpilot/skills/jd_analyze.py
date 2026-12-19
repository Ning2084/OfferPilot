from __future__ import annotations

from typing import Any

from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class JdAnalyzeSkill(SkillSubgraph):
    name = "jd_analyze"
    description = "当用户粘贴 JD、询问岗位匹配度、解析任职要求时使用"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        evidence: list[str] = []
        existing = state.get("jd_parsed")
        parsed: dict[str, Any] = {}
        if isinstance(existing, dict) and (existing.get("stack") or existing.get("must")):
            parsed = {
                k: v
                for k, v in existing.items()
                if not str(k).startswith("_") and k not in ("match",)
            }
            evidence.append("reuse:jd_parsed")
        else:
            jd_text = state.get("jd_text") or state.get("user_input") or ""
            if len(jd_text.strip()) < 20:
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output={},
                    warnings=["请提供更完整的 JD 文本"],
                )
            analyzed = run_tool("analyze_jd", {"raw_text": jd_text})
            if not analyzed.get("ok"):
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output={},
                    warnings=[str(analyzed.get("error") or "analyze_jd failed")],
                )
            parsed = analyzed.get("result") or {}
            evidence.append("tool:analyze_jd")
        output: dict[str, Any] = {
            "parsed": parsed,
            "via": "reuse:jd_parsed" if "reuse:jd_parsed" in evidence else "tool:analyze_jd",
        }
        resume = state.get("resume_parsed")
        if resume:
            matched = run_tool(
                "match_resume_jd",
                {"parsed_resume": resume, "parsed_jd": parsed},
            )
            if matched.get("ok"):
                output["match"] = matched.get("result")
                base = "reuse" if "reuse:jd_parsed" in evidence else "analyze"
                output["via"] = f"tool:{base}+match_resume_jd"
                evidence.append("tool:match_resume_jd")
            else:
                return SkillResult(
                    ok=False,
                    skill_name=self.name,
                    output=output,
                    warnings=[str(matched.get("error") or "match_resume_jd failed")],
                    evidence=evidence,
                )
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=output,
            warnings=list(parsed.get("warnings") or []),
            evidence=evidence,
        )
