"""Subprocess Chroma mutations — isolates native segfaults from the API process.

On some Windows builds, chromadb upsert/delete can SIGSEGV the whole process.
Run mutating ops in a child; parent survives and degrades if the child dies.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_WORKER = Path(__file__).resolve().parent / "chroma_worker_main.py"


def run_chroma_mutation(
    *,
    chroma_path: str,
    collection: str,
    op: str,
    payload: dict[str, Any],
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    """Run upsert/delete in a subprocess. Returns {ok, ...} or {ok:False, error}."""
    req = {
        "chroma_path": chroma_path,
        "collection": collection,
        "op": op,
        "payload": payload,
    }
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    try:
        proc = subprocess.run(
            [sys.executable, str(_WORKER)],
            input=json.dumps(req, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            timeout=timeout_sec,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "chroma_worker_timeout"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"chroma_worker_spawn:{exc}"}

    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace")[:500]
        logger.warning(
            "chroma worker crashed/exit=%s stderr=%s",
            proc.returncode,
            stderr,
        )
        return {
            "ok": False,
            "error": f"chroma_worker_exit_{proc.returncode}",
            "stderr": stderr,
        }

    try:
        return json.loads((proc.stdout or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return {"ok": False, "error": "chroma_worker_bad_json"}
