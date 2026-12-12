from __future__ import annotations

import re
from typing import Any


TECH_PATTERNS = [
    "python",
    "java",
    "golang",
    "go",
    "typescript",
    "javascript",
    "react",
    "vue",
    "fastapi",
    "django",
    "flask",
    "spring",
    "redis",
    "mysql",
    "postgres",
    "postgresql",
    "kafka",
    "docker",
    "kubernetes",
    "k8s",
    "langgraph",
    "langchain",
    "pytorch",
    "tensorflow",
    "spark",
    "flink",
    "elasticsearch",
    "nginx",
    "linux",
    "git",
    "ci/cd",
    "aws",
    "gcp",
    "azure",
]

IMPLICIT_MAP = [
    (r"抗压|压力大|承压", "可能需要较强抗压能力"),
    (r"加班|弹性工作|on[- ]?call", "可能存在加班或 on-call"),
    (r"沟通|协作|跨部门", "强调沟通与协作"),
    (r"主人翁|自驱|ownership", "强调自驱与 ownership"),
]


def _split_sections(text: str) -> dict[str, str]:
    headers = {
        "duty": r"职责|工作内容|responsibilities",
        "must": r"任职要求|岗位要求|要求|qualifications|requirements",
        "plus": r"加分|优先|nice to have|plus",
    }
    current = "general"
    buckets: dict[str, list[str]] = {"general": [], "duty": [], "must": [], "plus": []}
    for line in text.splitlines():
        hit = None
        for key, pat in headers.items():
            if re.search(pat, line, re.I) and len(line.strip()) < 40:
                hit = key
                break
        if hit:
            current = hit
            continue
        buckets[current].append(line)
    return {k: "\n".join(v).strip() for k, v in buckets.items()}


def _bullets(block: str) -> list[str]:
    out: list[str] = []
    for line in block.splitlines():
        s = line.strip().lstrip("-•*·\t 1234567890.、)")
        if len(s) >= 4:
            out.append(s)
    return out[:40]


def _extract_stack(text: str) -> list[str]:
    low = text.lower()
    found = []
    for t in TECH_PATTERNS:
        if t in low:
            label = "PostgreSQL" if t in {"postgres", "postgresql"} else t
            if label == "k8s":
                label = "Kubernetes"
            elif label == "go":
                label = "Golang"
            found.append(label if label[0].isupper() or label in {"CI/CD"} else label.title() if label.islower() else label)
    # normalize
    norm = []
    for x in found:
        n = x.upper() if x.lower() in {"aws", "gcp"} else (x[0].upper() + x[1:] if x else x)
        if n.lower() == "python":
            n = "Python"
        if n.lower() == "fastapi":
            n = "FastAPI"
        if n.lower() == "langgraph":
            n = "LangGraph"
        if n not in norm:
            norm.append(n)
    return norm[:30]


def _extract_years(text: str) -> float | None:
    m = re.search(r"(\d+)\s*[-–~到]?\s*(\d+)?\s*年", text)
    if not m:
        m = re.search(r"(\d+)\+?\s*years?", text, re.I)
        if m:
            return float(m.group(1))
        return None
    if m.group(2):
        return (float(m.group(1)) + float(m.group(2))) / 2.0
    return float(m.group(1))


def analyze_jd(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    warnings: list[str] = []
    low_confidence = len(text) < 100
    if low_confidence:
        warnings.append("JD 文本过短（<100 字），解析置信度偏低")
    warnings.append("使用规则解析（可无 LLM）")

    sections = _split_sections(text)
    must = _bullets(sections.get("must") or "") or _bullets(sections.get("general") or text)[:12]
    plus = _bullets(sections.get("plus") or "")
    stack = _extract_stack(text)
    years = _extract_years(text)
    implicit = []
    for pat, msg in IMPLICIT_MAP:
        if re.search(pat, text, re.I):
            implicit.append(msg)

    # if must empty, derive from stack lines
    if not must and stack:
        must = [f"熟悉 {s}" for s in stack[:8]]

    return {
        "must": must,
        "plus": plus,
        "implicit": implicit,
        "stack": stack,
        "years": years,
        "low_confidence": low_confidence,
        "warnings": warnings,
    }


def _norm_skill(s: str) -> str:
    return re.sub(r"[\s\-_/]+", "", s.lower())


def match_resume_jd(resume: dict[str, Any], jd: dict[str, Any]) -> dict[str, Any]:
    skills = [_norm_skill(x) for x in (resume.get("skills") or []) if x]
    skill_set = set(skills)
    target = []
    for x in (jd.get("stack") or []) + (jd.get("must") or []):
        # extract tech-like tokens from must lines
        if isinstance(x, str) and len(x) < 40:
            target.append(_norm_skill(x))
        for t in TECH_PATTERNS:
            if t in str(x).lower():
                target.append(_norm_skill(t))
    target = list(dict.fromkeys([t for t in target if t]))
    hit = [t for t in target if any(t in s or s in t for s in skill_set)]
    skill_score = (len(hit) / len(target)) if target else 0.5

    jd_years = jd.get("years")
    resume_years = resume.get("years")
    if jd_years is None or resume_years is None:
        years_score = 0.6
    else:
        diff = abs(float(resume_years) - float(jd_years))
        years_score = max(0.0, 1.0 - diff / 5.0)

    blob = " ".join(
        (resume.get("skills") or [])
        + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
        + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
    ).lower()
    must_items = [str(m) for m in (jd.get("must") or [])][:20]
    kw_hit = 0
    for m in must_items:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9\+#\.]{1,20}|[\u4e00-\u9fff]{2,8}", m)
        if any(tok.lower() in blob for tok in tokens[:4]):
            kw_hit += 1
    keyword_score = (kw_hit / len(must_items)) if must_items else 0.5

    score = round(100 * (0.5 * skill_score + 0.2 * years_score + 0.3 * keyword_score))
    gaps: list[dict[str, str]] = []
    for t in target:
        if not any(t in s or s in t for s in skill_set):
            gaps.append(
                {
                    "type": "missing_stack",
                    "item": t,
                    "detail": f"JD 要求相关技能未在简历 skills 中明确覆盖: {t}",
                }
            )
    for m in must_items:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9\+#\.]{1,20}|[\u4e00-\u9fff]{2,8}", m)
        if tokens and not any(tok.lower() in blob for tok in tokens[:4]):
            gaps.append(
                {
                    "type": "missing_must",
                    "item": m[:80],
                    "detail": "任职要求在经历/项目描述中命中较弱",
                }
            )
    # dedupe by item
    seen = set()
    uniq = []
    for g in gaps:
        if g["item"] in seen:
            continue
        seen.add(g["item"])
        uniq.append(g)
    if skill_score < 0.5:
        uniq.insert(
            0,
            {
                "type": "weak_coverage",
                "item": "skill_coverage",
                "detail": f"技能覆盖率偏低（{skill_score:.0%}）",
            },
        )

    return {
        "score": score,
        "breakdown": {
            "skill": round(skill_score, 3),
            "years": round(years_score, 3),
            "keyword": round(keyword_score, 3),
        },
        "gaps": uniq[:30],
    }
