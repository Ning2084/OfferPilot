"""Service soft-fallback gate (SOP: graph is path of record)."""

from __future__ import annotations

from offerpilot.config import get_settings


def allow_service_fallback() -> bool:
    """True only when OP_ALLOW_SERVICE_FALLBACK=1 (or settings.allow_service_fallback)."""
    return get_settings().service_fallback_allowed


def graph_failed_payload(
    *,
    result: dict | None = None,
    reason: str = "graph_failed",
    via: str = "graph:failed",
    extra: dict | None = None,
) -> dict:
    """Honest degrade payload when graph fails and service fallback is disabled."""
    r = result or {}
    out = {
        "ok": False,
        "degraded": True,
        "degraded_reason": r.get("degraded_reason") or r.get("error") or reason,
        "via": via,
        "error": r.get("error") or reason,
    }
    if extra:
        out.update(extra)
    return out
