from __future__ import annotations

from offerpilot.graph.state import GraphState


def grade_docs_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "grade_docs", "event": "start"})
    docs = state.get("docs") or []
    if not docs:
        grade = 0.0
    else:
        scores = [float(d.get("score", 0)) for d in docs]
        # normalize rough keyword hits into 0-1
        grade = min(1.0, sum(1 for s in scores if s > 0) / max(len(docs), 1))
        if any(scores):
            grade = max(grade, 0.55)
    return {
        "doc_grade": grade,
        "node_trace": trace + [{"node": "grade_docs", "event": "end", "doc_grade": grade}],
    }
