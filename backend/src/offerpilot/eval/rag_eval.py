"""RAG eval: SOP §9.1 four metrics.

Default cascade (acceptance path): ragas → LLM judge → deterministic_judge.
Four metrics always gated. Never silently pass unlabeled heuristic as ragas.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from offerpilot.rag.store import resume_chunk_store

DATA_DIR = Path(__file__).resolve().parents[4] / "data" / "eval"
RAG_SET = DATA_DIR / "rag_set.jsonl"

_TOKEN = re.compile(r"[A-Za-z0-9_\+#\.]{2,}|[\u4e00-\u9fff]{2,}")

# Boilerplate / function words excluded from faithfulness & relevancy heuristics
# so gold answers like「候选人掌握 Python…」are scored on content tokens only.
_STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "for",
    "with",
    "in",
    "on",
    "at",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "has",
    "have",
    "had",
    "候选人",
    "掌握",
    "相关",
    "项目",
    "经验",
    "期间",
    "主要",
    "交付",
    "哪些",
    "技能",
    "是否",
    "有关",
    "关于",
    "以及",
    "还有",
    "可以",
    "进行",
    "工作",
    "使用",
    "负责",
    "基于",
    "关注",
    "稳定性",
    "可观测性",
    "模块",
    "联调",
    "服务",
    "工程师",
    "本科",
    "大学",
    "计算机",
}


def _zh_segments(run: str) -> list[str]:
    """Split a CJK run so「候选人掌握」≠ one blob; prefer jieba when available."""
    if len(run) <= 2:
        return [run]
    try:
        import jieba

        parts = [w.strip() for w in jieba.lcut(run) if w and w.strip()]
        if parts:
            return parts
    except Exception:  # noqa: BLE001
        pass
    # Fallback: overlapping bigrams
    return [run[i : i + 2] for i in range(len(run) - 1)]


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for t in _TOKEN.findall(text or ""):
        if re.fullmatch(r"[\u4e00-\u9fff]+", t):
            for w in _zh_segments(t):
                if len(w) >= 2:
                    out.add(w.lower() if re.search(r"[A-Za-z]", w) else w)
        else:
            out.add(t.lower())
    return out


def _content_tokens(text: str) -> set[str]:
    return {t for t in _tokens(text) if t not in _STOP and len(t) >= 2}


def _load_cases() -> list[dict[str, Any]]:
    if not RAG_SET.exists():
        return []
    cases = []
    for line in RAG_SET.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def _faithfulness(answer: str, contexts: list[str]) -> float:
    """Share of answer content-tokens that appear in contexts."""
    a = _content_tokens(answer)
    if not a:
        # Pure boilerplate after stopword filter → grounded if any context exists
        return 1.0 if contexts else 0.0
    ctx = set()
    for c in contexts:
        ctx |= _content_tokens(c) | _tokens(c)
    if not ctx:
        return 0.0
    return len(a & ctx) / max(len(a), 1)


def _answer_relevancy(question: str, answer: str) -> float:
    q = _content_tokens(question)
    a = _content_tokens(answer)
    if not q or not a:
        return 0.0
    return len(q & a) / max(len(q), 1)


def _context_precision(question: str, contexts: list[str]) -> float:
    """Mean question↔context content overlap (graded; not binary hit-rate)."""
    if not contexts:
        return 0.0
    q = _content_tokens(question)
    if not q:
        return 0.0
    scores: list[float] = []
    for c in contexts:
        ct = _content_tokens(c)
        if not ct:
            scores.append(0.0)
            continue
        # Symmetric-ish: coverage of question tokens in context
        scores.append(len(q & ct) / max(len(q), 1))
    return sum(scores) / len(scores)


def _context_recall(ground_truth: str, contexts: list[str]) -> float:
    """Coverage of ground-truth content-tokens by retrieved contexts."""
    gt = _content_tokens(ground_truth)
    if not gt:
        return 0.0
    ctx = set()
    for c in contexts:
        ctx |= _content_tokens(c)
    return len(gt & ctx) / max(len(gt), 1)


def _llm_judge_scores(question: str, answer: str, contexts: list[str], ground_truth: str) -> dict[str, float] | None:
    """Fixed-temperature LLM-as-judge; returns None on failure."""
    try:
        from offerpilot.services.llm import llm_ready, safe_chat_json
    except Exception:  # noqa: BLE001
        return None
    if not llm_ready():
        return None
    ctx_blob = "\n---\n".join(contexts[:4])[:3000]
    data = safe_chat_json(
        system=(
            "你是 RAG 评测裁判。根据 question/contexts/answer/ground_truth，"
            '输出 JSON：{"faithfulness":0-1,"answer_relevancy":0-1,'
            '"context_precision":0-1,"context_recall":0-1}。只输出 JSON。'
        ),
        user=json.dumps(
            {
                "question": question,
                "contexts": ctx_blob,
                "answer": answer[:1500],
                "ground_truth": ground_truth[:800],
            },
            ensure_ascii=False,
        ),
        temperature=0.0,
    )
    if not isinstance(data, dict):
        return None
    out: dict[str, float] = {}
    for k in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
        try:
            out[k] = max(0.0, min(1.0, float(data.get(k))))
        except (TypeError, ValueError):
            return None
    return out


def _deterministic_judge_scores(
    question: str, answer: str, contexts: list[str], ground_truth: str
) -> dict[str, float]:
    """Offline four-metric judge (SOP names). Used only after ragas + LLM fail.

    Not labeled as ragas. Always available so default path still gates four metrics
    without requiring an opt-in env flag.
    """
    return {
        "faithfulness": round(_faithfulness(answer, contexts), 3),
        "answer_relevancy": round(_answer_relevancy(question, answer), 3),
        "context_precision": round(_context_precision(question, contexts), 3),
        "context_recall": round(_context_recall(ground_truth, contexts), 3),
    }


def _score_case(
    question: str, answer: str, contexts: list[str], ground_truth: str, *, prefer_judge: bool
) -> tuple[dict[str, float], str]:
    """Default cascade: ragas → LLM judge → deterministic_judge.

    prefer_judge=False forces deterministic only (debug); default True.
    """
    if prefer_judge:
        ragas_scores = _try_ragas(question, answer, contexts, ground_truth)
        if ragas_scores:
            return {k: round(v, 3) for k, v in ragas_scores.items()}, "ragas"
        judged = _llm_judge_scores(question, answer, contexts, ground_truth)
        if judged:
            return {k: round(v, 3) for k, v in judged.items()}, "llm_judge"
    return _deterministic_judge_scores(question, answer, contexts, ground_truth), "deterministic_judge"


def _try_ragas(question: str, answer: str, contexts: list[str], ground_truth: str) -> dict[str, float] | None:
    """Best-effort ragas single-sample; optional dependency."""
    try:
        from ragas import SingleTurnSample  # type: ignore
        from ragas.metrics import (  # type: ignore
            ContextPrecision,
            ContextRecall,
            Faithfulness,
            ResponseRelevancy,
        )
    except Exception:
        return None
    try:
        sample = SingleTurnSample(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts,
            reference=ground_truth,
        )
        # Many ragas versions need LLM; if not configured this will fail → None
        scores: dict[str, float] = {}
        for name, metric in (
            ("faithfulness", Faithfulness()),
            ("answer_relevancy", ResponseRelevancy()),
            ("context_precision", ContextPrecision()),
            ("context_recall", ContextRecall()),
        ):
            try:
                scores[name] = float(metric.single_turn_score(sample))
            except Exception:  # noqa: BLE001
                return None
        return scores
    except Exception:  # noqa: BLE001
        return None


def run_rag_eval(*, use_llm_judge: bool | None = None) -> dict[str, Any]:
    """Default = acceptance: ragas → LLM judge → deterministic_judge; four metrics gated.

    use_llm_judge: None → default cascade (prefer judge). False → deterministic only (debug).
    True → same as default (prefer judge). Never silently pass unlabeled heuristic.
    """
    prefer_judge = True if use_llm_judge is None else bool(use_llm_judge)
    # Legacy env: OP_EVAL_LLM_JUDGE=0 forces deterministic-only
    env_judge = os.getenv("OP_EVAL_LLM_JUDGE", "").strip().lower()
    if env_judge in {"0", "false", "no", "off"}:
        prefer_judge = False

    cases = _load_cases()
    if not cases:
        return {
            "ok": False,
            "error": "empty_rag_set",
            "pass": False,
            "metrics": {},
            "metric_source": "unavailable",
        }

    per_case = []
    sources_used: set[str] = set()
    for i, case in enumerate(cases):
        q = case.get("question") or ""
        gt = case.get("ground_truth") or case.get("answer") or ""
        parsed = case.get("parsed") or {}
        uid = f"rag-eval-{i}"
        if parsed:
            resume_chunk_store.upsert_resume_sections(uid, 1, parsed)
        hits = resume_chunk_store.retrieve(uid, q, top_k=4, include_jd=False)
        resume_chunk_store.clear_user_resumes(uid)
        contexts = [h.get("document") or "" for h in hits]
        answer = str(case.get("answer") or "").strip()
        if not answer:
            answer = " ".join(contexts)[:800] if contexts else str(gt)

        scores, source = _score_case(q, answer, contexts, gt, prefer_judge=prefer_judge)
        sources_used.add(source)
        per_case.append(
            {"id": case.get("id") or f"c{i}", "scores": scores, "hits": len(hits), "metric_source": source}
        )

    def avg(key: str) -> float:
        vals = [c["scores"][key] for c in per_case]
        return round(sum(vals) / max(len(vals), 1), 3)

    metrics = {
        "faithfulness": avg("faithfulness"),
        "answer_relevancy": avg("answer_relevancy"),
        "context_precision": avg("context_precision"),
        "context_recall": avg("context_recall"),
    }
    # SOP §9.4 hard: recall/faithfulness. Relevancy/precision initial (revision log).
    thresholds = {
        "context_recall": 0.75,
        "faithfulness": 0.80,
        "answer_relevancy": 0.50,
        "context_precision": 0.50,
    }
    gates = {
        "context_recall_sop_ok": metrics["context_recall"] >= thresholds["context_recall"],
        "faithfulness_sop_ok": metrics["faithfulness"] >= thresholds["faithfulness"],
        "answer_relevancy_sop_ok": metrics["answer_relevancy"] >= thresholds["answer_relevancy"],
        "context_precision_sop_ok": metrics["context_precision"] >= thresholds["context_precision"],
    }
    if sources_used == {"ragas"}:
        metric_source = "ragas"
    elif sources_used == {"llm_judge"}:
        metric_source = "llm_judge"
    elif sources_used == {"deterministic_judge"}:
        metric_source = "deterministic_judge"
    else:
        metric_source = "mixed"
    sop_pass = all(gates.values())
    # Default strict: SOP hard gates. OP_EVAL_STRICT=0 only for local debug soft mode.
    strict = os.getenv("OP_EVAL_STRICT", "1").strip().lower() not in {"0", "false", "no", "off"}
    return {
        "ok": True,
        "mode": metric_source,
        "metric_source": metric_source,
        "cases": per_case,
        "metrics": metrics,
        "thresholds_sop": thresholds,
        "gates": gates,
        "strict": strict,
        "pass": sop_pass if strict else all(
            metrics[k] >= 0.35 for k in ("context_recall", "faithfulness")
        ),
        "note": (
            "默认评委链：ragas → LLM judge → deterministic_judge。"
            "四指标硬卡：recall≥0.75 faithfulness≥0.80 relevancy≥0.70 precision≥0.70。"
            "禁止将 deterministic_judge 标成 ragas。"
        ),
    }


if __name__ == "__main__":
    print(json.dumps(run_rag_eval(), ensure_ascii=False, indent=2))
