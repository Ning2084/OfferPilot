from __future__ import annotations

from sqlalchemy.orm import Session

from offerpilot.models import SkillEdge, SkillNode

# Seed knowledge: dst requires src  => edge(src -> dst, rel=requires) means dst needs src first
# Query: for missing skill X, find prerequisites by edges where dst_id=X and rel=requires

NODES: list[dict] = [
    {"id": "python", "name": "Python", "category": "语言", "aliases": ["py"]},
    {"id": "fastapi", "name": "FastAPI", "category": "框架", "aliases": ["fast api"]},
    {"id": "django", "name": "Django", "category": "框架", "aliases": []},
    {"id": "flask", "name": "Flask", "category": "框架", "aliases": []},
    {"id": "postgresql", "name": "PostgreSQL", "category": "中间件", "aliases": ["postgres", "pgsql"]},
    {"id": "mysql", "name": "MySQL", "category": "中间件", "aliases": []},
    {"id": "redis", "name": "Redis", "category": "中间件", "aliases": []},
    {"id": "docker", "name": "Docker", "category": "工程", "aliases": []},
    {"id": "kubernetes", "name": "Kubernetes", "category": "工程", "aliases": ["k8s"]},
    {"id": "linux", "name": "Linux", "category": "工程", "aliases": []},
    {"id": "git", "name": "Git", "category": "工程", "aliases": []},
    {"id": "kafka", "name": "Kafka", "category": "中间件", "aliases": []},
    {"id": "langgraph", "name": "LangGraph", "category": "AI", "aliases": []},
    {"id": "langchain", "name": "LangChain", "category": "AI", "aliases": []},
    {"id": "http", "name": "HTTP/API", "category": "基础", "aliases": ["rest", "api"]},
    {"id": "sql", "name": "SQL", "category": "基础", "aliases": []},
    {"id": "tcp", "name": "网络基础", "category": "基础", "aliases": ["tcp", "network"]},
    {"id": "typescript", "name": "TypeScript", "category": "语言", "aliases": ["ts"]},
    {"id": "react", "name": "React", "category": "框架", "aliases": []},
    {"id": "java", "name": "Java", "category": "语言", "aliases": []},
    {"id": "spring", "name": "Spring", "category": "框架", "aliases": ["springboot", "spring boot"]},
]

# src is prerequisite of dst when rel=requires
EDGES: list[dict] = [
    {"src_id": "python", "dst_id": "fastapi", "rel": "requires", "weight": 0.95},
    {"src_id": "http", "dst_id": "fastapi", "rel": "requires", "weight": 0.85},
    {"src_id": "python", "dst_id": "django", "rel": "requires", "weight": 0.9},
    {"src_id": "python", "dst_id": "flask", "rel": "requires", "weight": 0.9},
    {"src_id": "sql", "dst_id": "postgresql", "rel": "requires", "weight": 0.9},
    {"src_id": "sql", "dst_id": "mysql", "rel": "requires", "weight": 0.9},
    {"src_id": "tcp", "dst_id": "redis", "rel": "requires", "weight": 0.7},
    {"src_id": "linux", "dst_id": "docker", "rel": "requires", "weight": 0.75},
    {"src_id": "docker", "dst_id": "kubernetes", "rel": "requires", "weight": 0.9},
    {"src_id": "python", "dst_id": "langchain", "rel": "requires", "weight": 0.8},
    {"src_id": "langchain", "dst_id": "langgraph", "rel": "requires", "weight": 0.85},
    {"src_id": "fastapi", "dst_id": "langgraph", "rel": "co_occurs", "weight": 0.5},
    {"src_id": "postgresql", "dst_id": "fastapi", "rel": "co_occurs", "weight": 0.55},
    {"src_id": "redis", "dst_id": "fastapi", "rel": "co_occurs", "weight": 0.5},
    {"src_id": "typescript", "dst_id": "react", "rel": "requires", "weight": 0.7},
    {"src_id": "java", "dst_id": "spring", "rel": "requires", "weight": 0.95},
    {"src_id": "git", "dst_id": "docker", "rel": "co_occurs", "weight": 0.4},
    {"src_id": "linux", "dst_id": "kafka", "rel": "requires", "weight": 0.6},
]


def seed_skill_graph(db: Session) -> None:
    for n in NODES:
        existing = db.get(SkillNode, n["id"])
        if existing:
            existing.name = n["name"]
            existing.category = n["category"]
            existing.aliases = n["aliases"]
        else:
            db.add(SkillNode(**n))
    db.flush()
    for e in EDGES:
        row = (
            db.query(SkillEdge)
            .filter(
                SkillEdge.src_id == e["src_id"],
                SkillEdge.dst_id == e["dst_id"],
                SkillEdge.rel == e["rel"],
            )
            .first()
        )
        if row:
            row.weight = e["weight"]
        else:
            db.add(SkillEdge(**e, evidence="seed"))
    db.commit()
