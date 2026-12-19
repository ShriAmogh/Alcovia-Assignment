from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Callable

from app.permissions import (
    ToolException,
    authorize_student,
    get_authorized_student_ids,
    resolve_caller,
)
from app.repository import DataRepository, parse_iso_datetime


def _project_student(student: dict[str, Any]) -> dict[str, Any]:
    return {
        "student_id": student["student_id"],
        "name": student["name"],
        "grade": student["grade"],
        "coach_id": student["coach_id"],
        "status": student["status"],
    }


def _project_session(session: dict[str, Any]) -> dict[str, Any]:
    raw_summary = session.get("summary_for_family")
    summary = raw_summary if isinstance(raw_summary, str) and raw_summary.strip() else None
    return {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": summary,
    }


def _project_progress(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "log_id": entry["log_id"],
        "student_id": entry["student_id"],
        "date": entry["date"],
        "text": entry["text"],
    }


def _parse_iso_date(value: Any, field_name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ToolException("invalid_request", f"'{field_name}' must be a YYYY-MM-DD date string.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ToolException("invalid_request", f"'{field_name}' must be a valid YYYY-MM-DD date.") from exc


def _parse_record_date(value: str) -> date:
    """Parse messy stored date strings (YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY) for comparison."""
    cleaned = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return date.fromisoformat(cleaned)


def list_students(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    allowed_ids = get_authorized_student_ids(repo, caller_id, role)
    name_filter = args.get("name")
    if name_filter is not None and not isinstance(name_filter, str):
        raise ToolException("invalid_request", "'name' must be a string.")

    needle = name_filter.strip().lower() if isinstance(name_filter, str) and name_filter.strip() else None
    results = []
    for student in repo.students:
        if student.get("student_id") not in allowed_ids:
            continue
        if needle and needle not in student.get("name", "").lower():
            continue
        results.append(_project_student(student))
    return {"students": results}


def get_roadmap(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    authorize_student(repo, caller_id, role, student_id)
    roadmap = next((r for r in repo.roadmaps if r.get("student_id") == student_id), None)
    if roadmap is None:
        raise ToolException("not_found", f"No roadmap found for student '{student_id}'.")
    return {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": roadmap.get("goals", []),
    }


def list_sessions(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    authorize_student(repo, caller_id, role, student_id)

    status_filter = args.get("status")
    if status_filter is not None and status_filter not in {"upcoming", "past"}:
        raise ToolException("invalid_request", "'status' must be 'upcoming', 'past', or omitted.")

    matched = []
    for session in repo.sessions:
        if session.get("student_id") != student_id:
            continue
        start_dt = parse_iso_datetime(session["start"])
        if status_filter == "upcoming":
            if not (start_dt >= repo.now and session.get("status") == "scheduled"):
                continue
        elif status_filter == "past":
            if not (start_dt < repo.now or session.get("status") in {"completed", "cancelled"}):
                continue
        matched.append((start_dt, session))

    matched.sort(key=lambda item: item[0])
    return {"sessions": [_project_session(s) for _, s in matched]}


def get_progress(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    authorize_student(repo, caller_id, role, student_id)

    from_raw = args.get("from")
    to_raw = args.get("to")
    from_date = _parse_iso_date(from_raw, "from") if from_raw is not None else None
    to_date = _parse_iso_date(to_raw, "to") if to_raw is not None else None

    if from_date and to_date and from_date > to_date:
        raise ToolException("invalid_request", "'from' date must not be after 'to' date.")

    matched = []
    for entry in repo.progress_logs:
        if entry.get("student_id") != student_id:
            continue
        entry_date = _parse_record_date(entry["date"])
        if from_date and entry_date < from_date:
            continue
        if to_date and entry_date > to_date:
            continue
        matched.append((entry_date, entry))

    matched.sort(key=lambda item: item[0])
    return {"entries": [_project_progress(e) for _, e in matched]}


def search_faqs(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    resolve_caller(repo, caller_id, role)
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolException("invalid_request", "'query' must be a non-empty string.")

    tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1]
    if not tokens:
        raise ToolException("invalid_request", "'query' must contain searchable terms.")

    scored: list[tuple[int, dict[str, Any]]] = []
    for faq in repo.faqs:
        audience = faq.get("audience", "all")
        if role in {"teen", "parent"} and audience == "internal":
            continue

        q_text = faq.get("question", "").lower()
        a_text = faq.get("answer", "").lower()
        c_text = faq.get("category", "").lower()

        score = 0
        for tok in tokens:
            if tok in q_text:
                score += 3
            if tok in c_text:
                score += 2
            if tok in a_text:
                score += 1
        if query.strip().lower() in q_text:
            score += 5

        if score > 0:
            scored.append((score, faq))

    scored.sort(key=lambda item: (-item[0], item[1].get("faq_id", "")))
    results = [
        {
            "faq_id": f["faq_id"],
            "question": f["question"],
            "answer": f["answer"],
            "updated_at": f["updated_at"],
        }
        for _, f in scored
    ]
    return {"results": results}


def reschedule_session(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    resolve_caller(repo, caller_id, role)
    session_id = args.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ToolException("invalid_request", "'session_id' must be a non-empty string.")

    new_dt_raw = args.get("new_datetime")
    try:
        new_dt = parse_iso_datetime(new_dt_raw)
    except ValueError as exc:
        raise ToolException("invalid_request", f"Invalid 'new_datetime': {exc}") from exc

    session = next((s for s in repo.sessions if s.get("session_id") == session_id), None)
    if session is None:
        raise ToolException("not_found", f"Session '{session_id}' was not found.")

    authorize_student(repo, caller_id, role, session["student_id"])

    if session.get("status") != "scheduled":
        raise ToolException(
            "invalid_request",
            f"Cannot reschedule session '{session_id}' with status '{session.get('status')}'.",
        )

    if new_dt <= repo.now:
        raise ToolException("invalid_request", "'new_datetime' must be in the future.")

    old_start = session["start"]
    session["start"] = new_dt_raw.strip()

    repo.append_action_log(
        {
            "action": "reschedule_session",
            "caller_id": caller_id,
            "role": role,
            "session_id": session_id,
            "student_id": session["student_id"],
            "old_datetime": old_start,
            "new_datetime": session["start"],
            "timestamp": repo.now.isoformat(),
        }
    )
    return {"session": _project_session(session)}


def escalate_to_coach(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    student = authorize_student(repo, caller_id, role, student_id)

    reason = args.get("reason")
    summary = args.get("summary")
    if not isinstance(reason, str) or not reason.strip():
        raise ToolException("invalid_request", "'reason' must be a non-empty string.")
    if not isinstance(summary, str) or not summary.strip():
        raise ToolException("invalid_request", "'summary' must be a non-empty string.")

    task_id = repo.next_task_id()
    task = {
        "task_id": task_id,
        "student_id": student_id,
        "coach_id": student["coach_id"],
        "reason": reason.strip(),
    }
    repo.append_action_log(
        {
            "action": "escalate_to_coach",
            "caller_id": caller_id,
            "role": role,
            "task_id": task_id,
            "student_id": student_id,
            "coach_id": student["coach_id"],
            "reason": reason.strip(),
            "summary": summary.strip(),
            "timestamp": repo.now.isoformat(),
        }
    )
    return {"task": task}


def log_feedback(repo: DataRepository, caller_id: str, role: str, args: dict[str, Any]) -> dict[str, Any]:
    student_id = args.get("student_id")
    authorize_student(repo, caller_id, role, student_id)

    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolException("invalid_request", "'text' must be a non-empty string.")

    feedback_id = repo.next_feedback_id()
    repo.append_action_log(
        {
            "action": "log_feedback",
            "caller_id": caller_id,
            "role": role,
            "feedback_id": feedback_id,
            "student_id": student_id,
            "text": text.strip(),
            "timestamp": repo.now.isoformat(),
        }
    )
    return {
        "feedback": {
            "feedback_id": feedback_id,
            "student_id": student_id,
        }
    }


TOOL_HANDLERS: dict[str, Callable[[DataRepository, str, str, dict[str, Any]], dict[str, Any]]] = {
    "list_students": list_students,
    "get_roadmap": get_roadmap,
    "list_sessions": list_sessions,
    "get_progress": get_progress,
    "search_faqs": search_faqs,
    "reschedule_session": reschedule_session,
    "escalate_to_coach": escalate_to_coach,
    "log_feedback": log_feedback,
}


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "list_students",
        "description": (
            "List students the caller is authorized to act for (self for teen, linked children for parent, "
            "assigned students for coach). Optionally filter by a case-insensitive substring of the student's name. "
            "Read-only; call this first when you need to resolve a student_id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Optional case-insensitive name filter."}
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "Fetch a student's personal roadmap of goals and milestones with statuses and due dates. "
            "Read-only. Requires an authorized student_id; returns not_found if the student has no roadmap."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Target student ID (e.g. ST001)."}
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": (
            "List a student's mentor sessions sorted earliest first. Read-only. "
            "Optionally filter by status ('upcoming' or 'past'); omit status to return all sessions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Target student ID."},
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional filter: 'upcoming' or 'past'.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": (
            "Fetch dated progress log entries for a student, sorted earliest first. Read-only. "
            "Optional 'from' and 'to' YYYY-MM-DD dates are inclusive."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Target student ID."},
                "from": {"type": "string", "description": "Optional inclusive start date (YYYY-MM-DD)."},
                "to": {"type": "string", "description": "Optional inclusive end date (YYYY-MM-DD)."},
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": (
            "Search Alcovia program FAQs by keyword query. Read-only. "
            "Automatically excludes internal-only FAQs for teen and parent callers."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Non-empty search query."}
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": (
            "Move a scheduled session to a new future ISO-8601 datetime with timezone offset. "
            "Mutates session start time and logs the action. Refuses completed, cancelled, or past times."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Target session ID (e.g. S005)."},
                "new_datetime": {
                    "type": "string",
                    "description": "New future ISO-8601 datetime with timezone offset (e.g. 2026-12-28T17:30:00+05:30).",
                },
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "Create a follow-up task for the student's assigned coach and log it to the action log. "
            "Use for requests requiring human coach intervention (e.g. mentor_change, schedule_conflict)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Target student ID."},
                "reason": {"type": "string", "description": "Short reason code or label."},
                "summary": {"type": "string", "description": "Clear summary of the request for the coach."},
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": (
            "Record program feedback or a complaint for an authorized student and append it to the action log."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Target student ID."},
                "text": {"type": "string", "description": "Feedback or complaint text."},
            },
            "required": ["student_id", "text"],
            "additionalProperties": False,
        },
    },
]
