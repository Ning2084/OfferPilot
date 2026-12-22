"""CLI entry for Chroma mutations (stdin JSON → stdout JSON). Do not import from API hot path."""

from __future__ import annotations

import json
import sys
from typing import Any


def _client(path: str):
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    return chromadb.PersistentClient(
        path=path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def _collection(client: Any, name: str):
    return client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})


def main() -> int:
    raw = sys.stdin.buffer.read()
    req = json.loads(raw.decode("utf-8"))
    path = req["chroma_path"]
    name = req["collection"]
    op = req["op"]
    payload = req.get("payload") or {}

    client = _client(path)

    if op == "reset_collection":
        try:
            client.delete_collection(name)
        except Exception:  # noqa: BLE001
            pass
        _collection(client, name)
        print(json.dumps({"ok": True, "op": op}))
        return 0

    col = _collection(client, name)

    if op == "upsert":
        col.upsert(
            ids=payload["ids"],
            documents=payload["documents"],
            metadatas=payload["metadatas"],
            embeddings=payload["embeddings"],
        )
        print(json.dumps({"ok": True, "op": op, "n": len(payload["ids"])}))
        return 0

    if op == "delete_ids":
        ids = payload.get("ids") or []
        if ids:
            col.delete(ids=ids)
        print(json.dumps({"ok": True, "op": op, "n": len(ids)}))
        return 0

    if op == "delete_where":
        where = payload.get("where")
        if where:
            col.delete(where=where)
        print(json.dumps({"ok": True, "op": op}))
        return 0

    print(json.dumps({"ok": False, "error": f"unknown_op:{op}"}))
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(json.dumps({"ok": False, "error": str(exc)[:400]}))
        raise SystemExit(1)
