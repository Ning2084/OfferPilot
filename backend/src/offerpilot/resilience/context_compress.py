"""Context compression: Headroom-first (SOP §8), structured/truncate fallback."""

from __future__ import annotations

import json
from typing import Any

from offerpilot.config import get_settings
from offerpilot.resilience.compress_store import store


def _clip(obj: Any, max_chars: int) -> Any:
    if isinstance(obj, str):
        return obj if len(obj) <= max_chars else obj[: max_chars - 12] + "…[clipped]"
    if isinstance(obj, list):
        out = []
        budget = max_chars
        for item in obj[:12]:
            s = json.dumps(item, ensure_ascii=False) if not isinstance(item, str) else item
            if len(s) > budget:
                out.append(_clip(item, max(40, budget)))
                break
            out.append(item if isinstance(item, (str, int, float, bool)) or item is None else _clip(item, min(400, budget)))
            budget -= len(s)
        if len(obj) > len(out):
            out.append({"_more": len(obj) - len(out)})
        return out
    if isinstance(obj, dict):
        keep_keys = (
            "ok",
            "tool",
            "error",
            "fatal",
            "issues",
            "coverage",
            "score",
            "match_score",
            "gaps",
            "nodes",
            "questions",
            "bullets",
            "p50",
            "p75",
            "talk_tracks",
            "warnings",
            "degraded",
            "degraded_reason",
            "document",
            "metadata",
            "section",
            "id",
            "result",
            "attempts",
            "circuit_state",
        )
        slim: dict[str, Any] = {}
        for k in keep_keys:
            if k in obj:
                slim[k] = _clip(obj[k], 800)
        if not slim:
            for i, (k, v) in enumerate(obj.items()):
                if i >= 8:
                    slim["_keys_omitted"] = len(obj) - 8
                    break
                slim[k] = _clip(v, 400)
        return slim
    return obj


def _max_tool_result_chars(tool_results: list[dict[str, Any]]) -> int:
    best = 0
    for t in tool_results or []:
        try:
            best = max(best, len(json.dumps(t, ensure_ascii=False)))
        except (TypeError, ValueError):
            best = max(best, len(str(t)))
    return best


def _structured_fallback(
    tool_results: list[dict[str, Any]],
    docs: list[dict[str, Any]],
    *,
    content_id: str,
    raw: str,
    raw_len: int,
) -> dict[str, Any]:
    settings = get_settings()
    threshold = int(settings.compress_threshold_chars or 4000)
    force_chars = int(getattr(settings, "compress_force_chars", None) or 2000)
    target_ratio = float(settings.compress_target_ratio or 0.4)
    force = _max_tool_result_chars(tool_results) >= force_chars or raw_len >= force_chars

    structured = {
        "tools": [_clip(t, 1200) for t in (tool_results or [])[:8]],
        "docs": [
            {
                "id": d.get("id") or (d.get("metadata") or {}).get("section"),
                "snippet": _clip(d.get("document") or d.get("text") or "", 280),
                "meta": _clip(d.get("metadata") or {}, 200),
            }
            for d in (docs or [])[:6]
        ],
        "evidence_hash": content_id,
        "note": "完整原文可经 headroom_retrieve / retrieve_compressed 取回",
    }
    structured_text = json.dumps(structured, ensure_ascii=False)
    structured_len = len(structured_text)
    ratio = 1 - structured_len / max(raw_len, 1)
    compressed_by = "structured"
    degraded = False
    reason = ""

    if not force and raw_len <= threshold and ratio < 0.05:
        compressed_text = raw
        compressed_by = "passthrough"
        ratio = 0.0
    elif ratio < target_ratio and structured_len > threshold:
        keep = max(int(threshold * 0.9), 500)
        compressed_text = structured_text[:keep] + f"...[truncated evidence_hash={content_id}]"
        compressed_by = "truncate"
        degraded = True
        reason = "compressed_by=truncate"
        ratio = 1 - len(compressed_text) / max(raw_len, 1)
    else:
        compressed_text = structured_text
        reason = f"compressed_by=structured ratio={ratio:.2f}"

    return {
        "compressed_context": compressed_text,
        "evidence_hash": content_id,
        "raw_chars": raw_len,
        "compressed_chars": len(compressed_text),
        "ratio": round(ratio, 3),
        "compressed_by": compressed_by,
        "degraded": degraded,
        "degraded_reason": reason,
        "target_ratio": target_ratio,
        "forced": force,
        "target_met": ratio >= target_ratio if (raw_len > threshold or force) else True,
        "tokens_before": None,
        "tokens_after": None,
    }


