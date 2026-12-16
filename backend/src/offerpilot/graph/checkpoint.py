from __future__ import annotations

import logging
import os
from typing import Any

from offerpilot.config import get_settings

logger = logging.getLogger(__name__)

_checkpointer: Any = None
_store: Any = None
_provider: str = "memory"
_pool: Any = None


def _to_psycopg_conninfo(uri: str) -> str:
    """SQLAlchemy-style URI → psycopg conninfo."""
    u = (uri or "").strip()
    if u.startswith("postgresql+psycopg://"):
        return "postgresql://" + u[len("postgresql+psycopg://") :]
    if u.startswith("postgres+psycopg://"):
        return "postgresql://" + u[len("postgres+psycopg://") :]
    return u


def _allow_memory_fallback() -> bool:
    return os.getenv("OP_ALLOW_MEMORY_CHECKPOINTER", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def get_checkpoint_provider() -> str:
    return _provider


def _ensure_pool():
    global _pool
    if _pool is not None:
        return _pool
    settings = get_settings()
    conninfo = _to_psycopg_conninfo(
        getattr(settings, "checkpoint_postgres_uri", None) or settings.postgres_uri
    )
    from psycopg_pool import ConnectionPool

    _pool = ConnectionPool(
        conninfo=conninfo,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0},
    )
    return _pool


def get_checkpointer() -> Any:
    """PostgresSaver required for P2 final gate. Memory only if OP_ALLOW_MEMORY_CHECKPOINTER=1."""
    global _checkpointer, _provider
    if _checkpointer is not None:
        return _checkpointer

    try:
        from langgraph.checkpoint.postgres import PostgresSaver

        pool = _ensure_pool()
        saver = PostgresSaver(pool)
        saver.setup()
        _checkpointer = saver
        _provider = "postgres"
        logger.info("LangGraph checkpointer: PostgresSaver")
        return _checkpointer
    except Exception as exc:  # noqa: BLE001
        if _allow_memory_fallback():
            logger.warning("PostgresSaver unavailable (%s); MemorySaver (dev escape hatch)", exc)
            from langgraph.checkpoint.memory import MemorySaver

            _checkpointer = MemorySaver()
            _provider = "memory"
            return _checkpointer
        raise RuntimeError(
            "P2 要求 PostgresSaver；请启动 PostgreSQL 或临时设置 OP_ALLOW_MEMORY_CHECKPOINTER=1。"
            f" 原因: {exc}"
        ) from exc


def get_store() -> Any:
    """PostgresStore sharing the same pool as checkpointer (SOP: same backend)."""
    global _store, _provider
    if _store is not None:
        return _store

    try:
        from langgraph.store.postgres import PostgresStore

        pool = _ensure_pool()
        store = PostgresStore(pool)
        store.setup()
        _store = store
        _provider = "postgres"
        logger.info("LangGraph store: PostgresStore")
        return _store
    except Exception as exc:  # noqa: BLE001
        if _allow_memory_fallback():
            logger.warning("PostgresStore unavailable (%s); InMemoryStore (dev escape hatch)", exc)
            from langgraph.store.memory import InMemoryStore

            _store = InMemoryStore()
            return _store
        raise RuntimeError(
            "P2 要求 PostgresStore 与 checkpointer 同 Postgres；"
            f"请启动 PostgreSQL 或 OP_ALLOW_MEMORY_CHECKPOINTER=1。原因: {exc}"
        ) from exc


def reset_checkpointer() -> None:
    global _checkpointer, _store, _provider, _pool
    if _pool is not None:
        try:
            _pool.close()
        except Exception:  # noqa: BLE001
            pass
    _pool = None
    _checkpointer = None
    _store = None
    _provider = "memory"
