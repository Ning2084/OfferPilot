from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from offerpilot.config import get_settings
from offerpilot.schemas import Education, Experience, ProjectItem, ResumeJSON

logger = logging.getLogger(__name__)

_OCR_WORKER = Path(__file__).resolve().parent / "ocr_worker_main.py"


def _ocr_extra_installed() -> bool:
    """True if optional Windows winocr is importable."""
    try:
        import importlib.util

        return sys.platform == "win32" and importlib.util.find_spec("winocr") is not None
    except Exception:  # noqa: BLE001
        return False


def _pdf_ocr_text(path: Path) -> tuple[str, str]:
    """Default PDF path: render pages → winocr (Windows). Returns (text, source_tag)."""
    settings = get_settings()
    if not getattr(settings, "resume_ocr_enabled", True):
        logger.info("resume OCR disabled")
        return "", "ocr_disabled"
    if not _ocr_extra_installed():
        logger.info("resume OCR unavailable (need Windows winocr)")
        return "", "ocr_unavailable"

    scale = float(getattr(settings, "resume_ocr_dpi_scale", 1.5) or 1.5)
    scale = max(1.0, min(scale, 3.5))
    max_pages = int(getattr(settings, "resume_ocr_max_pages", 6) or 6)
    max_pages = max(1, min(max_pages, 30))
    req = {"path": str(path.resolve()), "scale": scale, "max_pages": max_pages}
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    try:
        proc = subprocess.run(
            [sys.executable, str(_OCR_WORKER)],
            input=json.dumps(req, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            timeout=90.0,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.warning("resume OCR timeout")
        return "", "ocr_timeout"
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR subprocess failed to start: %s", exc)
        return "", "ocr_start_failed"

    if proc.returncode != 0 and not (proc.stdout or b"").strip():
        err = (proc.stderr or b"").decode("utf-8", errors="replace")[:300]
        logger.warning("OCR subprocess exit %s: %s", proc.returncode, err)
        return "", "ocr_exit_error"

    try:
        payload = json.loads((proc.stdout or b"{}").decode("utf-8"))
    except Exception:  # noqa: BLE001
        logger.warning("OCR subprocess returned non-JSON")
        return "", "ocr_bad_json"

    if not payload.get("ok"):
        logger.warning("OCR failed: %s", payload.get("error") or "unknown")
        return "", "ocr_failed"

    text = str(payload.get("text") or "").strip()
    engine = str(payload.get("engine") or "winocr")
    fmt = str(payload.get("format") or "text")
    logger.info(
        "resume OCR ok engine=%s format=%s chars=%d scale=%g max_pages=%d truncated=%s",
        engine,
        fmt,
        len(text),
        scale,
        max_pages,
        bool(payload.get("truncated_pages")),
    )
    return text, f"ocr:{engine}:{fmt}"


def _pdf_text_layer(path: Path) -> tuple[str, str]:
    """Fallback: PyMuPDF text layer → heuristic Markdown (no word boxes)."""
    import fitz

    from offerpilot.services.ocr_layout_md import plain_lines_to_markdown

    doc = fitz.open(path)
    try:
        parts = [page.get_text() for page in doc]
    finally:
        doc.close()
    plain = "\n".join(parts).strip()
    text = plain_lines_to_markdown(plain) if plain else ""
    logger.info("resume PDF text-layer→md chars=%d", len(text))
    return text, "pdf_text_layer_md"


def extract_text(path: Path) -> tuple[str, list[str]]:
    """Extract plain text from PDF only. Default OCR; text-layer fallback. No UI source tags."""
    suffix = path.suffix.lower()
    settings = get_settings()
    min_chars = int(getattr(settings, "resume_ocr_min_chars", 40) or 40)
    min_chars = max(10, min(min_chars, 200))

    if suffix != ".pdf":
        raise ValueError("格式错误：仅支持 PDF 文件")

    try:
        # PDF 统一默认 OCR；失败/过薄再 PyMuPDF 文本层（不把来源写进 parse_warnings）
        ocr_text, ocr_tag = _pdf_ocr_text(path)
        if len(ocr_text.strip()) >= min_chars:
            logger.info("resume extract source=%s", ocr_tag)
            return ocr_text, []

        layer_text, layer_tag = _pdf_text_layer(path)
        if len(layer_text.strip()) >= min_chars:
            logger.info("resume extract source=%s (ocr thin/failed)", layer_tag)
            return layer_text, []

        if ocr_text.strip() or layer_text.strip():
            if len(ocr_text.strip()) >= len(layer_text.strip()):
                logger.info("resume extract source=%s (thin)", ocr_tag)
                return ocr_text, []
            logger.info("resume extract source=%s (thin)", layer_tag)
            return layer_text, []
        raise ValueError("PDF 无法抽取文本，请确认文件可读或在 Windows 上安装 winocr（uv sync）")
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001
        try:
            layer_text, layer_tag = _pdf_text_layer(path)
            if layer_text.strip():
                logger.warning("resume extract exception, fallback %s: %s", layer_tag, exc)
                return layer_text, []
        except Exception as inner:  # noqa: BLE001
            raise ValueError(f"PDF 解析失败：{exc}; 兜底亦失败：{inner}") from inner
        raise ValueError(f"PDF 解析失败：{exc}") from exc


def _section_blocks(text: str) -> dict[str, str]:
    headers = {
        "education": r"教育|学历|education",
        "internship": r"实习|intern",
        "experience": r"工作经历|工作经验|employment|experience",
        "project": r"项目|project",
        "awards": r"获奖|荣誉|奖项|award|honor",
        "skills": r"技能|skills|技术栈",
    }
    lines = text.splitlines()
    current = "summary"
    buckets: dict[str, list[str]] = {k: [] for k in ["summary", *headers]}
    for line in lines:
        # Markdown section: ## 教育经历
        bare = re.sub(r"^#{1,3}\s+", "", line).strip()
        hit = None
        probe = bare if bare != line.strip() else line.strip()
        for key, pat in headers.items():
            if re.search(pat, probe, re.I) and len(probe) < 30:
                hit = key
                break
        if hit:
            current = hit
            continue
        if line.strip():
            buckets[current].append(line)
    return {k: "\n".join(v).strip() for k, v in buckets.items()}


def _split_bullets(block: str) -> list[str]:
    bullets: list[str] = []
    for line in block.splitlines():
        raw = line.strip()
        if raw.startswith("#"):
            continue
        s = re.sub(r"^[-*•·]\s+", "", raw).strip()
        s = s.lstrip("-•*·\t ").strip()
        if len(s) >= 8:
            bullets.append(s)
    return bullets[:20]


def _chunks_to_experiences(block: str) -> list[Experience]:
    items: list[Experience] = []
    for chunk in re.split(r"\n{2,}", block or ""):
        bullets = _split_bullets(chunk)
        if not bullets and not chunk.strip():
            continue
        first = chunk.splitlines()[0].strip() if chunk.splitlines() else ""
        if not bullets and len(first) < 4:
            continue
        items.append(
            Experience(
                company=first[:80] or None,
                title=None,
                bullets=bullets[:8] if bullets else ([first] if first else []),
            )
        )
    return items[:8]


def _looks_intern(exp: Experience) -> bool:
    blob = f"{exp.company or ''} {exp.title or ''} {' '.join(exp.bullets[:2])}"
    return bool(re.search(r"实习|intern", blob, re.I))


def _extract_age_gender(text: str) -> tuple[int | None, str | None]:
    age: int | None = None
    gender: str | None = None
    head = text[:1500]
    m_age = re.search(r"(?:年龄|Age)[:：\s]*([1-9]\d?)\s*岁?", head, re.I)
    if not m_age:
        m_age = re.search(r"\b([1-5]\d)\s*岁\b", head)
    if m_age:
        val = int(m_age.group(1))
        if 16 <= val <= 70:
            age = val
    if re.search(r"(?:性别|Gender)[:：\s]*(男|女|男性|女性)", head, re.I):
        g = re.search(r"(?:性别|Gender)[:：\s]*(男|女|男性|女性)", head, re.I)
        if g:
            gender = "男" if "男" in g.group(1) else "女"
    elif re.search(r"(?<![a-zA-Z])男(?![a-zA-Z])", head[:400]) and not re.search(
        r"(?<![a-zA-Z])女(?![a-zA-Z])", head[:400]
    ):
        gender = "男"
    elif re.search(r"(?<![a-zA-Z])女(?![a-zA-Z])", head[:400]) and not re.search(
        r"(?<![a-zA-Z])男(?![a-zA-Z])", head[:400]
    ):
        gender = "女"
    return age, gender


def _extract_contact(text: str) -> tuple[str | None, str | None]:
    head = text[:2500]
    phone: str | None = None
    email: str | None = None
    m_mail = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", head)
    if m_mail:
        email = m_mail.group(0)
    m_phone = re.search(
        r"(?:电话|手机|Mobile|Tel|Phone)[:：\s]*([+＋]?\d[\d\-\s]{8,16}\d)",
        head,
        re.I,
    )
    if m_phone:
        phone = re.sub(r"[\s\-]", "", m_phone.group(1))
    if not phone:
        m_cn = re.search(r"(?<!\d)(1[3-9]\d{9})(?!\d)", head)
        if m_cn:
            phone = m_cn.group(1)
    return phone, email


_NAME_STOP = re.compile(
    r"简历|resume|curriculum|vitae|个人简历|求职|意向|应聘|电话|手机|邮箱|"
    r"email|mail|http|www|教育|经历|项目|技能|自我|评价|简介|profile|"
    r"出生|籍贯|政治|党员|未婚|已婚|现居|户口|工作|实习|荣誉|奖项|校园|社团",
    re.I,
)
# Section-like starts — not a person name even if 2–4 CJK
_NAME_BLOCK = re.compile(
    r"^(?:个人简历|简历|求职意向|基本信息|教育经历|工作经历|实习经历|项目经历|"
    r"专业技能|自我评价|荣誉奖项|校园经历|联系方式)",
)
_CJK_NAME = re.compile(r"^[\u4e00-\u9fff·•]{2,4}$")
_CJK_RUN = re.compile(r"^([\u4e00-\u9fff·•]{2,4})")
_LATIN_NAME = re.compile(r"^[A-Za-z][A-Za-z\-']+(?:\s+[A-Za-z][A-Za-z\-']+){0,3}$")
# High-frequency surnames (single char) for glued titles: 张三软件工程师
_COMMON_SURNAME = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳唐费廉薛"
    "雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹"
    "姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝闵"
    "席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯"
    "管卢莫经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚程邢裴陆荣"
    "翁荀羊於惠甄曲家封芮储靳井段富巫乌焦巴弓牧隗山谷车侯蓬仲伊宫宁仇"
    "甘厉祖武符刘景詹束龙叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺"
    "蒙池乔阴翟谭贡劳逄姬申冉宰郦雍桑桂牛寿通边扈燕冀浦尚农温别庄晏柴"
    "瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广"
    "禄阙东欧殳沃利蔚越夔隆师巩聂晁勾敖融冷訾辛阚那简饶空曾毋沙乜养鞠"
    "须丰巢关蒯相查荆红游竺权逯盖益桓公"
)
_COMPOUND_SURNAME = (
    "欧阳",
    "太史",
    "端木",
    "上官",
    "司马",
    "东方",
    "独孤",
    "南宫",
    "万俟",
    "闻人",
    "夏侯",
    "诸葛",
    "尉迟",
    "公孙",
    "慕容",
    "长孙",
    "宇文",
    "司徒",
    "司空",
    "申屠",
)


def _normalize_resume_head(text: str) -> str:
    """Collapse OCR spaces between CJK and trim BOM for head parsing."""
    t = (text or "").lstrip("\ufeff").strip()
    # OCR often yields "张 三" / "李  四"
    t = re.sub(r"(?<=[\u4e00-\u9fff])[ \t　]+(?=[\u4e00-\u9fff])", "", t)
    return t


def _is_blocked_name_token(cand: str) -> bool:
    if not cand:
        return True
    if _NAME_BLOCK.match(cand) or _NAME_STOP.search(cand):
        return True
    if cand in {"男", "女", "先生", "女士", "同学", "老师"}:
        return True
    return False


_NAME_FALSE_SUFFIX = re.compile(
    r"(?:大学|学院|公司|集团|有限|科技|中心|医院|银行|学校|研究所|实验室|小学|中学)$"
)


def _looks_like_person_name(s: str) -> bool:
    t = _normalize_resume_head(s)
    if not t or len(t) > 24:
        return False
    if _is_blocked_name_token(t):
        return False
    if "男" in t or "女" in t:
        return False
    if re.search(r"\d|@|/|\\|：|:|，|,|。|\.|（|）|\(|\)", t):
        if not re.fullmatch(r"[\u4e00-\u9fff·•]{2,4}", t):
            return False
    if _CJK_NAME.match(t):
        if _NAME_FALSE_SUFFIX.search(t):
            return False
        if any(t.startswith(sur) for sur in _COMPOUND_SURNAME):
            return True
        return t[0] in _COMMON_SURNAME
    if _LATIN_NAME.match(t) and 2 <= len(t) <= 40:
        return True
    return False


def _rest_ok_after_name(rest: str) -> bool:
    """True if text after a candidate name looks like non-name continuation."""
    if not rest:
        return True
    ch0 = rest[0]
    if ch0 in " \t|｜/·•—_，,－-":
        return True
    if ch0 in "男女" or ch0.isdigit() or ch0 in "岁@":
        return True
    if re.match(r"^[A-Za-z]", rest):
        return True
    if rest.startswith(
        (
            "求职",
            "应聘",
            "电话",
            "手机",
            "邮箱",
            "微信",
            "男",
            "女",
            "岁",
            "软件",
            "硬件",
            "后端",
            "前端",
            "算法",
            "开发",
            "工程",
            "实习",
            "本科",
            "硕士",
            "博士",
            "在读",
            "届",
        )
    ):
        return True
    # Glued generic CJK title (张三软件工程师) — allow if not a section header
    if re.match(r"^[\u4e00-\u9fff]", rest) and not _NAME_BLOCK.match(rest):
        return True
    return False


def _cjk_name_from_prefix(s: str) -> str | None:
    """Pull leading Chinese name from a line, including glued titles (张三软件工程师)."""
    s = _normalize_resume_head(s)
    if not s or _NAME_BLOCK.match(s):
        return None

    # Minority names with middle dot
    m_dot = re.match(r"^([\u4e00-\u9fff]{1,3}[·•][\u4e00-\u9fff]{1,3})", s)
    if m_dot and not _is_blocked_name_token(m_dot.group(1)):
        cand = m_dot.group(1)
        if _rest_ok_after_name(s[len(cand) :]):
            return cand

    # Compound surnames: 欧阳锋
    for sur in _COMPOUND_SURNAME:
        if not s.startswith(sur):
            continue
        for given_len in (1, 2):
            n = len(sur) + given_len
            if len(s) < n:
                continue
            cand = s[:n]
            if _is_blocked_name_token(cand) or "男" in cand or "女" in cand:
                continue
            if _rest_ok_after_name(s[n:]):
                return cand

    # Single-char surname: prefer 2-char name then 3-char (avoid 张三软件 as 4-char)
    if s[0] not in _COMMON_SURNAME:
        return None
    for n in (2, 3):
        if len(s) < n:
            continue
        cand = s[:n]
        if not re.fullmatch(r"[\u4e00-\u9fff]+", cand):
            continue
        if _is_blocked_name_token(cand) or "男" in cand or "女" in cand:
            continue
        if _rest_ok_after_name(s[n:]):
            return cand
    return None


def _extract_name(text: str) -> str | None:
    """Name from labeled field, head lines, or leading CJK (no dedicated 姓名 field)."""
    raw = text or ""
    head = _normalize_resume_head(raw[:1200])
    if not head:
        return None

    labeled = re.search(
        r"(?:姓名|名字|Name)[:：\s]*([^\n\r，,；;|]{2,24})",
        head,
        re.I,
    )
    if labeled:
        cand = labeled.group(1).strip()
        cand = re.split(r"[\s|/｜]", cand, maxsplit=1)[0].strip()
        cand = _normalize_resume_head(cand)
        from_prefix = _cjk_name_from_prefix(cand)
        if from_prefix:
            return from_prefix
        if _looks_like_person_name(cand):
            return cand[:20]

    # Scan early lines (OCR/MD may put noise or # title on line 0)
    for line in head.splitlines()[:16]:
        s = re.sub(r"^#{1,3}\s+", "", line).strip()
        if not s or _NAME_BLOCK.match(s):
            continue
        if _looks_like_person_name(s):
            return s[:20]
        cjk = _cjk_name_from_prefix(s)
        if cjk:
            return cjk
        m_en = re.match(
            r"^([A-Za-z][A-Za-z\-']+(?:\s+[A-Za-z][A-Za-z\-']+){0,3})\b",
            s,
        )
        if m_en and not _NAME_STOP.search(m_en.group(1)):
            return m_en.group(1)[:40]

    # Document-start fallback (single blob, no newlines)
    return _cjk_name_from_prefix(head)


def _resolve_name(text: str, llm_name: str | None = None) -> str | None:
    """Prefer document-head extraction; fall back to cleaned LLM name."""
    extracted = _extract_name(text)
    if extracted:
        return extracted
    if not llm_name:
        return None
    cleaned = _normalize_resume_head(str(llm_name))
    if not cleaned:
        return None
    if _looks_like_person_name(cleaned):
        return cleaned[:20]
    return _cjk_name_from_prefix(cleaned)


def rule_parse(text: str, *, user_id: str, version: int, source_file: str) -> ResumeJSON:
    settings = get_settings()
    warnings: list[str] = []
    if not settings.llm_enabled:
        warnings.append("未配置 DeepSeek/API Key，使用规则解析降级")

    blocks = _section_blocks(text)
    name = _resolve_name(text)
    age, gender = _extract_age_gender(text)
    phone, email = _extract_contact(text)

    from offerpilot.services.skills_filter import filter_tech_skills

    skills: list[str] = []
    skill_block = blocks.get("skills", "")
    for part in re.split(r"[,，/|、\s]+", skill_block):
        p = part.strip()
        if 1 < len(p) <= 24:
            skills.append(p)
    skills = filter_tech_skills(list(dict.fromkeys(skills)), limit=40)

    raw_exps = _chunks_to_experiences(blocks.get("experience", ""))
    internships = _chunks_to_experiences(blocks.get("internship", ""))
    experiences: list[Experience] = []
    for e in raw_exps:
        if _looks_intern(e):
            internships.append(e)
        else:
            experiences.append(e)
    # dedupe internships by company+first bullet
    seen: set[str] = set()
    uniq_intern: list[Experience] = []
    for e in internships:
        key = f"{e.company}|{(e.bullets or [''])[0][:40]}"
        if key in seen:
            continue
        seen.add(key)
        uniq_intern.append(e)
    internships = uniq_intern[:8]

    projects: list[ProjectItem] = []
    for chunk in re.split(r"\n{2,}", blocks.get("project", "") or ""):
        bullets = _split_bullets(chunk)
        if not bullets:
            continue
        first = chunk.splitlines()[0].strip() if chunk.splitlines() else ""
        projects.append(ProjectItem(name=first[:80] or None, bullets=bullets[:8]))

    educations: list[Education] = []
    edu_text = blocks.get("education", "")
    if edu_text:
        lines = [ln.strip() for ln in edu_text.splitlines() if ln.strip()]
        school = lines[0] if lines else edu_text[:80]
        degree = None
        major = None
        for ln in lines[1:4]:
            if re.search(r"本科|硕士|博士|学士|研究生|大专", ln):
                degree = ln[:40]
            elif not major:
                major = ln[:40]
        educations.append(Education(school=school or None, degree=degree, major=major))

    awards: list[str] = []
    for line in (blocks.get("awards", "") or "").splitlines():
        s = line.strip().lstrip("-•*·\t ")
        if 3 < len(s) <= 120:
            awards.append(s)
    awards = list(dict.fromkeys(awards))[:12]

    if not experiences and not internships and not projects and not skills:
        warnings.append("结构化字段较少，建议检查简历版式或改用 LLM 解析")

    return ResumeJSON(
        user_id=user_id,
        version=version,
        name=name,
        age=age,
        gender=gender,
        phone=phone,
        email=email,
        educations=educations,
        experiences=experiences,
        internships=internships,
        projects=projects,
        awards=awards,
        skills=skills,
        parse_warnings=warnings,
        source_file=source_file,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def _llm_parse(text: str, *, user_id: str, version: int, source_file: str) -> ResumeJSON | None:
    from offerpilot.services.llm import safe_chat_json

    # Keep upload path under proxy timeout: short LLM budget, then rule fallback
    data = safe_chat_json(
        system=(
            "你是简历解析器。输入可能是 Markdown（# 姓名、## 章节、- 条目）。"
            "按章节标题对齐字段；禁止编造原文没有的公司、项目、数字、奖项、年龄、性别或技能。"
            "name：优先 # 标题或文首人名（无「姓名」字段也必须取）；勿留空。"
            "年龄用整数岁；性别仅填「男」或「女」，原文未写则 null。"
            "phone 填手机号；email 填邮箱；原文没有则 null。"
            "实习经历放入 internships；正式工作放入 experiences。"
            "获奖/荣誉放入 awards（字符串列表）。"
            "输出 JSON："
            '{"name":str|null,"age":int|null,"gender":"男"|"女"|null,'
            '"phone":str|null,"email":str|null,"skills":[str],'
            '"educations":[{"school":str|null,"degree":str|null,"major":str|null}],'
            '"experiences":[{"company":str|null,"title":str|null,"bullets":[str]}],'
            '"internships":[{"company":str|null,"title":str|null,"bullets":[str]}],'
            '"projects":[{"name":str|null,"bullets":[str]}],'
            '"awards":[str]}'
            "skills 仅填工程技术栈（语言/框架/中间件/工具，如 Python、PyTorch、Docker）；"
            "不要填数据集名（COCO、ImageNet、nuScenes）或模型/检测器名（DETR、DINO、YOLO、ResNet）。"
        ),
        user=text[:8000],
        timeout=18.0,
        max_tokens=1400,
    )
    if not isinstance(data, dict):
        return None
    try:

        def _exps(key: str) -> list[Experience]:
            return [
                Experience(
                    company=(e or {}).get("company"),
                    title=(e or {}).get("title"),
                    bullets=list((e or {}).get("bullets") or [])[:12],
                )
                for e in (data.get(key) or [])[:8]
            ]

        experiences = _exps("experiences")
        internships = _exps("internships")
        # if model stuffed interns into experiences, split
        kept: list[Experience] = []
        for e in experiences:
            if _looks_intern(e):
                internships.append(e)
            else:
                kept.append(e)
        experiences = kept

        projects = [
            ProjectItem(
                name=(p or {}).get("name"),
                bullets=list((p or {}).get("bullets") or [])[:12],
            )
            for p in (data.get("projects") or [])[:8]
        ]
        educations = [
            Education(
                school=(e or {}).get("school"),
                degree=(e or {}).get("degree"),
                major=(e or {}).get("major"),
            )
            for e in (data.get("educations") or [])[:4]
        ]
        from offerpilot.services.skills_filter import filter_tech_skills

        skills = filter_tech_skills(
            [str(s) for s in (data.get("skills") or []) if str(s).strip()],
            limit=40,
        )
        awards = [str(a).strip() for a in (data.get("awards") or []) if str(a).strip()][:12]
        age_val = data.get("age")
        age: int | None = None
        if isinstance(age_val, int) and 16 <= age_val <= 70:
            age = age_val
        elif isinstance(age_val, str) and age_val.isdigit():
            n = int(age_val)
            if 16 <= n <= 70:
                age = n
        gender_raw = data.get("gender")
        gender: str | None = None
        if isinstance(gender_raw, str):
            if "男" in gender_raw:
                gender = "男"
            elif "女" in gender_raw:
                gender = "女"
        if age is None or gender is None:
            ra, rg = _extract_age_gender(text)
            age = age if age is not None else ra
            gender = gender if gender is not None else rg
        phone = str(data.get("phone") or "").strip() or None
        email = str(data.get("email") or "").strip() or None
        if not phone or not email:
            rp, re_mail = _extract_contact(text)
            phone = phone or rp
            email = email or re_mail
        name = _resolve_name(text, str(data.get("name") or "").strip() or None)
        return ResumeJSON(
            user_id=user_id,
            version=version,
            name=name,
            age=age,
            gender=gender,
            phone=phone,
            email=email,
            educations=educations,
            experiences=experiences,
            internships=internships,
            projects=projects,
            awards=awards,
            skills=skills,
            parse_warnings=[],
            source_file=source_file,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        return None


def parse_resume_file(
    path: Path, *, user_id: str, version: int
) -> ResumeJSON:
    """Upload parse: PDF OCR→layout MD→LLM structure→rules (text-layer MD fallback)."""
    text, extract_warnings = extract_text(path)
    if not text.strip():
        raise ValueError("无法抽取文本，请上传可读 PDF；扫描件需 Windows winocr（uv sync）")
    llm_parsed = _llm_parse(text, user_id=user_id, version=version, source_file=str(path))
    if llm_parsed:
        # 无「姓名」字段时强制用文首人名回填（不依赖 LLM 是否填 name）
        llm_parsed.name = _resolve_name(text, llm_parsed.name)
        llm_parsed.parse_warnings = [*extract_warnings, *llm_parsed.parse_warnings]
        return llm_parsed
    parsed = rule_parse(text, user_id=user_id, version=version, source_file=str(path))
    parsed.name = _resolve_name(text, parsed.name)
    parsed.parse_warnings = [
        *extract_warnings,
        "LLM 结构化未成功，已降级规则解析",
        *parsed.parse_warnings,
    ]
    return parsed
