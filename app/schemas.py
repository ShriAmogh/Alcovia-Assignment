from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


Role = Literal["teen", "parent", "coach"]
ErrorCode = Literal["forbidden", "not_found", "invalid_request", "needs_clarification"]


class ToolRequest(BaseModel):
    caller_id: str = Field(..., min_length=1)
    role: str = Field(..., min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str


class ToolSuccess(BaseModel):
    ok: Literal[True] = True
    data: dict[str, Any]


class ToolError(BaseModel):
    ok: Literal[False] = False
    error: ErrorDetail