def compress_payload(
    tool_results: list[dict[str, Any]],
    docs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return compressed_context + stats; prefer Headroom, else structured/truncate."""
    settings = get_settings()
    threshold = int(settings.compress_threshold_chars or 4000)
    force_chars = int(getattr(settings, "compress_force_chars", None) or 2000)
    target_ratio = float(settings.compress_target_ratio or 0.4)

    raw_obj = {"tools": tool_results, "docs": docs}
    raw = json.dumps(raw_obj, ensure_ascii=False)
    raw_len = len(raw)
    content_id = store(raw, meta={"kind": "tools_docs", "raw_chars": raw_len})
    force = _max_tool_result_chars(tool_results) >= force_chars or raw_len >= force_chars

    if not force and raw_len <= threshold:
        return {
            "compressed_context": raw,
            "evidence_hash": content_id,
            "raw_chars": raw_len,
            "compressed_chars": raw_len,
            "ratio": 0.0,
            "compressed_by": "passthrough",
            "degraded": False,
            "degraded_reason": "",
            "target_ratio": target_ratio,
            "forced": False,
            "target_met": True,
            "tokens_before": None,
            "tokens_after": None,
        }

    # Prefer Headroom graph-node compression (SOP §8.1 mode A)
    try:
        from offerpilot.mcp_servers.headroom_bridge import headroom_compress

        hr = headroom_compress(raw, model=settings.llm_model)
        compressed_text = str(hr.get("compressed") or "")
        if not compressed_text:
            raise RuntimeError("empty_headroom_output")
        ratio = float(hr.get("ratio") or (1 - len(compressed_text) / max(raw_len, 1)))
        savings = float(hr.get("savings_percent") or 0)
        provider = str(hr.get("provider") or "headroom")
        # no-op / truncate / missing transformers → structured path must still hit ≥40%
        if (
            provider in {"truncate", "noop"}
            or bool(hr.get("degraded"))
            or (ratio < target_ratio and (force or raw_len > threshold))
        ):
            fb = _structured_fallback(
                tool_results,
                docs,
                content_id=content_id,
                raw=raw,
                raw_len=raw_len,
            )
            # Prefer structured if it meets target; else keep headroom/truncate result
            if float(fb.get("ratio") or 0) >= target_ratio or float(fb.get("ratio") or 0) >= ratio:
                fb["degraded_reason"] = (
                    (fb.get("degraded_reason") or "")
                    + f";headroom_fallback:{provider}"
                ).strip(";")
                fb["transforms"] = list(hr.get("transforms") or []) + ["structured_after_headroom"]
                fb["headroom_attempted"] = True
                return fb
        return {
            "compressed_context": compressed_text,
            "evidence_hash": content_id,
            "headroom_hash": hr.get("hash"),
            "raw_chars": raw_len,
            "compressed_chars": len(compressed_text),
            "ratio": round(ratio, 3),
            "compressed_by": "headroom" if provider == "headroom" else provider,
            "degraded": bool(hr.get("degraded")),
            "degraded_reason": str(hr.get("degraded_reason") or ""),
            "target_ratio": target_ratio,
            "forced": force,
            "target_met": ratio >= target_ratio,
            "tokens_before": hr.get("original_tokens"),
            "tokens_after": hr.get("compressed_tokens"),
            "savings_percent": hr.get("savings_percent"),
            "transforms": hr.get("transforms") or [],
        }
    except Exception:  # noqa: BLE001
        return _structured_fallback(
            tool_results,
            docs,
            content_id=content_id,
            raw=raw,
            raw_len=raw_len,
        )
