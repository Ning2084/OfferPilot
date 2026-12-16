"""Reversible compress cache: full payload by content hash (SOP §9.3).

Headroom MCP is optional; when unavailable we use local file/Redis cache
so `retrieve_compressed` can restore evidence for citations.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import redis

from offerpilot.config import get_settings

_MEMORY: dict[str, dict[str, Any]] = {}
_STATS_LOCK = threading.Lock()
_HITS = 0
_MISSES = 0
_STORES = 0


def _cache_dir() -> Path:
    root = Path(get_settings().chroma_dir).resolve().parent / "compress_cache"
    root.mkdir(parents=True, exist_ok=True)
    return root


def content_hash(payload: str | bytes | dict[str, Any]) -> str:
    if isinstance(payload, dict):
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = payload
    return hashlib.sha256(raw).hexdigest()[:24]


def _record_hit() -> None:
    global _HITS
    with _STATS_LOCK:
        _HITS += 1


def _record_miss() -> None:
    global _MISSES
    with _STATS_LOCK:
        _MISSES += 1


def cache_stats() -> dict[str, Any]:
    """Process-local hit/miss counters for demo / eval panel."""
    with _STATS_LOCK:
        hits = _HITS
        misses = _MISSES
        stores = _STORES
    total = hits + misses
    hit_rate = round(hits / total, 3) if total else None
    entries = 0
    try:
        entries = len(list(_cache_dir().glob("*.json")))
    except Exception:
        entries = 0
    return {
        "hits": hits,
        "misses": misses,
        "stores": stores,
        "lookups": total,
        "hit_rate": hit_rate,
        "file_entries": entries,
        "note": "进程内计数；重启清零。file_entries 为本地压缩缓存文件数。",
    }


def reset_cache_stats() -> None:
    global _HITS, _MISSES, _STORES
    with _STATS_LOCK:
        _HITS = 0
        _MISSES = 0
        _STORES = 0


def store(payload: str | dict[str, Any], *, meta: dict[str, Any] | None = None) -> str:
    global _STORES
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    h = content_hash(text)
    record = {
        "hash": h,
        "text": text,
        "meta": meta or {},
        "stored_at": time.time(),
        "chars": len(text),
    }
    settings = get_settings()
    try:
        r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        r.ping()
        key = f"compress:{h}"
        r.setex(key, max(int(settings.compress_cache_ttl_sec or 86400), 60), json.dumps(record, ensure_ascii=False))
        with _STATS_LOCK:
            _STORES += 1
        return h
    except Exception:
        pass
    path = _cache_dir() / f"{h}.json"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    _MEMORY[h] = record
    with _STATS_LOCK:
        _STORES += 1
    return h


def retrieve(content_hash_id: str) -> dict[str, Any] | None:
    h = (content_hash_id or "").strip()
    if not h:
        _record_miss()
        return None
    settings = get_settings()
    try:
        r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        r.ping()
        raw = r.get(f"compress:{h}")
        if raw:
            _record_hit()
            return json.loads(raw)
    except Exception:
        pass
    if h in _MEMORY:
        _record_hit()
        return _MEMORY[h]
    path = _cache_dir() / f"{h}.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        _MEMORY[h] = data
        _record_hit()
        return data
    _record_miss()
    return None
