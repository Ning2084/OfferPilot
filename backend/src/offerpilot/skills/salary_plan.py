from __future__ import annotations

from typing import Any

from offerpilot.services.salary_plan import parse_salary_query
from offerpilot.skills.base import SkillResult, SkillSubgraph
from offerpilot.tools.internal import run_tool


class SalaryPlanSkill(SkillSubgraph):
    name = "salary_plan"
    description = "按城市/岗位/年限测算分位区间与谈判话术"

    def execute(self, state: dict[str, Any]) -> SkillResult:
        # Prefer explicit args from module API (via user_input JSON-ish fields on state)
        role = state.get("salary_role")
        city = state.get("salary_city")
        years = state.get("salary_years")
        expect = state.get("salary_expect")
        level = state.get("salary_level")

        if not role:
            text = state.get("user_input") or ""
            parsed = parse_salary_query(text)
            profile = state.get("profile") or {}
            payload = profile.get("payload") if isinstance(profile, dict) else {}
            if isinstance(payload, dict):
                if payload.get("location_pref") and parsed["city"] == "上海":
                    parsed["city"] = str(payload.get("location_pref"))
                if payload.get("salary_expect") and not parsed.get("expect"):
                    try:
                        parsed["expect"] = float(payload["salary_expect"])
                    except (TypeError, ValueError):
                        pass
            role = parsed.get("role") or "后端工程师"
            city = city or parsed.get("city") or "上海"
            years = years if years is not None else parsed.get("years")
            expect = expect if expect is not None else parsed.get("expect")

        args: dict[str, Any] = {
            "role": role or "后端工程师",
            "city": city or "上海",
            "years": years,
            "expect": expect,
        }
        if level:
            args["level"] = level
        out = run_tool("estimate_salary", args)
        if not out.get("ok"):
            return SkillResult(
                ok=False,
                skill_name=self.name,
                output={},
                warnings=[str(out.get("error") or "estimate_salary failed")],
            )
        result = out.get("result") or {}
        result = {**result, "via": "graph:skill_salary_plan"}
        return SkillResult(
            ok=True,
            skill_name=self.name,
            output=result,
            evidence=["tool:estimate_salary"],
        )
