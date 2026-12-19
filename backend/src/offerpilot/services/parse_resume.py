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
    try:
        import importlib.util

        return (
            importlib.util.find_spec("rapidocr_onnxruntime") is not None
            or importlib.util.find_spec("winocr") is not None
        )
    except Exception:  # noqa: BLE001
        return False


def _pdf_ocr_text(path: Path) -> tuple[str, list[str]]:
    """Primary path: render PDF pages → RapidOCR in a subprocess (Windows-safe)."""
    warnings: list[str] = []
    settings = get_settings()
    if not getattr(settings, "resume_ocr_enabled", True):
        return "", ["OCR 已关闭（RESUME_OCR_ENABLED=0）"]
    if not _ocr_extra_installed():
        return "", ["OCR 引擎未安装，请执行：uv sync --extra ocr"]

    scale = float(getattr(settings, "resume_ocr_dpi_scale", 2.0) or 2.0)
    scale = max(1.0, min(scale, 3.5))
    req = {"path": str(path.resolve()), "scale": scale}
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    try:
        proc = subprocess.run(
            [sys.executable, str(_OCR_WORKER)],
            input=json.dumps(req, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            timeout=120.0,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "", ["OCR 超时（120s），已准备降级 PDF 文本层"]
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR subprocess failed to start: %s", exc)
        return "", [f"OCR 子进程启动失败：{exc}"]

    if proc.returncode != 0 and not (proc.stdout or b"").strip():
        err = (proc.stderr or b"").decode("utf-8", errors="replace")[:300]
        return "", [f"OCR 子进程异常退出（code={proc.returncode}）{('：' + err) if err else ''}"]

    try:
        payload = json.loads((proc.stdout or b"{}").decode("utf-8"))
    except Exception:  # noqa: BLE001
        return "", ["OCR 子进程返回非 JSON，已准备降级"]

    if not payload.get("ok"):
        return "", [f"OCR 失败：{payload.get('error') or 'unknown'}"]

    text = str(payload.get("text") or "").strip()
    engine = str(payload.get("engine") or "ocr")
    if text:
        warnings.append(f"文本来源：OCR（{engine} 子进程，scale={scale:g}）")
    else:
        warnings.append("OCR 未识别到有效文字")
    return text, warnings


def _pdf_text_layer(path: Path) -> tuple[str, list[str]]:
    """Fallback: PyMuPDF embedded text layer (non-OCR)."""
    warnings: list[str] = []
    import fitz

    doc = fitz.open(path)
    try:
        parts = [page.get_text() for page in doc]
    finally:
        doc.close()
    text = "\n".join(parts).strip()
    if text:
        warnings.append("文本来源：PDF 文本层")
    if len(text) < 40:
        warnings.append("PDF 文本层过少，可能为扫描件")
    return text, warnings


def _docx_text(path: Path) -> tuple[str, list[str]]:
    from docx import Document

    doc = Document(str(path))
    text = "\n".join(p.text for p in doc.paragraphs).strip()
    warnings = ["文本来源：DOCX 段落抽取"] if text else ["DOCX 无可读段落"]
    return text, warnings


def extract_text(path: Path) -> tuple[str, list[str]]:
    """Extract plain text. PDF: 文本层优先，过薄再 OCR（扫描件）。DOCX: 段落抽取。"""
    warnings: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            layer_text, layer_warn = _pdf_text_layer(path)
            warnings.extend(layer_warn)
            if len(layer_text.strip()) >= 40:
                # 可编辑 PDF：跳过 OCR，结构化预览秒级返回
                return layer_text, warnings

            ocr_text, ocr_warn = _pdf_ocr_text(path)
            warnings.extend(ocr_warn)
            if len(ocr_text.strip()) >= 40:
                return ocr_text, warnings
            if layer_text.strip() or ocr_text.strip():
                # 两者都薄：取较长结果
                if len(ocr_text.strip()) >= len(layer_text.strip()):
                    return ocr_text, warnings
                return layer_text, warnings
            raise ValueError("PDF 无法抽取文本（文本层与 OCR 均失败）")
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001
            try:
                layer_text, layer_warn = _pdf_text_layer(path)
                warnings.append(f"抽取异常，已降级文本层：{exc}")
                warnings.extend(layer_warn)
                if layer_text.strip():
                    return layer_text, warnings
            except Exception as inner:  # noqa: BLE001
                raise ValueError(f"PDF 解析失败：{exc}; 兜底亦失败：{inner}") from inner
            raise ValueError(f"PDF 解析失败：{exc}") from exc
    if suffix in {".docx", ".doc"}:
        try:
            text, doc_warn = _docx_text(path)
            warnings.extend(doc_warn)
            if not text.strip():
                raise ValueError("DOCX 无文本内容")
            return text, warnings
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"DOCX 解析失败：{exc}") from exc
    raise ValueError(f"不支持的文件类型: {suffix}")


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
        hit = None
        for key, pat in headers.items():
            if re.search(pat, line, re.I) and len(line.strip()) < 30:
                hit = key
                break
        if hit:
            current = hit
            continue
        buckets[current].append(line)
    return {k: "\n".join(v).strip() for k, v in buckets.items()}


def _split_bullets(block: str) -> list[str]:
    bullets: list[str] = []
    for line in block.splitlines():
        s = line.strip().lstrip("-•*·\t ")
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


def rule_parse(text: str, *, user_id: str, version: int, source_file: str) -> ResumeJSON:
    settings = get_settings()
    warnings: list[str] = []
    if not settings.llm_enabled:
        warnings.append("未配置 DeepSeek/API Key，使用规则解析降级")

    blocks = _section_blocks(text)
    name = None
    for line in text.splitlines()[:8]:
        s = line.strip()
        if 1 < len(s) <= 20 and not re.search(r"简历|resume|电话|邮箱|email|@|http", s, re.I):
            name = s
            break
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
            "你是简历解析器。从原文提取结构化字段。"
            "禁止编造原文没有的公司、项目、数字、奖项、年龄、性别或技能。"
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
        user=text[:12000],
        timeout=25.0,
        max_tokens=1800,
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
        return ResumeJSON(
            user_id=user_id,
            version=version,
            name=data.get("name"),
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
    """Upload parse pipeline: OCR(text) → LLM structure → rule structure."""
    text, extract_warnings = extract_text(path)
    if not text.strip():
        raise ValueError("无法抽取文本，请换可复制文本的 PDF/DOCX，或安装 OCR：uv sync --extra ocr")
    llm_parsed = _llm_parse(text, user_id=user_id, version=version, source_file=str(path))
    if llm_parsed:
        llm_parsed.parse_warnings = [*extract_warnings, *llm_parsed.parse_warnings]
        return llm_parsed
    parsed = rule_parse(text, user_id=user_id, version=version, source_file=str(path))
    parsed.parse_warnings = [
        *extract_warnings,
        "LLM 结构化未成功，已降级规则解析",
        *parsed.parse_warnings,
    ]
    return parsed
