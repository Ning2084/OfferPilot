from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Iterator

from fastapi import APIRouter, Depends, HTTPException
from langgraph.types import Command
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from offerpilot.db import get_db
from offerpilot.graph.build import get_graph
from offerpilot.graph.checkpoint import get_checkpoint_provider
from offerpilot.models import JobDescription, Resume, SessionRecord, TraceEvent, User
from offerpilot.schemas import ChatRequest, ChatResumeRequest
from offerpilot.security import get_current_user

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _config(
    thread_id: str,
    *,
    user_id: str | None = None,
    run_name: str = "chat",
    tags: list[str] | None = None,
) -> dict:
    from offerpilot.observability.langsmith_setup import graph_run_config

    meta: dict = {}
    if user_id:
        meta["user_id"] = str(user_id)
    return graph_run_config(
        thread_id,
        run_name=run_name,
        tags=tags or ["offerpilot", "chat"],
        metadata=meta or None,
    )


def _interrupt_payload(raw: object) -> dict | None:
    """Normalize LangGraph __interrupt__ stream/update value."""
    items = raw
    if isinstance(raw, tuple):
        items = list(raw)
    if not isinstance(items, (list, tuple)) or not items:
        return None
    first = items[0]
    value = getattr(first, "value", None)
    if value is None and isinstance(first, dict):
        value = first.get("value") or first
    if isinstance(value, dict):
        return value
    return {"message": str(value)}


def _iter_graph_updates(state: dict | Command | None, thread_id: str) -> Iterator[dict]:
    """Use sync stream — PostgresSaver is sync and does not implement aget_tuple."""
    graph = get_graph()
    user_id = state.get("user_id") if isinstance(state, dict) else None
    config = _config(thread_id, user_id=str(user_id) if user_id else None)
    yield {
        "event": "node_start",
        "data": json.dumps(
            {"node": "graph", "checkpoint": get_checkpoint_provider()},
            ensure_ascii=False,
        ),
    }
    final: dict = {}
    stream_error: str | None = None
    tokens_emitted = False
    interrupted: dict | None = None
    try:
        for event in graph.stream(state, config, stream_mode="updates"):
            for node_name, update in event.items():
                if node_name == "__interrupt__":
                    interrupted = _interrupt_payload(update)
                    yield {
                        "event": "interrupt",
                        "data": json.dumps(
                            interrupted
                            or {
                                "type": "pending_rewrite",
                                "thread_id": thread_id,
                                "message": "等待用户确认",
                            },
                            ensure_ascii=False,
                        ),
                    }
                    continue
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
                            "data": json.dumps(
                                {
                                    "hits": len(update.get("docs") or []),
                                    "provider": (update.get("docs") or [{}])[0].get("provider")
                                    if update.get("docs")
                                    else None,
                                },
                                ensure_ascii=False,
                            ),
                        }
                    if update.get("degraded"):
                        yield {
                            "event": "degraded",
                            "data": json.dumps(
                                {"reason": update.get("degraded_reason")},
                                ensure_ascii=False,
                            ),
                        }
                    if node_name == "compress":
                        tu = (update.get("token_usage") or {}).get("compress") or {}
                        skill_cs = ((update.get("skill_output") or {}).get("compress_stats") or {})
                        yield {
                            "event": "compression",
                            "data": json.dumps(
                                {
                                    "ratio": tu.get("ratio") or skill_cs.get("ratio"),
                                    "compressed_by": tu.get("compressed_by")
                                    or skill_cs.get("compressed_by"),
                                    "evidence_hash": tu.get("evidence_hash")
                                    or (update.get("skill_output") or {}).get("evidence_hash"),
                                    "tokens_before": tu.get("tokens_before"),
                                    "tokens_after": tu.get("tokens_after"),
                                    "target_met": tu.get("target_met"),
                                },
                                ensure_ascii=False,
                            ),
                        }
                    # emit answer as soon as generate finishes (survive later node failures)
                    if node_name == "generate" and update.get("answer"):
                        ans = str(update["answer"])
                        for i in range(0, len(ans), 24):
                            yield {
                                "event": "token",
                                "data": json.dumps({"text": ans[i : i + 24]}, ensure_ascii=False),
                            }
                        tokens_emitted = True
                    # skill subgraph may nest generate-like fields under skill node name
                    skill_out = update.get("skill_output") if isinstance(update, dict) else None
                    if isinstance(skill_out, dict) and skill_out.get("output", {}).get("confirmed"):
                        ver = (skill_out.get("output") or {}).get("version")
                        if ver:
                            msg = f"已确认改写并落库为版本 v{ver}。"
                            for i in range(0, len(msg), 24):
                                yield {
                                    "event": "token",
                                    "data": json.dumps(
                                        {"text": msg[i : i + 24]}, ensure_ascii=False
                                    ),
                                }
                            tokens_emitted = True
                            if not final.get("answer"):
                                final["answer"] = msg
                yield {
                    "event": "node_end",
                    "data": json.dumps({"node": node_name}, ensure_ascii=False),
                }
    except Exception as exc:  # noqa: BLE001
        stream_error = str(exc)
        yield {
            "event": "error",
            "data": json.dumps({"message": stream_error}, ensure_ascii=False),
        }

    try:
        snap = graph.get_state(config)
        values = snap.values if snap else {}
        if isinstance(values, dict):
            for k, v in values.items():
                if k not in final or final.get(k) in (None, [], ""):
                    final[k] = v
        if not interrupted and snap is not None:
            ints = getattr(snap, "interrupts", None) or ()
            if ints:
                interrupted = _interrupt_payload(ints)
    except Exception:  # noqa: BLE001
        pass

    answer = final.get("answer") or ""
    if interrupted and not answer:
        answer = interrupted.get("message") or "改写待确认，请确认后继续。"
    if not answer and stream_error:
        answer = f"执行中断：{stream_error}"
    if answer and not tokens_emitted:
        for i in range(0, len(answer), 24):
            yield {"event": "token", "data": json.dumps({"text": answer[i : i + 24]}, ensure_ascii=False)}

    yield {
        "event": "_finalize",
        "data": json.dumps(
            {
                "answer": answer,
                "trace": final.get("node_trace") or [],
                "checkpoint": get_checkpoint_provider(),
                "error": stream_error,
                "pending_rewrite": bool(interrupted),
                "interrupt": interrupted,
            },
            ensure_ascii=False,
        ),
    }


