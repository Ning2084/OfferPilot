"""OfferPilot MCP catalog: Tools / Resources / Prompts (SOP §3)."""

from __future__ import annotations

from typing import Any

from offerpilot.tools.internal import TOOLS

# MCP-facing tools (side-effect or param judgment) + bridge to internal tools
MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "diagnose_resume",
        "description": "诊断结构化简历，返回问题清单",
        "inputSchema": {
            "type": "object",
            "properties": {"parsed": {"type": "object"}, "jd_text": {"type": "string"}},
            "required": ["parsed"],
        },
        "internal": "diagnose_resume",
    },
    {
        "name": "parse_resume",
        "description": "解析简历文件路径为结构化 JSON",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "user_id": {"type": "string"},
                "version": {"type": "integer"},
            },
            "required": ["file_path", "user_id"],
        },
        "internal": "parse_resume",
    },
    {
        "name": "get_salary_range",
        "description": "测算薪资分位与谈判话术",
        "inputSchema": {
            "type": "object",
            "properties": {
                "role": {"type": "string"},
                "city": {"type": "string"},
                "years": {"type": "number"},
                "expect": {"type": "number"},
            },
            "required": ["role", "city"],
        },
        "internal": "estimate_salary",
    },
    {
        "name": "record_application",
        "description": "记录一条投递事件（需 user_id）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "company": {"type": "string"},
                "role": {"type": "string"},
                "status": {"type": "string"},
                "direction": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["user_id", "company", "role"],
        },
        "internal": None,
        "handler": "record_application",
    },
    {
        "name": "query_jd",
        "description": "查询当前用户已保存的 JD 列表（本地库，非外网爬取）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "role": {"type": "string"},
                "top_k": {"type": "integer"},
            },
            "required": ["user_id"],
        },
        "internal": None,
        "handler": "query_jd",
    },
    {
        "name": "search_faq",
        "description": "检索内置面经/FAQ 样例（本地种子，非外网）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stack": {"type": "string"},
                "topic": {"type": "string"},
                "top_k": {"type": "integer"},
            },
        },
        "internal": None,
        "handler": "search_faq",
    },
    {
        "name": "retrieve_compressed",
        "description": "按 evidence_hash 取回压缩前原文（可逆压缩，Headroom 替代）",
        "inputSchema": {
            "type": "object",
            "properties": {"content_hash": {"type": "string"}},
            "required": ["content_hash"],
        },
        "internal": "retrieve_compressed",
    },
]

# Also expose remaining internal tools for completeness
_seen = {t["name"] for t in MCP_TOOLS}
for name, spec in TOOLS.items():
    if name in _seen:
        continue
    MCP_TOOLS.append(
        {
            "name": name,
            "description": spec.description,
            "inputSchema": {"type": "object", "properties": {}},
            "internal": name,
        }
    )

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "resume://{user_id}/current",
        "name": "current_resume",
        "description": "当前用户最新版本结构化简历",
        "mimeType": "application/json",
    },
    {
        "uri": "resume://{user_id}/raw",
        "name": "raw_resume",
        "description": "最新简历原始文件路径",
        "mimeType": "text/plain",
    },
    {
        "uri": "jd://{user_id}/latest",
        "name": "latest_jd",
        "description": "当前用户最近保存的结构化 JD",
        "mimeType": "application/json",
    },
    {
        "uri": "faq://{stack}/{topic}",
        "name": "faq_topic",
        "description": "某技术栈主题的面经合集（本地种子）",
        "mimeType": "application/json",
    },
    {
        "uri": "gap://{user_id}/latest",
        "name": "latest_gap_graph",
        "description": "当前用户最近简历与最近 JD 的差距图谱快照",
        "mimeType": "application/json",
    },
]

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "resume_review",
        "description": "一键进入简历诊断",
        "arguments": [
            {"name": "resume_version", "description": "可选版本号", "required": False},
        ],
        "template": "请诊断我的简历{{#resume_version}}（版本 {{resume_version}}）{{/resume_version}}，列出可量化与结构问题。",
    },
    {
        "name": "jd_match",
        "description": "一键 JD 解析与简历匹配",
        "arguments": [
            {"name": "jd_text", "description": "JD 原文", "required": True},
            {"name": "resume_id", "description": "简历 id", "required": False},
        ],
        "template": "请解析以下 JD 并与我的简历匹配：\n{{jd_text}}",
    },
    {
        "name": "mock_interview",
        "description": "一键模拟面试出题",
        "arguments": [
            {"name": "difficulty", "description": "easy|medium|hard", "required": False},
        ],
        "template": "开始模拟面试，难度 {{difficulty}}，按我的简历和 JD 出题。",
    },
    {
        "name": "weekly_review",
        "description": "生成一周求职复盘",
        "arguments": [],
        "template": "请根据我的投递与面试记录，生成一周求职复盘与下周行动建议。",
    },
    {
        "name": "gap_plan",
        "description": "一键生成差距补齐计划",
        "arguments": [
            {"name": "focus", "description": "可选：优先补的方向", "required": False},
        ],
        "template": "请基于我的简历与 JD 生成差距图谱，说明先补什么{{#focus}}（重点：{{focus}}）{{/focus}}。",
    },
]


def list_capabilities() -> dict[str, Any]:
    from offerpilot.mcp_servers.client import HEADROOM_TOOLS
    from offerpilot.mcp_servers.headroom_bridge import headroom_available

    tools = [
        {
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t.get("inputSchema") or {"type": "object"},
            "server": "offerpilot",
        }
        for t in MCP_TOOLS
    ]
    seen = {t["name"] for t in tools}
    for t in HEADROOM_TOOLS:
        if t["name"] in seen:
            continue
        tools.append(
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t.get("inputSchema") or {"type": "object"},
                "server": "headroom",
            }
        )
        seen.add(t["name"])
    return {
        "server": "offerpilot-mcp",
        "transport": ["http", "graph-client"],
        "tools": tools,
        "resources": RESOURCES,
        "prompts": [
            {
                "name": p["name"],
                "description": p["description"],
                "arguments": p.get("arguments") or [],
            }
            for p in PROMPTS
        ],
        "headroom": {
            "available": headroom_available(),
            "tools": [t["name"] for t in HEADROOM_TOOLS],
        },
        "graph_tool_count": len(tools),
    }
