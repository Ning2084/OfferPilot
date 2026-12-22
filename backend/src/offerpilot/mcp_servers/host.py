"""Runnable MCP host: list / call_tool / read_resource / get_prompt."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from offerpilot.db import SessionLocal
from offerpilot.mcp_servers.catalog import MCP_TOOLS, PROMPTS, list_capabilities
from offerpilot.mcp_servers.faq_seed import search_faq
from offerpilot.models import Application, JobDescription, Resume
from offerpilot.tools.internal import run_tool

_RESUME_RE = re.compile(r"^resume://(?P<user_id>[^/]+)/(?P<kind>current|raw)$")
_JD_RE = re.compile(r"^jd://(?P<user_id>[^/]+)/latest$")
_FAQ_RE = re.compile(r"^faq://(?P<stack>[^/]+)/(?P<topic>[^/]+)$")
_GAP_RE = re.compile(r"^gap://(?P<user_id>[^/]+)/latest$")


def _tool_meta(name: str) -> dict[str, Any] | None:
    for t in MCP_TOOLS:
        if t["name"] == name:
            return t
    return None


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = dict(arguments or {})
    meta = _tool_meta(name)
    if not meta:
        return {"ok": False, "error": f"unknown_tool:{name}"}

    handler = meta.get("handler")
    if handler == "search_faq":
        items = search_faq(args.get("stack"), args.get("topic"), int(args.get("top_k") or 5))
        return {"ok": True, "result": {"items": items, "total": len(items)}}

    if handler == "query_jd":
        user_id = args.get("user_id")
        if not user_id:
            return {"ok": False, "error": "user_id_required"}
        top_k = int(args.get("top_k") or 10)
        role = (args.get("role") or "").strip()
        db = SessionLocal()
        try:
            q = db.query(JobDescription).filter(JobDescription.user_id == UUID(str(user_id)))
            rows = q.order_by(JobDescription.created_at.desc()).limit(50).all()
            items = []
            for r in rows:
                title = r.title or ""
                if role and role.lower() not in (title + " " + (r.raw_text or "")[:200]).lower():
                    continue
                items.append(
                    {
                        "jd_id": str(r.id),
                        "title": r.title,
                        "company": r.company,
                        "stack": (r.parsed or {}).get("stack") or [],
                    }
                )
                if len(items) >= top_k:
                    break
            return {"ok": True, "result": {"items": items, "total": len(items)}}
        finally:
            db.close()

    if handler == "record_application":
        user_id = args.get("user_id")
        company = args.get("company")
        role = args.get("role")
        if not user_id or not company or not role:
            return {"ok": False, "error": "user_id_company_role_required"}
        status = args.get("status") or "applied"
        direction = args.get("direction") or ""
        db = SessionLocal()
        try:
            row = Application(
                user_id=UUID(str(user_id)),
                company=str(company),
                role=str(role),
                status=str(status),
                direction=str(direction),
                note=str(args.get("note") or ""),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return {"ok": True, "result": {"id": str(row.id), "status": row.status}}
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            return {"ok": False, "error": str(exc)}
        finally:
            db.close()

    internal = meta.get("internal") or name
    # map get_salary_range args → estimate_salary
    if name == "get_salary_range":
        mapped = {
            "role": args.get("role") or "后端工程师",
            "city": args.get("city") or "上海",
            "years": args.get("years"),
            "expect": args.get("expect"),
        }
        return run_tool("estimate_salary", mapped)
    return run_tool(internal, args)


def read_resource(uri: str) -> dict[str, Any]:
    m = _RESUME_RE.match(uri)
    if m:
        user_id = m.group("user_id")
        kind = m.group("kind")
        db = SessionLocal()
        try:
            row = (
                db.query(Resume)
                .filter(Resume.user_id == UUID(str(user_id)))
                .order_by(Resume.version.desc())
                .first()
            )
            if not row:
                return {"ok": False, "error": "resume_not_found", "uri": uri}
            if kind == "raw":
                return {
                    "ok": True,
                    "uri": uri,
                    "mimeType": "text/plain",
                    "text": row.file_path or "",
                }
            return {
                "ok": True,
                "uri": uri,
                "mimeType": "application/json",
                "data": {
                    "resume_id": str(row.id),
                    "version": row.version,
                    "parsed": row.parsed,
                    "diagnosis": row.diagnosis,
                },
            }
        finally:
            db.close()

    m = _JD_RE.match(uri)
    if m:
        user_id = m.group("user_id")
        db = SessionLocal()
        try:
            row = (
                db.query(JobDescription)
                .filter(JobDescription.user_id == UUID(str(user_id)))
                .order_by(JobDescription.created_at.desc())
                .first()
            )
            if not row:
                return {"ok": False, "error": "jd_not_found", "uri": uri}
            return {
                "ok": True,
                "uri": uri,
                "mimeType": "application/json",
                "data": {
                    "jd_id": str(row.id),
                    "title": row.title,
                    "parsed": row.parsed,
                    "raw_text": (row.raw_text or "")[:4000],
                },
            }
        finally:
            db.close()

    m = _FAQ_RE.match(uri)
    if m:
        items = search_faq(m.group("stack"), m.group("topic"), top_k=10)
        return {"ok": True, "uri": uri, "mimeType": "application/json", "data": {"items": items}}

    m = _GAP_RE.match(uri)
    if m:
        from offerpilot.services.gap_graph import build_gap_graph

        user_id = m.group("user_id")
        db = SessionLocal()
        try:
            resume = (
                db.query(Resume)
                .filter(Resume.user_id == UUID(str(user_id)))
                .order_by(Resume.version.desc())
                .first()
            )
            jd = (
                db.query(JobDescription)
                .filter(JobDescription.user_id == UUID(str(user_id)))
                .order_by(JobDescription.created_at.desc())
                .first()
            )
            if not resume or not jd:
                return {
                    "ok": False,
                    "error": "resume_or_jd_missing",
                    "uri": uri,
                    "hint": "需先有简历与 JD",
                }
            graph = build_gap_graph(
                db,
                resume.parsed or {},
                jd.parsed or {},
                role_hint=jd.title or "目标岗位",
                user_id=str(user_id),
            )
            return {
                "ok": True,
                "uri": uri,
                "mimeType": "application/json",
                "data": {
                    "resume_id": str(resume.id),
                    "jd_id": str(jd.id),
                    "nodes": graph.get("nodes"),
                    "edges": graph.get("edges"),
                    "gaps": graph.get("gaps"),
                    "learning_path": graph.get("learning_path"),
                    "degraded": graph.get("degraded"),
                    "warnings": graph.get("warnings"),
                },
            }
        finally:
            db.close()

    return {"ok": False, "error": "unsupported_uri", "uri": uri}


def get_prompt(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = dict(arguments or {})
    prompt = next((p for p in PROMPTS if p["name"] == name), None)
    if not prompt:
        return {"ok": False, "error": f"unknown_prompt:{name}"}
    text = prompt.get("template") or ""
    # simple mustache-ish replace
    for k, v in args.items():
        text = text.replace(f"{{{{{k}}}}}", str(v))
    text = re.sub(r"\{\{#[^}]+\}\}.*?\{\{/\w+\}\}", "", text, flags=re.S)
    text = re.sub(r"\{\{[^}]+\}\}", "", text)
    return {
        "ok": True,
        "name": name,
        "description": prompt.get("description"),
        "messages": [{"role": "user", "content": text.strip()}],
    }


def demo_smoke() -> dict[str, Any]:
    caps = list_capabilities()
    faq = call_tool("search_faq", {"stack": "backend", "topic": "redis", "top_k": 2})
    prompt = get_prompt("resume_review", {})
    return {
        "tools": len(caps["tools"]),
        "resources": len(caps["resources"]),
        "prompts": len(caps["prompts"]),
        "search_faq_ok": faq.get("ok"),
        "prompt_ok": prompt.get("ok"),
        "prompt_preview": (prompt.get("messages") or [{}])[0].get("content", "")[:80],
    }


__all__ = [
    "list_capabilities",
    "call_tool",
    "read_resource",
    "get_prompt",
    "demo_smoke",
]
