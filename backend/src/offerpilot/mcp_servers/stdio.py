"""Minimal MCP-compatible JSON-RPC over stdio (interrupt-free demo host).

Protocol subset: initialize / tools/list / tools/call / resources/list /
resources/read / prompts/list / prompts/get / ping.

Usage:
  python -m offerpilot.mcp_servers --stdio
"""

from __future__ import annotations

import json
import sys
from typing import Any

from offerpilot.mcp_servers.host import call_tool, get_prompt, list_capabilities, read_resource


SERVER_INFO = {"name": "offerpilot-mcp", "version": "0.1.0"}
PROTOCOL_VERSION = "2024-11-05"


def _ok(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications (no id) — ignore
    if req_id is None and method and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return _ok(
            req_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {},
                    "resources": {},
                    "prompts": {},
                },
                "serverInfo": SERVER_INFO,
            },
        )

    if method in {"ping", "notifications/initialized"}:
        if req_id is None:
            return None
        return _ok(req_id, {})

    caps = list_capabilities()

    if method == "tools/list":
        tools = [
            {
                "name": t["name"],
                "description": t.get("description") or "",
                "inputSchema": t.get("inputSchema") or {"type": "object", "properties": {}},
            }
            for t in caps.get("tools") or []
        ]
        return _ok(req_id, {"tools": tools})

    if method == "tools/call":
        name = params.get("name") or ""
        arguments = params.get("arguments") or {}
        result = call_tool(name, arguments if isinstance(arguments, dict) else {})
        text = json.dumps(result, ensure_ascii=False)
        return _ok(
            req_id,
            {
                "content": [{"type": "text", "text": text}],
                "isError": not bool(result.get("ok", True)),
            },
        )

    if method == "resources/list":
        resources = [
            {
                "uri": r.get("uri"),
                "name": r.get("name") or r.get("uri"),
                "description": r.get("description") or "",
                "mimeType": r.get("mimeType") or "application/json",
            }
            for r in caps.get("resources") or []
        ]
        return _ok(req_id, {"resources": resources})

    if method == "resources/read":
        uri = params.get("uri") or ""
        data = read_resource(uri)
        text = json.dumps(data, ensure_ascii=False)
        return _ok(
            req_id,
            {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": text,
                    }
                ]
            },
        )

    if method == "prompts/list":
        prompts = [
            {
                "name": p.get("name"),
                "description": p.get("description") or "",
                "arguments": p.get("arguments") or [],
            }
            for p in caps.get("prompts") or []
        ]
        return _ok(req_id, {"prompts": prompts})

    if method == "prompts/get":
        name = params.get("name") or ""
        arguments = params.get("arguments") or {}
        data = get_prompt(name, arguments if isinstance(arguments, dict) else {})
        text = json.dumps(data, ensure_ascii=False)
        return _ok(
            req_id,
            {
                "description": (data or {}).get("description") or name,
                "messages": [
                    {
                        "role": "user",
                        "content": {"type": "text", "text": text},
                    }
                ],
            },
        )

    return _err(req_id, -32601, f"Method not found: {method}")


def serve_stdio() -> None:
    """Blocking stdin/stdout JSON-RPC loop (one message per line)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = _err(None, -32700, "Parse error")
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        if not isinstance(msg, dict):
            continue
        resp = _handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
