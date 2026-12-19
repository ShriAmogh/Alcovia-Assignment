from __future__ import annotations

import json
import os
from typing import Any, Iterator

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.permissions import ToolException, resolve_caller
from app.repository import DataRepository
from app.tools import TOOL_HANDLERS, TOOL_SPECS


def _build_gemini_tools() -> list[types.Tool]:
    declarations = []
    for spec in TOOL_SPECS:
        schema = spec["input_schema"]
        properties: dict[str, types.Schema] = {}
        for prop_name, prop_def in schema.get("properties", {}).items():
            prop_kwargs: dict[str, Any] = {
                "type": types.Type.STRING,
                "description": prop_def.get("description", ""),
            }
            if "enum" in prop_def:
                prop_kwargs["enum"] = prop_def["enum"]
            properties[prop_name] = types.Schema(**prop_kwargs)

        declarations.append(
            types.FunctionDeclaration(
                name=spec["name"],
                description=spec["description"],
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties=properties,
                    required=schema.get("required", []),
                ),
            )
        )
    return [types.Tool(function_declarations=declarations)]


def run_chat(
    repo: DataRepository,
    caller_id: str,
    role: str,
    message: str,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Run a Gemini tool-calling turn scoped strictly to the verified caller."""
    identity = resolve_caller(repo, caller_id, role)
    load_dotenv()
    api_key = os.getenv("GEMINI_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ToolException("invalid_request", "GEMINI_KEY is not configured in .env.")

    client = genai.Client(api_key=api_key)
    tools = _build_gemini_tools()

    system_instruction = (
        f"You are the Alcovia assistant helping {identity.get('name', caller_id)} "
        f"(caller_id={caller_id}, role={role}). "
        f"Current date/time is {repo.now.isoformat()}. "
        "Always use the provided tools to look up student data, roadmaps, sessions, progress, or FAQs, "
        "and to reschedule sessions, escalate to coaches, or log feedback. "
        "Before calling reschedule_session, first call search_faqs (e.g. query='break') to check for "
        "program breaks or holidays; if the requested date falls during a break, do not reschedule and "
        "explain why. "
        "Never guess or invent data. If a tool returns an error (such as forbidden or not_found), "
        "explain it clearly and politely without bypassing rules."
    )

    contents: list[types.Content] = []
    for turn in history or []:
        turn_role = "user" if turn.get("role") == "user" else "model"
        text = turn.get("text", "")
        if text:
            contents.append(types.Content(role=turn_role, parts=[types.Part.from_text(text=text)]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))

    tool_calls_used: list[dict[str, Any]] = []
    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=tools,
        temperature=0.2,
    )

    for _ in range(6):
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=contents,
            config=config,
        )
        candidate_content = response.candidates[0].content if response.candidates else None
        if candidate_content is not None:
            contents.append(candidate_content)

        if not response.function_calls:
            return {
                "reply": response.text or "I could not generate a response.",
                "tool_calls": tool_calls_used,
            }

        fn_response_parts: list[types.Part] = []
        for call in response.function_calls:
            tool_name = call.name
            args = dict(call.args or {})
            handler = TOOL_HANDLERS.get(tool_name)
            if handler is None:
                result: dict[str, Any] = {
                    "ok": False,
                    "error": {"code": "not_found", "message": f"Unknown tool '{tool_name}'."},
                }
            else:
                try:
                    data = handler(repo, caller_id, role, args)
                    result = {"ok": True, "data": data}
                except ToolException as exc:
                    result = {"ok": False, "error": {"code": exc.code, "message": exc.message}}

            tool_calls_used.append({"tool": tool_name, "args": args, "result": result})
            fn_response_parts.append(
                types.Part.from_function_response(name=tool_name, response=result)
            )

        contents.append(types.Content(role="user", parts=fn_response_parts))

    return {
        "reply": "Reached the maximum number of tool steps for this request.",
        "tool_calls": tool_calls_used,
    }


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def run_chat_stream(
    repo: DataRepository,
    caller_id: str,
    role: str,
    message: str,
    history: list[dict[str, str]] | None = None,
) -> Iterator[str]:
    """Stream SSE status, tool_call, tool_result, and done events for a chat turn."""
    try:
        identity = resolve_caller(repo, caller_id, role)
        load_dotenv()
        api_key = os.getenv("GEMINI_KEY") or os.getenv("GEMINI_API_KEY")
        if not api_key:
            yield _sse("error", {"message": "GEMINI_KEY is not configured in .env."})
            return

        client = genai.Client(api_key=api_key)
        tools = _build_gemini_tools()

        system_instruction = (
            f"You are the Alcovia assistant helping {identity.get('name', caller_id)} "
            f"(caller_id={caller_id}, role={role}). "
            f"Current date/time is {repo.now.isoformat()}. "
            "Always use the provided tools to look up student data, roadmaps, sessions, progress, or FAQs, "
            "and to reschedule sessions, escalate to coaches, or log feedback. "
            "Before calling reschedule_session, first call search_faqs (e.g. query='break') to check for "
            "program breaks or holidays; if the requested date falls during a break, do not reschedule and "
            "explain why. "
            "Never guess or invent data. If a tool returns an error (such as forbidden or not_found), "
            "explain it clearly and politely without bypassing rules."
        )

        contents: list[types.Content] = []
        for turn in history or []:
            turn_role = "user" if turn.get("role") == "user" else "model"
            text = turn.get("text", "")
            if text:
                contents.append(types.Content(role=turn_role, parts=[types.Part.from_text(text=text)]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))

        tool_calls_used: list[dict[str, Any]] = []
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            temperature=0.2,
        )

        for step in range(1, 7):
            yield _sse("status", {"message": f"Alcovia Assistant is thinking (step {step})..."})
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=contents,
                config=config,
            )
            candidate_content = response.candidates[0].content if response.candidates else None
            if candidate_content is not None:
                contents.append(candidate_content)

            if not response.function_calls:
                yield _sse(
                    "done",
                    {
                        "reply": response.text or "I could not generate a response.",
                        "tool_calls": tool_calls_used,
                    },
                )
                return

            fn_response_parts: list[types.Part] = []
            for call in response.function_calls:
                tool_name = call.name
                args = dict(call.args or {})
                yield _sse("tool_call", {"tool": tool_name, "args": args})

                handler = TOOL_HANDLERS.get(tool_name)
                if handler is None:
                    result: dict[str, Any] = {
                        "ok": False,
                        "error": {"code": "not_found", "message": f"Unknown tool '{tool_name}'."},
                    }
                else:
                    try:
                        data = handler(repo, caller_id, role, args)
                        result = {"ok": True, "data": data}
                    except ToolException as exc:
                        result = {"ok": False, "error": {"code": exc.code, "message": exc.message}}

                tool_calls_used.append({"tool": tool_name, "args": args, "result": result})
                yield _sse("tool_result", {"tool": tool_name, "ok": result["ok"]})
                fn_response_parts.append(
                    types.Part.from_function_response(name=tool_name, response=result)
                )

            contents.append(types.Content(role="user", parts=fn_response_parts))

        yield _sse(
            "done",
            {
                "reply": "Reached the maximum number of tool steps for this request.",
                "tool_calls": tool_calls_used,
            },
        )
    except ToolException as exc:
        yield _sse("error", {"message": exc.message})
    except Exception as exc:
        yield _sse("error", {"message": str(exc)})
