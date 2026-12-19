from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from offerpilot.api import application, auth, chat, gap, interview, jd, mcp, meta, profile, resume, salary
from offerpilot.api import eval as eval_api
from offerpilot.config import get_settings
from offerpilot.db import SessionLocal, init_db
from offerpilot.services.skill_graph_seed import seed_skill_graph

settings = get_settings()
Path(settings.raw_dir).mkdir(parents=True, exist_ok=True)
Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(resume.router)
app.include_router(jd.router)
app.include_router(gap.router)
app.include_router(interview.router)
app.include_router(salary.router)
app.include_router(application.router)
app.include_router(chat.router)
app.include_router(profile.router)
app.include_router(mcp.router)
app.include_router(eval_api.router)
app.include_router(meta.router)


@app.on_event("startup")
def on_startup() -> None:
    import logging
    import os
    import threading

    log = logging.getLogger("offerpilot.startup")
    init_db()
    # P2: fail fast unless PostgresSaver/Store ready (or OP_ALLOW_MEMORY_CHECKPOINTER=1)
    from offerpilot.graph.build import reset_graph
    from offerpilot.graph.checkpoint import get_checkpointer, get_store

    get_checkpointer()
    get_store()
    reset_graph()

    from offerpilot.observability.langsmith_setup import configure_langsmith

    ls = configure_langsmith()
    if ls.get("enabled"):
        log.info("LangSmith enabled project=%s", ls.get("project"))

    db = SessionLocal()
    try:
        seed_skill_graph(db)
    finally:
        db.close()

    # P3 RAG seed is idempotent but can block reload windows → Bad Gateway on auth.
    # Run in background so /api/auth|/api/health accept traffic ASAP after restart.
    def _seed_rag_bg() -> None:
        try:
            from offerpilot.rag.seed_knowledge import seed_rag_corpus

            seed_rag_corpus(force=False)
        except Exception as exc:  # noqa: BLE001
            log.warning("RAG corpus seed skipped: %s", exc)

    threading.Thread(target=_seed_rag_bg, name="seed-rag", daemon=True).start()

    s = get_settings()
    require_llm = bool(s.require_llm) or (
        os.getenv("OP_REQUIRE_LLM", "").strip().lower() in {"1", "true", "yes"}
    )
    if not s.llm_enabled:
        msg = "未配置 DEEPSEEK_API_KEY/OPENAI_API_KEY：工具将走规则路径（非 SOP 主路径）"
        if require_llm:
            log.error("OP_REQUIRE_LLM=1 且无 Key：%s", msg)
        else:
            log.warning(msg)
    if s.embedding_mode == "hash" or s.rerank_mode == "lexical":
        log.warning(
            "RAG 离线默认 embedding=%s rerank=%s；生产建议 http|bge（见 .env.example）",
            s.embedding_mode,
            s.rerank_mode,
        )
    if s.service_fallback_allowed:
        log.warning("OP_ALLOW_SERVICE_FALLBACK 已开启：图失败会静默改走 service（验收默认应关闭）")
    log.info("API ready on port (see README); prefer --reload-dir src to avoid Bad Gateway flaps")
