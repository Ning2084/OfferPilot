from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from offerpilot.db import SessionLocal
from offerpilot.memory.profile_store import reflect_write
from offerpilot.models import Application
from offerpilot.services.application_review import review_applications
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.services.gap_graph import build_gap_graph
from offerpilot.services.jd_analyze import analyze_jd, match_resume_jd
from offerpilot.services.llm import llm_ready, safe_chat_json
from offerpilot.services.mock_interview import build_question_plan, score_answer
from offerpilot.services.parse_resume import parse_resume_file
from offerpilot.services.resume_rewrite import rewrite_resume_bullets
from offerpilot.services.salary_plan import estimate_salary


class ParseResumeArgs(BaseModel):
    file_path: str
    user_id: str
    version: int = 1


class DiagnoseArgs(BaseModel):
    parsed: dict[str, Any]
    jd_text: str | None = None


class AnalyzeJdArgs(BaseModel):
    raw_text: str


class MatchResumeJdArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    polish: bool = True
    retrieve: bool = True


class BuildGapGraphArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    role_hint: str | None = None
    user_id: str | None = None
    match_gaps: list[dict[str, Any]] | None = None
    match_preview: dict[str, Any] | None = None


class PlanMockInterviewArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    difficulty: str = "medium"
    role_hint: str | None = None


class EstimateSalaryArgs(BaseModel):
    role: str = "后端工程师"
    city: str = "上海"
    years: float | None = 3
    expect: float | None = None
    level: str | None = None


class ExtractSkillsArgs(BaseModel):
    text: str


class GenQuestionsArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    n: int = 4
    difficulty: str = "medium"


class ScoreAnswerArgs(BaseModel):
    question: str
    answer: str
    keywords: list[str] = []


class ProfilePatchArgs(BaseModel):
    user_id: str
    delta: dict[str, Any]
    summary: str = ""


class RewriteResumeArgs(BaseModel):
    parsed_resume: dict[str, Any]
    gaps: list[dict[str, Any]] = []
    jd_keywords: list[str] = []


class ReviewApplicationsArgs(BaseModel):
    user_id: str


class RetrieveCompressedArgs(BaseModel):
    content_hash: str


class HeadroomCompressArgs(BaseModel):
    content: str
    model: str | None = None


class HeadroomRetrieveArgs(BaseModel):
    hash: str | None = None
    content_hash: str | None = None
    query: str | None = None


class HeadroomStatsArgs(BaseModel):
    pass


class ToolSpec(BaseModel):
    name: str
    description: str
    args_schema: type[BaseModel]


TOOLS: dict[str, ToolSpec] = {
    "parse_resume": ToolSpec(
        name="parse_resume",
        description="Parse resume file via DeepSeek when configured, else rules",
        args_schema=ParseResumeArgs,
    ),
    "diagnose_resume": ToolSpec(
        name="diagnose_resume",
        description="Diagnose resume issues with DeepSeek refinement when available",
        args_schema=DiagnoseArgs,
    ),
    "extract_skills": ToolSpec(
        name="extract_skills",
        description="Extract and normalize skills from free text (DeepSeek preferred)",
        args_schema=ExtractSkillsArgs,
    ),
    "analyze_jd": ToolSpec(
        name="analyze_jd",
        description="Parse JD into must/plus/implicit/stack via DeepSeek or rules",
        args_schema=AnalyzeJdArgs,
    ),
    "match_resume_jd": ToolSpec(
        name="match_resume_jd",
        description="Score resume against parsed JD",
        args_schema=MatchResumeJdArgs,
    ),
    "build_gap_graph": ToolSpec(
        name="build_gap_graph",
        description="Build skill gap causal graph from resume and JD",
        args_schema=BuildGapGraphArgs,
    ),
    "gen_questions": ToolSpec(
        name="gen_questions",
        description="Generate mock interview questions (DeepSeek or template bank)",
        args_schema=GenQuestionsArgs,
    ),
    "score_answer": ToolSpec(
        name="score_answer",
        description="Score an interview answer with DeepSeek rubric when available",
        args_schema=ScoreAnswerArgs,
    ),
    "plan_mock_interview": ToolSpec(
        name="plan_mock_interview",
        description="Build customized mock interview question plan",
        args_schema=PlanMockInterviewArgs,
    ),
    "estimate_salary": ToolSpec(
        name="estimate_salary",
        description="Estimate salary percentiles; polish scripts via DeepSeek when available",
        args_schema=EstimateSalaryArgs,
    ),
    "rewrite_resume": ToolSpec(
        name="rewrite_resume",
        description="Rewrite resume bullets without inventing facts (DeepSeek preferred)",
        args_schema=RewriteResumeArgs,
    ),
    "profile_patch": ToolSpec(
        name="profile_patch",
        description="Write incremental profile facts for a user",
        args_schema=ProfilePatchArgs,
    ),
    "review_applications": ToolSpec(
        name="review_applications",
        description="Aggregate application funnel and suggest direction weights",
        args_schema=ReviewApplicationsArgs,
    ),
    "retrieve_compressed": ToolSpec(
        name="retrieve_compressed",
        description="Retrieve full pre-compress payload by evidence hash (reversible compress)",
        args_schema=RetrieveCompressedArgs,
    ),
    "headroom_compress": ToolSpec(
        name="headroom_compress",
        description="Headroom MCP: compress large content; returns hash for retrieve",
        args_schema=HeadroomCompressArgs,
    ),
    "headroom_retrieve": ToolSpec(
        name="headroom_retrieve",
        description="Headroom MCP: retrieve original by hash",
        args_schema=HeadroomRetrieveArgs,
    ),
    "headroom_stats": ToolSpec(
        name="headroom_stats",
        description="Headroom MCP: compression session stats",
        args_schema=HeadroomStatsArgs,
    ),
}


