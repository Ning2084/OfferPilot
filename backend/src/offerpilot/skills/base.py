from __future__ import annotations

from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from offerpilot.graph.state import GraphState


class SkillResult(BaseModel):
    ok: bool = True
    skill_name: str
    output: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class Skill(Protocol):
    name: str
    description: str

    def build(self) -> StateGraph: ...

    def run(self, state: dict[str, Any]) -> SkillResult: ...


class SkillSubgraph:
    """Mixin: one-node StateGraph that writes skill_output; run() for tests/compat."""

    name: str
    description: str

    def execute(self, state: dict[str, Any]) -> SkillResult:
        raise NotImplementedError

    def _execute_node(self, state: GraphState) -> dict[str, Any]:
        trace = list(state.get("node_trace") or [])
        trace.append({"node": f"skill_{self.name}", "event": "start"})
        result = self.execute(dict(state))
        out: dict[str, Any] = {
            "skill_output": result.model_dump(),
            "node_trace": trace
            + [{"node": f"skill_{self.name}", "event": "end", "ok": result.ok}],
        }
        if not result.ok:
            out["degraded"] = True
            out["degraded_reason"] = (
                ";".join(result.warnings) if result.warnings else f"skill_failed:{self.name}"
            )
        elif isinstance(result.output, dict) and result.output.get("degraded"):
            out["degraded"] = True
            out["degraded_reason"] = str(
                result.output.get("degraded_reason") or "skill_output_degraded"
            )
        return out

    def build(self) -> StateGraph:
        g: StateGraph = StateGraph(GraphState)
        g.add_node("execute", self._execute_node)
        g.add_edge(START, "execute")
        g.add_edge("execute", END)
        return g

    def run(self, state: dict[str, Any]) -> SkillResult:
        """Compat / unit-test entry: compile subgraph and read skill_output."""
        final = self.build().compile().invoke(state)
        blob = final.get("skill_output") if isinstance(final, dict) else None
        if isinstance(blob, dict) and blob.get("skill_name"):
            return SkillResult.model_validate(blob)
        return self.execute(state)
