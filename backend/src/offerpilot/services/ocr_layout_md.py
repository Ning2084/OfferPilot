"""Rule-based layout → Markdown from OCR word boxes (winocr) or plain lines.

Goal: improve section/field accuracy for resume structuring without a heavy doc model.
Time cost: typically milliseconds per page after OCR (no extra model call).
"""

from __future__ import annotations

import re
from typing import Any

# Resume section titles → markdown ## headings
_SECTION_PAT = re.compile(
    r"^(?:"
    r"基本信息|个人概况|个人信息|自我评价|个人总结|"
    r"求职意向|应聘岗位|目标岗位|"
    r"教育经历|教育背景|学历教育|"
    r"工作经历|工作经验|职业经历|任职经历|"
    r"实习经历|实习经验|"
    r"项目经历|项目经验|主要项目|"
    r"专业技能|技能清单|技术栈|掌握技能|"
    r"获奖情况|荣誉奖项|奖项荣誉|校园荣誉|"
    r"校园经历|社团经历|科研经历|论文|"
    r"Education|Experience|Projects?|Skills?|Awards?|Internship|Summary|Profile"
    r")\s*$",
    re.I,
)
_BULLET_LEAD = re.compile(r"^[\-•●○◆◇▪▫·‧∙．.\d]+[\.、\)］\]]\s*")
_MD_HEADING = re.compile(r"^#{1,3}\s+")


def _word_box(w: dict[str, Any]) -> tuple[str, float, float, float, float] | None:
    txt = str(w.get("text") or "").strip()
    if not txt:
        return None
    br = w.get("bounding_rect") or w
    try:
        x = float(br.get("x", w.get("x0", 0)) or 0)
        y = float(br.get("y", w.get("top", 0)) or 0)
        ww = float(br.get("width", (w.get("x1", 0) - x) if w.get("x1") is not None else 0) or 0)
        hh = float(br.get("height", (w.get("bottom", 0) - y) if w.get("bottom") is not None else 0) or 0)
    except Exception:  # noqa: BLE001
        return None
    if ww <= 0 and hh <= 0 and "x0" in w:
        try:
            x = float(w["x0"])
            y = float(w["top"])
            ww = float(w["x1"]) - x
            hh = float(w["bottom"]) - y
        except Exception:  # noqa: BLE001
            return None
    return txt, x, y, max(ww, 1.0), max(hh, 1.0)


def extract_words_from_winocr_payload(payload: Any) -> list[dict[str, float | str]]:
    """Flatten winocr recognize_pil_sync result into word dicts with boxes."""
    words: list[dict[str, float | str]] = []
    if not isinstance(payload, dict):
        return words
    for line in payload.get("lines") or []:
        if not isinstance(line, dict):
            continue
        for w in line.get("words") or []:
            if not isinstance(w, dict):
                continue
            parsed = _word_box(w)
            if not parsed:
                continue
            txt, x, y, ww, hh = parsed
            words.append(
                {
                    "text": txt,
                    "x0": x,
                    "top": y,
                    "x1": x + ww,
                    "bottom": y + hh,
                    "h": hh,
                }
            )
    return words


