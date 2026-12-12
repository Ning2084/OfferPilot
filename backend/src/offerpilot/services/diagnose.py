from __future__ import annotations

import re
from typing import Any

from offerpilot.config import get_settings
from offerpilot.schemas import Diagnosis, Issue, ResumeJSON


def diagnose_resume(parsed: ResumeJSON | dict[str, Any], jd_text: str | None = None) -> Diagnosis:
    data = parsed if isinstance(parsed, ResumeJSON) else ResumeJSON.model_validate(parsed)
    issues: list[Issue] = []

    for idx, exp in enumerate(data.experiences):
        for b_i, bullet in enumerate(exp.bullets):
            missing = []
            if not re.search(r"负责|参与|完成|实现|主导|设计", bullet):
                missing.append("Action")
            if not re.search(r"\d|%|提升|降低|增长|减少", bullet):
                missing.append("Result/量化")
            if missing:
                issues.append(
                    Issue(
                        section="experiences",
                        item=f"{idx}:{b_i}",
                        type="star_incomplete" if "Action" in missing else "no_metrics",
                        detail=f"经历描述可能缺少: {', '.join(missing)} — {bullet[:60]}",
                        severity="high" if "Result" in ",".join(missing) or "量化" in ",".join(missing) else "medium",
                    )
                )
            if len(bullet) > 120:
                issues.append(
                    Issue(
                        section="experiences",
                        item=f"{idx}:{b_i}",
                        type="verbose",
                        detail=f"句子过长（{len(bullet)} 字），建议拆分",
                        severity="low",
                    )
                )

    for idx, proj in enumerate(data.projects):
        for b_i, bullet in enumerate(proj.bullets):
            if not re.search(r"\d|%|提升|降低|QPS|延迟|用户", bullet):
                issues.append(
                    Issue(
                        section="projects",
                        item=f"{idx}:{b_i}",
                        type="no_metrics",
                        detail=f"项目描述缺少量化结果 — {bullet[:60]}",
                        severity="medium",
                    )
                )

    if not data.skills:
        issues.append(
            Issue(
                section="skills",
                item="0",
                type="star_incomplete",
                detail="未识别到技能列表，建议补充关键技术栈",
                severity="high",
            )
        )

    coverage: dict[str, Any] = {}
    if jd_text and len(jd_text) >= 40:
        tokens = [t.lower() for t in re.findall(r"[A-Za-z][A-Za-z0-9\+\#\.]{1,24}|[\u4e00-\u9fff]{2,12}", jd_text)]
        must = list(dict.fromkeys(tokens))[:30]
        blob = " ".join(data.skills + [b for e in data.experiences for b in e.bullets]).lower()
        hit = [k for k in must if k.lower() in blob]
        miss = [k for k in must if k.lower() not in blob]
        coverage = {"must_keywords": must, "hit": hit, "miss": miss, "hit_rate": (len(hit) / len(must)) if must else 0}
        for k in miss[:8]:
            issues.append(
                Issue(
                    section="skills",
                    item=k,
                    type="keyword_gap",
                    detail=f"目标 JD 关键词未覆盖: {k}",
                    severity="medium",
                )
            )

    severity_rank = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: severity_rank.get(i.severity, 9))

    settings = get_settings()
    degraded = not settings.llm_enabled
    return Diagnosis(
        ok=True,
        issues=issues,
        coverage=coverage,
        degraded=degraded,
        degraded_reason="规则诊断（未配置 OPENAI_API_KEY）" if degraded else None,
    )
