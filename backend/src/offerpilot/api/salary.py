from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from offerpilot.graph.invoke_task import invoke_task, skill_payload
from offerpilot.models import User
from offerpilot.security import get_current_user
from offerpilot.services.salary_plan import estimate_salary

router = APIRouter(prefix="/api/salary", tags=["salary"])


class EstimateBody(BaseModel):
    role: str = Field(default="后端工程师")
    city: str = Field(default="上海")
    years: float | None = 3
    expect: float | None = None
    level: str | None = None


def _estimate_via_graph(
    *,
    user_id: str,
    role: str,
    city: str,
    years: float | None,
    expect: float | None,
    level: str | None,
) -> dict:
    from offerpilot.resilience.fallback import allow_service_fallback, graph_failed_payload

    result = invoke_task(
        user_id=str(user_id),
        skill_name="salary_plan",
        user_input=f"测算 {city} {role} {years or ''} 年薪资",
        salary_role=role,
        salary_city=city,
        salary_years=years,
        salary_expect=expect,
        salary_level=level,
    )
    payload = skill_payload(result)
    if result.get("ok") and payload.get("p50") is not None:
        return {**payload, "via": result.get("via")}
    if allow_service_fallback():
        out = estimate_salary(role=role, city=city, years=years, expect=expect, level=level)
        out["degraded"] = True
        out["degraded_reason"] = (
            result.get("degraded_reason") or result.get("error") or "graph_salary_fallback"
        )
        out["via"] = "service:estimate_salary"
        return out
    return graph_failed_payload(
        result=result,
        reason="graph_salary_failed",
        via="graph:failed",
        extra={"role": role, "city": city},
    )


@router.get("/estimate")
def get_estimate(
    role: str = Query(default="后端工程师"),
    city: str = Query(default="上海"),
    years: float | None = Query(default=3),
    expect: float | None = Query(default=None),
    level: str | None = Query(default=None),
    user: User = Depends(get_current_user),
):
    return _estimate_via_graph(
        user_id=str(user.id),
        role=role,
        city=city,
        years=years,
        expect=expect,
        level=level,
    )


@router.post("/estimate")
def post_estimate(
    body: EstimateBody,
    user: User = Depends(get_current_user),
):
    return _estimate_via_graph(
        user_id=str(user.id),
        role=body.role,
        city=body.city,
        years=body.years,
        expect=body.expect,
        level=body.level,
    )
