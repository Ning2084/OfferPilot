"""岗位出题：仅依据 JD / 岗位检索，附带标准答案；不读简历。"""

from __future__ import annotations

import re
from typing import Any

from offerpilot.services.llm import llm_ready, safe_chat_json


def _jd_skills(jd: dict[str, Any]) -> list[str]:
    skills: list[str] = []
    for key in ("stack", "must", "plus"):
        for item in jd.get(key) or []:
            token = re.split(r"[，,；;：:\s]", str(item))[0].strip()
            if token and token not in skills and len(token) <= 40:
                skills.append(token)
    return skills[:12] or ["岗位核心技能"]


def _retrieve_job_hints(user_id: str, role: str, jd: dict[str, Any]) -> list[str]:
    try:
        from offerpilot.rag.store import resume_chunk_store

        q_parts = [role]
        q_parts.extend(_jd_skills(jd)[:6])
        query = " ".join(str(x) for x in q_parts if x)[:200]
        hits = resume_chunk_store.retrieve(
            user_id,
            query or role,
            top_k=4,
            include_jd=True,
            include_knowledge=True,
            doc_types=["jd", "knowledge"],
        )
        texts: list[str] = []
        for h in hits or []:
            t = (h.get("text") or h.get("document") or "").strip()
            if t:
                texts.append(t[:280])
        return texts[:4]
    except Exception:
        return []


def build_job_only_plan(
    jd: dict[str, Any],
    *,
    difficulty: str = "medium",
    role_hint: str | None = None,
) -> list[dict[str, Any]]:
    skills = _jd_skills(jd)
    role = role_hint or "目标岗位"
    primary = skills[0]
    secondary = skills[1] if len(skills) > 1 else skills[0]
    must = str((jd.get("must") or ["核心任职要求"])[0])[:60]
    depth = {"easy": "请简要说明", "hard": "请深入到原理、边界条件与生产案例"}.get(
        difficulty, "请结合场景说明"
    )
    plan = [
        {
            "index": 1,
            "track": "tech",
            "q": f"针对「{role}」，{depth}你对 {primary} 的理解，以及岗位侧常见风险。",
            "standard_answer": (
                f"建议先给出 {primary} 的定义与适用场景，再点出 2–3 个生产风险"
                f"（稳定性、可观测性、回滚），最后用可验证指标收尾。"
            ),
            "keywords": [primary.lower(), "原理", "风险"],
        },
        {
            "index": 2,
            "track": "tech",
            "q": f"本岗位关注「{must}」。请说明你会如何证明自己具备该项能力。",
            "standard_answer": (
                f"围绕「{must}」给出可证据链：做过什么、关键决策、量化结果、复盘改进；"
                "避免只堆名词。"
            ),
            "keywords": [must[:20], "验证", "能力"],
        },
        {
            "index": 3,
            "track": "project",
            "q": f"如果要用 {secondary} 支撑「{role}」核心交付，你会如何设计方案与里程碑？",
            "standard_answer": (
                f"先对齐目标与约束，再拆里程碑（PoC→灰度→稳态），说明 {secondary} "
                "选型理由、风险与备选。"
            ),
            "keywords": [secondary.lower(), "方案", "里程碑"],
        },
        {
            "index": 4,
            "track": "behavior",
            "q": f"在「{role}」协作中，如何处理需求变更与交付压力？",
            "standard_answer": (
                "先澄清变更影响（范围/工期/质量），同步干系人选项，锁定最小可交付，"
                "并留下书面对齐与复盘。"
            ),
            "keywords": ["协作", "变更", "交付"],
        },
        {
            "index": 5,
            "track": "tech",
            "q": f"围绕 {primary} / {secondary}，说明你会如何排查一次线上异常。",
            "standard_answer": (
                "按「现象→影响面→最近变更→指标/日志/链路→假设验证→止血→根因→防再发」"
                "顺序说明，并点出与岗位栈相关的检查点。"
            ),
            "keywords": [primary.lower(), secondary.lower(), "排查"],
        },
    ]
    if difficulty == "easy":
        return plan[:3]
    if difficulty == "hard":
        return plan
    return plan[:4]


def gen_job_questions(
    jd: dict[str, Any],
    *,
    role_hint: str | None = None,
    difficulty: str = "medium",
    n: int = 4,
    user_id: str | None = None,
) -> dict[str, Any]:
    """检索/生成岗位题目，并附标准答案。"""
    role = role_hint or "目标岗位"
    n = max(1, min(int(n or 4), 8))
    hints = _retrieve_job_hints(user_id, role, jd) if user_id else []
    evidence = ["source:jd"]
    if hints:
        evidence.append("retrieve:jd_knowledge")

    if llm_ready():
        data = safe_chat_json(
            system=(
                "你是资深招聘出题官。只根据岗位 JD 出题并给出标准答案要点，禁止使用简历信息。"
                f"输出 JSON：{{\"questions\":[{{\"index\":1,\"track\":\"tech|project|behavior\","
                f"\"q\":str,\"standard_answer\":str,\"keywords\":[str]}}]}}，共 {n} 题。"
                "standard_answer 为可对照的参考答法（要点清晰，200字内）。"
            ),
            user=str(
                {
                    "role": role,
                    "jd": {
                        "must": jd.get("must"),
                        "plus": jd.get("plus"),
                        "stack": jd.get("stack"),
                        "implicit": jd.get("implicit"),
                        "years": jd.get("years"),
                    },
                    "difficulty": difficulty,
                    "retrieved_hints": hints,
                }
            )[:9000],
        )
        if isinstance(data, dict) and isinstance(data.get("questions"), list) and data["questions"]:
            qs = []
            for i, q in enumerate(data["questions"][:n], 1):
                if not isinstance(q, dict) or not q.get("q"):
                    continue
                qs.append(
                    {
                        "index": i,
                        "track": q.get("track") or "tech",
                        "q": str(q.get("q")),
                        "standard_answer": str(q.get("standard_answer") or "暂无标准答案，请结合岗位 JD 自行完善。"),
                        "keywords": q.get("keywords") or [],
                    }
                )
            if qs:
                return {
                    "questions": qs,
                    "total": len(qs),
                    "degraded": False,
                    "provider": "deepseek",
                    "evidence": evidence + ["llm:job_only"],
                    "role": role,
                }

    plan = build_job_only_plan(jd, difficulty=difficulty, role_hint=role)
    return {
        "questions": [
            {
                "index": q["index"],
                "track": q["track"],
                "q": q["q"],
                "standard_answer": q.get("standard_answer") or "",
                "keywords": q.get("keywords") or [],
            }
            for q in plan[:n]
        ],
        "total": min(len(plan), n),
        "degraded": True,
        "provider": "rules+retrieve" if hints else "rules",
        "evidence": evidence + ["rules:job_only"],
        "role": role,
    }
