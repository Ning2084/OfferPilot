from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.resilience.context_compress import compress_payload


def compress_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "compress", "event": "start"})
    tool_results = state.get("tool_results") or []
    docs = state.get("docs") or []

    stats = compress_payload(tool_results, docs)
    degraded = bool(stats.get("degraded") or state.get("degraded"))
    reason = stats.get("degraded_reason") or state.get("degraded_reason") or ""

    token_usage = {
        **(state.get("token_usage") or {}),
        "compress": {
            "raw_chars": stats["raw_chars"],
            "compressed_chars": stats["compressed_chars"],
            "ratio": stats["ratio"],
            "compressed_by": stats["compressed_by"],
            "evidence_hash": stats["evidence_hash"],
            "target_met": stats["target_met"],
            "tokens_before": stats.get("tokens_before"),
            "tokens_after": stats.get("tokens_after"),
            "savings_percent": stats.get("savings_percent"),
            "transforms": stats.get("transforms") or [],
        },
    }

    return {
        "degraded": degraded,
        "degraded_reason": reason,
        "token_usage": token_usage,
        "compressed_context": stats["compressed_context"],
        "node_trace": trace
        + [
            {
                "node": "compress",
                "event": "end",
                "ratio": stats["ratio"],
                "compressed_by": stats["compressed_by"],
                "evidence_hash": stats["evidence_hash"],
                "target_met": stats["target_met"],
                "tokens_before": stats.get("tokens_before"),
                "tokens_after": stats.get("tokens_after"),
            }
        ],
        "skill_output": {
            **(state.get("skill_output") or {}),
            "compressed_context": stats["compressed_context"],
            "evidence_hash": stats["evidence_hash"],
            "compress_stats": {
                "ratio": stats["ratio"],
                "compressed_by": stats["compressed_by"],
                "raw_chars": stats["raw_chars"],
                "compressed_chars": stats["compressed_chars"],
                "tokens_before": stats.get("tokens_before"),
                "tokens_after": stats.get("tokens_after"),
                "savings_percent": stats.get("savings_percent"),
                "target_met": stats["target_met"],
            },
        },
    }
