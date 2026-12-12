from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.skills.registry import get_skill


def run_skill_node(state: GraphState) -> dict:
    """Skill subgraph entry — keeps registry extensible without changing trunk edges."""
    trace = list(state.get("node_trace") or [])
    name = state.get("skill_name")
    trace.append({"node": f"skill_{name}", "event": "start"})
    skill = get_skill(name)
    if not skill:
        return {
            "degraded": True,
            "degraded_reason": f"unknown_skill:{name}",
            "node_trace": trace + [{"node": f"skill_{name}", "event": "end", "ok": False}],
        }
    result = skill.run(state)  # type: ignore[arg-type]
    return {
        "skill_output": result.model_dump(),
        "node_trace": trace + [{"node": f"skill_{name}", "event": "end", "ok": result.ok}],
    }
