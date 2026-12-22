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
    "transformer",
    "detr",
    "dino",
    "coco",
    "visdrone",
    "yolo",
    "yolov8",
    "opencv",
    "object detection",
    "computer vision",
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


def extract_job_title(raw_text: str, fallback: str = "未命名岗位") -> str:
    """Prefer explicit 岗位/职位 line; else first non-empty line."""
    text = (raw_text or "").strip()
    if not text:
        return fallback
    m = re.search(
        r"(?:岗位名称|职位名称|招聘岗位|岗位|职位|Position|Title)\s*[:：]\s*([^\n]{2,48})",
        text,
        re.I,
    )
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip(" ·|-")[:48] or fallback
    for line in text.splitlines():
        s = line.strip().lstrip("-•*·\t ")
        if 2 <= len(s) <= 48 and not re.match(r"^(任职|岗位要求|要求|职责|加分)", s):
            return s[:48]
    return fallback


def suggest_roles_for_resume(resume: dict[str, Any]) -> list[dict[str, Any]]:
    """Propose 2–3 target roles + requirement text from a parsed resume."""
    from offerpilot.services.llm import llm_ready, safe_chat_json

    skills = resume.get("skills") or []
    name = resume.get("name") or ""
    years = resume.get("years")
    blob = {
        "name": name,
        "skills": skills[:30],
        "years": years,
        "experiences": (resume.get("experiences") or [])[:4],
        "projects": (resume.get("projects") or [])[:3],
        "education": resume.get("education"),
    }

    if llm_ready():
        data = safe_chat_json(
            system=(
                "仅根据本份简历 JSON 推荐 1～2 个目标岗位。"
                "输出 JSON：{\"roles\":[{\"title\":str,\"requirements\":str}]}。"
                "title 形如「后端工程师(Python)」；requirements 只能使用简历中已出现的技能/项目关键词写任职要求，"
                "禁止引入简历未出现的技术、框架、库或业务域；禁止参考其他岗位或历史 JD。"
            ),
            user=str(blob)[:8000],
        )
        if isinstance(data, dict) and isinstance(data.get("roles"), list):
            out: list[dict[str, Any]] = []
            for r in data["roles"][:3]:
                if not isinstance(r, dict):
                    continue
                title = str(r.get("title") or "").strip()[:48]
                req = str(r.get("requirements") or "").strip()
                if title and req:
                    out.append({"title": title, "requirements": req})
            if out:
                return out

    # Rule fallback: one role from top skills
    top = [str(s) for s in skills[:6] if s]
    stack = "、".join(top) if top else "相关技术栈"
    title = f"工程师（{top[0]}）" if top else "通用工程师"
    req = (
        f"岗位：{title}\n任职要求：\n"
        f"1. 熟悉 {stack}\n"
        f"2. 具备相关项目或业务经验"
        + (f"\n3. 工作经验约 {years} 年" if years else "")
    )
    return [{"title": title, "requirements": req}]


