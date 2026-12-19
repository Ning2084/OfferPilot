"""Reciprocal Rank Fusion."""

from __future__ import annotations

from typing import Any


def reciprocal_rank_fusion(
    *ranked_lists: list[dict[str, Any]],
    k: int = 60,
    id_key: str = "id",
    top_n: int | None = 20,
) -> list[dict[str, Any]]:
    """Merge multiple ranked hit lists by RRF. Preserves first-seen fields; adds rrf_score."""
    scores: dict[str, float] = {}
    payloads: dict[str, dict[str, Any]] = {}
    for hits in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            hid = str(hit.get(id_key) or "")
            if not hid:
                continue
            scores[hid] = scores.get(hid, 0.0) + 1.0 / (k + rank)
            if hid not in payloads:
                payloads[hid] = dict(hit)
            else:
                # merge recall tags
                prev = payloads[hid].get("recall")
                cur = hit.get("recall")
                if prev and cur and str(prev) != str(cur):
                    payloads[hid]["recall"] = f"{prev}+{cur}"
                for key in ("bm25_score", "vector_score", "provider"):
                    if key in hit and key not in payloads[hid]:
                        payloads[hid][key] = hit[key]

    fused = []
    for hid, sc in scores.items():
        item = dict(payloads[hid])
        item["rrf_score"] = float(sc)
        item["score"] = float(sc)
        fused.append(item)
    fused.sort(key=lambda x: float(x.get("rrf_score") or 0), reverse=True)
    if top_n is not None:
        return fused[: max(1, top_n)]
    return fused
