from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from offerpilot.memory.profile_schema import (
    SKILL_LEVEL_ORDER,
    diff_core,
    normalize_profile,
)
from offerpilot.models import Profile
from offerpilot.services.skills_filter import (
    filter_tech_skill_map,
    normalize_human_stage,
)

MEMORY_LIMIT = 20
MEMORY_INJECT = 3
SUMMARY_MAX = 500
SUMMARY_MIN = 300

SKILL_LABELS: dict[str, str] = {
    "resume_diagnose": "简历诊断",
    "resume_rewrite": "简历改写",
    "jd_analyze": "岗位匹配",
    "gap_graph": "差距图谱",
    "mock_interview": "模拟面试",
    "salary_plan": "薪资测算",
    "application_review": "投递复盘",
    "session": "会话",
    "note": "备注",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fmt_skills(skills: dict[str, Any] | None) -> str:
    skills = filter_tech_skill_map(skills if isinstance(skills, dict) else None, limit=20)
    if not skills:
        return "暂无"
    items = sorted(
        ((str(k), v) for k, v in skills.items() if k),
        key=lambda kv: SKILL_LEVEL_ORDER.get(str(kv[1] or ""), 0),
        reverse=True,
    )[:5]
    parts: list[str] = []
    for k, v in items:
        level = str(v).strip() if v is not None else ""
        if not level or level in {"None", "null", "未知"}:
            parts.append(k)
        else:
            parts.append(f"{k}（{level}）")
    return "、".join(parts) if parts else "暂无"


def _fmt_edu(edu: dict[str, Any] | None) -> str:
    if not isinstance(edu, dict) or not any(edu.values()):
        return "未填写"
    bits = [edu.get("degree"), edu.get("school"), edu.get("major")]
    return " / ".join(str(x) for x in bits if x) or "未填写"


def _fmt_salary(sal: dict[str, Any] | None) -> str:
    if not isinstance(sal, dict) or not sal:
        return "未填"
    unit = sal.get("unit") or "k"
    lo, hi = sal.get("min"), sal.get("max")
    if lo is None and hi is None:
        return "未填"
    if lo is not None and hi is not None:
        return f"{lo}–{hi}{unit}"
    return f"{lo or hi}{unit}"


def _render_template(p: dict[str, Any], *, compact: bool = False) -> str:
    roles = "、".join(str(x) for x in (p.get("target_roles") or [])[:6]) or (
        str(p.get("target_role") or "未定")
    )
    years = p.get("years")
    years_s = f"{years} 年" if years is not None else "未填"
    locs = "、".join(str(x) for x in (p.get("location_pref") or [])[:4]) or (
        str(p.get("salary_city") or "未填")
    )
    cons = "；".join(str(x) for x in (p.get("constraints") or [])[:6]) or "无"
    pending = "；".join(str(x) for x in (p.get("pending") or [])[:6]) or "无"
    rejected = "；".join(str(x) for x in (p.get("rejected_directions") or [])[:6]) or "无"
    stage = normalize_human_stage(str(p.get("stage") or ""))
    skills = _fmt_skills(p.get("skills") if isinstance(p.get("skills"), dict) else None)
    if compact:
        tech = filter_tech_skill_map(
            p.get("skills") if isinstance(p.get("skills"), dict) else None, limit=5
        )
        skills = "、".join(tech.keys()) or "暂无"
        pending = "；".join(str(x) for x in (p.get("pending") or [])[:3]) or "无"
        rejected = "；".join(str(x) for x in (p.get("rejected_directions") or [])[:3]) or "无"
    return (
        "【求职画像】\n"
        f"目标岗位：{roles}；经验：{years_s}；学历：{_fmt_edu(p.get('education') if isinstance(p.get('education'), dict) else None)}\n"
        f"技能：{skills}\n"
        f"地域与薪资期望：{locs} / {_fmt_salary(p.get('salary_expect') if isinstance(p.get('salary_expect'), dict) else None)}\n"
        f"硬性约束：{cons}\n"
        f"当前阶段：{stage}\n"
        f"待办：{pending}\n"
        f"已知阻力：{rejected}"
    )


def recompress_summary(text: str, payload: dict[str, Any] | None = None) -> str:
    """If over 500 chars, re-compress (never bare truncate as final strategy)."""
    t = (text or "").strip()
    if len(t) <= SUMMARY_MAX:
        return t
    # 1) Rule compact from payload
    if payload is not None:
        compact = _render_template(normalize_profile(payload), compact=True)
        if len(compact) <= SUMMARY_MAX:
            return compact
        t = compact
    # 2) LLM rewrite if available
    try:
        from offerpilot.services.llm import safe_chat

        rewritten = safe_chat(
            system=(
                "将下列求职画像压缩为 300–500 汉字，保留【求职画像】标题与关键字段"
                "（目标岗位、技能、地域薪资、约束、阶段、待办、阻力）。只输出压缩后正文。"
            ),
            user=t[:2000],
            max_tokens=600,
            temperature=0.1,
        )
        if rewritten and SUMMARY_MIN <= len(rewritten.strip()) <= SUMMARY_MAX + 40:
            out = rewritten.strip()
            if len(out) > SUMMARY_MAX:
                # last resort after LLM: sentence-aware trim at paragraph
                parts = out.split("\n")
                acc: list[str] = []
                for line in parts:
                    if sum(len(x) for x in acc) + len(line) + 1 > SUMMARY_MAX:
                        break
                    acc.append(line)
                out = "\n".join(acc) if acc else out[:SUMMARY_MAX]
            return out
    except Exception:  # noqa: BLE001
        pass
    # 3) Paragraph drop (still not mid-word slice of template meaning)
    lines = t.split("\n")
    while len("\n".join(lines)) > SUMMARY_MAX and len(lines) > 2:
        lines.pop()
    result = "\n".join(lines)
    if len(result) > SUMMARY_MAX:
        result = result[: SUMMARY_MAX - 1] + "…"
    return result


def build_user_summary(payload: dict[str, Any] | None) -> str:
    """SOP §7.3 fixed template, 300–500 字目标；过长走重压缩。"""
    p = normalize_profile(payload)
    text = _render_template(p, compact=False)
    if len(text) > SUMMARY_MAX:
        return recompress_summary(text, p)
    return text


def format_profile_summary(payload: dict[str, Any], summary: str) -> str:
    """Agent inject: SOP template (+ optional recent memories)."""
    p = normalize_profile(payload)
    base = (summary or "").strip()
    if not base or "【求职画像】" not in base or base.startswith("最近"):
        base = build_user_summary(p)
    else:
        base = recompress_summary(base, p) if len(base) > SUMMARY_MAX else base
    parts: list[str] = [base]
    memories = p.get("memories") if isinstance(p, dict) else None
    if isinstance(memories, list) and memories:
        recent = memories[-MEMORY_INJECT:]
        lines = []
        for m in recent:
            if not isinstance(m, dict):
                continue
            kind = str(m.get("kind") or "note")
            label = SKILL_LABELS.get(kind, kind)
            text = (m.get("text") or "").strip()
            if text:
                lines.append(f"- {label}：{text}")
        if lines:
            parts.append("近期记忆：\n" + "\n".join(lines))
    return "\n".join(parts)


def public_memories(payload: dict[str, Any] | None, *, limit: int = 8) -> list[dict[str, Any]]:
    memories = (payload or {}).get("memories") if isinstance(payload, dict) else None
    if not isinstance(memories, list):
        return []
    out: list[dict[str, Any]] = []
    for m in memories[-limit:]:
        if not isinstance(m, dict):
            continue
        kind = str(m.get("kind") or "note")
        text = (m.get("text") or "").strip()
        if not text:
            continue
        out.append(
            {
                "kind": kind,
                "label": SKILL_LABELS.get(kind, "动态"),
                "text": text[:220],
                "ts": m.get("ts"),
            }
        )
    out.reverse()
    return out


def load_profile(db: Session, user_id: UUID) -> tuple[dict[str, Any], str]:
    row = db.get(Profile, user_id)
    if not row:
        return {}, "暂无画像摘要。"
    payload = normalize_profile(dict(row.payload or {}), user_id=str(user_id))
    user_sum = (row.summary or "").strip()
    if "【求职画像】" not in user_sum or user_sum.startswith("最近"):
        user_sum = build_user_summary(payload)
    summary = format_profile_summary(payload, user_sum)
    return payload, summary


def load_profile_for_api(db: Session, user_id: UUID) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    row = db.get(Profile, user_id)
    if not row:
        return {}, "完善目标岗位后，这里会生成稳定摘要。", []
    payload = normalize_profile(dict(row.payload or {}), user_id=str(user_id))
    summary = (row.summary or "").strip()
    if "【求职画像】" not in summary or summary.startswith("最近") or "[" in summary[:12]:
        summary = build_user_summary(payload)
        row.payload = payload
        row.summary = summary
        db.commit()
    return payload, summary, public_memories(payload)


def append_memory(
    payload: dict[str, Any],
    *,
    kind: str,
    text: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = dict(payload or {})
    memories = list(out.get("memories") or [])
    memories.append(
        {
            "ts": _now_iso(),
            "kind": kind,
            "text": (text or "")[:400],
            "meta": meta or {},
        }
    )
    if len(memories) > MEMORY_LIMIT:
        memories = memories[-MEMORY_LIMIT:]
    out["memories"] = memories
    return out


def extract_profile_delta_llm(
    *,
    user_input: str,
    answer: str,
    skill_name: str | None,
    skill_output: dict[str, Any] | None,
    current: dict[str, Any],
) -> dict[str, Any]:
    """LLM extract incremental facts; empty dict if unavailable."""
    from offerpilot.services.llm import safe_chat_json

    brief = {
        "target_roles": current.get("target_roles"),
        "skills": current.get("skills"),
        "years": current.get("years"),
        "location_pref": current.get("location_pref"),
        "salary_expect": current.get("salary_expect"),
        "constraints": current.get("constraints"),
        "stage": current.get("stage"),
        "rejected_directions": current.get("rejected_directions"),
        "pending": current.get("pending"),
    }
    skill_snip = {}
    so = skill_output or {}
    for k in ("match", "parsed", "gap_graph", "salary", "interview_plan", "diagnosis"):
        if so.get(k) is not None:
            skill_snip[k] = so.get(k)
    data = safe_chat_json(
        system=(
            "从会话抽取求职画像增量。只输出 JSON 对象，字段可选："
            "target_roles(list), skills(object 技能:熟练度), years(number), "
            "education(object), location_pref(list), salary_expect({min,max,unit}), "
            "constraints(list), stage(str), rejected_directions(list), pending(list)。"
            "skills 只填工程技术栈（如 Python/PyTorch/Docker），不要数据集(COCO)或模型名(DETR/DINO/YOLO)。"
            "stage 只填求职阶段（求职中/面试中/校招/社招等），禁止填模块名如模拟面试、简历诊断。"
            "没有新事实则输出 {}。不要编造。"
        ),
        user=(
            f"当前画像：{json.dumps(brief, ensure_ascii=False)[:1200]}\n"
            f"skill={skill_name}\n"
            f"用户：{(user_input or '')[:500]}\n"
            f"助手：{(answer or '')[:800]}\n"
            f"技能产出摘要：{json.dumps(skill_snip, ensure_ascii=False)[:1200]}"
        ),
        max_tokens=800,
        temperature=0.1,
    )
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if v is not None}
    return {}


def merge_profile_delta(
    old: dict[str, Any],
    delta: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Overlay delta onto normalized old; return (new_payload, conflicts)."""
    base = normalize_profile(old)
    incoming = dict(delta or {})
    # Map legacy session fields into schema when useful
    if incoming.get("salary_city") and not incoming.get("location_pref"):
        incoming["location_pref"] = [str(incoming["salary_city"])]
    if incoming.get("salary_ask") is not None and not incoming.get("salary_expect"):
        try:
            ask = float(incoming["salary_ask"])
            incoming["salary_expect"] = {"min": ask, "max": ask, "unit": "k*14"}
        except (TypeError, ValueError):
            pass
    if incoming.get("target_role") and not incoming.get("target_roles"):
        incoming["target_roles"] = [str(incoming["target_role"])]
    if incoming.get("priority_gaps") and isinstance(incoming["priority_gaps"], list):
        pending = list(base.get("pending") or [])
        for g in incoming["priority_gaps"][:3]:
            item = f"补齐：{g}"
            if item not in pending:
                pending.append(item)
        incoming["pending"] = pending[:10]

    tentative = dict(base)
    for k, v in incoming.items():
        if str(k).startswith("_"):
            continue
        tentative[k] = v
    new_payload = normalize_profile(tentative, user_id=str(base.get("user_id") or ""))
    # Preserve memories / last_* from merge
    for k, v in incoming.items():
        if k not in new_payload and not str(k).startswith("_"):
            new_payload[k] = v
    conflicts = diff_core(base, new_payload)
    return new_payload, conflicts


def reflect_write(db: Session, user_id: UUID, delta: dict[str, Any], summary: str | None = None) -> None:
    """Merge delta + episodic memory; user-facing summary from template only."""
    row = db.get(Profile, user_id)
    if not row:
        row = Profile(user_id=user_id, payload={}, summary="")
        db.add(row)
    payload = normalize_profile(dict(row.payload or {}), user_id=str(user_id))
    delta_copy = dict(delta or {})
    mem_kind = delta_copy.pop("_memory_kind", None)
    mem_text = delta_copy.pop("_memory_text", None)
    mem_meta = delta_copy.pop("_memory_meta", None)
    payload, _conflicts = merge_profile_delta(payload, delta_copy)
    if mem_text:
        payload = append_memory(
            payload,
            kind=str(mem_kind or "session"),
            text=str(mem_text),
            meta=mem_meta if isinstance(mem_meta, dict) else None,
        )
    elif summary:
        payload = append_memory(
            payload,
            kind=str(delta.get("last_skill") or delta.get("last_intent") or "session"),
            text=summary,
            meta={
                "last_intent": delta_copy.get("last_intent"),
                "last_skill": delta_copy.get("last_skill"),
            },
        )
    row.payload = payload
    row.summary = build_user_summary(payload)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
