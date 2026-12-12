from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from offerpilot.graph.edges import after_grade, after_route, after_tools
from offerpilot.graph.nodes.compress import compress_node
from offerpilot.graph.nodes.error_handler import error_handler_node
from offerpilot.graph.nodes.execute_tools import execute_tools_node
from offerpilot.graph.nodes.generate import generate_node
from offerpilot.graph.nodes.grade_docs import grade_docs_node
from offerpilot.graph.nodes.load_profile import load_profile_node
from offerpilot.graph.nodes.plan import plan_node
from offerpilot.graph.nodes.reflect_write import reflect_write_node
from offerpilot.graph.nodes.retrieve import retrieve_node
from offerpilot.graph.nodes.rewrite_query import rewrite_query_node
from offerpilot.graph.nodes.route_intent import route_intent_node
from offerpilot.graph.nodes.run_skill import run_skill_node
from offerpilot.graph.state import GraphState


def _wrap_async(fn):
    """Allow sync nodes and async execute_tools in one graph."""

    async def _inner(state: GraphState):
        result = fn(state)
        if hasattr(result, "__await__"):
            return await result
        return result

    return _inner


def build_graph():
    g = StateGraph(GraphState)
    g.add_node("load_profile", _wrap_async(load_profile_node))
    g.add_node("route_intent", _wrap_async(route_intent_node))
    g.add_node("retrieve", _wrap_async(retrieve_node))
    g.add_node("grade_docs", _wrap_async(grade_docs_node))
    g.add_node("rewrite_query", _wrap_async(rewrite_query_node))
    g.add_node("plan", _wrap_async(plan_node))
    g.add_node("execute_tools", _wrap_async(execute_tools_node))
    g.add_node("compress", _wrap_async(compress_node))
    g.add_node("generate", _wrap_async(generate_node))
    g.add_node("reflect_write", _wrap_async(reflect_write_node))
    g.add_node("error_handler", _wrap_async(error_handler_node))
    g.add_node("run_skill", _wrap_async(run_skill_node))

    g.add_edge(START, "load_profile")
    g.add_edge("load_profile", "route_intent")
    g.add_conditional_edges(
        "route_intent",
        after_route,
        {"generate": "generate", "run_skill": "run_skill", "retrieve": "retrieve"},
    )
    g.add_edge("run_skill", "plan")
    g.add_edge("retrieve", "grade_docs")
    g.add_conditional_edges(
        "grade_docs",
        after_grade,
        {"plan": "plan", "rewrite_query": "rewrite_query"},
    )
    g.add_edge("rewrite_query", "retrieve")
    g.add_edge("plan", "execute_tools")
    g.add_conditional_edges(
        "execute_tools",
        after_tools,
        {
            "error_handler": "error_handler",
            "execute_tools": "execute_tools",
            "compress": "compress",
        },
    )
    g.add_edge("compress", "generate")
    g.add_edge("error_handler", "generate")
    g.add_edge("generate", "reflect_write")
    g.add_edge("reflect_write", END)

    # Memory checkpointer: compile without PostgresSaver first if DB unavailable;
    # API layer can still persist traces. Upgrade to PostgresSaver when compose is up.
    return g.compile()


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


def reset_graph() -> None:
    global _GRAPH
    _GRAPH = None


def export_mermaid() -> str:
    return """flowchart TD
  S([START]) --> load_profile
  load_profile --> route_intent
  route_intent -->|chitchat| generate
  route_intent -->|skill| run_skill
  route_intent -->|qa| retrieve
  run_skill --> plan
  retrieve --> grade_docs
  grade_docs -->|ok| plan
  grade_docs -->|rewrite| rewrite_query
  rewrite_query --> retrieve
  plan --> execute_tools
  execute_tools -->|fatal| error_handler
  execute_tools --> compress
  error_handler --> generate
  compress --> generate
  generate --> reflect_write
  reflect_write --> E([END])
"""
