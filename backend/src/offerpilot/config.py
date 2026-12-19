from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(_ENV_PATH), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "OfferPilot"
    secret_key: str = "dev-secret-change-me"
    access_token_expire_minutes: int = 60 * 24 * 7
    postgres_uri: str = "postgresql+psycopg://postgres:postgres@localhost:5432/offerpilot"
    checkpoint_postgres_uri: str = ""
    redis_url: str = "redis://localhost:6379/0"
    chroma_dir: str = str(Path(__file__).resolve().parents[3] / "data" / "chroma")
    # Optional remote Chroma (recommended on Windows): e.g. http://127.0.0.1:8000
    chroma_http_url: str = ""
    raw_dir: str = str(Path(__file__).resolve().parents[3] / "data" / "raw")

    # DeepSeek / OpenAI-compatible
    deepseek_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.deepseek.com"
    # Official IDs: deepseek-flash | deepseek-v4-pro（deepseek-chat 已于 2026-07 退役）
    llm_model: str = "deepseek-flash"

    tool_timeout_sec: int = 20
    tool_retry_max: int = 2
    tool_retry_base_delay_sec: float = 0.35
    max_tool_rounds: int = 2
    circuit_fail_threshold: int = 5
    circuit_window_sec: int = 60
    circuit_open_sec: int = 30
    compress_threshold_chars: int = 4000
    compress_force_chars: int = 2000
    compress_target_ratio: float = 0.4
    compress_cache_ttl_sec: int = 86400
    # RAG embedding: hash (offline) | http | bge — production prefers http|bge
    embedding_mode: str = "hash"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 384
    embedding_base_url: str = ""
    # RAG rerank: lexical (offline) | bge | http | none — production prefers bge|http
    rerank_mode: str = "lexical"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_base_url: str = ""
    rag_recall_k: int = 20
    rag_rrf_k: int = 60
    # Resume PDF: winocr → rule layout Markdown; text-layer→heuristic MD fallback
    resume_ocr_enabled: bool = True
    resume_ocr_dpi_scale: float = 1.5
    resume_ocr_max_pages: int = 6
    resume_ocr_min_chars: int = 40
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # When false (default): graph failure returns degraded/error, no silent service re-run.
    allow_service_fallback: bool = False
    # When true: startup/meta warn if no LLM key (rules-only is not SOP happy path).
    require_llm: bool = False

    # LangSmith (SOP §11.6) — no key ⇒ tracing forced off at startup
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "offerpilot"
    langsmith_endpoint: str = ""

    @model_validator(mode="after")
    def _normalize_llm(self) -> Settings:
        if not self.openai_base_url:
            self.openai_base_url = "https://api.deepseek.com"
        legacy = {"deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}
        if not self.llm_model or self.llm_model.strip() in legacy:
            self.llm_model = "deepseek-flash"
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def llm_api_key(self) -> str:
        return (self.deepseek_api_key or self.openai_api_key or "").strip()

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key)

    @property
    def service_fallback_allowed(self) -> bool:
        raw = os.getenv("OP_ALLOW_SERVICE_FALLBACK", "").strip().lower()
        if raw in {"1", "true", "yes", "on"}:
            return True
        if raw in {"0", "false", "no", "off"}:
            return False
        return bool(self.allow_service_fallback)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def _upsert_env_file(updates: dict[str, str]) -> None:
    """Best-effort persist LLM keys into backend/.env for process restarts."""
    path = _ENV_PATH
    lines: list[str] = []
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=", line)
        if m and m.group(1) in updates:
            key = m.group(1)
            out.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            out.append(line)
    for key, val in updates.items():
        if key not in seen:
            out.append(f"{key}={val}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def update_llm_settings(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    persist: bool = True,
) -> Settings:
    """Hot-update LLM env for the running process; optionally write backend/.env."""
    file_updates: dict[str, str] = {}
    if api_key is not None:
        key = api_key.strip()
        os.environ["DEEPSEEK_API_KEY"] = key
        file_updates["DEEPSEEK_API_KEY"] = key
    if base_url is not None:
        url = base_url.strip() or "https://api.deepseek.com"
        os.environ["OPENAI_BASE_URL"] = url
        file_updates["OPENAI_BASE_URL"] = url
    if model is not None:
        mid = model.strip() or "deepseek-flash"
        os.environ["LLM_MODEL"] = mid
        file_updates["LLM_MODEL"] = mid
    if persist and file_updates:
        try:
            _upsert_env_file(file_updates)
        except OSError:
            pass
    get_settings.cache_clear()
    return get_settings()


# Tools that call the configured chat model when a key is present
LLM_TOOL_USES: list[dict[str, str]] = [
    {"tool": "parse_resume", "usage": "简历结构化解析"},
    {"tool": "diagnose_resume", "usage": "简历问题诊断润色"},
    {"tool": "extract_skills", "usage": "技能抽取"},
    {"tool": "analyze_jd", "usage": "岗位要求解析"},
    {"tool": "match_resume_jd", "usage": "匹配差距文案润色"},
    {"tool": "build_gap_graph", "usage": "差距图谱建议润色"},
    {"tool": "gen_questions", "usage": "模拟面试出题"},
    {"tool": "score_answer", "usage": "面试作答评分"},
    {"tool": "plan_mock_interview", "usage": "面试计划（同出题模型）"},
    {"tool": "estimate_salary", "usage": "薪资话术润色"},
    {"tool": "rewrite_resume", "usage": "简历改写"},
    {"tool": "review_applications", "usage": "投递复盘润色"},
    {"tool": "chat_generate", "usage": "工作台对话生成"},
    {"tool": "rewrite_query", "usage": "检索查询改写"},
]
