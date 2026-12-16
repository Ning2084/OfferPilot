"""Configurable embeddings: hash | http | bge (optional sentence-transformers)."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any

import httpx

from offerpilot.config import get_settings

logger = logging.getLogger(__name__)
_TOKEN = re.compile(r"[A-Za-z0-9_\+#\.]{2,}|[\u4e00-\u9fff]{1,}")
_bge_model = None
_bge_tried = False


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text or "")]


def hash_embed(text: str, dim: int = 384) -> list[float]:
    vec = [0.0] * dim
    toks = _tokens(text)
    if not toks:
        return vec
    for t in toks:
        h = int(hashlib.md5(t.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _fit_dim(vec: list[float], dim: int) -> list[float]:
    if len(vec) == dim:
        return vec
    if len(vec) > dim:
        vec = vec[:dim]
    else:
        vec = vec + [0.0] * (dim - len(vec))
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _http_embed(text: str, *, dim: int) -> list[float] | None:
    settings = get_settings()
    key = settings.llm_api_key
    if not key:
        return None
    base = (settings.embedding_base_url or settings.openai_base_url or "").rstrip("/")
    if not base:
        return None
    if base.endswith("/v1"):
        url = f"{base}/embeddings"
    else:
        url = f"{base}/v1/embeddings"
    model = settings.embedding_model or "text-embedding-3-small"
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "input": (text or "")[:8000]},
            )
            resp.raise_for_status()
            data = resp.json()
        emb = ((data.get("data") or [{}])[0]).get("embedding")
        if not isinstance(emb, list) or not emb:
            return None
        return _fit_dim([float(x) for x in emb], dim)
    except Exception as exc:  # noqa: BLE001
        logger.warning("HTTP embedding failed, will fall back: %s", exc)
        return None


def _load_bge():
    global _bge_model, _bge_tried
    if _bge_tried:
        return _bge_model
    _bge_tried = True
    settings = get_settings()
    model_name = settings.embedding_model or "BAAI/bge-m3"
    # If user left OpenAI-style default while requesting bge mode, force bge-m3
    if model_name.startswith("text-embedding"):
        model_name = "BAAI/bge-m3"
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore

        _bge_model = SentenceTransformer(model_name)
        logger.info("Loaded bge embedding model: %s", model_name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("bge embedding unavailable (%s); hash fallback", exc)
        _bge_model = None
    return _bge_model


def _bge_embed(text: str, *, dim: int) -> list[float] | None:
    model = _load_bge()
    if model is None:
        return None
    try:
        vec = model.encode((text or "")[:8000], normalize_embeddings=True)
        return _fit_dim([float(x) for x in list(vec)], dim)
    except Exception as exc:  # noqa: BLE001
        logger.warning("bge encode failed: %s", exc)
        return None


def get_embedding(text: str) -> tuple[list[float], dict[str, Any]]:
    """Return (vector, meta). meta may include degraded=True when falling back."""
    settings = get_settings()
    mode = (settings.embedding_mode or "hash").strip().lower()
    dim = int(settings.embedding_dim or 384)
    meta: dict[str, Any] = {"mode": mode, "dim": dim}

    if mode in {"bge", "bge-m3", "local"}:
        vec = _bge_embed(text, dim=dim)
        if vec is not None:
            meta["provider"] = "bge"
            meta["model"] = settings.embedding_model or "BAAI/bge-m3"
            return vec, meta
        meta["degraded"] = True
        meta["degraded_reason"] = "embedding_bge_fallback_hash"
        meta["provider"] = "hash"
        return hash_embed(text, dim=dim), meta

    if mode == "http":
        vec = _http_embed(text, dim=dim)
        if vec is not None:
            meta["provider"] = "http"
            return vec, meta
        meta["degraded"] = True
        meta["degraded_reason"] = "embedding_http_fallback_hash"
        meta["provider"] = "hash"
        return hash_embed(text, dim=dim), meta

    meta["provider"] = "hash"
    return hash_embed(text, dim=dim), meta
