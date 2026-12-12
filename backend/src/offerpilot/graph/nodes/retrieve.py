from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.rag.store import resume_chunk_store


def retrieve_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "retrieve", "event": "start"})
    user_id = state.get("user_id") or ""
    query = state.get("user_input") or ""
    docs = resume_chunk_store.retrieve(user_id, query, top_k=5)
    return {
        "docs": docs,
        "node_trace": trace + [{"node": "retrieve", "event": "end", "hits": len(docs)}],
    }
