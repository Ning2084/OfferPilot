from __future__ import annotations

import re


def to_chat_plain(text: str | None) -> str:
    """Strip Markdown / markup so chat bubbles show clean plain text."""
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")

    # fenced code blocks → keep inner text
    s = re.sub(r"```[\w+-]*\n?(.*?)```", lambda m: m.group(1).strip(), s, flags=re.S)

    # markdown tables → readable lines
    lines_out: list[str] = []
    for line in s.split("\n"):
        raw = line.rstrip()
        if re.match(r"^\s*\|?\s*:?-{3,}", raw.replace("|", " ")):
            continue  # skip |---|---| separator
        if raw.count("|") >= 2 and raw.strip().startswith("|"):
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            cells = [c for c in cells if c and c != "---"]
            if cells:
                lines_out.append("· " + "：".join(cells) if len(cells) == 2 else "· " + " / ".join(cells))
            continue
        if raw.count("|") >= 2:
            cells = [c.strip() for c in raw.split("|") if c.strip()]
            if cells:
                lines_out.append("· " + " / ".join(cells))
            continue
        lines_out.append(raw)
    s = "\n".join(lines_out)

    # headings ## / ### → keep title text
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", s)

    # images ![alt](url) / links [text](url)
    s = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)

    # bold / italic / strike
    s = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", s)
    s = re.sub(r"(?<!_)_(?!_)(.+?)(?<!_)_(?!_)", r"\1", s)
    s = re.sub(r"~~(.+?)~~", r"\1", s)

    # inline code
    s = re.sub(r"`([^`]+)`", r"\1", s)

    # leftover emphasis markers often left by models
    s = s.replace("**", "").replace("__", "")
    s = re.sub(r"(?m)^\s*>\s?", "", s)  # blockquote
    s = re.sub(r"(?m)^\s*[-*+]\s+", "· ", s)  # bullets
    s = re.sub(r"(?m)^\s*\d+[.)、]\s+", lambda m: m.group(0).replace(")", ".").lstrip(), s)

    # horizontal rules
    s = re.sub(r"(?m)^\s*([-*_]\s*){3,}\s*$", "", s)

    # collapse excess blank lines
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()
