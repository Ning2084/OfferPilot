from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from offerpilot.config import get_settings
from offerpilot.rag.bm25 import bm25_topk
from offerpilot.rag.embed import get_embedding
from offerpilot.rag.rerank import rerank_hits
from offerpilot.rag.rrf import reciprocal_rank_fusion

logger = logging.getLogger(__name__)

COLLECTION_RESUME = "resume_chunks"
COLLECTION_JD = "jd_chunks"
COLLECTION_KNOWLEDGE = "knowledge_chunks"
# Dev SOP alias
COLLECTION_KB_ALIAS = "kb_chunks"

GLOBAL_USER = "__global__"

DOC_TYPE_TO_COLLECTION = {
    "resume": COLLECTION_RESUME,
    "jd": COLLECTION_JD,
    "knowledge": COLLECTION_KNOWLEDGE,
    "kb": COLLECTION_KNOWLEDGE,
    "faq": COLLECTION_KNOWLEDGE,
    "skill_graph": COLLECTION_KNOWLEDGE,
}


def _embed(text: str) -> list[float]:
    vec, _meta = get_embedding(text)
    return vec


def _chroma_enabled() -> bool:
    """Chroma is the default vector store on all platforms.

    Opt out: OP_DISABLE_CHROMADB=1 or OP_USE_CHROMADB=0.
    """
    disable = os.getenv("OP_DISABLE_CHROMADB", "").strip().lower()
    if disable in {"1", "true", "yes"}:
        return False
    flag = os.getenv("OP_USE_CHROMADB", "").strip().lower()
    if flag in {"0", "false", "no"}:
        return False
    return True


def _meta_str(meta: dict[str, Any]) -> dict[str, str]:
    return {str(k): str(v) for k, v in (meta or {}).items()}


def _where_eq(**kwargs: Any) -> dict[str, Any] | None:
    """Build Chroma where: single key OK; multi-key needs $and."""
    items = [(str(k), v) for k, v in kwargs.items() if v is not None]
    if not items:
        return None
    if len(items) == 1:
        k, v = items[0]
        return {k: v}
    return {"$and": [{k: v} for k, v in items]}


def _mutations_isolated() -> bool:
    """Isolate upsert/delete in a subprocess (Windows chromadb may segfault inline)."""
    inline = os.getenv("OP_CHROMA_INLINE", "").strip().lower()
    if inline in {"1", "true", "yes"}:
        return False
    force = os.getenv("OP_CHROMA_SUBPROCESS", "").strip().lower()
    if force in {"1", "true", "yes"}:
        return True
    if force in {"0", "false", "no"}:
        return False
    return os.name == "nt"


