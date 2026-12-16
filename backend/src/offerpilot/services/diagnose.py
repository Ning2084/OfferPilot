from __future__ import annotations

import re
from typing import Any

from offerpilot.config import get_settings
from offerpilot.schemas import Diagnosis, Issue, ResumeJSON

SEV_LABEL = {"high": "高", "medium": "中", "low": "低"}

ISSUE_TYPE_LABEL = {
    "missing_experience": "缺少经历",
    "no_metrics": "缺少量化",
    "star_incomplete": "STAR 不完整",
    "verbose": "描述过长",
    "keyword_gap": "关键词缺口",
}

SECTION_LABEL = {
    "experiences": "经历",
    "internships": "实习",
    "projects": "项目",
    "skills": "技能",
    "education": "教育",
    "educations": "教育",
    "awards": "奖项",
}


def issue_display_fields(issue: dict[str, Any] | Issue) -> dict[str, str]:
    """Normalize issue fields for UI / chat text (aligned with 问题清单)."""
    data = issue.model_dump() if isinstance(issue, Issue) else dict(issue or {})
    sev = str(data.get("severity") or "medium")
    typ = str(data.get("type") or "")
    section = str(data.get("section") or "")
    return {
        "severity": sev,
        "severity_label": SEV_LABEL.get(sev, sev),
        "type": typ,
        "type_label": ISSUE_TYPE_LABEL.get(typ, typ or "问题"),
        "section": section,
        "section_label": SECTION_LABEL.get(section, section),
        "detail": str(data.get("detail") or "").strip(),
    }


def format_diagnosis_answer(issues: list[Any], *, limit: int = 8) -> str:
    """Chat reply text that mirrors the 问题清单 page layout."""
    rows = list(issues or [])[:limit]
    lines = [f"诊断完成，共 {len(issues or [])} 类问题（同类已合并）："]
    if not rows:
        lines.append("未发现明显问题。可在「问题清单」查看详情，或再说「改写简历」。")
        return "\n".join(lines)
    for i, issue in enumerate(rows, 1):
        f = issue_display_fields(issue)
        head = f"{i}. [{f['severity_label']}] {f['type_label']}"
        if f["section_label"]:
            head = f"{head} · {f['section_label']}"
        lines.append(head)
        if f["detail"]:
            lines.append(f"   {f['detail']}")
    lines.append("可在「问题清单」对照修改；需要我改写某几条可以说「改写简历」。")
    return "\n".join(lines)


def _collapse_issues(issues: list[Issue]) -> list[Issue]:
    """Merge same-type noise (e.g. many no_metrics) into one summary issue."""
    buckets: dict[str, list[Issue]] = {}
    order: list[str] = []
    for issue in issues:
        key = f"{issue.type}|{issue.section}"
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(issue)

    collapsed: list[Issue] = []
    for key in order:
        group = buckets[key]
        if len(group) == 1:
            collapsed.append(group[0])
            continue
        typ, section = key.split("|", 1)
        snippets: list[str] = []
        for g in group[:8]:
            # Prefer short bullet excerpt after em-dash / colon
            detail = g.detail or ""
            m = re.search(r"[—\-–:：]\s*(.+)$", detail)
            snip = (m.group(1) if m else detail).strip()
            snip = re.sub(r"^(项目|经历)描述缺少量化结果\s*[—\-]?\s*", "", snip)
            snip = re.sub(r"^经历描述可能缺少:[^—]*[—\-]\s*", "", snip)
            if snip and snip not in snippets:
                snippets.append(snip[:48] + ("…" if len(snip) > 48 else ""))
        severity = group[0].severity
        if any(g.severity == "high" for g in group):
            severity = "high"
        elif any(g.severity == "medium" for g in group):
            severity = "medium"
        label = {
            "no_metrics": "多条描述缺少量化结果",
            "star_incomplete": "多条描述 STAR 不完整",
            "verbose": "多条描述过长",
            "keyword_gap": "多项 JD 关键词未覆盖",
        }.get(typ, f"同类问题 ×{len(group)}")
        lines = "；".join(snippets[:6])
        more = f" 等共 {len(group)} 处" if len(group) > 6 else f"（共 {len(group)} 处）"
        collapsed.append(
            Issue(
                section=section,
                item="aggregated",
                type=typ,
                detail=f"{label}{more}：{lines}" if lines else f"{label}{more}",
                severity=severity,
            )
        )
    return collapsed


