from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from offerpilot.models import User
from offerpilot.security import get_current_user

router = APIRouter(prefix="/api/eval", tags=["eval"])

REPORT_DIR = Path(__file__).resolve().parents[4] / "data" / "eval" / "reports"


class EvalRunBody(BaseModel):
    suite: Literal["agent", "rag", "all"] = "all"
    save: bool = True
    arm_c_mode: Literal["tool", "graph"] | None = None
    use_llm_judge: bool | None = None


def _load_report(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["report_path"] = str(path)
    data["ok"] = True
    return data


def _list_report_files(suite: str) -> list[Path]:
    if not REPORT_DIR.exists():
        return []
    files = sorted(REPORT_DIR.glob(f"*_{suite}.json"), reverse=True)
    if not files and suite == "all":
        files = sorted(REPORT_DIR.glob("*.json"), reverse=True)
    return files


def _point_from_report(data: dict[str, Any], path: Path) -> dict[str, Any]:
    agent = data.get("agent") or {}
    rag = data.get("rag") or {}
    metrics_a = agent.get("metrics") or {}
    metrics_r = rag.get("metrics") or {}
    comparison = agent.get("comparison") or {}
    cases = agent.get("cases") or []
    tool_calls = len(cases)
    tool_ok = sum(1 for c in cases if (c.get("C") or {}).get("tool_ok"))
    rag_hits = [int(c.get("hits") or 0) for c in (rag.get("cases") or [])]
    return {
        "generated_at": data.get("generated_at") or path.stem,
        "suite": data.get("suite"),
        "filename": path.name,
        "agent_pass": bool(agent.get("pass")) if agent else None,
        "rag_pass": bool(rag.get("pass")) if rag else None,
        "task_success_rate_C": metrics_a.get("task_success_rate_C"),
        "task_success_rate_B": metrics_a.get("task_success_rate_B"),
        "task_success_rate_A": metrics_a.get("task_success_rate_A"),
        "tool_call_accuracy": metrics_a.get("tool_call_accuracy"),
        "tool_call_count": tool_calls,
        "tool_call_ok_count": tool_ok,
        "avg_rounds": metrics_a.get("avg_rounds"),
        "degraded_rate": metrics_a.get("degraded_rate"),
        "latency_p50_ms": metrics_a.get("latency_p50_ms"),
        "comparison_A": comparison.get("A"),
        "comparison_B": comparison.get("B"),
        "comparison_C": comparison.get("C"),
        "faithfulness": metrics_r.get("faithfulness"),
        "answer_relevancy": metrics_r.get("answer_relevancy"),
        "context_precision": metrics_r.get("context_precision"),
        "context_recall": metrics_r.get("context_recall"),
        "rag_hits_avg": round(sum(rag_hits) / len(rag_hits), 2) if rag_hits else None,
    }


@router.post("/run")
def run_eval(body: EvalRunBody, user: User = Depends(get_current_user)) -> dict[str, Any]:
    _ = user
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "suite": body.suite,
    }
    if body.suite in {"agent", "all"}:
        from offerpilot.eval.agent_eval import run_agent_eval

        report["agent"] = run_agent_eval(arm_c_mode=body.arm_c_mode)
    if body.suite in {"rag", "all"}:
        from offerpilot.eval.rag_eval import run_rag_eval

        report["rag"] = run_rag_eval(use_llm_judge=body.use_llm_judge)

    if body.save:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = REPORT_DIR / f"{stamp}_{body.suite}.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(path)
    from offerpilot.resilience.compress_store import cache_stats

    report["compress_cache"] = cache_stats()
    report["ok"] = True
    return report


@router.get("/report")
def latest_report(
    suite: Literal["agent", "rag", "all"] = Query(default="all"),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _ = user
    files = _list_report_files(suite)
    if not files:
        return {"ok": False, "error": "no_reports"}
    data = _load_report(files[0])
    from offerpilot.resilience.compress_store import cache_stats

    data["compress_cache"] = cache_stats()
    return data


@router.get("/history")
def report_history(
    suite: Literal["agent", "rag", "all"] = Query(default="all"),
    limit: int = Query(default=12, ge=1, le=50),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Scan saved reports for simple trend series (eval panel curves)."""
    _ = user
    files = _list_report_files(suite)
    points: list[dict[str, Any]] = []
    for path in files[:limit]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            points.append(_point_from_report(data, path))
        except Exception:
            continue
    # chronological for charts (oldest → newest)
    points_chrono = list(reversed(points))
    return {
        "ok": True,
        "suite": suite,
        "count": len(points_chrono),
        "points": points_chrono,
    }
