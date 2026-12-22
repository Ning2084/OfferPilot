"""MCP Client for the LangGraph tool table (offerpilot host + Headroom tools)."""

from __future__ import annotations

from typing import Any

from offerpilot.mcp_servers import catalog
from offerpilot.mcp_servers import host as offerpilot_host
from offerpilot.mcp_servers.headroom_bridge import (
    headroom_available,
    headroom_compress,
    headroom_retrieve,
    headroom_stats,
)

HEADROOM_TOOLS: list[dict[str, Any]] = [
    {
        "name": "headroom_compress",
        "description": "Compress large tool/JSON/log content; returns hash for retrieve",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "model": {"type": "string"},
            },
            "required": ["content"],
        },
        "server": "headroom",
    },
    {
        "name": "headroom_retrieve",
        "description": "Retrieve original content by compression hash (reversible)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "hash": {"type": "string"},
                "content_hash": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": [],
        },
        "server": "headroom",
    },
    {
        "name": "headroom_stats",
        "description": "Session compression statistics (tokens saved, recent events)",
        "inputSchema": {"type": "object", "properties": {}},
        "server": "headroom",
    },
]


class GraphMcpClient:
    """In-process MCP client used by plan/execute_tools."""

    def __init__(self) -> None:
        self._offerpilot = {t["name"]: t for t in catalog.MCP_TOOLS}
        self._headroom = {t["name"]: t for t in HEADROOM_TOOLS}

    def list_tools(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for t in HEADROOM_TOOLS:
            out.append(
                {
                    "name": t["name"],
                    "description": t["description"],
                    "inputSchema": t.get("inputSchema") or {},
                    "server": "headroom",
                }
            )
            seen.add(t["name"])
        for t in catalog.MCP_TOOLS:
            name = t["name"]
            if name in seen:
                continue
            out.append(
                {
                    "name": name,
                    "description": t.get("description") or name,
                    "inputSchema": t.get("inputSchema") or {},
                    "server": "offerpilot",
                }
            )
            seen.add(name)
        return out

    def tool_names(self) -> set[str]:
        return {t["name"] for t in self.list_tools()}

    def has_tool(self, name: str) -> bool:
        return name in self._headroom or name in self._offerpilot or name == "retrieve_compressed"

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = dict(arguments or {})
        if name == "headroom_compress":
            return {
                "ok": True,
                "result": headroom_compress(str(args.get("content") or ""), model=args.get("model")),
                "via": "mcp:headroom",
            }
        if name == "headroom_retrieve":
            key = str(args.get("hash") or args.get("content_hash") or "")
            return {
                "ok": True,
                "result": headroom_retrieve(key, args.get("query")),
                "via": "mcp:headroom",
            }
        if name == "headroom_stats":
            return {"ok": True, "result": headroom_stats(), "via": "mcp:headroom"}

        # offerpilot MCP host (includes internal tools + handlers)
        out = offerpilot_host.call_tool(name, args)
        if isinstance(out, dict) and "via" not in out:
            out = {**out, "via": "mcp:offerpilot"}
        return out

    def capabilities(self) -> dict[str, Any]:
        return {
            "client": "GraphMcpClient",
            "graph_tool_count": len(self.list_tools()),
            "headroom": {
                "available": headroom_available(),
                "tools": [t["name"] for t in HEADROOM_TOOLS],
            },
            "offerpilot_tools": len(self._offerpilot),
        }


_CLIENT: GraphMcpClient | None = None


def get_mcp_client() -> GraphMcpClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = GraphMcpClient()
    return _CLIENT
