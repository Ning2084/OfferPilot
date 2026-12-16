from __future__ import annotations

import re
from typing import Any


TRACKS = ("tech", "project", "behavior")

STAR_HINTS = ("situation", "task", "action", "result", "背景", "任务", "行动", "结果", "因此", "导致")


def _skills_from(resume: dict[str, Any], jd: dict[str, Any]) -> list[str]:
    skills: list[str] = []
    for s in resume.get("skills") or []:
        if isinstance(s, str) and s.strip():
            skills.append(s.strip())
    for s in jd.get("stack") or []:
        if str(s) not in skills:
            skills.append(str(s))
    for m in (jd.get("must") or [])[:8]:
        token = re.split(r"[，,；;：:]", str(m))[0].strip()
        if token and token not in skills:
            skills.append(token)
    return skills[:12] or ["后端基础", "协作沟通"]


def _project_hint(resume: dict[str, Any]) -> str:
    projects = resume.get("projects") or []
    if projects:
        p = projects[0]
        name = p.get("name") if isinstance(p, dict) else None
        if name:
            return str(name)
        bullets = p.get("bullets") if isinstance(p, dict) else None
        if bullets:
            return str(bullets[0])[:40]
    exps = resume.get("experiences") or []
    if exps:
        e = exps[0]
        if isinstance(e, dict) and e.get("company"):
            return f"{e.get('company')}经历"
    return "你简历中的核心项目"


def build_question_plan(
    resume: dict[str, Any],
    jd: dict[str, Any],
    *,
    difficulty: str = "medium",
    role_hint: str | None = None,
) -> list[dict[str, Any]]:
    skills = _skills_from(resume, jd)
    project = _project_hint(resume)
    role = role_hint or "目标岗位"
    primary = skills[0]
    secondary = skills[1] if len(skills) > 1 else skills[0]
    depth = {"easy": "请简要说明", "hard": "请深入到原理、取舍与故障案例"}.get(
        difficulty, "请结合具体例子说明"
    )

    plan = [
        {
            "index": 1,
            "track": "tech",
            "q": f"针对{role}，{depth}你对 {primary} 的理解，以及它在生产环境里常见的坑。",
            "followup_prompt": f"如果 {primary} 出现性能瓶颈，你的排查顺序是什么？",
            "keywords": [primary.lower(), "性能", "缓存", "超时", "监控"],
        },
        {
            "index": 2,
            "track": "tech",
            "q": f"请对比或说明 {secondary} 与相关技术选型：何时用、何时不用。",
            "followup_prompt": f"如果团队反对引入 {secondary}，你如何论证或妥协？",
            "keywords": [secondary.lower(), "选型", "权衡", "成本"],
        },
        {
            "index": 3,
            "track": "project",
            "q": f"请用 STAR 讲一次「{project}」中你负责最关键的技术决策。",
            "followup_prompt": "如果重做一次，你会改哪一步？为什么？",
            "keywords": ["因为", "结果", "指标", "优化", "负责"],
        },
        {
            "index": 4,
            "track": "behavior",
            "q": "描述一次与产品/同事意见不一致的经历，你如何推动对齐并交付。",
            "followup_prompt": "对方仍坚持原方案时，你的底线与沟通策略是什么？",
            "keywords": ["沟通", "对齐", "妥协", "推进", "复盘"],
        },
        {
            "index": 5,
            "track": "behavior",
            "q": f"如果入职后前 30 天要在 {role} 方向做出可见产出，你的计划是什么？",
            "followup_prompt": "前两周如果信息不足，你优先找谁、问什么？",
            "keywords": ["计划", "优先级", "风险", "沟通", "产出"],
        },
    ]
    if difficulty == "easy":
        return plan[:3]
    if difficulty == "hard":
        return plan
    return plan[:4]


