from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.chat import run_chat, run_chat_stream
from app.permissions import ToolException, resolve_caller
from app.repository import DataRepository
from app.schemas import ErrorDetail, ToolError, ToolRequest, ToolSuccess
from app.tools import TOOL_HANDLERS, TOOL_SPECS


class LoginRequest(BaseModel):
    caller_id: str = Field(..., min_length=1)
    role: str = Field(..., min_length=1)


class ChatRequest(BaseModel):
    caller_id: str = Field(..., min_length=1)
    role: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    history: list[dict[str, str]] = Field(default_factory=list)


def create_app(repo: DataRepository | None = None) -> FastAPI:
    app = FastAPI(title="Alcovia Assistant Tool Layer", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    repository = repo or DataRepository()

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/auth/login")
    def login(payload: LoginRequest) -> dict[str, object]:
        try:
            identity = resolve_caller(repository, payload.caller_id.strip(), payload.role.strip())
            return {
                "ok": True,
                "user": {
                    "caller_id": payload.caller_id.strip(),
                    "role": payload.role.strip(),
                    "name": identity.get("name", payload.caller_id.strip()),
                },
            }
        except ToolException as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message}}

    @app.post("/chat")
    def chat(payload: ChatRequest) -> dict[str, object]:
        try:
            data = run_chat(
                repository,
                payload.caller_id.strip(),
                payload.role.strip(),
                payload.message,
                payload.history,
            )
            return {"ok": True, "data": data}
        except ToolException as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message}}

    @app.post("/chat/stream")
    def chat_stream(payload: ChatRequest) -> StreamingResponse:
        return StreamingResponse(
            run_chat_stream(
                repository,
                payload.caller_id.strip(),
                payload.role.strip(),
                payload.message,
                payload.history,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/tools")
    def get_tools() -> dict[str, object]:
        return {"tools": TOOL_SPECS}

    @app.post("/tools/{tool_name}", response_model=ToolSuccess | ToolError)
    def invoke_tool(tool_name: str, payload: ToolRequest) -> ToolSuccess | ToolError:
        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            return ToolError(
                error=ErrorDetail(code="not_found", message=f"Unknown tool '{tool_name}'.")
            )
        try:
            data = handler(repository, payload.caller_id, payload.role, payload.args)
            return ToolSuccess(data=data)
        except ToolException as exc:
            return ToolError(error=ErrorDetail(code=exc.code, message=exc.message))

    @app.get("/coach/tasks")
    def get_coach_tasks(caller_id: str, role: str) -> dict[str, object]:
        try:
            resolve_caller(repository, caller_id.strip(), role.strip())
            if role.strip() != "coach":
                raise ToolException("forbidden", "Only coaches can view coach tasks.")
            tasks = []
            if repository.actions_log_path.exists():
                with open(repository.actions_log_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        entry = json.loads(line)
                        if entry.get("action") == "escalate_to_coach" and entry.get("coach_id") == caller_id.strip():
                            tasks.append(entry)
            return {"ok": True, "tasks": tasks}
        except ToolException as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message}}

    @app.post("/reset")
    def reset_state() -> dict[str, object]:
        repository.reset()
        return {"ok": True}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
