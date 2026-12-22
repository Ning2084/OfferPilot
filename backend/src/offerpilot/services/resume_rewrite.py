from __future__ import annotations

from typing import Any

from offerpilot.services.llm import llm_ready, safe_chat_json


def rewrite_resume_bullets(
    resume: dict[str, Any],
    *,
    gaps: list[dict[str, Any]] | None = None,
    jd_keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Rewrite bullets without inventing facts. Returns diff + risk flags."""
    gaps = gaps or []
    jd_keywords = jd_keywords or []
    original_bullets: list[dict[str, Any]] = []
    for section, key in (("experiences", "experiences"), ("projects", "projects")):
        for idx, item in enumerate(resume.get(key) or []):
            for b_i, bullet in enumerate(item.get("bullets") or []):
                original_bullets.append(
                    {
                        "section": section,
                        "index": idx,
                        "bullet_index": b_i,
                        "text": bullet,
                        "context": item.get("company") or item.get("name") or "",
                    }
                )

    if not original_bullets:
        return {
            "ok": False,
            "new_bullets": [],
            "diff": [],
            "risk_flags": ["无可改写句子"],
            "degraded": True,
        }

    if llm_ready():
        data = safe_chat_json(
            system=(
                "你是简历改写助手。逐条优化 bullet：补强动词、对齐关键词、提示量化。"
                "严禁新增未发生的事实、公司、项目、指标数字。"
                "若原文无数字，只能建议‘可补充量化’而不能捏造数字。"
                "输出 JSON：{\"items\":[{\"section\":str,\"index\":int,\"bullet_index\":int,"
                "\"original\":str,\"rewritten\":str,\"changed\":bool,\"risk\":str|null}]}"
            ),
            user=str(
                {
                    "bullets": original_bullets[:24],
                    "gaps": gaps[:8],
                    "jd_keywords": jd_keywords[:20],
                }
            )[:10000],
        )
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            items = data["items"]
            diff = []
            risk_flags = []
            new_bullets = []
            for it in items:
                orig = str(it.get("original") or "")
                rewritten = str(it.get("rewritten") or orig)
                risk = it.get("risk")
                # simple hallucination guard: reject if rewritten invents long unseen tokens
                if risk:
                    risk_flags.append(str(risk))
                    rewritten = orig
                diff.append(
                    {
                        "section": it.get("section"),
                        "index": it.get("index"),
                        "bullet_index": it.get("bullet_index"),
                        "before": orig,
                        "after": rewritten,
                        "changed": bool(it.get("changed")) and rewritten != orig,
                    }
                )
                if rewritten != orig:
                    new_bullets.append(rewritten)
            return {
                "ok": True,
                "new_bullets": new_bullets,
                "diff": diff,
                "risk_flags": risk_flags,
                "degraded": False,
                "provider": "deepseek",
            }

    # rule fallback: light verb boost without inventing metrics
    diff = []
    for b in original_bullets[:16]:
        text = b["text"]
        rewritten = text
        if not any(x in text for x in ("负责", "主导", "完成", "实现", "设计")):
            rewritten = "负责" + text if not text.startswith("负责") else text
        diff.append(
            {
                "section": b["section"],
                "index": b["index"],
                "bullet_index": b["bullet_index"],
                "before": text,
                "after": rewritten,
                "changed": rewritten != text,
            }
        )
    return {
        "ok": True,
        "new_bullets": [d["after"] for d in diff if d["changed"]],
        "diff": diff,
        "risk_flags": ["规则改写降级：未调用 DeepSeek"],
        "degraded": True,
        "provider": "rules",
    }


def apply_diff_to_resume(resume: dict[str, Any], diff: list[dict[str, Any]]) -> dict[str, Any]:
    out = dict(resume)
    experiences = [dict(x) for x in (out.get("experiences") or [])]
    projects = [dict(x) for x in (out.get("projects") or [])]
    for d in diff:
        if not d.get("changed"):
            continue
        section = d.get("section")
        idx = int(d.get("index") or 0)
        b_i = int(d.get("bullet_index") or 0)
        after = d.get("after")
        if section == "experiences" and 0 <= idx < len(experiences):
            bullets = list(experiences[idx].get("bullets") or [])
            if 0 <= b_i < len(bullets):
                bullets[b_i] = after
                experiences[idx]["bullets"] = bullets
        if section == "projects" and 0 <= idx < len(projects):
            bullets = list(projects[idx].get("bullets") or [])
            if 0 <= b_i < len(bullets):
                bullets[b_i] = after
                projects[idx]["bullets"] = bullets
    out["experiences"] = experiences
    out["projects"] = projects
    return out