class ResumeChunkStore:
    """Hybrid RAG store backed by Chroma PersistentClient.

    Collections: resume_chunks | jd_chunks | knowledge_chunks.
    Pipeline: BM25 ‖ Chroma vector → RRF → rerank.
    No vector_json mirror; Chroma unavailable → BM25-only / empty degrade.
    On Windows, mutations run in a subprocess to avoid native upsert crashes.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.root = Path(settings.chroma_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.chroma_path = str(self.root / "chroma_db")
        self._client = None
        self._collections: dict[str, Any] = {}
        self.provider = "unavailable"
        self.isolate_mutations = _mutations_isolated()
        self.recall_k = int(getattr(settings, "rag_recall_k", 20) or 20)
        self.rrf_k = int(getattr(settings, "rag_rrf_k", 60) or 60)
        self.http_url = (getattr(settings, "chroma_http_url", None) or "").strip()
        if self.http_url:
            # Remote server: mutations are safe in-process (crash stays in container)
            self.isolate_mutations = False
        if _chroma_enabled():
            try:
                import chromadb
                from chromadb.config import Settings as ChromaSettings

                if self.http_url:
                    from urllib.parse import urlparse

                    parsed = urlparse(self.http_url)
                    host = parsed.hostname or "127.0.0.1"
                    port = int(parsed.port or (443 if parsed.scheme == "https" else 8000))
                    # HttpClient: avoid passing Settings that older servers reject (_type)
                    self._client = chromadb.HttpClient(
                        host=host,
                        port=port,
                        ssl=parsed.scheme == "https",
                    )
                    mode = f"http://{host}:{port}"
                else:
                    self._client = chromadb.PersistentClient(
                        path=self.chroma_path,
                        settings=ChromaSettings(anonymized_telemetry=False),
                    )
                    mode = self.chroma_path
                for name in (COLLECTION_RESUME, COLLECTION_JD, COLLECTION_KNOWLEDGE):
                    self._collection(name)
                self.provider = "chroma"
                logger.info(
                    "RAG provider=chroma mode=%s isolate_mutations=%s",
                    mode,
                    self.isolate_mutations,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Chroma unavailable: %s", exc)
                self._client = None
                self.provider = "unavailable"
        else:
            logger.info("RAG provider=unavailable (Chroma disabled via env)")

    def _collection(self, name: str):
        if name == COLLECTION_KB_ALIAS:
            name = COLLECTION_KNOWLEDGE
        if not self._client:
            return None
        if name not in self._collections:
            self._collections[name] = self._client.get_or_create_collection(
                name=name,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collections[name]

    def _chroma_ready(self) -> bool:
        return self._client is not None

    def _mark_chroma_failed(self, exc: Exception | str) -> None:
        logger.warning("Chroma operation failed: %s", exc)
        self.provider = "unavailable"
        self._client = None
        self._collections.clear()

    def _mutate(self, collection_name: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        if collection_name == COLLECTION_KB_ALIAS:
            collection_name = COLLECTION_KNOWLEDGE
        if self.isolate_mutations:
            from offerpilot.rag.chroma_worker import run_chroma_mutation

            result = run_chroma_mutation(
                chroma_path=self.chroma_path,
                collection=collection_name,
                op=op,
                payload=payload,
            )
            if not result.get("ok"):
                logger.warning("Chroma isolated %s failed: %s", op, result.get("error"))
            else:
                self.provider = "chroma"
                # Drop cached handles so next get/query sees worker writes
                self._collections.pop(collection_name, None)
            return result

        col = self._collection(collection_name)
        if col is None and op != "reset_collection":
            return {"ok": False, "error": "no_collection"}
        try:
            if op == "upsert":
                col.upsert(
                    ids=payload["ids"],
                    documents=payload["documents"],
                    metadatas=payload["metadatas"],
                    embeddings=payload["embeddings"],
                )
                self.provider = "chroma"
                return {"ok": True, "n": len(payload["ids"])}
            if op == "delete_ids":
                ids = payload.get("ids") or []
                if ids:
                    col.delete(ids=ids)
                return {"ok": True, "n": len(ids)}
            if op == "delete_where":
                where = payload.get("where")
                if where:
                    col.delete(where=where)
                return {"ok": True}
            if op == "reset_collection":
                if self._client is not None:
                    try:
                        self._client.delete_collection(collection_name)
                    except Exception:  # noqa: BLE001
                        pass
                    self._collections.pop(collection_name, None)
                    self._collection(collection_name)
                return {"ok": True}
            return {"ok": False, "error": f"unknown_op:{op}"}
        except Exception as exc:  # noqa: BLE001
            self._mark_chroma_failed(exc)
            return {"ok": False, "error": str(exc)}

    def _get_rows(
        self,
        collection_name: str,
        *,
        where: dict[str, Any] | None = None,
        ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        col = self._collection(collection_name)
        if col is None:
            return []
        try:
            kwargs: dict[str, Any] = {"include": ["documents", "metadatas", "embeddings"]}
            if ids:
                kwargs["ids"] = ids
            if where is not None:
                kwargs["where"] = where
            res = col.get(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chroma get failed (%s): %s", collection_name, exc)
            return []

        out_ids = res.get("ids") or []
        docs = res.get("documents") or []
        metas = res.get("metadatas") or []
        embs = res.get("embeddings")
        rows: list[dict[str, Any]] = []
        for i, doc_id in enumerate(out_ids):
            row: dict[str, Any] = {
                "id": doc_id,
                "document": docs[i] if i < len(docs) else "",
                "metadata": metas[i] if i < len(metas) else {},
            }
            if embs is not None and i < len(embs) and embs[i] is not None:
                row["embedding"] = list(embs[i])
            rows.append(row)
        return rows

    def _count_where(self, collection_name: str, where: dict[str, Any] | None = None) -> int:
        col = self._collection(collection_name)
        if col is None:
            return 0
        try:
            if where is None:
                return int(col.count())
            res = col.get(where=where, include=["metadatas"])
            return len(res.get("ids") or [])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chroma count failed (%s): %s", collection_name, exc)
            return 0

    def _upsert_chunks(
        self,
        *,
        collection_name: str,
        user_id: str,
        version: int | str,
        chunks: list[dict[str, Any]],
        replace_version: bool = True,
    ) -> int:
        if not chunks:
            return 0
        if collection_name == COLLECTION_KB_ALIAS:
            collection_name = COLLECTION_KNOWLEDGE
        if not self._chroma_ready():
            logger.warning("Chroma not ready; skip upsert collection=%s", collection_name)
            return 0

        ver = str(version)
        if not self.isolate_mutations and self._collection(collection_name) is None:
            return 0

        if replace_version:
            stale = self._get_rows(
                collection_name,
                where=_where_eq(user_id=str(user_id), version=ver),
            )
            stale_ids = [c["id"] for c in stale if c.get("id")]
            if stale_ids:
                del_res = self._mutate(
                    collection_name, "delete_ids", {"ids": stale_ids}
                )
                if not del_res.get("ok"):
                    logger.warning(
                        "Chroma replace_version delete failed: %s", del_res.get("error")
                    )

        enriched: list[dict[str, Any]] = []
        for c in chunks:
            emb, emb_meta = get_embedding(c["document"])
            meta = _meta_str(c.get("metadata") or {})
            meta["embed_mode"] = str(emb_meta.get("provider") or emb_meta.get("mode") or "hash")
            if emb_meta.get("degraded"):
                meta["embed_degraded"] = "1"
            if "user_id" not in meta:
                meta["user_id"] = str(user_id)
            if "version" not in meta:
                meta["version"] = ver
            enriched.append({**c, "metadata": meta, "embedding": emb})

        up_res = self._mutate(
            collection_name,
            "upsert",
            {
                "ids": [c["id"] for c in enriched],
                "documents": [c["document"] for c in enriched],
                "metadatas": [c["metadata"] for c in enriched],
                "embeddings": [c["embedding"] for c in enriched],
            },
        )
        if not up_res.get("ok"):
            logger.warning("Chroma upsert failed: %s", up_res.get("error"))
            return 0
        return len(chunks)

    def delete_resume_version(self, user_id: str, version: int | str) -> int:
        ver = str(version)
        rows = self._get_rows(
            COLLECTION_RESUME,
            where=_where_eq(user_id=str(user_id), version=ver),
        )
        ids = [c["id"] for c in rows if c.get("id")]
        if not ids:
            return 0
        res = self._mutate(COLLECTION_RESUME, "delete_ids", {"ids": ids})
        if not res.get("ok"):
            logger.warning("Chroma delete version failed: %s", res.get("error"))
            return 0
        return len(ids)

    def clear_user_resumes(self, user_id: str) -> int:
        rows = self._get_rows(
            COLLECTION_RESUME,
            where=_where_eq(user_id=str(user_id), doc_type="resume"),
        )
        ids = [c["id"] for c in rows if c.get("id")]
        if not ids:
            rows = self._get_rows(
                COLLECTION_RESUME, where=_where_eq(user_id=str(user_id))
            )
            ids = [c["id"] for c in rows if c.get("id")]
        n = len(ids)
        if not ids:
            return 0
        res = self._mutate(COLLECTION_RESUME, "delete_ids", {"ids": ids})
        if not res.get("ok"):
            res = self._mutate(
                COLLECTION_RESUME,
                "delete_where",
                {"where": _where_eq(user_id=str(user_id))},
            )
            if not res.get("ok"):
                logger.warning("Chroma clear resumes failed: %s", res.get("error"))
                return 0
        return n

    def clear_user_jds(self, user_id: str) -> int:
        rows = self._get_rows(
            COLLECTION_JD,
            where=_where_eq(user_id=str(user_id), doc_type="jd"),
        )
        ids = [c["id"] for c in rows if c.get("id")]
        if not ids:
            rows = self._get_rows(COLLECTION_JD, where=_where_eq(user_id=str(user_id)))
            ids = [c["id"] for c in rows if c.get("id")]
        n = len(ids)
        if not ids:
            return 0
        res = self._mutate(COLLECTION_JD, "delete_ids", {"ids": ids})
        if not res.get("ok"):
            res = self._mutate(
                COLLECTION_JD,
                "delete_where",
                {"where": _where_eq(user_id=str(user_id))},
            )
            if not res.get("ok"):
                logger.warning("Chroma clear jds failed: %s", res.get("error"))
                return 0
        return n

    def upsert_resume_sections(self, user_id: str, version: int, parsed: dict[str, Any]) -> int:
        chunks: list[dict[str, Any]] = []
        idx = 0
        for section, value in parsed.items():
            if section in {"user_id", "version", "parse_warnings", "source_file", "created_at"}:
                continue
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if not text or text in {"[]", "{}", "null"}:
                continue
            chunks.append(
                {
                    "id": f"resume:{user_id}:v{version}:{section}:{uuid4().hex[:8]}",
                    "document": text[:4000],
                    "metadata": {
                        "user_id": str(user_id),
                        "doc_type": "resume",
                        "section": str(section),
                        "version": str(version),
                        "chunk_index": str(idx),
                        "updated_at": str(parsed.get("created_at") or ""),
                    },
                }
            )
            idx += 1
        return self._upsert_chunks(
            collection_name=COLLECTION_RESUME,
            user_id=user_id,
            version=version,
            chunks=chunks,
        )

    def upsert_jd_sections(self, user_id: str, jd_id: str, parsed: dict[str, Any], raw_text: str) -> int:
        chunks: list[dict[str, Any]] = []
        company = str(parsed.get("company") or "")
        role = str(parsed.get("role") or parsed.get("title") or "")
        city = str(parsed.get("city") or "")
        level = str(parsed.get("level") or "")
        if raw_text.strip():
            chunks.append(
                {
                    "id": f"jd:{jd_id}:raw",
                    "document": raw_text[:6000],
                    "metadata": {
                        "user_id": str(user_id),
                        "doc_type": "jd",
                        "section": "raw",
                        "version": str(jd_id),
                        "jd_id": str(jd_id),
                        "company": company,
                        "role": role,
                        "city": city,
                        "level": level,
                        "chunk_index": "0",
                    },
                }
            )
        for i, section in enumerate(("must", "plus", "stack", "implicit"), start=1):
            value = parsed.get(section)
            if not value:
                continue
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            chunks.append(
                {
                    "id": f"jd:{jd_id}:{section}",
                    "document": text[:4000],
                    "metadata": {
                        "user_id": str(user_id),
                        "doc_type": "jd",
                        "section": section,
                        "version": str(jd_id),
                        "jd_id": str(jd_id),
                        "company": company,
                        "role": role,
                        "city": city,
                        "level": level,
                        "chunk_index": str(i),
                    },
                }
            )
        return self._upsert_chunks(
            collection_name=COLLECTION_JD,
            user_id=user_id,
            version=jd_id,
            chunks=chunks,
        )

    def upsert_knowledge_chunks(self, chunks: list[dict[str, Any]], *, force: bool = False) -> int:
        if self._count_where(COLLECTION_KNOWLEDGE) > 0 and not force:
            return 0
        if force and self._count_where(COLLECTION_KNOWLEDGE) > 0:
            res = self._mutate(COLLECTION_KNOWLEDGE, "reset_collection", {})
            if not res.get("ok"):
                logger.warning("Chroma knowledge reset failed: %s", res.get("error"))
        return self._upsert_chunks(
            collection_name=COLLECTION_KNOWLEDGE,
            user_id=GLOBAL_USER,
            version="seed",
            chunks=chunks,
            replace_version=False,
        )

    def upsert_global_jd_chunks(self, chunks: list[dict[str, Any]], *, force: bool = False) -> int:
        existing_n = self._count_where(
            COLLECTION_JD,
            where=_where_eq(user_id=GLOBAL_USER, version="sample-seed"),
        )
        if existing_n > 0 and not force:
            return 0
        return self._upsert_chunks(
            collection_name=COLLECTION_JD,
            user_id=GLOBAL_USER,
            version="sample-seed",
            chunks=chunks,
            replace_version=True,
        )

    def _load_corpus(
        self,
        collection_name: str,
        user_id: str,
        *,
        include_global: bool = False,
    ) -> list[dict[str, Any]]:
        if collection_name == COLLECTION_KNOWLEDGE:
            return self._get_rows(
                COLLECTION_KNOWLEDGE, where=_where_eq(user_id=GLOBAL_USER)
            )

        rows = self._get_rows(collection_name, where=_where_eq(user_id=str(user_id)))
        if include_global and user_id != GLOBAL_USER:
            rows.extend(
                self._get_rows(collection_name, where=_where_eq(user_id=GLOBAL_USER))
            )
        return rows

    def _chroma_vector_topk(
        self,
        collection_name: str,
        user_id: str,
        query: str,
        top_k: int,
        *,
        include_global: bool,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        col = self._collection(collection_name)
        if col is None or col.count() == 0:
            return []
        try:
            kwargs: dict[str, Any] = {
                "query_embeddings": [_embed(query)],
                "n_results": min(top_k * 2, 40),
                "include": ["documents", "metadatas", "distances"],
            }
            if collection_name == COLLECTION_KNOWLEDGE:
                kwargs["where"] = _where_eq(user_id=GLOBAL_USER)
            elif not include_global:
                kwargs["where"] = _where_eq(user_id=str(user_id))
            # include_global for jd: omit where, filter in post
            res = col.query(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chroma query failed: %s", exc)
            return []

        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        out: list[dict[str, Any]] = []
        for i, doc_id in enumerate(ids):
            meta = metas[i] if i < len(metas) else {}
            uid = str((meta or {}).get("user_id") or "")
            if collection_name != COLLECTION_KNOWLEDGE:
                allowed = {str(user_id)}
                if include_global:
                    allowed.add(GLOBAL_USER)
                if uid not in allowed:
                    continue
            if filters:
                skip = False
                for fk, fv in filters.items():
                    if str((meta or {}).get(fk) or "") != str(fv):
                        skip = True
                        break
                if skip:
                    continue
            dist = float(dists[i]) if i < len(dists) else 1.0
            vec_score = max(0.0, 1.0 - dist)
            out.append(
                {
                    "id": doc_id,
                    "document": docs[i] if i < len(docs) else "",
                    "metadata": meta or {},
                    "vector_score": vec_score,
                    "score": vec_score,
                    "recall": "vector",
                    "provider": "chroma",
                }
            )
        out.sort(key=lambda x: float(x["vector_score"]), reverse=True)
        return out[:top_k]

    def hybrid_retrieve(
        self,
        query: str,
        user_id: str,
        doc_types: list[str] | None = None,
        top_k: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """SOP hybrid path: BM25 ‖ Chroma vector → RRF → rerank → top_k."""
        types = doc_types or ["resume", "jd", "knowledge"]
        collections: list[str] = []
        for t in types:
            col = DOC_TYPE_TO_COLLECTION.get(t.lower().strip())
            if col and col not in collections:
                collections.append(col)

        recall_k = self.recall_k
        vector_lists: list[list[dict[str, Any]]] = []
        bm25_lists: list[list[dict[str, Any]]] = []
        degraded_to_bm25_only = False

        for col_name in collections:
            include_global = col_name in {COLLECTION_JD, COLLECTION_KNOWLEDGE}
            corpus = self._load_corpus(col_name, user_id, include_global=include_global)
            if filters:
                corpus = [
                    c
                    for c in corpus
                    if all(
                        str((c.get("metadata") or {}).get(fk) or "") == str(fv)
                        for fk, fv in filters.items()
                    )
                ]

            v_hits: list[dict[str, Any]] = []
            try:
                if self._chroma_ready() and self._collection(col_name) is not None:
                    v_hits = self._chroma_vector_topk(
                        col_name,
                        user_id,
                        query,
                        recall_k,
                        include_global=include_global,
                        filters=filters,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("vector recall failed (%s); BM25-only for %s", exc, col_name)
                degraded_to_bm25_only = True
                v_hits = []

            if not v_hits and self._chroma_ready():
                # Query path empty but corpus may still exist (e.g. filter mismatch)
                degraded_to_bm25_only = degraded_to_bm25_only or not self._chroma_ready()

            if not self._chroma_ready():
                degraded_to_bm25_only = True

            b_hits = bm25_topk(query, corpus, top_k=recall_k)
            for h in b_hits:
                h["provider"] = self.provider if self.provider != "unavailable" else "bm25"
            if v_hits:
                vector_lists.append(v_hits)
            if b_hits:
                bm25_lists.append(b_hits)

        if not vector_lists and not bm25_lists:
            return []

        if not vector_lists and bm25_lists:
            fused = reciprocal_rank_fusion(*bm25_lists, k=self.rrf_k, top_n=recall_k)
            for h in fused:
                h["degraded"] = True
                h["degraded_reason"] = "vector_unavailable_bm25_only"
        else:
            fused = reciprocal_rank_fusion(
                *(vector_lists + bm25_lists),
                k=self.rrf_k,
                top_n=recall_k,
            )
            if degraded_to_bm25_only:
                for h in fused:
                    h.setdefault("degraded", True)
                    h.setdefault("degraded_reason", "vector_partial_bm25_mix")

        final = rerank_hits(query, fused, top_k=top_k)
        for h in final:
            meta = h.get("metadata") or {}
            if not h.get("source_url") and meta.get("source_url"):
                h["source_url"] = meta["source_url"]
            if not h.get("source_file") and meta.get("source_file"):
                h["source_file"] = meta["source_file"]
            if not h.get("source") and meta.get("source"):
                h["source"] = meta["source"]
        return final

    def retrieve(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        *,
        include_jd: bool = True,
        include_knowledge: bool = True,
        doc_types: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        if doc_types is None:
            types = ["resume"]
            if include_jd:
                types.append("jd")
            if include_knowledge:
                types.append("knowledge")
            doc_types = types
        return self.hybrid_retrieve(
            query=query,
            user_id=user_id,
            doc_types=doc_types,
            top_k=top_k,
        )


resume_chunk_store = ResumeChunkStore()