def _extract_skills(text: str) -> list[str]:
    if llm_ready():
        data = safe_chat_json(
            system='从文本抽取技能列表，输出 JSON：{"skills":[str]}。不要编造。',
            user=text[:6000],
        )
        if isinstance(data, dict) and isinstance(data.get("skills"), list):
            return [str(s).strip() for s in data["skills"] if str(s).strip()][:40]
    import re

    from offerpilot.services.jd_analyze import TECH_PATTERNS

    found = []
    low = text.lower()
    for t in TECH_PATTERNS:
        if t in low:
            found.append(t)
    for part in re.split(r"[,，、/\s]+", text):
        p = part.strip()
        if 1 < len(p) <= 20:
            found.append(p)
    return list(dict.fromkeys(found))[:40]


def _gen_questions(resume: dict, jd: dict, n: int, difficulty: str) -> dict[str, Any]:
    if llm_ready():
        data = safe_chat_json(
            system=(
                "根据简历与 JD 生成面试题。"
                f"输出 JSON：{{\"questions\":[{{\"index\":1,\"track\":\"tech|project|behavior\",\"q\":str,\"keywords\":[str]}}]}}，共 {n} 题。"
                "不要编造简历没有的项目名。"
            ),
            user=str({"resume": resume, "jd": jd, "difficulty": difficulty})[:9000],
        )
        if isinstance(data, dict) and isinstance(data.get("questions"), list) and data["questions"]:
            qs = []
            for i, q in enumerate(data["questions"][:n], 1):
                qs.append(
                    {
                        "index": i,
                        "track": q.get("track") or "tech",
                        "q": q.get("q") or "",
                        "keywords": q.get("keywords") or [],
                    }
                )
            return {"questions": qs, "total": len(qs), "degraded": False, "provider": "deepseek"}
    plan = build_question_plan(resume, jd, difficulty=difficulty)
    return {
        "questions": [{"index": q["index"], "track": q["track"], "q": q["q"]} for q in plan[:n]],
        "total": min(len(plan), n),
        "degraded": True,
        "provider": "rules",
    }


