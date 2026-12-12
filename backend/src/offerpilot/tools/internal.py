from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from offerpilot.services.diagnose import diagnose_resume
from offerpilot.services.parse_resume import parse_resume_file


class ParseResumeArgs(BaseModel):
    file_path: str
    user_id: str
    version: int = 1


class DiagnoseArgs(BaseModel):
    parsed: dict[str, Any]
    jd_text: str | None = None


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
    return {"ok": False, "error": "not_implemented"}
