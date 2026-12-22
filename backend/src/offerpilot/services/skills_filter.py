"""Distinguish real tech skills from datasets / paper model names / benchmarks."""

from __future__ import annotations

import re

# Datasets, benchmarks, competition names — not engineering skills
_DATASET_OR_BENCH = {
    "coco",
    "mscoco",
    "ms-coco",
    "voc",
    "pascal",
    "pascalvoc",
    "imagenet",
    "cifar",
    "cifar10",
    "cifar100",
    "mnist",
    "fashionmnist",
    "visdrone",
    "kitti",
    "nuscenes",
    "waymo",
    "cityscapes",
    "ade20k",
    "lvis",
    "objects365",
    "openimages",
    "flickr",
    "flickr30k",
    "squad",
    "glue",
    "superglue",
    "mmlu",
    "hellaswag",
    "dotav1",
    "dota",
    "hrsc",
    "ucas",
    "nwpu",
    "diou",
}

# Detector / architecture paper names often listed as "skills" by mistake
_PAPER_MODEL = {
    "detr",
    "dino",
    "deformable-detr",
    "deformabledetr",
    "maskrcnn",
    "fasterrcnn",
    "faster-rcnn",
    "mask-rcnn",
    "yolov3",
    "yolov4",
    "yolov5",
    "yolov7",
    "yolov8",
    "yolo",
    "ssd",
    "retinanet",
    "centernet",
    "fcos",
    "swin",
    "swintransformer",
    "vit",
    "beit",
    "mae",
    "clip",
    "sam",
    "segmentanything",
    "resnet",
    "resnet50",
    "resnet101",
    "vgg",
    "alexnet",
    "efficientnet",
    "mobilenet",
    "unet",
    "transformer",  # alone usually means the paper arch, not a stack skill
}

# Prefer keeping these even if short / ambiguous
_TECH_ALLOW = {
    "python",
    "java",
    "golang",
    "go",
    "c++",
    "cpp",
    "c#",
    "csharp",
    "javascript",
    "typescript",
    "js",
    "ts",
    "rust",
    "scala",
    "kotlin",
    "swift",
    "php",
    "ruby",
    "pytorch",
    "tensorflow",
    "keras",
    "jax",
    "mxnet",
    "onnx",
    "opencv",
    "sklearn",
    "scikit-learn",
    "numpy",
    "pandas",
    "fastapi",
    "flask",
    "django",
    "spring",
    "springboot",
    "redis",
    "mysql",
    "postgresql",
    "postgres",
    "mongodb",
    "elasticsearch",
    "kafka",
    "rabbitmq",
    "docker",
    "kubernetes",
    "k8s",
    "linux",
    "git",
    "linux",
    "nginx",
    "react",
    "vue",
    "angular",
    "node",
    "nodejs",
    "nextjs",
    "grpc",
    "http",
    "rest",
    "graphql",
    "cuda",
    "tensorrt",
    "triton",
    "langchain",
    "llamaindex",
    "huggingface",
    "transformers",  # HF library — keep (distinct from bare "Transformer")
    "spark",
    "hadoop",
    "airflow",
    "fastapi",
    "uvicorn",
    "celery",
}


def _norm(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.replace(" ", "").replace("_", "").replace("·", "")
    return s


def is_tech_skill(name: str) -> bool:
    """True if name looks like an engineering / stack skill worth showing."""
    raw = (name or "").strip()
    if not raw or len(raw) > 32:
        return False
    key = _norm(raw)
    if not key or key in {"none", "null", "n/a"}:
        return False
    if key in _TECH_ALLOW:
        return True
    if key in _DATASET_OR_BENCH or key in _PAPER_MODEL:
        return False
    # COCO2017 / DETR-DC5 style
    if re.fullmatch(r"(coco|voc|imagenet|cifar|visdrone|kitti|dota)[\w\-]*", key):
        return False
    if re.fullmatch(r"(yolo|detr|dino|resnet|vit|swin|bert|gpt)[\w\-]*", key):
        return False
    # Chinese soft skills / filler
    if re.search(r"沟通|抗压|责任心|团队合作|学习能力|吃苦", raw):
        return False
    # Prefer tokens that look like stack: letters/digits/#/+/
    if re.search(r"[A-Za-z]", raw) or re.search(
        r"编程|开发|框架|数据库|中间件|容器|微服务|算法工程|后端|前端|运维", raw
    ):
        # still drop pure model/dataset if matched above
        return True
    return False


def filter_tech_skills(skills: list[str] | None, *, limit: int = 20) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for s in skills or []:
        name = str(s).strip()
        if not name or not is_tech_skill(name):
            continue
        k = _norm(name)
        if k in seen:
            continue
        seen.add(k)
        out.append(name)
        if len(out) >= limit:
            break
    return out


def filter_tech_skill_map(skills: dict[str, str] | None, *, limit: int = 20) -> dict[str, str]:
    if not isinstance(skills, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in skills.items():
        key = str(k).strip()
        if not key or not is_tech_skill(key):
            continue
        level = "" if v is None else str(v).strip()
        if level in {"None", "null"}:
            level = "熟悉"
        out[key] = level or "熟悉"
        if len(out) >= limit:
            break
    return out


HUMAN_STAGES = {
    "求职中",
    "面试中",
    "校招",
    "社招",
    "转行",
    "准备中",
    "已拿offer",
    "暂缓",
}

_SKILL_AS_STAGE = {
    "mock_interview",
    "resume_diagnose",
    "jd_analyze",
    "gap_graph",
    "salary_plan",
    "application_review",
    "resume_rewrite",
    "session",
    "模拟面试",
    "简历诊断",
    "岗位匹配",
    "差距图谱",
    "薪资测算",
    "投递复盘",
    "简历改写",
}


def normalize_human_stage(stage: str | None, *, default: str = "求职中") -> str:
    s = (stage or "").strip()
    if not s or s in _SKILL_AS_STAGE or s.lower() in _SKILL_AS_STAGE:
        return default
    if s in HUMAN_STAGES:
        return s
    # reject snake_case module ids
    if re.fullmatch(r"[a-z][a-z0-9_]+", s):
        return default
    return s[:32]
