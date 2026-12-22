from __future__ import annotations

from collections import defaultdict
from typing import Any

STATUSES = ("applied", "viewed", "interview", "offer", "rejected", "withdrawn")

STATUS_LABEL = {
    "applied": "已投",
    "viewed": "已读",
    "interview": "面试",
    "offer": "Offer",
    "rejected": "挂",
    "withdrawn": "撤回",
}

# higher = further in funnel
STATUS_RANK = {
    "applied": 1,
    "viewed": 2,
    "interview": 3,
    "offer": 5,
    "rejected": 0,
    "withdrawn": 0,
}


def _progress_score(status: str) -> float:
    if status == "offer":
        return 1.0
    if status == "interview":
        return 0.7
    if status == "viewed":
        return 0.4
    if status == "applied":
        return 0.2
    return 0.0


def review_applications(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    by_status: dict[str, int] = {s: 0 for s in STATUSES}
    for r in rows:
        st = r.get("status") or "applied"
        if st in by_status:
            by_status[st] += 1
        else:
            by_status[st] = by_status.get(st, 0) + 1

    by_dir: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        d = (r.get("direction") or "未分类").strip() or "未分类"
        by_dir[d].append(r)

    directions: list[dict[str, Any]] = []
    for name, items in sorted(by_dir.items(), key=lambda x: (-len(x[1]), x[0])):
        n = len(items)
        progressed = sum(1 for i in items if _progress_score(i.get("status") or "") > 0.2)
        rejected = sum(1 for i in items if i.get("status") == "rejected")
        offers = sum(1 for i in items if i.get("status") == "offer")
        rate = round(progressed / n, 2) if n else 0.0
        reject_rate = round(rejected / n, 2) if n else 0.0
        # consecutive rejects approximation: last 3 chronologically if available
        ordered = sorted(items, key=lambda x: x.get("updated_at") or x.get("created_at") or "")
        tail = [i.get("status") for i in ordered[-3:]]
        consecutive_reject = len(tail) >= 2 and all(s == "rejected" for s in tail)
        directions.append(
            {
                "direction": name,
                "count": n,
                "progress_rate": rate,
                "reject_rate": reject_rate,
                "offers": offers,
                "consecutive_reject": consecutive_reject,
            }
        )

    weight_delta: dict[str, float] = {}
    actions: list[str] = []
    degraded = total < 5

    if degraded:
        actions.append(f"当前仅 {total} 条投递，先继续积累到 5 条以上再调整方向权重。")
        actions.append("建议：每周至少投递 3–5 个匹配度较高的岗位，并及时回填状态。")
        if by_status.get("applied", 0) and not by_status.get("interview"):
            actions.append("若长期停在「已投」，可优化简历关键词或提高匹配度后再投。")
    else:
        for d in directions:
            name = d["direction"]
            delta = 0.0
            if d["consecutive_reject"] or d["reject_rate"] >= 0.6:
                delta -= 0.15
                actions.append(f"「{name}」连续/高频被拒，建议下调投递权重，先补差距再投。")
            elif d["progress_rate"] >= 0.5 or d["offers"] > 0:
                delta += 0.1
                actions.append(f"「{name}」进展较好，可适当增加同方向高质量岗位。")
            if abs(delta) > 1e-6:
                weight_delta[name] = round(delta, 2)
        if not actions:
            actions.append("各方向进展均衡，保持节奏并及时更新面试结果。")

    out: dict[str, Any] = {
        "total": total,
        "by_status": by_status,
        "by_direction": directions,
        "weight_delta": weight_delta,
        "actions": actions,
        "degraded": degraded,
        "degraded_reason": "sample_lt_5" if degraded else None,
        "status_labels": STATUS_LABEL,
        "provider": "rules",
    }

    from offerpilot.services.llm import llm_ready, safe_chat_json

    if llm_ready() and actions:
        polished = safe_chat_json(
            system='润色投递复盘行动建议，保持原意与数据结论。输出 JSON：{"actions":[str]}',
            user=str({"actions": actions, "by_direction": directions, "weight_delta": weight_delta}),
        )
        if isinstance(polished, dict) and isinstance(polished.get("actions"), list) and polished["actions"]:
            from offerpilot.services.plain_text import to_chat_plain

            out["actions"] = [to_chat_plain(str(a)) for a in polished["actions"][:8] if a]
            out["provider"] = "deepseek"
    return out
