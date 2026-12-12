from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel


class SkillResult(BaseModel):
    ok: bool = True
    skill_name: str
    output: dict[str, Any]
    warnings: list[str] = []


class Skill(Protocol):
    name: str
    description: str

    def run(self, state: dict[str, Any]) -> SkillResult: ...
