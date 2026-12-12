"""Minimal MCP-style capability catalog for resume module.

Full MCP stdio/SSE transport can be wired later; this module proves Tools/Resources/Prompts
are listable for the resume path.
"""

from __future__ import annotations

from typing import Any

from offerpilot.tools.internal import TOOLS


RESOURCES = [
    {
        "uri_template": "resume://{user_id}/current",
        "name": "current_resume",
        "description": "当前用户最新版本结构化简历",
    },
    {
        "uri_template": "resume://{user_id}/raw",
        "name": "raw_resume",
        "description": "简历原始解析文本路径",
    },
]

PROMPTS = [
    {
        "name": "/resume_review",
        "description": "一键进入简历诊断",
        "arguments": ["resume_version"],
    }
]


def list_capabilities() -> dict[str, Any]:
    return {
        "tools": [
            {"name": t.name, "description": t.description} for t in TOOLS.values()
        ],
        "resources": RESOURCES,
        "prompts": PROMPTS,
    }
