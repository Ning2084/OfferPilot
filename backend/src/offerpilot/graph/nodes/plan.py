from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.services.jd_analyze import analyze_jd


def plan_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "plan", "event": "start"})
    plan: list[dict] = []
    skill = state.get("skill_name")
    skill_out = state.get("skill_output") or {}

    if skill == "resume_diagnose" and state.get("resume_parsed"):
        plan.append(
            {
                "tool": "diagnose_resume",
                "args": {"parsed": state.get("resume_parsed"), "jd_text": state.get("jd_text")},
            }
        )
    elif skill == "jd_analyze":
        jd_text = state.get("jd_text") or state.get("user_input") or ""
        parsed = skill_out.get("parsed") or (skill_out.get("output") or {}).get("parsed")
        if not parsed:
            plan.append({"tool": "analyze_jd", "args": {"raw_text": jd_text}})
            parsed = {"must": [], "stack": [], "plus": [], "implicit": []}
        if state.get("resume_parsed"):
            plan.append(
                {
                    "tool": "match_resume_jd",
                    "args": {
                        "parsed_resume": state.get("resume_parsed"),
                        "parsed_jd": parsed,
                    },
                }
            )
    elif skill == "gap_graph" and state.get("resume_parsed"):
        jd_parsed = state.get("jd_parsed") or skill_out.get("parsed")
        if not jd_parsed:
            jd_text = state.get("jd_text") or ""
            if jd_text.strip():
                jd_parsed = analyze_jd(jd_text)
        if jd_parsed:
            plan.append(
                {
                    "tool": "build_gap_graph",
                    "args": {
                        "parsed_resume": state.get("resume_parsed"),
                        "parsed_jd": jd_parsed,
                    },
                }
            )
    elif skill == "mock_interview" and state.get("resume_parsed"):
        jd_parsed = state.get("jd_parsed") or skill_out.get("parsed")
        if not jd_parsed:
            jd_text = state.get("jd_text") or ""
            if jd_text.strip():
                jd_parsed = analyze_jd(jd_text)
            else:
                jd_parsed = {"stack": [], "must": []}
        plan.append(
            {
                "tool": "plan_mock_interview",
                "args": {
                    "parsed_resume": state.get("resume_parsed"),
                    "parsed_jd": jd_parsed,
                    "difficulty": "medium",
                },
            }
        )
    return {
        "plan": plan,
        "needs_more_tools": False,
        "node_trace": trace + [{"node": "plan", "event": "end", "steps": len(plan)}],
    }
