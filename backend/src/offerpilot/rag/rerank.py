"""Rerank fused hits: lexical | bge (optional) | http | none."""

from __future__ import annotations

import logging
import math
import re
from typing import Any

import httpx

from offerpilot.config import get_settings
from offerpilot.rag.bm25 import tokenize

logger = logging.getLogger(__name__)
_TOKEN = re.compile(r"[A-Za-z0-9_\+#\.]{2,}|[\u4e00-\u9fff]{1,}")
_bge_reranker = None
_bge_reranker_tried = False


def _lexical_score(query: str, document: str) -> float:
    q = set(tokenize(query) or _TOKEN.findall((query or "").lower()))
    if not q:
        return 0.0
    d = set(tokenize(document) or _TOKEN.findall((document or "").lower()))
    if not d:
        return 0.0
    inter = len(q & d)
    return inter / math.sqrt(len(q) * len(d))


def _load_bge_reranker():
    global _bge_reranker, _bge_reranker_tried
    if _bge_reranker_tried:
        return _bge_reranker
    _bge_reranker_tried = True
    settings = get_settings()
    model_name = settings.rerank_model or "BAAI/bge-reranker-v2-m3"
    try:
        from sentence_transformers import CrossEncoder  # type: ignore

        _bge_reranker = CrossEncoder(model_name)
        logger.info("Loaded bge reranker: %s", model_name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("bge reranker unavailable (%s); lexical fallback", exc)
        _bge_reranker = None
    return _bge_reranker


def _http_rerank(query: str, documents: list[str]) -> list[float] | None:
    """Optional OpenAI-compatible rerank endpoint (if configured)."""
    settings = get_settings()
    base = (settings.rerank_base_url or "").rstrip("/")
    key = settings.llm_api_key
    if not base or not key:
        return None
    url = f"{base}/rerank" if not base.endswith("/rerank") else base
    try:
        with httpx.Client(timeout=45.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": settings.rerank_model or "bge-reranker-v2-m3",
                    "query": query,
                    "documents": documents,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        results = data.get("results") or data.get("data") or []
        scores = [0.0] * len(documents)
        for r in results:
            idx = int(r.get("index", -1))
            if 0 <= idx < len(scores):
                scores[idx] = float(r.get("relevance_score") or r.get("score") or 0.0)
        return scores
    except Exception as exc:  # noqa: BLE001
        logger.warning("HTTP rerank failed: %s", exc)
        return None


def rerank_hits(
    query: str,
    hits: list[dict[str, Any]],
    *,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    if not hits:
        return []
    settings = get_settings()
    mode = (settings.rerank_mode or "lexical").strip().lower()
    docs = [str(h.get("document") or "") for h in hits]
    scores: list[float]
    provider = mode

    if mode in {"none", "off", "0"}:
        out = list(hits[: max(1, top_k)])
        for h in out:
            h["rerank_provider"] = "none"
        return out

    if mode == "bge":
        model = _load_bge_reranker()
        if model is not None:
            try:
                pairs = [[query, d] for d in docs]
                raw = model.predict(pairs)
                scores = [float(x) for x in raw]
                provider = "bge"
            except Exception as exc:  # noqa: BLE001
                logger.warning("bge rerank predict failed: %s", exc)
                scores = [_lexical_score(query, d) for d in docs]
                provider = "lexical_fallback"
        else:
            scores = [_lexical_score(query, d) for d in docs]
            provider = "lexical_fallback"
    elif mode == "http":
        http_scores = _http_rerank(query, docs)
        if http_scores is not None:
            scores = http_scores
            provider = "http"
        else:
            scores = [_lexical_score(query, d) for d in docs]
            provider = "lexical_fallback"
    else:
        scores = [_lexical_score(query, d) for d in docs]
        provider = "lexical"

    ranked = []
    for hit, sc in zip(hits, scores, strict=False):
        item = dict(hit)
        item["rerank_score"] = float(sc)
        item["score"] = float(sc)
        item["rerank_provider"] = provider
        ranked.append(item)
    ranked.sort(key=lambda x: float(x.get("rerank_score") or 0), reverse=True)
    return ranked[: max(1, top_k)]
