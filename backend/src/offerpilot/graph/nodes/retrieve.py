from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.memory.profile_schema import (
    apply_retrieval_hint_to_query,
    build_retrieval_hint,
    downweight_docs,
)
from offerpilot.rag.store import resume_chunk_store


def _doc_types_for_state(state: GraphState) -> list[str]:
    """Pick collections by intent / skill (SOP: filter before rank)."""
    intent = (state.get("intent") or "").lower()
    skill = (state.get("skill_name") or "").lower()
    q = (state.get("user_input") or "").lower()

    if skill in {"resume_diagnose", "resume_rewrite"} or "简历" in q:
        return ["resume", "knowledge"]
    if skill in {"jd_analyze", "gap_graph"} or "jd" in q or "岗位" in q:
        return ["resume", "jd", "knowledge"]
    if skill in {"mock_interview"} or "面试" in q or "面经" in q:
        return ["knowledge", "resume", "jd"]
    if intent == "qa":
        return ["resume", "jd", "knowledge"]
    return ["resume", "jd", "knowledge"]


def retrieve_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "retrieve", "event": "start"})
    user_id = state.get("user_id") or ""
    query = state.get("user_input") or ""
    doc_types = _doc_types_for_state(state)

    profile = state.get("profile") if isinstance(state.get("profile"), dict) else {}
    hint = build_retrieval_hint(profile)
    enriched_query = apply_retrieval_hint_to_query(query, hint)

    docs = resume_chunk_store.hybrid_retrieve(
        query=enriched_query,
        user_id=user_id,
        doc_types=doc_types,
        top_k=8,
    )
    docs = downweight_docs(docs, hint)[:5]
    provider = resume_chunk_store.provider
    recall = sorted({str(d.get("recall") or "") for d in docs if d.get("recall")})
    rerank_providers = sorted(
        {str(d.get("rerank_provider") or "") for d in docs if d.get("rerank_provider")}
    )
    down_n = sum(1 for d in docs if d.get("profile_downweighted"))
    return {
        "docs": docs,
        "retrieval_hint": hint,
        "node_trace": trace
        + [
            {
                "node": "retrieve",
                "event": "end",
                "hits": len(docs),
                "provider": provider,
                "doc_types": doc_types,
                "recall": recall,
                "rerank": rerank_providers,
                "profile_hint": {
                    "must_roles": hint.get("must_roles"),
                    "level": hint.get("level"),
                    "downweight": hint.get("downweight"),
                    "downweighted_hits": down_n,
                    "query_expanded": enriched_query != query,
                },
            }
        ],
    }
