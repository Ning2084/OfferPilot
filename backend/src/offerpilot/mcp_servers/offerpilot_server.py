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
    {
        "uri_template": "jd://{user_id}/latest",
        "name": "latest_jd",
        "description": "当前用户最近保存的结构化 JD",
    },
    {
        "uri_template": "gap://{user_id}/latest",
        "name": "latest_gap",
        "description": "当前用户最近一次差距图谱结果",
    },
    {
        "uri_template": "interview://{user_id}/latest",
        "name": "latest_interview",
        "description": "当前用户最近一场模拟面试",
    },
]

PROMPTS = [
    {
        "name": "/resume_review",
        "description": "一键进入简历诊断",
        "arguments": ["resume_version"],
    },
    {
        "name": "/jd_match",
        "description": "一键进入 JD 解析与简历匹配",
        "arguments": ["jd_text", "resume_id"],
    },
    {
        "name": "/gap_plan",
        "description": "一键生成差距补齐因果链",
        "arguments": ["resume_id", "jd_id"],
    },
    {
        "name": "/mock_interview",
        "description": "一键进入模拟面试出题",
        "arguments": ["resume_id", "jd_id", "difficulty"],
    },
]


def list_capabilities() -> dict[str, Any]:
    return {
        "tools": [
            {"name": t.name, "description": t.description} for t in TOOLS.values()
        ],
        "resources": RESOURCES,
        "prompts": PROMPTS,
    }
