from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from offerpilot.graph.checkpoint import get_checkpointer, get_store
from offerpilot.graph.edges import after_grade, after_route, after_route_path_map, after_tools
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
from offerpilot.graph.state import GraphState
from offerpilot.skills.registry import SKILL_REGISTRY, register_skills, skill_node_name

# SOP: node-level RetryPolicy on execute_tools (transient network / timeout only)
_TOOLS_RETRY = RetryPolicy(
    max_attempts=3,
    initial_interval=0.5,
    backoff_factor=2.0,
    max_interval=8.0,
    jitter=True,
    retry_on=(TimeoutError, ConnectionError, OSError),
)


def build_graph():
    # Keep nodes synchronous so PostgresSaver (sync) works with graph.stream.
    g = StateGraph(GraphState)
    g.add_node("load_profile", load_profile_node)
    g.add_node("route_intent", route_intent_node)
    g.add_node("retrieve", retrieve_node)
    g.add_node("grade_docs", grade_docs_node)
    g.add_node("rewrite_query", rewrite_query_node)
    g.add_node("plan", plan_node)
    g.add_node("execute_tools", execute_tools_node, retry_policy=_TOOLS_RETRY)
    g.add_node("compress", compress_node)
    g.add_node("generate", generate_node)
    g.add_node("reflect_write", reflect_write_node)
    g.add_node("error_handler", error_handler_node)

    skill_nodes = register_skills(g)

    g.add_edge(START, "load_profile")
    g.add_edge("load_profile", "route_intent")
    g.add_conditional_edges("route_intent", after_route, after_route_path_map())
    for node in skill_nodes:
        g.add_edge(node, "plan")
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
            "plan": "plan",
            "compress": "compress",
        },
    )
    g.add_edge("compress", "generate")
    g.add_edge("error_handler", "generate")
    g.add_edge("generate", "reflect_write")
    g.add_edge("reflect_write", END)

    return g.compile(checkpointer=get_checkpointer(), store=get_store())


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
    skill_lines = "\n".join(
        f"  route_intent -->|task| {skill_node_name(n)}" for n in SKILL_REGISTRY
    )
    skill_to_plan = "\n".join(f"  {skill_node_name(n)} --> plan" for n in SKILL_REGISTRY)
    return f"""flowchart TD
  S([START]) --> load_profile
  load_profile --> route_intent
  route_intent -->|chitchat| generate
{skill_lines}
  route_intent -->|qa| retrieve
{skill_to_plan}
  retrieve --> grade_docs
  grade_docs -->|ok| plan
  grade_docs -->|rewrite| rewrite_query
  rewrite_query --> retrieve
  plan --> execute_tools
  execute_tools -->|fatal| error_handler
  execute_tools -->|needs_more_tools| plan
  execute_tools --> compress
  error_handler --> generate
  compress --> generate
  generate --> reflect_write
  reflect_write --> E([END])
"""
