"""LangSmith tracing setup — SOP §11.6 / Dev SOP env (LANGSMITH_*).

No API key → tracing forced off (even if LANGSMITH_TRACING=true).
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger("offerpilot.langsmith")

_CONFIGURED = False
_ENABLED = False


def _truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


def is_langsmith_enabled() -> bool:
    return bool(_ENABLED)


def langsmith_status() -> dict[str, Any]:
    """Read-only status for /api/llm/status (safe to call before configure)."""
    from offerpilot.config import get_settings

    s = get_settings()
    key = (s.langsmith_api_key or os.getenv("LANGSMITH_API_KEY") or "").strip()
    want = _truthy(
        os.getenv("LANGSMITH_TRACING")
        or os.getenv("LANGCHAIN_TRACING_V2")
        or ("true" if s.langsmith_tracing else "false")
    )
    project = (s.langsmith_project or os.getenv("LANGSMITH_PROJECT") or "offerpilot").strip()
    return {
        "enabled": bool(_ENABLED) if _CONFIGURED else bool(want and key),
        "configured": _CONFIGURED,
        "has_key": bool(key),
        "project": project,
        "tracing_requested": want,
    }


def configure_langsmith() -> dict[str, Any]:
    """Apply env + Settings; call once at startup. Idempotent."""
    global _CONFIGURED, _ENABLED

    from offerpilot.config import get_settings

    s = get_settings()
    key = (s.langsmith_api_key or os.getenv("LANGSMITH_API_KEY") or "").strip()
    project = (s.langsmith_project or os.getenv("LANGSMITH_PROJECT") or "offerpilot").strip() or "offerpilot"
    endpoint = (s.langsmith_endpoint or os.getenv("LANGSMITH_ENDPOINT") or "").strip()

    want = bool(s.langsmith_tracing) or _truthy(os.getenv("LANGSMITH_TRACING")) or _truthy(
        os.getenv("LANGCHAIN_TRACING_V2")
    )

    if want and not key:
        logger.warning("LANGSMITH_TRACING requested but no LANGSMITH_API_KEY — tracing disabled")
        want = False

    if want and key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGSMITH_API_KEY"] = key
        os.environ["LANGCHAIN_API_KEY"] = key  # older clients
        os.environ["LANGSMITH_PROJECT"] = project
        os.environ["LANGCHAIN_PROJECT"] = project
        if endpoint:
            os.environ["LANGSMITH_ENDPOINT"] = endpoint
            os.environ["LANGCHAIN_ENDPOINT"] = endpoint
        _ENABLED = True
        logger.info("LangSmith tracing ON project=%s", project)
    else:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        _ENABLED = False
        if not key:
            logger.info("LangSmith tracing OFF (no API key)")
        else:
            logger.info("LangSmith tracing OFF (LANGSMITH_TRACING not enabled)")

    _CONFIGURED = True
    return langsmith_status()


def graph_run_config(
    thread_id: str,
    *,
    run_name: str = "offerpilot_graph",
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """RunnableConfig for LangGraph invoke/stream; adds LangSmith fields when enabled."""
    cfg: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
    enabled = _ENABLED
    if not _CONFIGURED:
        key = (os.getenv("LANGSMITH_API_KEY") or "").strip()
        enabled = bool(key) and (
            _truthy(os.getenv("LANGSMITH_TRACING")) or _truthy(os.getenv("LANGCHAIN_TRACING_V2"))
        )
    if not enabled:
        return cfg

    meta = {"thread_id": thread_id, **(metadata or {})}
    cfg["run_name"] = run_name
    cfg["tags"] = list(tags or ["offerpilot"])
    cfg["metadata"] = meta
    return cfg
