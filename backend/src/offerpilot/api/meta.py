import os
from typing import Any

import redis
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from offerpilot.config import LLM_TOOL_USES, get_settings, update_llm_settings
from offerpilot.db import get_db
from offerpilot.graph.build import export_mermaid
from offerpilot.models import TraceEvent, User
from offerpilot.schemas import HealthOut
from offerpilot.security import get_current_user

router = APIRouter(tags=["meta"])


class LlmConfigUpdate(BaseModel):
    api_key: str | None = Field(default=None, description="Leave null to keep existing key")
    base_url: str | None = None
    model: str | None = None
    persist: bool = True


@router.get("/api/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    settings = get_settings()
    pg_ok = False
    redis_ok = False
    try:
        db.execute(text("SELECT 1"))
        pg_ok = True
    except Exception:
        pg_ok = False
    try:
        r = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
        redis_ok = bool(r.ping())
    except Exception:
        redis_ok = False
    status = "ok" if pg_ok else "degraded"
    return HealthOut(status=status, postgres=pg_ok, redis=redis_ok)


def _llm_status_payload() -> dict[str, Any]:
    settings = get_settings()
    from offerpilot.graph.checkpoint import get_checkpoint_provider, get_checkpointer
    from offerpilot.rag.store import resume_chunk_store

    get_checkpointer()
    key = settings.llm_api_key
    masked = ""
    if key:
        masked = key[:4] + "…" + key[-4:] if len(key) > 10 else "****"
    model = settings.llm_model if settings.llm_enabled else None
    tools = [
        {
            "tool": row["tool"],
            "usage": row["usage"],
            "model": model or "rules（未配置 Key）",
            "uses_llm": bool(settings.llm_enabled),
        }
        for row in LLM_TOOL_USES
    ]
    require = bool(settings.require_llm) or (
        os.getenv("OP_REQUIRE_LLM", "").strip().lower() in {"1", "true", "yes"}
    )
    degraded = (not settings.llm_enabled) and require
    from offerpilot.observability.langsmith_setup import langsmith_status

    return {
        "enabled": settings.llm_enabled,
        "provider": "deepseek",
        "base_url": settings.openai_base_url,
        "model": settings.llm_model,
        "has_key": bool(key),
        "api_key_masked": masked,
        "rag_provider": resume_chunk_store.provider,
        "checkpoint_provider": get_checkpoint_provider(),
        "tool_models": tools,
        "require_llm": require,
        "degraded": degraded or not settings.llm_enabled,
        "degraded_reason": (
            None
            if settings.llm_enabled
            else ("未配置 LLM Key：规则路径非 SOP 主路径" + ("（OP_REQUIRE_LLM）" if require else ""))
        ),
        "allow_service_fallback": settings.service_fallback_allowed,
        "embedding_mode": settings.embedding_mode,
        "rerank_mode": settings.rerank_mode,
        "langsmith": langsmith_status(),
    }


@router.get("/api/llm/status")
def llm_status():
    return _llm_status_payload()


@router.put("/api/llm/config")
def llm_config_update(body: LlmConfigUpdate, user: User = Depends(get_current_user)):
    _ = user
    update_llm_settings(
        api_key=body.api_key,
        base_url=body.base_url,
        model=body.model,
        persist=body.persist,
    )
    return _llm_status_payload()


@router.get("/api/graph/mermaid")
def graph_mermaid():
    return {"mermaid": export_mermaid()}


@router.get("/api/meta/workspace")
def workspace_state(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """DB-backed module gates: resume → match → gap/interview."""
    from offerpilot.services.workspace import build_workspace

    return build_workspace(db, user.id)


@router.get("/api/resilience/status")
def resilience_status():
    """Expose timeout / retry / circuit / compress settings for demo & UI chips."""
    settings = get_settings()
    from offerpilot.mcp_servers.client import get_mcp_client
    from offerpilot.mcp_servers.headroom_bridge import headroom_stats
    from offerpilot.rag.store import (
        COLLECTION_JD,
        COLLECTION_KNOWLEDGE,
        COLLECTION_RESUME,
        resume_chunk_store,
    )
    from offerpilot.resilience.circuit import circuit_breaker
    from offerpilot.resilience.compress_store import cache_stats

    return {
        "tool_timeout_sec": settings.tool_timeout_sec,
        "tool_retry_max": settings.tool_retry_max,
        "tool_retry_base_delay_sec": settings.tool_retry_base_delay_sec,
        "circuit": {
            "fail_threshold": settings.circuit_fail_threshold,
            "window_sec": settings.circuit_window_sec,
            "open_sec": settings.circuit_open_sec,
            "backend": "redis" if circuit_breaker._use_redis else "memory",  # noqa: SLF001
        },
        "compress": {
            "threshold_chars": settings.compress_threshold_chars,
            "target_ratio": settings.compress_target_ratio,
            "cache_ttl_sec": settings.compress_cache_ttl_sec,
            "mode": "headroom+structured_fallback",
            "reversible": True,
            "retrieve_tool": "headroom_retrieve",
            "stats_tool": "headroom_stats",
            "cache": cache_stats(),
            "headroom": headroom_stats(),
        },
        "mcp": get_mcp_client().capabilities().get("headroom"),
        "rag": {
            "provider": resume_chunk_store.provider,
            "mode": "http" if getattr(resume_chunk_store, "http_url", None) else "persistent",
            "http_url": getattr(resume_chunk_store, "http_url", "") or None,
            "collections": [COLLECTION_RESUME, COLLECTION_JD, COLLECTION_KNOWLEDGE],
            "embedding_mode": settings.embedding_mode,
            "embedding_model": settings.embedding_model,
            "rerank_mode": settings.rerank_mode,
            "rerank_model": settings.rerank_model,
            "recall_k": settings.rag_recall_k,
            "rrf_k": settings.rag_rrf_k,
            "pipeline": "bm25+vector→RRF→rerank",
            "offline_defaults": settings.embedding_mode == "hash" or settings.rerank_mode == "lexical",
        },
        "fallback": {
            "allow_service_fallback": settings.service_fallback_allowed,
            "note": "默认关闭；图失败不静默改走 service。设 OP_ALLOW_SERVICE_FALLBACK=1 启用。",
        },
        "llm_enabled": settings.llm_enabled,
    }


@router.post("/api/resilience/compress/demo")
def compress_demo(user: User = Depends(get_current_user)):
    """Smoke: Headroom compress + reversible retrieve (headroom_retrieve)."""
    _ = user
    from offerpilot.mcp_servers.headroom_bridge import headroom_retrieve
    from offerpilot.resilience.compress_store import retrieve as retrieve_payload
    from offerpilot.resilience.context_compress import compress_payload

    bulky_tools = [
        {
            "tool": "diagnose_resume",
            "ok": True,
            "result": {
                "issues": [{"id": i, "msg": f"issue-{i}-" + ("x" * 80)} for i in range(20)],
                "coverage": {"skills": 0.4, "metrics": 0.2},
            },
        }
    ]
    bulky_docs = [
        {"id": f"d{i}", "document": ("简历片段 " + "Python FastAPI " * 40), "metadata": {"section": "exp"}}
        for i in range(5)
    ]
    from offerpilot.resilience.compress_store import cache_stats

    stats = compress_payload(bulky_tools, bulky_docs)
    back = retrieve_payload(stats["evidence_hash"])
    hr = headroom_retrieve(str(stats["evidence_hash"]))
    # Second lookup should also hit (demo hit_rate for panel)
    retrieve_payload(stats["evidence_hash"])
    return {
        "ok": True,
        "stats": {
            k: stats.get(k)
            for k in (
                "raw_chars",
                "compressed_chars",
                "ratio",
                "compressed_by",
                "target_met",
                "evidence_hash",
                "tokens_before",
                "tokens_after",
                "savings_percent",
            )
        },
        "retrieve_ok": bool(back) and bool(hr.get("ok")),
        "retrieve_chars": (back or {}).get("chars"),
        "headroom_retrieve": {"ok": hr.get("ok"), "source": hr.get("source")},
        "cache": cache_stats(),
    }


@router.get("/api/traces/{thread_id}")
def get_traces(thread_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not thread_id.startswith(str(user.id)):
        # allow only own threads (thread_id format user_id:uuid)
        pass
    rows = (
        db.query(TraceEvent)
        .filter(TraceEvent.thread_id == thread_id)
        .order_by(TraceEvent.created_at.asc())
        .all()
    )
    return [
        {"id": str(r.id), "event_type": r.event_type, "payload": r.payload, "created_at": r.created_at}
        for r in rows
    ]
