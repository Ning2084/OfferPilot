from __future__ import annotations

import json

from offerpilot.graph.state import GraphState


def compress_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "compress", "event": "start"})
    tool_results = state.get("tool_results") or []
    docs = state.get("docs") or []
    raw = json.dumps({"tools": tool_results, "docs": docs}, ensure_ascii=False)
    # Headroom optional; truncate fallback with leave-trace
    if len(raw) > 4000:
        compressed = raw[:4000] + "...[truncated]"
        degraded = True
        reason = "compressed_by=truncate"
    else:
        compressed = raw
        degraded = bool(state.get("degraded"))
        reason = state.get("degraded_reason") or ""
    return {
        "degraded": degraded,
        "degraded_reason": reason,
        "node_trace": trace
        + [
            {
                "node": "compress",
                "event": "end",
                "ratio": round(1 - len(compressed) / max(len(raw), 1), 3),
                "compressed_by": "truncate" if degraded and "truncate" in reason else "passthrough",
            }
        ],
        # stash compressed context into skill_output channel for generate
        "skill_output": {
            **(state.get("skill_output") or {}),
            "compressed_context": compressed,
        },
    }
