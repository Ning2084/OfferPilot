from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    username: str

    model_config = {"from_attributes": True}


class Education(BaseModel):
    school: str | None = None
    degree: str | None = None
    major: str | None = None
    start: str | None = None
    end: str | None = None


class Experience(BaseModel):
    company: str | None = None
    title: str | None = None
    start: str | None = None
    end: str | None = None
    bullets: list[str] = Field(default_factory=list)


class ProjectItem(BaseModel):
    name: str | None = None
    role: str | None = None
    stack: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)


class ResumeJSON(BaseModel):
    user_id: str
    version: int
    name: str | None = None
    age: int | None = None
    gender: str | None = None
    phone: str | None = None
    email: str | None = None
    target_role: str | None = None
    years: float | None = None
    educations: list[Education] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    internships: list[Experience] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    awards: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    source_file: str = ""
    created_at: str = ""


Severity = Literal["high", "medium", "low"]


class Issue(BaseModel):
    section: str
    item: str
    type: str
    detail: str
    severity: Severity


class Diagnosis(BaseModel):
    ok: bool = True
    issues: list[Issue] = Field(default_factory=list)
    coverage: dict[str, Any] = Field(default_factory=dict)
    degraded: bool = False
    degraded_reason: str | None = None


class ResumeListItem(BaseModel):
    resume_id: UUID
    version: int
    created_at: datetime
    name: str | None = None
    label: str = ""
    original_filename: str | None = None
    age: int | None = None
    education_summary: str | None = None
    parse_warning_count: int = 0
    issue_count: int = 0


class ResumeDetail(BaseModel):
    resume_id: UUID
    user_id: UUID
    version: int
    source_file: str
    parsed: dict[str, Any]
    diagnosis: dict[str, Any]
    created_at: datetime


class UploadResponse(BaseModel):
    resume_id: UUID
    user_id: UUID
    version: int
    parsed: dict[str, Any]
    diagnosis: dict[str, Any]


class JdCreateRequest(BaseModel):
    raw_text: str = Field(min_length=1)
    title: str | None = None
    company: str | None = None


class JdMatchRequest(BaseModel):
    resume_id: UUID | None = None
    jd_id: UUID | None = None
    raw_text: str | None = None
    title: str | None = None
    company: str | None = None


class JdListItem(BaseModel):
    jd_id: UUID
    title: str | None = None
    company: str | None = None
    created_at: datetime
    low_confidence: bool = False
    stack_count: int = 0
    match_score: float | int | None = None
    matched_resume_id: UUID | str | None = None
    gap_count: int = 0


class JdDetail(BaseModel):
    jd_id: UUID
    user_id: UUID
    title: str | None = None
    company: str | None = None
    raw_text: str
    parsed: dict[str, Any]
    created_at: datetime


class JdMatchResponse(BaseModel):
    jd_id: UUID | None = None
    resume_id: UUID
    parsed: dict[str, Any]
    match: dict[str, Any]
    title: str | None = None


class JdSuggestItem(BaseModel):
    title: str
    jd_id: UUID | None = None
    raw_text: str
    parsed: dict[str, Any]
    match: dict[str, Any]


class JdSuggestResponse(BaseModel):
    resume_id: UUID
    suggestions: list[JdSuggestItem]


class JdGenQuestionsRequest(BaseModel):
    jd_id: UUID
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    n: int = Field(default=4, ge=1, le=8)


class JdGenQuestionsResponse(BaseModel):
    jd_id: UUID
    role: str | None = None
    questions: list[dict[str, Any]]
    total: int = 0
    degraded: bool = False
    provider: str | None = None
    evidence: list[str] = Field(default_factory=list)


class ChatRequest(BaseModel):
    query: str
    thread_id: str | None = None
    resume_id: UUID | None = None
    jd_id: UUID | None = None
    jd_text: str | None = None
    intent_hint: str | None = None


class ChatResumeRequest(BaseModel):
    thread_id: str
    confirmed: bool = True


class ProfileOut(BaseModel):
    payload: dict[str, Any]
    summary: str
    memories: list[dict[str, Any]] = []


class ProfilePatch(BaseModel):
    # Legacy flat fields (still accepted; normalized into SOP 7.2)
    target_role: str | None = None
    salary_city: str | None = None
    salary_ask: float | None = None
    preference_note: str | None = None
    target_stack: list[str] | None = None
    # SOP §7.2
    target_roles: list[str] | None = None
    skills: dict[str, str] | None = None
    years: float | None = None
    education: dict[str, Any] | None = None
    location_pref: list[str] | None = None
    salary_expect: dict[str, Any] | None = None
    constraints: list[str] | None = None
    stage: str | None = None
    rejected_directions: list[str] | None = None
    pending: list[str] | None = None


class HealthOut(BaseModel):
    status: str
    postgres: bool
    redis: bool