def analyze_jd(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    warnings: list[str] = []
    low_confidence = len(text) < 100
    if low_confidence:
        warnings.append("岗位文本过短（<100 字），解析置信度偏低")

    from offerpilot.services.llm import llm_ready, safe_chat_json

    if llm_ready():
        data = safe_chat_json(
            system=(
                "只解析当前这段岗位原文为 JSON："
                '{"must":[str],"plus":[str],"implicit":[str],"stack":[str],"years":number|null}。'
                "stack 只能是具体技术名（Python/FastAPI/PostgreSQL），禁止软技能与 Agent 泛词；"
                "沟通/抗压/协作等放入 implicit；加分项技术只进 plus，不要并入 must/stack；"
                "postgres 与 postgresql 只保留 PostgreSQL；禁止编造原文没有的技术。"
            ),
            user=text[:8000],
        )
        if isinstance(data, dict) and (data.get("must") or data.get("stack")):
            raw = {
                "must": list(data.get("must") or [])[:20],
                "plus": list(data.get("plus") or [])[:12],
                "implicit": list(data.get("implicit") or [])[:8],
                "stack": list(data.get("stack") or [])[:16],
                "years": data.get("years"),
                "low_confidence": low_confidence,
                "warnings": warnings,
                "degraded": False,
            }
            cleaned = _clean_jd_fields(raw)
            return {k: v for k, v in cleaned.items() if not str(k).startswith("_")}

    warnings.append("使用规则解析（未配置或 DeepSeek 调用失败）")

    sections = _split_sections(text)
    must = _bullets(sections.get("must") or "") or _bullets(sections.get("general") or text)[:12]
    plus = _bullets(sections.get("plus") or "")
    # 技术栈只从必备要求段抽取，避免把加分项 LangGraph 等算进必备
    stack = _extract_stack(sections.get("must") or sections.get("general") or text)
    years = _extract_years(text)
    implicit = []
    for pat, msg in IMPLICIT_MAP:
        if re.search(pat, text, re.I):
            implicit.append(msg)

    if not must and stack:
        must = [f"熟悉 {s}" for s in stack[:8]]

    raw = {
        "must": must,
        "plus": plus,
        "implicit": implicit,
        "stack": stack,
        "years": years,
        "low_confidence": low_confidence,
        "warnings": warnings,
    }
    cleaned = _clean_jd_fields(raw)
    return {k: v for k, v in cleaned.items() if not str(k).startswith("_")}


SOFT_SKILL_RE = re.compile(
    r"抗压|压力|沟通|协作|表达|团队合作|责任心|自驱|主人翁|学习能力|逻辑思维|"
    r"承压|加班|沟通协作|软技能|责任心强|积极主动|抗压能力",
    re.I,
)

TECH_ALIAS = {
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "k8s": "kubernetes",
    "kubernetes": "kubernetes",
    "js": "javascript",
    "ts": "typescript",
    "golang": "go",
    "go": "go",
    "fastapi": "fastapi",
    "fast api": "fastapi",
    "pytorch": "pytorch",
    "tf": "tensorflow",
}


def _norm_skill(s: str) -> str:
    raw = re.sub(r"[\s\-_/]+", "", (s or "").lower())
    return TECH_ALIAS.get(raw, raw)


def _is_soft_skill(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    # 纯软技能 / 无技术词的软性表述
    has_tech = any(t in s.lower() for t in TECH_PATTERNS)
    if SOFT_SKILL_RE.search(s) and not has_tech:
        return True
    if re.fullmatch(r".{0,6}(沟通|协作|抗压|承压).{0,12}", s):
        return True
    return False


def _display_tech(canon: str) -> str:
    labels = {
        "postgresql": "PostgreSQL",
        "fastapi": "FastAPI",
        "python": "Python",
        "redis": "Redis",
        "docker": "Docker",
        "linux": "Linux",
        "kubernetes": "Kubernetes",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "langgraph": "LangGraph",
        "langchain": "LangChain",
        "go": "Golang",
    }
    return labels.get(canon, canon[:1].upper() + canon[1:] if canon else canon)


def _extract_tech_tokens(text: str) -> list[str]:
    """Only concrete tech tokens; never whole soft-skill sentences."""
    if _is_soft_skill(text):
        return []
    low = str(text).lower()
    found: list[str] = []
    for t in TECH_PATTERNS:
        if t in low:
            found.append(_norm_skill(t))
    # short bare skill labels
    if isinstance(text, str) and len(text) <= 24 and re.fullmatch(r"[A-Za-z][A-Za-z0-9\+#\.]{1,22}", text.strip()):
        found.append(_norm_skill(text.strip()))
    return list(dict.fromkeys([x for x in found if x and not _is_soft_skill(x)]))


_BLOCKED_STACK_TOKENS = {"agent", "agents", "llm", "ai", "ml"}


def _clean_jd_fields(jd: dict[str, Any]) -> dict[str, Any]:
    """Normalize analyze output: soft skills out of stack/must; 加分项技术不进必备栈."""
    must_raw = [str(x).strip() for x in (jd.get("must") or []) if str(x).strip()]
    plus_raw = [str(x).strip() for x in (jd.get("plus") or []) if str(x).strip()]
    stack_raw = [str(x).strip() for x in (jd.get("stack") or []) if str(x).strip()]
    implicit = [str(x).strip() for x in (jd.get("implicit") or []) if str(x).strip()]

    def _years_only(text: str) -> bool:
        if _extract_tech_tokens(text):
            return False
        return bool(re.search(r"\d+\s*[-–~到]?\s*\d*\s*年|\d+\+?\s*years?", text, re.I))

    must_hard: list[str] = []
    for m in must_raw:
        if _is_soft_skill(m):
            if m not in implicit:
                implicit.append(m[:80])
            continue
        if _years_only(m):
            continue
        must_hard.append(m)

    must_tech: list[str] = []
    for m in must_hard:
        for tok in _extract_tech_tokens(m):
            if tok in _BLOCKED_STACK_TOKENS:
                continue
            if tok not in must_tech:
                must_tech.append(tok)

    plus_tech: set[str] = set()
    for p in plus_raw:
        for tok in _extract_tech_tokens(p):
            plus_tech.add(tok)

    stack_canon: list[str] = []
    for s in stack_raw:
        if _is_soft_skill(s):
            continue
        for tok in _extract_tech_tokens(s) or ([_norm_skill(s)] if len(s) < 24 else []):
            if not tok or tok in _BLOCKED_STACK_TOKENS or _is_soft_skill(tok):
                continue
            # 仅出现在加分项、未出现在必备中的技术，不进入必备 stack
            if tok in plus_tech and tok not in must_tech:
                continue
            if tok not in stack_canon:
                stack_canon.append(tok)

    # 必备技术以 must 为准；若 must 抽到技术则覆盖 stack
    if must_tech:
        stack_canon = list(must_tech)

    stack_display = [_display_tech(t) for t in stack_canon]
    return {
        **jd,
        "must": must_hard[:20],
        "plus": plus_raw[:12],
        "implicit": implicit[:8],
        "stack": stack_display[:16],
        # Persist for gap_graph / tools (underscore keys used to be stripped by analyze_jd)
        "stack_canon": stack_canon[:16],
        "_stack_canon": stack_canon[:16],
    }


def _resume_skill_set(resume: dict[str, Any]) -> set[str]:
    skills = [_norm_skill(x) for x in (resume.get("skills") or []) if x]
    blob = " ".join(
        [str(x) for x in (resume.get("skills") or [])]
        + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
        + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
    ).lower()
    for t in TECH_PATTERNS:
        if t in blob:
            skills.append(_norm_skill(t))
    return set(skills)


def _tech_covered(canon: str, skill_set: set[str], blob: str) -> bool:
    """更严：优先技能集合精确/互含；blob 命中要求整词边界，避免短串误伤。"""
    c = (canon or "").strip().lower()
    if not c:
        return False
    if any(c == s or (len(c) >= 3 and (c in s or s in c)) for s in skill_set):
        return True
    aliases = [c]
    if c == "postgresql":
        aliases += ["postgres", "postgresql"]
    elif c == "javascript":
        aliases += ["javascript", "js"]
    elif c == "typescript":
        aliases += ["typescript", "ts"]
    elif c == "kubernetes":
        aliases += ["kubernetes", "k8s"]
    for a in aliases:
        if len(a) <= 2:
            # 短词必须出现在技能集合，禁止靠长文本偶然包含
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", blob, re.I):
            return True
        if re.search(rf"(?<![\u4e00-\u9fff]){re.escape(a)}(?![\u4e00-\u9fff])", blob):
            return True
    return False


def _retrieve_match_signal(resume: dict[str, Any], jd: dict[str, Any]) -> float:
    """可选：用知识库/JD 片段检索，估计岗位专业对齐度（0~1，缺省中性）。"""
    try:
        from offerpilot.rag.store import resume_chunk_store

        role_bits = []
        for k in ("stack", "must"):
            role_bits.extend(str(x) for x in (jd.get(k) or [])[:6])
        query = " ".join(role_bits)[:180]
        if not query.strip():
            return 0.5
        # 用简历文本当“伪 user”检索岗位知识；无 user 隔离时走全局 knowledge/jd
        hits = resume_chunk_store.retrieve(
            user_id="__match__",
            query=query,
            top_k=3,
            include_jd=True,
            include_knowledge=True,
            doc_types=["jd", "knowledge"],
        )
        if not hits:
            return 0.5
        blob = " ".join(
            [str(x) for x in (resume.get("skills") or [])]
            + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
            + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
        ).lower()
        overlap = 0
        for h in hits:
            t = (h.get("text") or h.get("document") or "").lower()
            tokens = re.findall(r"[a-z][a-z0-9\+#\.]{2,}|[\u4e00-\u9fff]{2,6}", t)
            hit_n = sum(1 for tok in tokens[:30] if tok in blob)
            if hit_n >= 2:
                overlap += 1
        return max(0.2, min(0.85, 0.35 + 0.2 * overlap))
    except Exception:
        return 0.5


def match_resume_jd(
    resume: dict[str, Any],
    jd: dict[str, Any],
    *,
    polish: bool = True,
    retrieve: bool = True,
) -> dict[str, Any]:
    """Score current resume vs this JD only. Soft skills / 加分项不计入技术缺口。

    收紧虚高：空目标不再给中性偏高分；缺口扣分；可选检索信号 + LLM 专业校准。
    polish/retrieve 可关：差距图谱等只消费 gaps 时跳过慢路径。
    """
    cleaned = _clean_jd_fields(jd)
    skill_set = _resume_skill_set(resume)
    blob = " ".join(
        [str(x) for x in (resume.get("skills") or [])]
        + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
        + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
    ).lower()

    # 必备技术栈：仅 stack + must 中的技术词；加分项(plus)不进入 target
    target = list(cleaned.get("_stack_canon") or [])
    if not target:
        for m in cleaned.get("must") or []:
            target.extend(_extract_tech_tokens(str(m)))
        target = list(dict.fromkeys(target))

    hit = [t for t in target if _tech_covered(t, skill_set, blob)]
    # 无明确技术目标 → 低置信偏严，避免虚高
    skill_score = (len(hit) / len(target)) if target else 0.28

    jd_years = cleaned.get("years")
    resume_years = resume.get("years")
    if jd_years is None or resume_years is None:
        years_score = 0.4
    else:
        diff = abs(float(resume_years) - float(jd_years))
        years_score = max(0.0, 1.0 - diff / 4.0)

    must_items = [str(m) for m in (cleaned.get("must") or []) if not _is_soft_skill(str(m))][:20]
    kw_hit = 0
    for m in must_items:
        techs = _extract_tech_tokens(m)
        if techs:
            # 要求覆盖该条 must 中的主要技术（全部命中才算）
            if all(_tech_covered(t, skill_set, blob) for t in techs[:3]):
                kw_hit += 1
            continue
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9\+#\.]{1,20}|[\u4e00-\u9fff]{2,8}", m)
        # 至少 2 个实质 token 命中，单字/单片段不够
        matched = sum(1 for tok in tokens[:6] if tok.lower() in blob)
        if matched >= 2 or (len(tokens) == 1 and tokens[0].lower() in blob and len(tokens[0]) >= 4):
            kw_hit += 1
    keyword_score = (kw_hit / len(must_items)) if must_items else 0.3

    retrieve_score = _retrieve_match_signal(resume, cleaned) if retrieve else 0.5
    # 权重：技能 0.42 + 关键词/必备 0.33 + 年限 0.15 + 检索专业对齐 0.10
    base = 0.42 * skill_score + 0.33 * keyword_score + 0.15 * years_score + 0.10 * retrieve_score
    score = round(100 * base)

    gaps: list[dict[str, str]] = []
    for t in target:
        if _tech_covered(t, skill_set, blob):
            continue
        label = _display_tech(t)
        gaps.append(
            {
                "type": "missing_stack",
                "item": label,
                "detail": f"简历未明确覆盖技术「{label}」，建议在技能栏或项目中补充。",
            }
        )

    for m in must_items:
        techs = _extract_tech_tokens(m)
        if techs:
            if all(_tech_covered(t, skill_set, blob) for t in techs[:3]):
                continue
        else:
            tokens = re.findall(r"[A-Za-z][A-Za-z0-9\+#\.]{1,20}|[\u4e00-\u9fff]{2,8}", m)
            matched = sum(1 for tok in tokens[:6] if tok.lower() in blob)
            if matched >= 2 or (len(tokens) == 1 and tokens and tokens[0].lower() in blob and len(tokens[0]) >= 4):
                continue
        if techs and all(_display_tech(t) in {g["item"] for g in gaps} for t in techs):
            continue
        gaps.append(
            {
                "type": "missing_must",
                "item": m[:80],
                "detail": "该任职要求在经历/项目描述中证据不足，建议补充可验证项目细节。",
            }
        )

    seen: set[str] = set()
    uniq: list[dict[str, str]] = []
    for g in gaps:
        key = _norm_skill(g["item"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(g)

    # 缺口惩罚：每条 stack/must 缺口扣分，抑制虚高
    miss_stack = sum(1 for g in uniq if g.get("type") == "missing_stack")
    miss_must = sum(1 for g in uniq if g.get("type") == "missing_must")
    penalty = min(35, miss_stack * 4 + miss_must * 5)
    score = max(0, min(100, score - penalty))

    if target and skill_score < 0.55:
        uniq.insert(
            0,
            {
                "type": "weak_coverage",
                "item": "skill_coverage",
                "detail": f"必备技术覆盖率偏低（{skill_score:.0%}），优先补齐技术栈缺口。",
            },
        )

    # 写回清洗后的字段，便于前端展示
    jd.clear()
    jd.update({k: v for k, v in cleaned.items() if not k.startswith("_")})

    out: dict[str, Any] = {
        "score": score,
        "breakdown": {
            "skill": round(skill_score, 3),
            "years": round(years_score, 3),
            "keyword": round(keyword_score, 3),
            "retrieve": round(retrieve_score, 3),
        },
        "gaps": uniq[:20],
        "provider": "rules+retrieve" if retrieve else "rules",
        "penalty": penalty,
    }

    from offerpilot.services.llm import llm_ready, safe_chat_json

    if polish and llm_ready():
        polished = safe_chat_json(
            system=(
                "你是资深技术招聘评估官。根据简历摘要与 JD、规则初分与缺口，给出更专业的匹配分。"
                "原则：宁严勿松；仅有名词堆砌但无项目证据应明显压分；"
                "校准分一般不高于规则分+5，且若缺口较多应低于规则分。"
                "输出 JSON："
                '{"score":0-100,"gaps":[{"type":str,"item":str,"detail":str}],'
                '"rationale":str}'
            ),
            user=str(
                {
                    "rule_score": score,
                    "breakdown": out["breakdown"],
                    "gaps": uniq[:12],
                    "resume": {
                        "skills": (resume.get("skills") or [])[:16],
                        "years": resume.get("years"),
                        "projects": (resume.get("projects") or [])[:3],
                    },
                    "jd": {
                        "must": cleaned.get("must"),
                        "stack": cleaned.get("stack"),
                        "years": cleaned.get("years"),
                    },
                }
            )[:8000],
        )
        if isinstance(polished, dict):
            try:
                llm_score = int(polished.get("score"))
                # 钳制：最多比规则分高 5，最低可压到规则分-25
                lo = max(0, score - 25)
                hi = min(100, score + 5)
                out["score"] = max(lo, min(hi, llm_score))
                out["provider"] = "rules+retrieve+llm"
                out["llm_rationale"] = str(polished.get("rationale") or "")[:240]
            except (TypeError, ValueError):
                pass
            if isinstance(polished.get("gaps"), list) and polished["gaps"]:
                refined = []
                for g in polished["gaps"][:20]:
                    if not isinstance(g, dict):
                        continue
                    item = str(g.get("item") or "")[:120]
                    if _is_soft_skill(item):
                        continue
                    from offerpilot.services.plain_text import to_chat_plain

                    refined.append(
                        {
                            "type": str(g.get("type") or "gap"),
                            "item": item,
                            "detail": to_chat_plain(str(g.get("detail") or ""))[:240],
                        }
                    )
                if refined:
                    out["gaps"] = refined
    return out
