from __future__ import annotations

from offerpilot.graph.state import GraphState


def grade_docs_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "grade_docs", "event": "start"})
    docs = state.get("docs") or []
    if not docs:
        grade = 0.0
    else:
        scores = [float(d.get("score") or 0) for d in docs]
        positive = [s for s in scores if s > 0.05]
        if not positive:
            grade = 0.25 if docs else 0.0
        else:
            # hybrid keyword/vector scores already ~0-1
            avg = sum(positive) / len(positive)
            coverage = len(positive) / max(len(docs), 1)
            grade = min(1.0, 0.55 * avg + 0.45 * coverage)
            if max(positive) >= 0.35:
                grade = max(grade, 0.6)
    return {
        "doc_grade": grade,
        "node_trace": trace + [{"node": "grade_docs", "event": "end", "doc_grade": grade}],
    }
