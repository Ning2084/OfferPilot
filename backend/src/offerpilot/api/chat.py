from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from offerpilot.db import get_db
from offerpilot.graph.build import get_graph
from offerpilot.models import JobDescription, Resume, SessionRecord, TraceEvent, User
from offerpilot.schemas import ChatRequest, ChatResumeRequest
from offerpilot.security import get_current_user

router = APIRouter(prefix="/api/chat", tags=["chat"])


async def _stream_graph(state: dict, db: Session, thread_id: str) -> AsyncIterator[dict]:
    graph = get_graph()
    yield {"event": "node_start", "data": json.dumps({"node": "graph"}, ensure_ascii=False)}

    final: dict = {}
    async for event in graph.astream(state, stream_mode="updates"):
        for node_name, update in event.items():
            yield {
                "event": "node_start",
                "data": json.dumps({"node": node_name}, ensure_ascii=False),
            }
            if isinstance(update, dict):
                final.update(update)
                if update.get("tool_results"):
                    for tr in update["tool_results"]:
                        yield {
                            "event": "tool_call",
                            "data": json.dumps(
                                {"tool": tr.get("tool"), "ok": tr.get("ok")},
                                ensure_ascii=False,
                            ),
                        }
                if "docs" in update:
                    yield {
                        "event": "retrieval",
                        "data": json.dumps({"hits": len(update.get("docs") or [])}, ensure_ascii=False),
                    }
                if update.get("degraded"):
                    yield {
                        "event": "degraded",
                        "data": json.dumps(
                            {"reason": update.get("degraded_reason")},
                            ensure_ascii=False,
                        ),
                    }
            yield {
                "event": "node_end",
                "data": json.dumps({"node": node_name}, ensure_ascii=False),
            }

    answer = final.get("answer") or ""
    for i in range(0, len(answer), 24):
        yield {"event": "token", "data": json.dumps({"text": answer[i : i + 24]}, ensure_ascii=False)}

    db.add(
        TraceEvent(
            thread_id=thread_id,
            event_type="done",
            payload={"answer": answer, "trace": final.get("node_trace") or []},
        )
    )
    db.commit()
    yield {
        "event": "done",
        "data": json.dumps(
            {"thread_id": thread_id, "answer": answer, "trace": final.get("node_trace") or []},
            ensure_ascii=False,
        ),
    }


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread_id = body.thread_id or f"{user.id}:{uuid.uuid4()}"
    sess = db.query(SessionRecord).filter(SessionRecord.thread_id == thread_id).first()
    if not sess:
        db.add(SessionRecord(user_id=user.id, thread_id=thread_id))
        db.commit()

    resume_parsed = None
    if body.resume_id:
        row = db.get(Resume, body.resume_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
        resume_parsed = row.parsed
    else:
        row = (
            db.query(Resume)
            .filter(Resume.user_id == user.id)
            .order_by(Resume.version.desc())
            .first()
        )
        if row:
            resume_parsed = row.parsed

    jd_text = body.jd_text
    jd_parsed = None
    if body.jd_id:
        jd_row = db.get(JobDescription, body.jd_id)
        if not jd_row or jd_row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        if not jd_text:
            jd_text = jd_row.raw_text
        jd_parsed = jd_row.parsed

    state = {
        "user_id": str(user.id),
        "thread_id": thread_id,
        "user_input": body.query,
        "resume_parsed": resume_parsed,
        "jd_text": jd_text,
        "jd_parsed": jd_parsed,
        "messages": [{"role": "user", "content": body.query}],
        "rewrite_round": 0,
        "node_trace": [],
    }
    if body.intent_hint == "gap_graph":
        state["skill_name"] = "gap_graph"
        state["intent"] = "task"
    return EventSourceResponse(_stream_graph(state, db, thread_id))


@router.post("/resume")
async def chat_resume(
    body: ChatResumeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sess = db.query(SessionRecord).filter(SessionRecord.thread_id == body.thread_id).first()
    if not sess or sess.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "会话不存在"})
    # Minimal interrupt resume: re-run a confirmation acknowledgement path
    state = {
        "user_id": str(user.id),
        "thread_id": body.thread_id,
        "user_input": "用户已确认，继续" if body.confirmed else "用户取消",
        "messages": [{"role": "user", "content": "resume"}],
        "intent": "chitchat",
        "rewrite_round": 0,
        "node_trace": [],
    }
    return EventSourceResponse(_stream_graph(state, db, body.thread_id))
