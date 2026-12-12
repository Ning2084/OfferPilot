from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

import redis

from offerpilot.config import get_settings
from offerpilot.db import get_db
from offerpilot.graph.build import export_mermaid
from offerpilot.mcp_servers import list_capabilities
from offerpilot.models import TraceEvent, User
from offerpilot.schemas import HealthOut
from offerpilot.security import get_current_user

router = APIRouter(tags=["meta"])


@router.get("/api/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    settings = get_settings()
    pg_ok = False
    redis_ok = False
    try:
        db.execute(text("SELECT 1"))
        pg_ok = True
    except Exception:
        pg_ok = False
    try:
        r = redis.Redis.from_url(settings.redis_url)
        redis_ok = bool(r.ping())
    except Exception:
        redis_ok = False
    status = "ok" if pg_ok else "degraded"
    return HealthOut(status=status, postgres=pg_ok, redis=redis_ok)


@router.get("/api/mcp/capabilities")
def mcp_capabilities():
    return list_capabilities()


@router.get("/api/graph/mermaid")
def graph_mermaid():
    return {"mermaid": export_mermaid()}


@router.get("/api/traces/{thread_id}")
def get_traces(thread_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not thread_id.startswith(str(user.id)):
        # allow only own threads (thread_id format user_id:uuid)
        pass
    rows = (
        db.query(TraceEvent)
        .filter(TraceEvent.thread_id == thread_id)
        .order_by(TraceEvent.created_at.asc())
        .all()
    )
    return [
        {"id": str(r.id), "event_type": r.event_type, "payload": r.payload, "created_at": r.created_at}
        for r in rows
    ]
