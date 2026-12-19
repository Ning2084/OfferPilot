from __future__ import annotations

from sqlalchemy.orm import Session

from offerpilot.models import SkillEdge, SkillNode

# Seed knowledge: dst requires src  => edge(src -> dst, rel=requires) means dst needs src first
# Query: for missing skill X, find prerequisites by edges where dst_id=X and rel=requires

NODES: list[dict] = [
    {"id": "python", "name": "Python", "category": "语言", "aliases": ["py", "蟒蛇"]},
    {"id": "fastapi", "name": "FastAPI", "category": "框架", "aliases": ["fast api", "后端框架"]},
    {"id": "django", "name": "Django", "category": "框架", "aliases": []},
    {"id": "flask", "name": "Flask", "category": "框架", "aliases": []},
    {"id": "postgresql", "name": "PostgreSQL", "category": "中间件", "aliases": ["postgres", "pgsql", "pg"]},
    {"id": "mysql", "name": "MySQL", "category": "中间件", "aliases": []},
    {"id": "redis", "name": "Redis", "category": "中间件", "aliases": ["缓存"]},
    {"id": "docker", "name": "Docker", "category": "工程", "aliases": ["容器"]},
    {"id": "kubernetes", "name": "Kubernetes", "category": "工程", "aliases": ["k8s", "容器编排"]},
    {"id": "linux", "name": "Linux", "category": "工程", "aliases": []},
    {"id": "git", "name": "Git", "category": "工程", "aliases": []},
    {"id": "kafka", "name": "Kafka", "category": "中间件", "aliases": []},
    {"id": "langgraph", "name": "LangGraph", "category": "AI", "aliases": []},
    {"id": "langchain", "name": "LangChain", "category": "AI", "aliases": []},
    {"id": "llm", "name": "LLM", "category": "AI", "aliases": ["large language model", "大模型", "大语言模型"]},
    {"id": "agent", "name": "Agent", "category": "AI", "aliases": ["ai agent", "智能体"]},
    {"id": "prompt", "name": "Prompt Engineering", "category": "AI", "aliases": ["prompt", "提示词", "提示工程"]},
    {
        "id": "function_calling",
        "name": "Function Calling",
        "category": "AI",
        "aliases": ["tool calling", "tools", "function call"],
    },
    {"id": "rag", "name": "RAG", "category": "AI", "aliases": ["retrieval augmented", "检索增强"]},
    {"id": "llamaindex", "name": "LlamaIndex", "category": "AI", "aliases": ["llama index"]},
    {"id": "mcp", "name": "MCP", "category": "AI", "aliases": ["model context protocol"]},
    {
        "id": "vector_db",
        "name": "向量库",
        "category": "AI",
        "aliases": [
            "chroma",
            "chromadb",
            "faiss",
            "milvus",
            "embedding",
            "embeddings",
            "向量库",
            "向量数据库",
        ],
    },
    {"id": "http", "name": "HTTP/API", "category": "基础", "aliases": ["rest", "api"]},
    {"id": "sql", "name": "SQL", "category": "基础", "aliases": []},
    {"id": "tcp", "name": "网络基础", "category": "基础", "aliases": ["tcp", "network"]},
    {"id": "typescript", "name": "TypeScript", "category": "语言", "aliases": ["ts"]},
    {"id": "react", "name": "React", "category": "框架", "aliases": []},
    {"id": "java", "name": "Java", "category": "语言", "aliases": []},
    {"id": "spring", "name": "Spring", "category": "框架", "aliases": ["springboot", "spring boot"]},
    # CV / Detection（避免 JD 抽到 Transformer/DETR 等后整图降级为关键词链）
    {"id": "pytorch", "name": "PyTorch", "category": "AI", "aliases": ["torch"]},
    {"id": "tensorflow", "name": "TensorFlow", "category": "AI", "aliases": ["tf"]},
    {"id": "opencv", "name": "OpenCV", "category": "CV", "aliases": ["cv2"]},
    {
        "id": "computer_vision",
        "name": "Computer Vision",
        "category": "CV",
        "aliases": ["cv", "视觉", "计算机视觉"],
    },
    {
        "id": "object_detection",
        "name": "Object Detection",
        "category": "CV",
        "aliases": ["detection", "目标检测", "检测"],
    },
    {
        "id": "transformer",
        "name": "Transformer",
        "category": "CV",
        "aliases": ["transformers", "vision transformer", "vit"],
    },
    {"id": "detr", "name": "DETR", "category": "CV", "aliases": ["deformable detr"]},
    {"id": "dino", "name": "DINO", "category": "CV", "aliases": ["grounding dino"]},
    {"id": "yolo", "name": "YOLO", "category": "CV", "aliases": ["yolov5", "yolov8", "yolov9"]},
    {"id": "coco", "name": "COCO", "category": "CV", "aliases": ["mscoco", "coco dataset"]},
    {"id": "visdrone", "name": "VisDrone", "category": "CV", "aliases": ["vis-drone", "drone detection"]},
    # CV deploy / acceleration
    {"id": "cuda", "name": "CUDA", "category": "CV", "aliases": ["gpu", "cudnn"]},
    {"id": "tensorrt", "name": "TensorRT", "category": "CV", "aliases": ["trt"]},
    {"id": "onnx", "name": "ONNX", "category": "CV", "aliases": ["onnxruntime", "ort"]},
    {
        "id": "model_deploy",
        "name": "模型部署",
        "category": "CV",
        "aliases": ["部署", "推理服务", "model serving", "serving"],
    },
    # Backend engineering extras
    {"id": "celery", "name": "Celery", "category": "工程", "aliases": ["异步任务", "task queue"]},
    {"id": "nginx", "name": "Nginx", "category": "工程", "aliases": ["反向代理"]},
    {"id": "pytest", "name": "Pytest", "category": "工程", "aliases": ["单元测试", "unit test"]},
    {"id": "ci_cd", "name": "CI/CD", "category": "工程", "aliases": ["github actions", "gitlab ci", "流水线"]},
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
    {"src_id": "llm", "dst_id": "agent", "rel": "requires", "weight": 0.9},
    {"src_id": "prompt", "dst_id": "agent", "rel": "requires", "weight": 0.8},
    {"src_id": "function_calling", "dst_id": "agent", "rel": "requires", "weight": 0.85},
    {"src_id": "rag", "dst_id": "agent", "rel": "co_occurs", "weight": 0.7},
    {"src_id": "vector_db", "dst_id": "rag", "rel": "requires", "weight": 0.85},
    {"src_id": "llm", "dst_id": "rag", "rel": "requires", "weight": 0.8},
    {"src_id": "python", "dst_id": "llamaindex", "rel": "requires", "weight": 0.75},
    {"src_id": "rag", "dst_id": "llamaindex", "rel": "co_occurs", "weight": 0.65},
    {"src_id": "llm", "dst_id": "mcp", "rel": "co_occurs", "weight": 0.6},
    {"src_id": "agent", "dst_id": "langgraph", "rel": "co_occurs", "weight": 0.7},
    {"src_id": "fastapi", "dst_id": "langgraph", "rel": "co_occurs", "weight": 0.5},
    {"src_id": "postgresql", "dst_id": "fastapi", "rel": "co_occurs", "weight": 0.55},
    {"src_id": "redis", "dst_id": "fastapi", "rel": "co_occurs", "weight": 0.5},
    {"src_id": "typescript", "dst_id": "react", "rel": "requires", "weight": 0.7},
    {"src_id": "java", "dst_id": "spring", "rel": "requires", "weight": 0.95},
    {"src_id": "git", "dst_id": "docker", "rel": "co_occurs", "weight": 0.4},
    {"src_id": "linux", "dst_id": "kafka", "rel": "requires", "weight": 0.6},
    # CV chain: pytorch → transformer → detr/dino; opencv → detection → coco/visdrone
    {"src_id": "python", "dst_id": "pytorch", "rel": "requires", "weight": 0.9},
    {"src_id": "python", "dst_id": "tensorflow", "rel": "requires", "weight": 0.85},
    {"src_id": "python", "dst_id": "opencv", "rel": "requires", "weight": 0.8},
    {"src_id": "pytorch", "dst_id": "transformer", "rel": "requires", "weight": 0.88},
    {"src_id": "transformer", "dst_id": "detr", "rel": "requires", "weight": 0.9},
    {"src_id": "transformer", "dst_id": "dino", "rel": "requires", "weight": 0.88},
    {"src_id": "pytorch", "dst_id": "detr", "rel": "requires", "weight": 0.75},
    {"src_id": "pytorch", "dst_id": "dino", "rel": "requires", "weight": 0.75},
    {"src_id": "opencv", "dst_id": "computer_vision", "rel": "requires", "weight": 0.7},
    {"src_id": "computer_vision", "dst_id": "object_detection", "rel": "requires", "weight": 0.85},
    {"src_id": "object_detection", "dst_id": "yolo", "rel": "requires", "weight": 0.8},
    {"src_id": "object_detection", "dst_id": "detr", "rel": "co_occurs", "weight": 0.7},
    {"src_id": "object_detection", "dst_id": "coco", "rel": "requires", "weight": 0.82},
    {"src_id": "object_detection", "dst_id": "visdrone", "rel": "requires", "weight": 0.8},
    {"src_id": "coco", "dst_id": "visdrone", "rel": "co_occurs", "weight": 0.55},
    {"src_id": "yolo", "dst_id": "visdrone", "rel": "co_occurs", "weight": 0.5},
    # CV deploy chain
    {"src_id": "pytorch", "dst_id": "cuda", "rel": "co_occurs", "weight": 0.75},
    {"src_id": "cuda", "dst_id": "tensorrt", "rel": "requires", "weight": 0.82},
    {"src_id": "pytorch", "dst_id": "onnx", "rel": "requires", "weight": 0.78},
    {"src_id": "onnx", "dst_id": "tensorrt", "rel": "co_occurs", "weight": 0.7},
    {"src_id": "onnx", "dst_id": "model_deploy", "rel": "requires", "weight": 0.8},
    {"src_id": "tensorrt", "dst_id": "model_deploy", "rel": "requires", "weight": 0.85},
    {"src_id": "fastapi", "dst_id": "model_deploy", "rel": "co_occurs", "weight": 0.55},
    {"src_id": "object_detection", "dst_id": "model_deploy", "rel": "co_occurs", "weight": 0.6},
    {"src_id": "yolo", "dst_id": "model_deploy", "rel": "co_occurs", "weight": 0.55},
    # Backend extras
    {"src_id": "python", "dst_id": "celery", "rel": "requires", "weight": 0.8},
    {"src_id": "redis", "dst_id": "celery", "rel": "requires", "weight": 0.75},
    {"src_id": "fastapi", "dst_id": "celery", "rel": "co_occurs", "weight": 0.6},
    {"src_id": "linux", "dst_id": "nginx", "rel": "requires", "weight": 0.7},
    {"src_id": "http", "dst_id": "nginx", "rel": "requires", "weight": 0.65},
    {"src_id": "python", "dst_id": "pytest", "rel": "requires", "weight": 0.7},
    {"src_id": "git", "dst_id": "ci_cd", "rel": "requires", "weight": 0.75},
    {"src_id": "docker", "dst_id": "ci_cd", "rel": "co_occurs", "weight": 0.65},
    {"src_id": "pytest", "dst_id": "ci_cd", "rel": "co_occurs", "weight": 0.55},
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
