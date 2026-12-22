"""Headroom compress / retrieve / stats bridge (SOP Headroom MCP tools)."""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

from offerpilot.config import get_settings
from offerpilot.resilience.compress_store import retrieve as local_retrieve
from offerpilot.resilience.compress_store import store as local_store

logger = logging.getLogger(__name__)

_STATS_LOCK = threading.Lock()
_STATS: dict[str, Any] = {
    "compressions": 0,
    "retrievals": 0,
    "tokens_saved": 0,
    "tokens_before": 0,
    "tokens_after": 0,
    "recent_events": [],
}


def _push_event(event: dict[str, Any]) -> None:
    with _STATS_LOCK:
        ev = list(_STATS.get("recent_events") or [])
        ev.insert(0, event)
        _STATS["recent_events"] = ev[:10]


def headroom_available() -> bool:
    try:
        from headroom import compress  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def headroom_compress(content: str, *, model: str | None = None) -> dict[str, Any]:
    """Compress arbitrary text; store original for reversible retrieve."""
    text = content or ""
    settings = get_settings()
    model_name = model or settings.llm_model or "gpt-4o"
    evidence_hash = local_store(text, meta={"kind": "headroom_compress", "model": model_name})

    if not text.strip():
        return {
            "ok": True,
            "compressed": "",
            "hash": evidence_hash,
            "original_tokens": 0,
            "compressed_tokens": 0,
            "savings_percent": 0.0,
            "transforms": [],
            "provider": "noop",
        }

    try:
        from headroom import compress

        messages = [
            {"role": "user", "content": "compress tool output"},
            {"role": "tool", "content": text},
        ]
        result = compress(messages, model=model_name)
        compressed_msg = (result.messages or messages)[-1]
        compressed = compressed_msg.get("content") if isinstance(compressed_msg, dict) else text
        if not isinstance(compressed, str):
            compressed = json.dumps(compressed, ensure_ascii=False)
        before = int(getattr(result, "tokens_before", 0) or 0)
        after = int(getattr(result, "tokens_after", 0) or 0)
        saved = int(getattr(result, "tokens_saved", max(before - after, 0)) or 0)
        transforms = list(getattr(result, "transforms_applied", None) or [])
        ratio = float(getattr(result, "compression_ratio", 0) or 0)
        if before > 0 and not ratio:
            ratio = 1.0 - (after / before)
        savings_pct = round(100.0 * (saved / before), 2) if before else round(100.0 * ratio, 2)

        with _STATS_LOCK:
            _STATS["compressions"] = int(_STATS["compressions"]) + 1
            _STATS["tokens_saved"] = int(_STATS["tokens_saved"]) + saved
            _STATS["tokens_before"] = int(_STATS["tokens_before"]) + before
            _STATS["tokens_after"] = int(_STATS["tokens_after"]) + after
        _push_event(
            {
                "type": "compress",
                "hash": evidence_hash,
                "tokens_before": before,
                "tokens_after": after,
                "provider": "headroom",
            }
        )
        return {
            "ok": True,
            "compressed": compressed,
            "hash": evidence_hash,
            "original_tokens": before,
            "compressed_tokens": after,
            "savings_percent": savings_pct,
            "transforms": [str(t) for t in transforms],
            "provider": "headroom",
            "ratio": round(ratio, 3),
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("headroom_compress failed, truncate fallback: %s", exc)
        keep = max(500, int(len(text) * 0.4))
        compressed = text[:keep] + f"...[truncated hash={evidence_hash}]"
        with _STATS_LOCK:
            _STATS["compressions"] = int(_STATS["compressions"]) + 1
        _push_event({"type": "compress", "hash": evidence_hash, "provider": "truncate", "error": str(exc)[:120]})
        return {
            "ok": True,
            "compressed": compressed,
            "hash": evidence_hash,
            "original_tokens": max(len(text) // 4, 1),
            "compressed_tokens": max(len(compressed) // 4, 1),
            "savings_percent": round(100.0 * (1 - len(compressed) / max(len(text), 1)), 2),
            "transforms": ["truncate_fallback"],
            "provider": "truncate",
            "degraded": True,
            "degraded_reason": f"headroom_unavailable:{exc}",
            "ratio": round(1 - len(compressed) / max(len(text), 1), 3),
        }


def headroom_retrieve(hash_key: str, query: str | None = None) -> dict[str, Any]:
    record = local_retrieve(hash_key)
    with _STATS_LOCK:
        _STATS["retrievals"] = int(_STATS["retrievals"]) + 1
    if not record:
        _push_event({"type": "retrieve", "hash": hash_key, "ok": False})
        return {"ok": False, "error": "hash_not_found", "hash": hash_key}
    text = str(record.get("text") or "")
    _push_event({"type": "retrieve", "hash": hash_key, "ok": True, "chars": len(text)})
    if query:
        q = query.lower()
        lines = [ln for ln in text.splitlines() if q in ln.lower()]
        return {
            "ok": True,
            "results": lines[:40] if lines else [text[:2000]],
            "source": "local",
            "hash": hash_key,
        }
    return {
        "ok": True,
        "original_content": text,
        "source": "local",
        "hash": hash_key,
        "meta": record.get("meta") or {},
        "chars": record.get("chars"),
    }


def headroom_stats() -> dict[str, Any]:
    with _STATS_LOCK:
        before = int(_STATS["tokens_before"])
        after = int(_STATS["tokens_after"])
        saved = int(_STATS["tokens_saved"])
        payload = {
            "ok": True,
            "compressions": int(_STATS["compressions"]),
            "retrievals": int(_STATS["retrievals"]),
            "tokens_saved": saved,
            "tokens_before": before,
            "tokens_after": after,
            "savings_percent": round(100.0 * saved / before, 2) if before else 0.0,
            "estimated_cost_saved_usd": round(saved * 0.000002, 6),
            "recent_events": list(_STATS["recent_events"] or []),
            "provider": "headroom" if headroom_available() else "local_bridge",
            "available": headroom_available(),
        }
    return payload


def reset_headroom_stats() -> None:
    with _STATS_LOCK:
        _STATS["compressions"] = 0
        _STATS["retrievals"] = 0
        _STATS["tokens_saved"] = 0
        _STATS["tokens_before"] = 0
        _STATS["tokens_after"] = 0
        _STATS["recent_events"] = []