def diagnose_resume(
    parsed: ResumeJSON | dict[str, Any],
    jd_text: str | None = None,
    *,
    use_llm: bool = True,
) -> Diagnosis:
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
                        severity="high" if "量化" in ",".join(missing) else "medium",
                    )
                )
            if len(bullet) > 120:
                issues.append(
                    Issue(
                        section="experiences",
                        item=f"{idx}:{b_i}",
                        type="verbose",
                        detail=f"句子过长（{len(bullet)} 字），建议拆分 — {bullet[:40]}",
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
    if not data.experiences and (data.projects or data.skills):
        issues.append(
            Issue(
                section="experiences",
                item="0",
                type="missing_experience",
                detail="经历/实习段落为空；若有实习或项目经历，建议补到经历栏或写清角色与成果",
                severity="high",
            )
        )

    coverage: dict[str, Any] = {}
    if jd_text and len(jd_text) >= 40:
        tokens = [
            t.lower()
            for t in re.findall(r"[A-Za-z][A-Za-z0-9\+\#\.]{1,24}|[\u4e00-\u9fff]{2,12}", jd_text)
        ]
        must = list(dict.fromkeys(tokens))[:30]
        blob = " ".join(data.skills + [b for e in data.experiences for b in e.bullets]).lower()
        hit = [k for k in must if k.lower() in blob]
        miss = [k for k in must if k.lower() not in blob]
        coverage = {
            "must_keywords": must,
            "hit": hit,
            "miss": miss,
            "hit_rate": (len(hit) / len(must)) if must else 0,
        }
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
    issues = _collapse_issues(issues)
    issues.sort(key=lambda i: severity_rank.get(i.severity, 9))

    settings = get_settings()
    if use_llm and settings.llm_enabled:
        from offerpilot.services.llm import safe_chat_json

        payload = {
            "skills": data.skills,
            "experiences": [e.model_dump() for e in data.experiences],
            "projects": [p.model_dump() for p in data.projects],
            "jd_text": (jd_text or "")[:2000],
            "rule_issues": [i.model_dump() for i in issues[:12]],
        }
        enriched = safe_chat_json(
            system=(
                "你是简历诊断顾问。基于结构化简历与规则问题，输出精炼问题清单。"
                "禁止编造事实。同类问题必须合并为一条（例如多条缺量化合并为一条，"
                "detail 里用分号列出需改的短句摘要，不要逐条重复「缺少量化」）。"
                "总条数 ≤ 8。输出 JSON："
                '{"issues":[{"section":str,"item":str,"type":str,"detail":str,'
                '"severity":"high|medium|low"}]}'
            ),
            user=str(payload)[:8000],
            timeout=25.0,
            max_tokens=1200,
        )
        if isinstance(enriched, dict) and isinstance(enriched.get("issues"), list):
            from offerpilot.services.plain_text import to_chat_plain

            llm_issues: list[Issue] = []
            for raw in enriched["issues"][:12]:
                try:
                    issue = Issue.model_validate(raw)
                    issue.detail = to_chat_plain(issue.detail)
                    llm_issues.append(issue)
                except Exception:
                    continue
            if llm_issues:
                issues = _collapse_issues(llm_issues)
                issues.sort(key=lambda i: severity_rank.get(i.severity, 9))
                return Diagnosis(ok=True, issues=issues[:8], coverage=coverage, degraded=False)
            return Diagnosis(
                ok=True,
                issues=issues[:8],
                coverage=coverage,
                degraded=True,
                degraded_reason="DeepSeek 诊断失败，已回退规则结果",
            )

    # use_llm=False：仅规则+去冗余（评测/调试）；产品路径默认 True（规则→合并→LLM）
    if not use_llm:
        return Diagnosis(
            ok=True,
            issues=issues[:8],
            coverage=coverage,
            degraded=True,
            degraded_reason="仅规则诊断（use_llm=False）",
        )
    degraded = not settings.llm_enabled
    return Diagnosis(
        ok=True,
        issues=issues[:8],
        coverage=coverage,
        degraded=degraded,
        degraded_reason="规则诊断（未配置 DeepSeek API Key）" if degraded else None,
    )