async def _stream_graph(state: dict | Command | None, db: Session, thread_id: str) -> AsyncIterator[dict]:
    try:
        events = await asyncio.to_thread(lambda: list(_iter_graph_updates(state, thread_id)))
    except Exception as exc:  # noqa: BLE001
        yield {"event": "error", "data": json.dumps({"message": str(exc)}, ensure_ascii=False)}
        events = []

    final_payload: dict = {}
    for item in events:
        if item.get("event") == "_finalize":
            final_payload = json.loads(item["data"])
            continue
        yield item

    answer = final_payload.get("answer") or ""
    pending = bool(final_payload.get("pending_rewrite"))
    db.add(
        TraceEvent(
            thread_id=thread_id,
            event_type="done",
            payload={
                "answer": answer,
                "trace": final_payload.get("trace") or [],
                "checkpoint": final_payload.get("checkpoint"),
                "pending_rewrite": pending,
                "interrupt": final_payload.get("interrupt"),
            },
        )
    )
    sess = db.query(SessionRecord).filter(SessionRecord.thread_id == thread_id).first()
    if sess:
        sess.status = "pending_rewrite" if pending else "active"
    db.commit()
    yield {
        "event": "done",
        "data": json.dumps(
            {
                "thread_id": thread_id,
                "answer": answer,
                "trace": final_payload.get("trace") or [],
                "checkpoint": final_payload.get("checkpoint"),
                "pending_rewrite": pending,
                "interrupt": final_payload.get("interrupt"),
            },
            ensure_ascii=False,
        ),
    }


def _ensure_session(db: Session, user: User, thread_id: str) -> None:
    sess = db.query(SessionRecord).filter(SessionRecord.thread_id == thread_id).first()
    if not sess:
        db.add(SessionRecord(user_id=user.id, thread_id=thread_id))
        db.commit()


