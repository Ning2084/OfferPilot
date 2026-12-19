"""BM25 keyword recall with optional jieba; regex fallback."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

_TOKEN = re.compile(r"[A-Za-z0-9_\+#\.]{2,}|[\u4e00-\u9fff]{1,}")
_jieba = None
_jieba_tried = False


def _get_jieba():
    global _jieba, _jieba_tried
    if _jieba_tried:
        return _jieba
    _jieba_tried = True
    try:
        import jieba  # type: ignore

        _jieba = jieba
    except Exception:  # noqa: BLE001
        _jieba = None
    return _jieba


def tokenize(text: str) -> list[str]:
    text = (text or "").strip().lower()
    if not text:
        return []
    jb = _get_jieba()
    if jb is not None:
        return [t.strip().lower() for t in jb.cut_for_search(text) if t.strip() and len(t.strip()) > 1]
    return [t.lower() for t in _TOKEN.findall(text)]


def bm25_scores(
    query: str,
    documents: list[str],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    """Classic BM25 scores for `query` against `documents`."""
    q_toks = tokenize(query)
    if not q_toks or not documents:
        return [0.0] * len(documents)

    doc_toks: list[list[str]] = [tokenize(d) for d in documents]
    N = len(doc_toks)
    avgdl = sum(len(t) for t in doc_toks) / max(N, 1)
    df: Counter[str] = Counter()
    for toks in doc_toks:
        for t in set(toks):
            df[t] += 1

    idf: dict[str, float] = {}
    for t in set(q_toks):
        n_q = df.get(t, 0)
        # Robertson–Sparck Jones IDF with +0.5 smoothing
        idf[t] = math.log(1.0 + (N - n_q + 0.5) / (n_q + 0.5))

    scores: list[float] = []
    q_tf = Counter(q_toks)
    for toks in doc_toks:
        dl = len(toks) or 1
        tf = Counter(toks)
        s = 0.0
        for t, qf in q_tf.items():
            if t not in tf:
                continue
            freq = tf[t]
            denom = freq + k1 * (1.0 - b + b * dl / max(avgdl, 1e-6))
            s += idf.get(t, 0.0) * (freq * (k1 + 1.0) / denom) * qf
        scores.append(float(s))
    return scores


def bm25_topk(
    query: str,
    corpus: list[dict[str, Any]],
    *,
    top_k: int = 20,
    text_key: str = "document",
) -> list[dict[str, Any]]:
    """Return corpus items with bm25_score, sorted desc, top_k."""
    if not corpus:
        return []
    docs = [str(c.get(text_key) or "") for c in corpus]
    scores = bm25_scores(query, docs)
    ranked = sorted(
        (
            {
                **item,
                "bm25_score": float(sc),
                "score": float(sc),
                "recall": "bm25",
            }
            for item, sc in zip(corpus, scores, strict=False)
            if sc > 0
        ),
        key=lambda x: float(x["bm25_score"]),
        reverse=True,
    )
    return ranked[: max(1, top_k)]
