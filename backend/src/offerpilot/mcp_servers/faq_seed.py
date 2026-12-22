"""Local FAQ / 面经 seed for MCP search_faq (no external crawl)."""

from __future__ import annotations

FAQ_SEED: list[dict[str, str]] = [
    {
        "stack": "backend",
        "topic": "fastapi",
        "title": "FastAPI 依赖注入与中间件",
        "content": "常见追问：Depends 生命周期、中间件顺序、后台任务与异常处理。",
    },
    {
        "stack": "backend",
        "topic": "postgres",
        "title": "PostgreSQL 索引与慢查询",
        "content": "EXPLAIN ANALYZE、覆盖索引、连接池与长事务风险。",
    },
    {
        "stack": "backend",
        "topic": "redis",
        "title": "Redis 缓存与击穿",
        "content": "缓存穿透/击穿/雪崩对策；TTL 与一致性权衡。",
    },
    {
        "stack": "ml",
        "topic": "rag",
        "title": "RAG 分块与召回",
        "content": "分块粒度、metadata 过滤、精排与幻觉控制。",
    },
    {
        "stack": "frontend",
        "topic": "react",
        "title": "React 状态与渲染",
        "content": "受控组件、key 的作用、并发特性与请求竞态。",
    },
    {
        "stack": "devops",
        "topic": "docker",
        "title": "容器化与健康检查",
        "content": "多阶段构建、健康检查、卷与配置分离。",
    },
]


def search_faq(stack: str | None = None, topic: str | None = None, top_k: int = 5) -> list[dict[str, str]]:
    stack_l = (stack or "").lower().strip()
    topic_l = (topic or "").lower().strip()
    scored: list[tuple[int, dict[str, str]]] = []
    for item in FAQ_SEED:
        score = 0
        if stack_l and stack_l in item["stack"]:
            score += 2
        if topic_l and (topic_l in item["topic"] or topic_l in item["title"].lower()):
            score += 3
        if not stack_l and not topic_l:
            score = 1
        if score:
            scored.append((score, item))
    scored.sort(key=lambda x: -x[0])
    return [x[1] for x in scored[: max(1, top_k)]]
