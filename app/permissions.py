from __future__ import annotations

from typing import Any

from app.repository import DataRepository


VALID_ROLES = {"teen", "parent", "coach"}


class ToolException(Exception):
    """Domain error mapped to the standard tool error envelope."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def resolve_caller(repo: DataRepository, caller_id: str, role: str) -> dict[str, Any]:
    """Validate caller_id and role against the identity records."""
    if role not in VALID_ROLES:
        raise ToolException("invalid_request", f"Unsupported role '{role}'. Must be one of: teen, parent, coach.")

    if role == "teen":
        for student in repo.students:
            if student.get("student_id") == caller_id:
                return student
        raise ToolException("forbidden", "Caller identity could not be verified.")

    if role == "parent":
        for parent in repo.parents:
            if parent.get("parent_id") == caller_id:
                return parent
        raise ToolException("forbidden", "Caller identity could not be verified.")

    for coach in repo.coaches:
        if coach.get("coach_id") == caller_id:
            return coach
    raise ToolException("forbidden", "Caller identity could not be verified.")


def get_authorized_student_ids(repo: DataRepository, caller_id: str, role: str) -> set[str]:
    """Return the set of student_ids the verified caller is permitted to access."""
    identity = resolve_caller(repo, caller_id, role)
    if role == "teen":
        return {identity["student_id"]}
    return set(identity.get("student_ids", []))


def authorize_student(repo: DataRepository, caller_id: str, role: str, student_id: str) -> dict[str, Any]:
    """Verify caller identity and ensure they are authorized to access student_id."""
    if not isinstance(student_id, str) or not student_id.strip():
        raise ToolException("invalid_request", "student_id must be a non-empty string.")

    allowed_ids = get_authorized_student_ids(repo, caller_id, role)
    student = next((s for s in repo.students if s.get("student_id") == student_id), None)
    if student is None:
        if student_id not in allowed_ids:
            raise ToolException("forbidden", "You are not authorized to access this student.")
        raise ToolException("not_found", f"Student '{student_id}' was not found.")

    if student_id not in allowed_ids:
        raise ToolException("forbidden", "You are not authorized to access this student.")
    return student
