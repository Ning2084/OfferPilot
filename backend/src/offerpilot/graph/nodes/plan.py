from __future__ import annotations

from offerpilot.graph.state import GraphState


def plan_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "plan", "event": "start"})
    plan: list[dict] = []
    if state.get("skill_name") == "resume_diagnose" and state.get("resume_parsed"):
        plan.append(
            {
                "tool": "diagnose_resume",
                "args": {"parsed": state.get("resume_parsed"), "jd_text": state.get("jd_text")},
            }
        )
    return {
        "plan": plan,
        "needs_more_tools": False,
        "node_trace": trace + [{"node": "plan", "event": "end", "steps": len(plan)}],
    }
