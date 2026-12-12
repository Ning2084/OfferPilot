from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from offerpilot.db import SessionLocal
from offerpilot.services.diagnose import diagnose_resume
from offerpilot.services.gap_graph import build_gap_graph
from offerpilot.services.jd_analyze import analyze_jd, match_resume_jd
from offerpilot.services.mock_interview import build_question_plan
from offerpilot.services.parse_resume import parse_resume_file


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


class BuildGapGraphArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    role_hint: str | None = None


class PlanMockInterviewArgs(BaseModel):
    parsed_resume: dict[str, Any]
    parsed_jd: dict[str, Any]
    difficulty: str = "medium"
    role_hint: str | None = None


class ToolSpec(BaseModel):
    name: str
    description: str
    args_schema: type[BaseModel]


TOOLS: dict[str, ToolSpec] = {
    "parse_resume": ToolSpec(
        name="parse_resume",
        description="Parse a resume file into ResumeJSON",
        args_schema=ParseResumeArgs,
    ),
    "diagnose_resume": ToolSpec(
        name="diagnose_resume",
        description="Rule/LLM diagnose resume issues",
        args_schema=DiagnoseArgs,
    ),
    "analyze_jd": ToolSpec(
        name="analyze_jd",
        description="Parse JD text into structured must/plus/implicit/stack",
        args_schema=AnalyzeJdArgs,
    ),
    "match_resume_jd": ToolSpec(
        name="match_resume_jd",
        description="Score resume against parsed JD with explainable breakdown",
        args_schema=MatchResumeJdArgs,
    ),
    "build_gap_graph": ToolSpec(
        name="build_gap_graph",
        description="Build skill gap causal graph from resume and JD",
        args_schema=BuildGapGraphArgs,
    ),
    "plan_mock_interview": ToolSpec(
        name="plan_mock_interview",
        description="Build customized mock interview question plan",
        args_schema=PlanMockInterviewArgs,
    ),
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
        return {"ok": True, "result": parsed.model_dump()}
    if name == "diagnose_resume":
        diag = diagnose_resume(validated.parsed, validated.jd_text)
        return {"ok": True, "result": diag.model_dump()}
    if name == "analyze_jd":
        return {"ok": True, "result": analyze_jd(validated.raw_text)}
    if name == "match_resume_jd":
        return {
            "ok": True,
            "result": match_resume_jd(validated.parsed_resume, validated.parsed_jd),
        }
    if name == "build_gap_graph":
        db = SessionLocal()
        try:
            graph = build_gap_graph(
                db,
                validated.parsed_resume,
                validated.parsed_jd,
                role_hint=validated.role_hint,
            )
        finally:
            db.close()
        return {"ok": True, "result": graph}
    if name == "plan_mock_interview":
        plan = build_question_plan(
            validated.parsed_resume,
            validated.parsed_jd,
            difficulty=validated.difficulty,
            role_hint=validated.role_hint,
        )
        return {
            "ok": True,
            "result": {
                "questions": [{"index": q["index"], "track": q["track"], "q": q["q"]} for q in plan],
                "total": len(plan),
                "degraded": True,
            },
        }
    return {"ok": False, "error": "not_implemented"}
