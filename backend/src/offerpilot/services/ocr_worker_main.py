"""Subprocess OCR worker — winocr + rule layout → Markdown.

PDF pages rendered by PyMuPDF → Windows Media.Ocr → word boxes clustered into
visual rows → resume-oriented Markdown. Used as default extract for PDF upload.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path


def _ocr_payload_winocr(img) -> dict | None:
    from winocr import recognize_pil_sync

    for lang in ("zh-Hans", "zh-Hant", "en"):
        try:
            payload = recognize_pil_sync(img.convert("RGBA"), lang)
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        text = str(payload.get("text") or "").strip()
        lines = payload.get("lines") or []
        if text or lines:
            return payload
    return None


def main() -> int:
    try:
        if sys.platform != "win32":
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": "OCR 仅 Windows winocr；请使用可复制文本的 PDF",
                    },
                    ensure_ascii=False,
                )
            )
            return 1

        try:
            import importlib.util

            if importlib.util.find_spec("winocr") is None:
                raise ImportError("winocr missing")
        except Exception:
            print(
                json.dumps(
                    {"ok": False, "error": "未安装 winocr；请执行：uv sync"},
                    ensure_ascii=False,
                )
            )
            return 1

        # Import layout helper from same package dir when run as script
        worker_dir = Path(__file__).resolve().parent
        if str(worker_dir) not in sys.path:
            sys.path.insert(0, str(worker_dir))
        try:
            from ocr_layout_md import winocr_payload_to_markdown
        except ImportError:
            from offerpilot.services.ocr_layout_md import winocr_payload_to_markdown

        raw = sys.stdin.buffer.read()
        req = json.loads(raw.decode("utf-8"))
        pdf_path = Path(str(req.get("path") or ""))
        scale = float(req.get("scale") or 1.5)
        scale = max(1.0, min(scale, 3.0))
        max_pages = int(req.get("max_pages") or 6)
        max_pages = max(1, min(max_pages, 20))
        if not pdf_path.is_file():
            print(json.dumps({"ok": False, "error": "file_not_found"}, ensure_ascii=False))
            return 1

        import pymupdf
        from PIL import Image

        matrix = pymupdf.Matrix(scale, scale)
        md_parts: list[str] = []
        truncated_pages = False
        doc = pymupdf.open(pdf_path)
        try:
            if doc.page_count > max_pages:
                truncated_pages = True
            for page_index, page in enumerate(doc):
                if page_index >= max_pages:
                    break
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
                payload = _ocr_payload_winocr(img)
                if not payload:
                    continue
                page_md = winocr_payload_to_markdown(payload, page_width=float(img.width))
                if page_md.strip():
                    md_parts.append(page_md.strip())
        finally:
            doc.close()

        text = "\n\n".join(md_parts).strip()
        print(
            json.dumps(
                {
                    "ok": True,
                    "text": text,
                    "format": "markdown",
                    "pages": len(md_parts),
                    "scale": scale,
                    "max_pages": max_pages,
                    "truncated_pages": truncated_pages,
                    "engine": "winocr+layout_md",
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)[:500]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