def score_answer(
    answer: str,
    keywords: list[str] | None = None,
    *,
    question: str | None = None,
) -> dict[str, Any]:
    from offerpilot.services.llm import llm_ready, safe_chat_json

    text = (answer or "").strip()
    if llm_ready() and text:
        data = safe_chat_json(
            system=(
                "你是面试官。按四维打分 1-5：accuracy/structure/depth/expression，并给一句中文 advice。"
                "输出 JSON：{\"scores\":{\"accuracy\":n,\"structure\":n,\"depth\":n,\"expression\":n},\"advice\":str}"
            ),
            user=f"题目：{question or ''}\n关键词：{keywords or []}\n回答：{text[:3000]}",
        )
        if isinstance(data, dict) and isinstance(data.get("scores"), dict):
            scores = data["scores"]
            try:
                out_scores = {
                    "accuracy": int(scores.get("accuracy", 3)),
                    "structure": int(scores.get("structure", 3)),
                    "depth": int(scores.get("depth", 3)),
                    "expression": int(scores.get("expression", 3)),
                }
                for k, v in list(out_scores.items()):
                    out_scores[k] = max(1, min(5, v))
                avg = sum(out_scores.values()) / 4
                return {
                    "scores": out_scores,
                    "avg": round(avg, 2),
                    "advice": str(data.get("advice") or "继续用 STAR 补充量化结果"),
                    "degraded": False,
                    "degraded_reason": None,
                }
            except (TypeError, ValueError):
                pass

    length = len(text)
    kw = keywords or []
    hit = sum(1 for k in kw if k and k.lower() in text.lower())
    star_hit = sum(1 for h in STAR_HINTS if h.lower() in text.lower())

    accuracy = 1
    if length >= 40:
        accuracy = 2
    if length >= 80 and hit >= 1:
        accuracy = 3
    if length >= 120 and hit >= 2:
        accuracy = 4
    if length >= 180 and hit >= 3:
        accuracy = 5

    structure = 2
    if star_hit >= 2 or re.search(r"首先|其次|最后|第一|第二", text):
        structure = 4
    if star_hit >= 3 and length >= 100:
        structure = 5
    if length < 30:
        structure = 1

    depth = 2
    if re.search(r"原因|原理|权衡|对比|指标|延迟|吞吐|复盘", text):
        depth = 3
    if re.search(r"瓶颈|故障|回滚|灰度|监控|SLO|取舍", text) and length >= 100:
        depth = 4
    if length >= 200 and hit >= 2:
        depth = min(5, depth + 1)
    if length < 40:
        depth = 1

    expression = 3 if length >= 60 else 2
    if length < 20:
        expression = 1
    if length >= 120 and not re.search(r"(.)\1{6,}", text):
        expression = 4
    if length >= 180:
        expression = 5

    scores = {
        "accuracy": accuracy,
        "structure": structure,
        "depth": depth,
        "expression": expression,
    }
    avg = sum(scores.values()) / 4
    advice_parts = []
    if accuracy <= 2:
        advice_parts.append("补充与题目关键词直接相关的技术点或事实依据")
    if structure <= 2:
        advice_parts.append("用 STAR 或「背景→行动→结果」组织答案")
    if depth <= 2:
        advice_parts.append("增加原理、权衡或量化结果，避免只复述概念")
    if expression <= 2:
        advice_parts.append("把答案写完整一些，避免过短")
    if not advice_parts:
        advice_parts.append("保持结构，可再补一个可量化结果或踩坑案例")

    return {
        "scores": scores,
        "avg": round(avg, 2),
        "advice": "；".join(advice_parts),
        "degraded": True,
        "degraded_reason": "规则评分（未配置 DeepSeek）",
    }


