"""Seed knowledge_chunks (FAQ + skill graph + sample JD corpus)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from offerpilot.mcp_servers.faq_seed import FAQ_SEED
from offerpilot.services.skill_graph_seed import NODES

logger = logging.getLogger(__name__)

GLOBAL_USER = "__global__"

# Compact sample JD corpus for P3 / week-1 style demo (≥20; pad toward 50)
_SAMPLE_JDS: list[dict[str, str]] = [
    {
        "company": "星云科技",
        "role": "Python后端",
        "city": "北京",
        "level": "P5",
        "text": "岗位职责：负责 FastAPI 服务开发与 PostgreSQL 建模；任职要求：Python3、SQL、Redis；加分：LangGraph、RAG。",
    },
    {
        "company": "云启智能",
        "role": "AI应用工程师",
        "city": "上海",
        "level": "P6",
        "text": "职责：搭建 Agent 工作流与工具调用；要求：LLM、Prompt、向量检索；加分：MCP、评测体系建设。",
    },
    {
        "company": "数联动力",
        "role": "后端开发",
        "city": "杭州",
        "level": "中级",
        "text": "职责：高并发 API、缓存与消息队列；要求：Go/Python、Kafka、Docker；加分：K8s。",
    },
    {
        "company": "视界AI",
        "role": "CV算法",
        "city": "深圳",
        "level": "中级",
        "text": "职责：目标检测与模型部署；要求：PyTorch、OpenCV、Transformer；加分：ONNX、TensorRT。",
    },
    {
        "company": "前端工场",
        "role": "React工程师",
        "city": "广州",
        "level": "P5",
        "text": "职责：复杂表单与可视化；要求：TypeScript、React、状态管理；加分：SSE、无障碍。",
    },
]


def _pad_sample_jds(target: int = 50) -> list[dict[str, str]]:
    out = list(_SAMPLE_JDS)
    stacks = ["FastAPI", "Django", "Spring", "Redis", "MySQL", "RAG", "Agent", "K8s", "React", "LLM"]
    cities = ["北京", "上海", "深圳", "杭州", "成都", "南京", "武汉", "西安"]
    i = 0
    while len(out) < target:
        stack = stacks[i % len(stacks)]
        city = cities[i % len(cities)]
        out.append(
            {
                "company": f"样例公司{i + 1}",
                "role": f"{stack}工程师",
                "city": city,
                "level": "P5" if i % 2 == 0 else "P6",
                "text": (
                    f"岗位职责：围绕 {stack} 交付业务功能与稳定性；"
                    f"任职要求：熟练 {stack}、SQL、协作沟通；"
                    f"加分项：系统设计和评测意识。工作城市：{city}。"
                ),
            }
        )
        i += 1
    return out


def build_knowledge_chunks() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).isoformat()
    chunks: list[dict[str, Any]] = []
    for i, faq in enumerate(FAQ_SEED):
        doc = f"{faq['title']}。{faq['content']}"
        chunks.append(
            {
                "id": f"kb:faq:{faq['stack']}:{faq['topic']}:{i}",
                "document": doc[:4000],
                "metadata": {
                    "user_id": GLOBAL_USER,
                    "doc_type": "faq",
                    "topic": faq["topic"],
                    "tech_stack": faq["stack"],
                    "source": "faq_seed",
                    "updated_at": now,
                    "chunk_index": str(i),
                },
            }
        )
    for i, node in enumerate(NODES):
        aliases = "、".join(node.get("aliases") or [])
        doc = f"技能节点：{node['name']}（{node['category']}）。别名：{aliases or '无'}。"
        chunks.append(
            {
                "id": f"kb:skill:{node['id']}",
                "document": doc[:4000],
                "metadata": {
                    "user_id": GLOBAL_USER,
                    "doc_type": "skill_graph",
                    "topic": node["name"],
                    "tech_stack": node["category"],
                    "source": "skill_graph_seed",
                    "updated_at": now,
                    "chunk_index": str(i),
                },
            }
        )
    return chunks


def build_sample_jd_chunks() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).isoformat()
    chunks: list[dict[str, Any]] = []
    for i, jd in enumerate(_pad_sample_jds(50)):
        chunks.append(
            {
                "id": f"jd:sample:{i}",
                "document": jd["text"][:6000],
                "metadata": {
                    "user_id": GLOBAL_USER,
                    "doc_type": "jd",
                    "company": jd["company"],
                    "role": jd["role"],
                    "city": jd["city"],
                    "level": jd["level"],
                    "source_url": f"seed://sample-jd/{i}",
                    "fetched_at": now,
                    "section": "raw",
                    "version": f"sample-{i}",
                    "jd_id": f"sample-{i}",
                    "chunk_index": "0",
                },
            }
        )
    return chunks


def seed_rag_corpus(*, force: bool = False) -> dict[str, int]:
    """Upsert global knowledge + sample JD into three-collection store."""
    from offerpilot.rag.store import resume_chunk_store

    store = resume_chunk_store
    kb = build_knowledge_chunks()
    jds = build_sample_jd_chunks()
    n_kb = store.upsert_knowledge_chunks(kb, force=force)
    n_jd = store.upsert_global_jd_chunks(jds, force=force)
    logger.info("RAG seed: knowledge=%s sample_jd=%s provider=%s", n_kb, n_jd, store.provider)
    return {
        "knowledge_chunks": int(n_kb),
        "jd_chunks": int(n_jd),
        "provider": str(store.provider),
    }
