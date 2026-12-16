from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from offerpilot.mcp_servers import call_tool, get_prompt, list_capabilities, read_resource
from offerpilot.models import User
from offerpilot.security import get_current_user

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


class ToolCallBody(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class PromptBody(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.get("/capabilities")
def mcp_capabilities():
    return list_capabilities()


@router.post("/tools/call")
def mcp_call_tool(body: ToolCallBody, user: User = Depends(get_current_user)):
    args = dict(body.arguments)
    # default user_id for tools that need it
    if "user_id" not in args and body.name in {"query_jd", "record_application"}:
        args["user_id"] = str(user.id)
    return call_tool(body.name, args)


@router.get("/resources/read")
def mcp_read_resource(uri: str, user: User = Depends(get_current_user)):
    # rewrite resume://me/... → actual user id
    resolved = uri.replace("://me/", f"://{user.id}/")
    if "{user_id}" in resolved:
        resolved = resolved.replace("{user_id}", str(user.id))
    return read_resource(resolved)


@router.post("/prompts/get")
def mcp_get_prompt(body: PromptBody, user: User = Depends(get_current_user)):
    _ = user
    return get_prompt(body.name, body.arguments)