def cluster_words_to_rows(
    words: list[dict[str, float | str]],
) -> list[list[dict[str, float | str]]]:
    """Re-cluster OCR words into visual rows by Y (winocr lines are often column-wise)."""
    if not words:
        return []
    heights = sorted(float(w["h"]) for w in words if float(w.get("h") or 0) > 0)
    med_h = heights[len(heights) // 2] if heights else 12.0
    tol = max(med_h * 0.55, 4.0)

    ordered = sorted(words, key=lambda w: (float(w["top"]), float(w["x0"])))
    rows: list[list[dict[str, float | str]]] = []
    cur: list[dict[str, float | str]] = []
    cur_y: float | None = None
    for w in ordered:
        y = float(w["top"])
        if cur_y is None or abs(y - cur_y) <= tol:
            cur.append(w)
            cur_y = y if cur_y is None else (cur_y * 0.7 + y * 0.3)
        else:
            rows.append(cur)
            cur = [w]
            cur_y = y
    if cur:
        rows.append(cur)

    for row in rows:
        row.sort(key=lambda w: float(w["x0"]))
    rows.sort(key=lambda row: sum(float(w["top"]) for w in row) / max(len(row), 1))
    return rows


def _join_row_text(row: list[dict[str, float | str]]) -> str:
    if not row:
        return ""
    parts: list[str] = []
    last_end: float | None = None
    # median char width proxy
    widths = [max(float(w["x1"]) - float(w["x0"]), 1.0) for w in row]
    med_w = sorted(widths)[len(widths) // 2] if widths else 10.0
    gap_space = med_w * 0.35
    gap_wide = med_w * 1.8
    for w in row:
        x0 = float(w["x0"])
        if last_end is not None:
            gap = x0 - last_end
            if gap > gap_wide:
                parts.append("  ")
            elif gap > gap_space:
                parts.append(" ")
        parts.append(str(w["text"]))
        last_end = float(w["x1"])
    # Collapse OCR spaces between CJK
    text = "".join(parts)
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", text)
    return text.strip()


def _row_metrics(row: list[dict[str, float | str]]) -> tuple[float, float, float]:
    """avg height, x0 min, x1 max."""
    hs = [float(w["h"]) for w in row]
    avg_h = sum(hs) / max(len(hs), 1)
    x0 = min(float(w["x0"]) for w in row)
    x1 = max(float(w["x1"]) for w in row)
    return avg_h, x0, x1


def rows_to_markdown(
    rows: list[list[dict[str, float | str]]],
    *,
    page_width: float | None = None,
) -> str:
    """Convert visual rows to resume-oriented Markdown."""
    if not rows:
        return ""

    heights = [_row_metrics(r)[0] for r in rows]
    med_h = sorted(heights)[len(heights) // 2] if heights else 12.0
    # left margin reference
    lefts = [_row_metrics(r)[1] for r in rows]
    med_left = sorted(lefts)[len(lefts) // 2] if lefts else 0.0
    indent_tol = max(med_h * 1.2, 18.0)

    md_lines: list[str] = []
    saw_title = False
    prev_blank = False

    for idx, row in enumerate(rows):
        text = _join_row_text(row)
        if not text:
            continue
        avg_h, x0, _x1 = _row_metrics(row)
        compact = text.strip()

        # Section heading
        if len(compact) <= 20 and _SECTION_PAT.match(compact):
            if md_lines and md_lines[-1] != "":
                md_lines.append("")
            md_lines.append(f"## {compact}")
            md_lines.append("")
            prev_blank = True
            continue

        # Document title / name: first short prominent line
        if (
            not saw_title
            and idx < 4
            and 1 < len(compact) <= 16
            and avg_h >= med_h * 1.15
            and not re.search(r"电话|手机|邮箱|@|http|简历", compact, re.I)
        ):
            md_lines.append(f"# {compact}")
            md_lines.append("")
            saw_title = True
            prev_blank = True
            continue

        if not saw_title and idx == 0 and 1 < len(compact) <= 24:
            # fallback title without size cue
            if not re.search(r"电话|手机|邮箱|教育|经历|项目|技能", compact, re.I):
                md_lines.append(f"# {compact}")
                md_lines.append("")
                saw_title = True
                prev_blank = True
                continue

        # Bullets: explicit markers or indented body lines
        bullet = False
        body = compact
        if _BULLET_LEAD.match(compact):
            body = _BULLET_LEAD.sub("", compact).strip() or compact
            bullet = True
        elif x0 > med_left + indent_tol and len(compact) >= 8:
            bullet = True
            body = compact

        if bullet:
            md_lines.append(f"- {body}")
            prev_blank = False
            continue

        # Paragraph / contact lines
        if not prev_blank and md_lines and md_lines[-1].startswith("##"):
            pass
        md_lines.append(compact)
        prev_blank = False

    # Trim trailing blanks
    while md_lines and md_lines[-1] == "":
        md_lines.pop()
    _ = page_width  # reserved for dual-column heuristics
    return "\n".join(md_lines).strip()


def winocr_payload_to_markdown(payload: Any, *, page_width: float | None = None) -> str:
    words = extract_words_from_winocr_payload(payload)
    if not words:
        # Fallback: native lines order
        lines = []
        if isinstance(payload, dict):
            for line in payload.get("lines") or []:
                if isinstance(line, dict):
                    t = str(line.get("text") or "").strip()
                    if t:
                        lines.append(t)
        return plain_lines_to_markdown(lines)
    rows = cluster_words_to_rows(words)
    return rows_to_markdown(rows, page_width=page_width)


def plain_lines_to_markdown(lines: list[str] | str) -> str:
    """Heuristic MD when only plain text exists (PDF text-layer fallback)."""
    if isinstance(lines, str):
        raw_lines = lines.splitlines()
    else:
        raw_lines = list(lines)
    md: list[str] = []
    saw_title = False
    for i, line in enumerate(raw_lines):
        s = line.strip()
        if not s:
            if md and md[-1] != "":
                md.append("")
            continue
        if _MD_HEADING.match(s):
            md.append(s)
            continue
        if len(s) <= 20 and _SECTION_PAT.match(s):
            if md and md[-1] != "":
                md.append("")
            md.append(f"## {s}")
            md.append("")
            continue
        if not saw_title and i < 5 and 1 < len(s) <= 16:
            if not re.search(r"电话|手机|邮箱|教育|经历|项目|技能|简历", s, re.I):
                md.append(f"# {s}")
                md.append("")
                saw_title = True
                continue
        if _BULLET_LEAD.match(s):
            md.append(f"- {_BULLET_LEAD.sub('', s).strip() or s}")
            continue
        md.append(s)
    while md and md[-1] == "":
        md.pop()
    return "\n".join(md).strip()
