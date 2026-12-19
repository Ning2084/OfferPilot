"""Subprocess OCR worker — isolates native crashes from the API process.

Priority:
- Windows: winocr (Media.Ocr) first; RapidOCR only if onnxruntime import probe passes
- Other OS: RapidOCR first, then winocr if present
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path


def _onnxruntime_import_ok() -> bool:
    """Probe in a nested process — onnxruntime can AV the whole interpreter on Windows."""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", "import onnxruntime"],
            capture_output=True,
            timeout=45.0,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _ocr_with_rapid(img) -> str | None:
    try:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        return None
    try:
        engine = RapidOCR()
        result, _ = engine(np.asarray(img.convert("RGB")))
    except Exception:
        return None
    if not result:
        return ""
    lines: list[str] = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            t = str(item[1] or "").strip()
            if t:
                lines.append(t)
    return "\n".join(lines)


def _ocr_with_winocr(img) -> str | None:
    try:
        from winocr import recognize_pil_sync
    except Exception:
        return None
    for lang in ("zh-Hans", "zh-Hant", "en"):
        try:
            payload = recognize_pil_sync(img.convert("RGBA"), lang)
        except Exception:
            continue
        if isinstance(payload, dict):
            t = str(payload.get("text") or "").strip()
        else:
            t = str(getattr(payload, "text", "") or "").strip()
        if t:
            return t
    return ""


def _ocr_page(png_bytes: bytes, *, prefer_rapid: bool) -> tuple[str, str]:
    from PIL import Image

    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    order = ("rapid", "winocr") if prefer_rapid else ("winocr", "rapid")
    last_empty_engine = ""
    for name in order:
        if name == "rapid":
            if not prefer_rapid:
                # onnx already failed probe — never import in this process (AV risk)
                continue
            text = _ocr_with_rapid(img)
            engine = "rapidocr"
        else:
            text = _ocr_with_winocr(img)
            engine = "winocr"
        if text is None:
            continue
        if text.strip():
            return text, engine
        last_empty_engine = engine
    if last_empty_engine:
        return "", last_empty_engine
    raise RuntimeError(
        "no OCR engine: install winocr (Windows) or rapidocr-onnxruntime"
    )


def main() -> int:
    try:
        raw = sys.stdin.buffer.read()
        req = json.loads(raw.decode("utf-8"))
        pdf_path = Path(str(req.get("path") or ""))
        scale = float(req.get("scale") or 2.0)
        scale = max(1.0, min(scale, 3.5))
        if not pdf_path.is_file():
            print(json.dumps({"ok": False, "error": "file_not_found"}, ensure_ascii=False))
            return 1

        # Decide engine order once per job (avoid repeated onnx probes).
        onnx_ok = _onnxruntime_import_ok()
        prefer_rapid = onnx_ok and sys.platform != "win32"
        if sys.platform == "win32" and onnx_ok:
            # Rare Windows builds where onnx works — still allow RapidOCR first.
            prefer_rapid = True
        if sys.platform == "win32" and not onnx_ok:
            prefer_rapid = False

        import pymupdf

        matrix = pymupdf.Matrix(scale, scale)
        parts: list[str] = []
        engine_name = ""
        doc = pymupdf.open(pdf_path)
        try:
            for page in doc:
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                page_text, engine_name = _ocr_page(
                    pix.tobytes("png"), prefer_rapid=prefer_rapid
                )
                if page_text.strip():
                    parts.append(page_text.strip())
        finally:
            doc.close()

        text = "\n\n".join(parts).strip()
        print(
            json.dumps(
                {
                    "ok": True,
                    "text": text,
                    "pages": len(parts),
                    "scale": scale,
                    "engine": engine_name or "none",
                    "onnx_ok": onnx_ok,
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