def run_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if not spec:
        return {"ok": False, "error": f"unknown tool: {name}"}
    try:
        validated = spec.args_schema.model_validate(args)
    except ValidationError as exc:
        return {"ok": False, "error": "schema_validation", "detail": exc.errors()}

    if name == "parse_resume":
        parsed = parse_resume_file(
            Path(validated.file_path),
            user_id=validated.user_id,
            version=validated.version,
        )
        return {"ok": True, "result": parsed.model_dump(), "llm": llm_ready()}
    if name == "diagnose_resume":
        diag = diagnose_resume(validated.parsed, validated.jd_text)
        return {"ok": True, "result": diag.model_dump(), "llm": llm_ready()}
    if name == "extract_skills":
        return {"ok": True, "result": {"skills": _extract_skills(validated.text)}, "llm": llm_ready()}
    if name == "analyze_jd":
        return {"ok": True, "result": analyze_jd(validated.raw_text), "llm": llm_ready()}
    if name == "match_resume_jd":
        return {
            "ok": True,
            "result": match_resume_jd(
                validated.parsed_resume,
                validated.parsed_jd,
                polish=validated.polish,
                retrieve=validated.retrieve,
            ),
            "llm": llm_ready(),
        }
    if name == "build_gap_graph":
        db = SessionLocal()
        try:
            graph = build_gap_graph(
                db,
                validated.parsed_resume,
                validated.parsed_jd,
                role_hint=validated.role_hint,
                user_id=validated.user_id,
                match_gaps=validated.match_gaps,
                match_preview=validated.match_preview,
            )
        finally:
            db.close()
        return {"ok": True, "result": graph, "llm": llm_ready()}
    if name == "gen_questions":
        return {
            "ok": True,
            "result": _gen_questions(
                validated.parsed_resume,
                validated.parsed_jd,
                validated.n,
                validated.difficulty,
            ),
            "llm": llm_ready(),
        }
    if name == "score_answer":
        return {
            "ok": True,
            "result": score_answer(
                validated.answer,
                validated.keywords,
                question=validated.question,
            ),
            "llm": llm_ready(),
        }
    if name == "plan_mock_interview":
        return {
            "ok": True,
            "result": _gen_questions(
                validated.parsed_resume,
                validated.parsed_jd,
                5,
                validated.difficulty,
            ),
            "llm": llm_ready(),
        }
    if name == "estimate_salary":
        return {
            "ok": True,
            "result": estimate_salary(
                role=validated.role,
                city=validated.city,
                years=validated.years,
                expect=validated.expect,
                level=validated.level,
            ),
            "llm": llm_ready(),
        }
    if name == "rewrite_resume":
        return {
            "ok": True,
            "result": rewrite_resume_bullets(
                validated.parsed_resume,
                gaps=validated.gaps,
                jd_keywords=validated.jd_keywords,
            ),
            "llm": llm_ready(),
        }
    if name == "profile_patch":
        db = SessionLocal()
        try:
            reflect_write(db, UUID(validated.user_id), validated.delta, summary=validated.summary)
        finally:
            db.close()
        return {"ok": True, "result": {"patched": True}, "llm": False}
    if name == "review_applications":
        db = SessionLocal()
        try:
            rows = (
                db.query(Application)
                .filter(Application.user_id == UUID(validated.user_id))
                .order_by(Application.updated_at.desc())
                .all()
            )
            payload = [
                {
                    "id": str(r.id),
                    "company": r.company,
                    "role": r.role,
                    "direction": r.direction,
                    "status": r.status,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                    "updated_at": r.updated_at.isoformat() if r.updated_at else "",
                }
                for r in rows
            ]
            result = review_applications(payload)
        finally:
            db.close()
        return {"ok": True, "result": result, "llm": llm_ready()}
    if name == "retrieve_compressed":
        from offerpilot.resilience.compress_store import retrieve as retrieve_payload

        record = retrieve_payload(validated.content_hash)
        if not record:
            return {"ok": False, "error": "hash_not_found", "content_hash": validated.content_hash}
        return {
            "ok": True,
            "result": {
                "hash": record.get("hash"),
                "chars": record.get("chars"),
                "meta": record.get("meta") or {},
                "text": record.get("text") or "",
            },
            "llm": False,
        }
    if name == "headroom_compress":
        from offerpilot.mcp_servers.headroom_bridge import headroom_compress

        return {
            "ok": True,
            "result": headroom_compress(validated.content, model=validated.model),
            "via": "mcp:headroom",
            "llm": False,
        }
    if name == "headroom_retrieve":
        from offerpilot.mcp_servers.headroom_bridge import headroom_retrieve

        key = validated.hash or validated.content_hash or ""
        out = headroom_retrieve(key, validated.query)
        return {"ok": bool(out.get("ok")), "result": out, "via": "mcp:headroom", "llm": False}
    if name == "headroom_stats":
        from offerpilot.mcp_servers.headroom_bridge import headroom_stats

        return {"ok": True, "result": headroom_stats(), "via": "mcp:headroom", "llm": False}
    return {"ok": False, "error": "not_implemented"}
