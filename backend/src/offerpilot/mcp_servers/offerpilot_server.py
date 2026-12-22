"""Backward-compatible re-export of MCP catalog/host."""

from __future__ import annotations

from offerpilot.mcp_servers.catalog import list_capabilities
from offerpilot.mcp_servers.host import call_tool, get_prompt, read_resource

__all__ = ["list_capabilities", "call_tool", "read_resource", "get_prompt"]
