from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from offerpilot.config import get_settings
from offerpilot.schemas import Education, Experience, ProjectItem, ResumeJSON


def extract_text(path: Path) -> tuple[str, list[str]]:
    warnings: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import fitz

        doc = fitz.open(path)
        parts = [page.get_text() for page in doc]
        doc.close()
        text = "\n".join(parts).strip()
        if len(text) < 40:
            warnings.append("文本过少，可能为扫描件（本切片未启用 OCR）")
        return text, warnings
    if suffix in {".docx", ".doc"}:
        from docx import Document

        doc = Document(str(path))
        text = "\n".join(p.text for p in doc.paragraphs).strip()
        return text, warnings
    raise ValueError(f"不支持的文件类型: {suffix}")


def _section_blocks(text: str) -> dict[str, str]:
    headers = {
        "education": r"教育|学历|education",
        "experience": r"工作经历|实习|experience|employment",
        "project": r"项目|project",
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


def rule_parse(text: str, *, user_id: str, version: int, source_file: str) -> ResumeJSON:
    settings = get_settings()
    warnings: list[str] = []
    if not settings.llm_enabled:
        warnings.append("未配置 OPENAI_API_KEY，使用规则解析降级")

    blocks = _section_blocks(text)
    name = None
    for line in text.splitlines()[:8]:
        s = line.strip()
        if 1 < len(s) <= 20 and not re.search(r"简历|resume|电话|邮箱|email|@|http", s, re.I):
            name = s
            break

    skills: list[str] = []
    skill_block = blocks.get("skills", "")
    for part in re.split(r"[,，/|、\s]+", skill_block):
        p = part.strip()
        if 1 < len(p) <= 24:
            skills.append(p)
    skills = list(dict.fromkeys(skills))[:40]

    experiences: list[Experience] = []
    exp_text = blocks.get("experience", "")
    for chunk in re.split(r"\n{2,}", exp_text):
        bullets = _split_bullets(chunk)
        if not bullets:
            continue
        first = chunk.splitlines()[0].strip() if chunk.splitlines() else ""
        experiences.append(
            Experience(company=first[:80] or None, title=None, bullets=bullets[:8])
        )

    projects: list[ProjectItem] = []
    proj_text = blocks.get("project", "")
    for chunk in re.split(r"\n{2,}", proj_text):
        bullets = _split_bullets(chunk)
        if not bullets:
            continue
        first = chunk.splitlines()[0].strip() if chunk.splitlines() else ""
        projects.append(ProjectItem(name=first[:80] or None, bullets=bullets[:8]))

    educations: list[Education] = []
    edu_text = blocks.get("education", "")
    if edu_text:
        first_line = edu_text.splitlines()[0].strip() if edu_text.splitlines() else edu_text[:80]
        educations.append(Education(school=first_line or None))

    if not experiences and not projects and not skills:
        warnings.append("结构化字段较少，建议检查简历版式或改用 LLM 解析")

    return ResumeJSON(
        user_id=user_id,
        version=version,
        name=name,
        educations=educations,
        experiences=experiences,
        projects=projects,
        skills=skills,
        parse_warnings=warnings,
        source_file=source_file,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def parse_resume_file(
    path: Path, *, user_id: str, version: int
) -> ResumeJSON:
    text, extract_warnings = extract_text(path)
    if not text.strip():
        raise ValueError("无法抽取文本，请换可复制文本的 PDF/DOCX")
    parsed = rule_parse(text, user_id=user_id, version=version, source_file=str(path))
    parsed.parse_warnings = [*extract_warnings, *parsed.parse_warnings]
    return parsed
