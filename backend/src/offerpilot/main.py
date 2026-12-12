from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from offerpilot.api import auth, chat, gap, interview, jd, meta, profile, resume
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
app.include_router(chat.router)
app.include_router(profile.router)
app.include_router(meta.router)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    db = SessionLocal()
    try:
        seed_skill_graph(db)
    finally:
        db.close()