def summarize_rounds(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rounds if r.get("scores")]
    if not scored:
        return {
            "overall": 0,
            "by_dimension": {},
            "weak_tracks": [],
            "highlights": ["尚未完成有效作答"],
            "actions": ["完成至少 3 题后再查看复盘"],
        }
    dims = ["accuracy", "structure", "depth", "expression"]
    by_dim = {
        d: round(sum(r["scores"].get(d, 0) for r in scored) / len(scored), 2) for d in dims
    }
    overall = round(sum(by_dim.values()) / 4, 2)
    track_avgs: dict[str, list[float]] = {}
    for r in scored:
        av = sum(r["scores"].values()) / 4
        track_avgs.setdefault(r.get("track") or "other", []).append(av)
    weak = sorted(
        ((t, sum(vs) / len(vs)) for t, vs in track_avgs.items()),
        key=lambda x: x[1],
    )
    weak_tracks = [t for t, _ in weak[:2]]
    highlights = []
    for r in scored:
        if sum(r["scores"].values()) / 4 >= 4:
            highlights.append(f"第{r.get('index')}题表现较好（{r.get('track')}）")
    if not highlights:
        highlights.append("本轮整体偏保守，建议针对弱项专项练题")
    actions = [
        f"优先强化：{', '.join(weak_tracks) or '综合表达'}",
        "把项目题答案写成可量化的 STAR 卡片",
        "对照 JD 技术栈补 1–2 个深挖案例",
    ]
    return {
        "overall": overall,
        "by_dimension": by_dim,
        "weak_tracks": weak_tracks,
        "highlights": highlights[:3],
        "actions": actions,
        "answered": len(scored),
        "total": len(rounds),
    }


def apply_answer(
    rounds: list[dict[str, Any]],
    answer: str,
    *,
    awaiting_followup: bool,
    current_index: int,
) -> dict[str, Any]:
    """Advance interview state. Returns updated fields."""
    if current_index < 0 or current_index >= len(rounds):
        return {"error": "无当前题目"}
    cur = dict(rounds[current_index])
    text = (answer or "").strip()
    if not text:
        return {"error": "答案不能为空"}

    if awaiting_followup:
        cur["followup_a"] = text
        scored = score_answer(
            (cur.get("a") or "") + "\n" + text,
            cur.get("keywords") or [],
            question=cur.get("q"),
        )
        cur["scores"] = scored["scores"]
        cur["advice"] = scored["advice"]
        rounds[current_index] = cur
        next_index = current_index + 1
        done_questions = next_index >= len(rounds)
        next_q = None if done_questions else rounds[next_index].get("q")
        cur["degraded"] = bool(scored.get("degraded"))
        if scored.get("degraded_reason"):
            cur["degraded_reason"] = scored.get("degraded_reason")
        return {
            "rounds": rounds,
            "current_index": next_index if not done_questions else current_index,
            "awaiting_followup": False,
            "phase": "finished_questions" if done_questions else "question",
            "question": next_q,
            "followup": None,
            "last_scores": scored["scores"],
            "last_advice": scored["advice"],
            "degraded": bool(scored.get("degraded")),
            "degraded_reason": scored.get("degraded_reason"),
        }

    cur["a"] = text
    followup = cur.get("followup_prompt")
    # trigger followup when answer is thin
    need_fu = bool(followup) and (
        len(text) < 80
        or score_answer(text, cur.get("keywords"), question=cur.get("q")).get("avg", 0) < 3.2
    )
    if need_fu:
        cur["followup"] = followup
        rounds[current_index] = cur
        return {
            "rounds": rounds,
            "current_index": current_index,
            "awaiting_followup": True,
            "phase": "followup",
            "question": cur.get("q"),
            "followup": followup,
            "last_scores": None,
            "last_advice": "请再补充一层追问后再评分",
            "degraded": False,
        }

    scored = score_answer(text, cur.get("keywords") or [], question=cur.get("q"))
    cur["scores"] = scored["scores"]
    cur["advice"] = scored["advice"]
    cur["degraded"] = bool(scored.get("degraded"))
    if scored.get("degraded_reason"):
        cur["degraded_reason"] = scored.get("degraded_reason")
    rounds[current_index] = cur
    next_index = current_index + 1
    done_questions = next_index >= len(rounds)
    next_q = None if done_questions else rounds[next_index].get("q")
    return {
        "rounds": rounds,
        "current_index": next_index if not done_questions else current_index,
        "awaiting_followup": False,
        "phase": "finished_questions" if done_questions else "question",
        "question": next_q,
        "followup": None,
        "last_scores": scored["scores"],
        "last_advice": scored["advice"],
        "degraded": bool(scored.get("degraded")),
        "degraded_reason": scored.get("degraded_reason"),
    }
