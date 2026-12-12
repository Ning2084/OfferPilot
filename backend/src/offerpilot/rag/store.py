from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from offerpilot.config import get_settings


class ResumeChunkStore:
    """Lightweight local chunk store (file-backed) so RAG works without embedding model.

    Metadata values are always strings per SOP. Swap to Chroma when embeddings are ready.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.root = Path(settings.chroma_dir) / "resume_chunks_json"
        self.root.mkdir(parents=True, exist_ok=True)

    def _user_file(self, user_id: str) -> Path:
        return self.root / f"{user_id}.json"

    def upsert_resume_sections(self, user_id: str, version: int, parsed: dict[str, Any]) -> int:
        chunks: list[dict[str, Any]] = []
        for section, value in parsed.items():
            if section in {"user_id", "version", "parse_warnings", "source_file", "created_at"}:
                continue
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if not text or text in {"[]", "{}", "null"}:
                continue
            chunks.append(
                {
                    "id": str(uuid4()),
                    "document": text[:4000],
                    "metadata": {
                        "user_id": str(user_id),
                        "doc_type": "resume",
                        "section": str(section),
                        "version": str(version),
                    },
                }
            )
        path = self._user_file(user_id)
        existing = []
        if path.exists():
            existing = [c for c in json.loads(path.read_text(encoding="utf-8")) if c["metadata"].get("version") != str(version)]
        path.write_text(json.dumps(existing + chunks, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(chunks)

    def retrieve(self, user_id: str, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        path = self._user_file(user_id)
        if not path.exists():
            return []
        chunks = json.loads(path.read_text(encoding="utf-8"))
        q = query.lower()
        scored: list[tuple[float, dict[str, Any]]] = []
        for c in chunks:
            doc = c.get("document", "")
            score = sum(1 for token in q.split() if token and token in doc.lower())
            scored.append((float(score), c))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            {"id": c["id"], "document": c["document"], "metadata": c["metadata"], "score": s}
            for s, c in scored[:top_k]
            if s > 0 or True
        ][:top_k]


resume_chunk_store = ResumeChunkStore()