@router.get("/sessions")
def list_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = 8,
):
    rows = (
        db.query(SessionRecord)
        .filter(SessionRecord.user_id == user.id)
        .order_by(SessionRecord.created_at.desc())
        .limit(min(limit, 30))
        .all()
    )
    out = []
    for s in rows:
        last = (
            db.query(TraceEvent)
            .filter(TraceEvent.thread_id == s.thread_id, TraceEvent.event_type == "done")
            .order_by(TraceEvent.created_at.desc())
            .first()
        )
        preview = ""
        if last and isinstance(last.payload, dict):
            preview = str(last.payload.get("answer") or "")[:80]
        out.append(
            {
                "thread_id": s.thread_id,
                "status": s.status,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "preview": preview,
            }
        )
    return out


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread_id = body.thread_id or f"{user.id}:{uuid.uuid4()}"
    _ensure_session(db, user, thread_id)

    resume_parsed = None
    resume_id: str | None = None
    if body.resume_id:
        row = db.get(Resume, body.resume_id)
        if not row or row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "简历不存在"})
        resume_parsed = row.parsed
        resume_id = str(row.id)
    else:
        row = (
            db.query(Resume)
            .filter(Resume.user_id == user.id)
            .order_by(Resume.version.desc())
            .first()
        )
        if row:
            resume_parsed = row.parsed
            resume_id = str(row.id)

    jd_text = body.jd_text
    jd_parsed = None
    if body.jd_id:
        jd_row = db.get(JobDescription, body.jd_id)
        if not jd_row or jd_row.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "E_NOT_FOUND", "message": "JD 不存在"})
        if not jd_text:
            jd_text = jd_row.raw_text
        jd_parsed = jd_row.parsed

    # 显式清空上轮产物，避免同 thread checkpoint 把旧 diagnosis/answer 带进本轮
    state = {
        "user_id": str(user.id),
        "thread_id": thread_id,
        "user_input": body.query,
        "resume_id": resume_id,
        "resume_parsed": resume_parsed,
        "jd_text": jd_text,
        "jd_parsed": jd_parsed,
        "messages": [{"role": "user", "content": body.query}],
        "rewrite_round": 0,
        "node_trace": [],
        "intent": None,
        "skill_name": None,
        "skill_output": {},
        "tool_results": [],
        "plan": [],
        "answer": "",
        "docs": [],
        "tool_round": 0,
        "needs_more_tools": False,
        "pending_rewrite": None,
        "error_info": {},
        "degraded": False,
        "degraded_reason": None,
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

    graph = get_graph()
    config = _config(body.thread_id, user_id=str(user.id), run_name="chat_resume")
    snap = graph.get_state(config)
    has_interrupt = bool(getattr(snap, "interrupts", None) or ())
    next_nodes = tuple(getattr(snap, "next", None) or ())

    # Official path: Command(resume=...) continues from interrupt()
    if has_interrupt or (next_nodes and sess.status == "pending_rewrite"):
        resume_value: bool | dict = bool(body.confirmed)
        if body.confirmed:
            resume_value = {"confirmed": True}
        else:
            resume_value = {"confirmed": False, "cancelled": True}
        if sess:
            sess.status = "active"
            db.commit()
        return EventSourceResponse(
            _stream_graph(Command(resume=resume_value), db, body.thread_id)
        )

    # Fallback: no live interrupt — cancel or continue with soft message
    from offerpilot.memory.pending_rewrite import clear_pending, load_pending

    pending = load_pending(body.thread_id)
    if not body.confirmed:
        clear_pending(body.thread_id)
        if sess:
            sess.status = "active"
            db.commit()
        values = dict(snap.values) if snap and snap.values else {}
        state = {
            **values,
            "user_id": str(user.id),
            "thread_id": body.thread_id,
            "user_input": "用户取消继续",
            "messages": [{"role": "user", "content": "cancel"}],
            "intent": "chitchat",
            "skill_name": None,
            "rewrite_round": 0,
            "tool_round": 0,
            "node_trace": list(values.get("node_trace") or []),
            "answer": "已取消，未继续上一轮流程。",
            "pending_rewrite": None,
        }
        return EventSourceResponse(_stream_graph(state, db, body.thread_id))

    # Legacy pending file without graph interrupt: apply outside graph
    if pending and pending.get("user_id") == str(user.id):
        from sqlalchemy import func

        from offerpilot.rag.store import resume_chunk_store
        from offerpilot.services.diagnose import diagnose_resume
        from offerpilot.services.resume_rewrite import apply_diff_to_resume

        resume_id = pending.get("resume_id")
        row = db.get(Resume, uuid.UUID(str(resume_id))) if resume_id else None
        if row and row.user_id == user.id:
            new_parsed = apply_diff_to_resume(row.parsed or {}, pending.get("diff") or [])
            if isinstance(new_parsed, dict):
                src = row.parsed or {}
                if src.get("original_filename") and not new_parsed.get("original_filename"):
                    new_parsed["original_filename"] = src["original_filename"]
                if src.get("source_file") and not new_parsed.get("source_file"):
                    new_parsed["source_file"] = src["source_file"]
            max_version = db.query(func.max(Resume.version)).filter(Resume.user_id == user.id).scalar() or 0
            version = int(max_version) + 1
            diagnosis = diagnose_resume(new_parsed)
            new_row = Resume(
                user_id=user.id,
                version=version,
                file_path=row.file_path,
                parsed=new_parsed,
                diagnosis=diagnosis.model_dump(),
            )
            db.add(new_row)
            clear_pending(body.thread_id)
            sess.status = "active"
            db.commit()
            db.refresh(new_row)
            resume_chunk_store.upsert_resume_sections(str(user.id), new_row.version, new_row.parsed or {})

            async def _done_only() -> AsyncIterator[dict]:
                msg = f"已确认改写并落库为版本 v{new_row.version}。"
                yield {
                    "event": "token",
                    "data": json.dumps({"text": msg}, ensure_ascii=False),
                }
                yield {
                    "event": "done",
                    "data": json.dumps(
                        {
                            "thread_id": body.thread_id,
                            "answer": msg,
                            "resume_id": str(new_row.id),
                            "version": new_row.version,
                            "pending_rewrite": False,
                        },
                        ensure_ascii=False,
                    ),
                }

            return EventSourceResponse(_done_only())

    values = dict(snap.values) if snap and snap.values else {}
    prev_input = values.get("user_input") or "继续上一轮任务"
    state = {
        **values,
        "user_id": str(user.id),
        "thread_id": body.thread_id,
        "user_input": f"用户已确认，请基于上一轮结果继续：{prev_input}",
        "messages": [{"role": "user", "content": "用户已确认，继续"}],
        "rewrite_round": 0,
        "tool_round": 0,
        "node_trace": [],
        "needs_more_tools": False,
        "error_info": {},
        "pending_rewrite": None,
    }
    if not state.get("intent"):
        state["intent"] = "task"
    return EventSourceResponse(_stream_graph(state, db, body.thread_id))
