from __future__ import annotations

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ACTIONS_LOG_PATH = Path("/tmp/actions_log.jsonl") if os.getenv("VERCEL") else BASE_DIR / "actions_log.jsonl"


def parse_iso_datetime(value: str) -> datetime:
    """Parse an ISO-8601 string into a timezone-aware datetime."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Datetime must be a non-empty ISO-8601 string.")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime must include a timezone offset.")
    return dt


class DataRepository:
    """In-memory repository backed by seed JSON files in data/ with reset support."""

    def __init__(self, data_dir: Path = DATA_DIR, actions_log_path: Path = ACTIONS_LOG_PATH) -> None:
        self.data_dir = data_dir
        self.actions_log_path = actions_log_path
        self._lock = Lock()
        self._seed: dict[str, Any] = {}
        self.students: list[dict[str, Any]] = []
        self.parents: list[dict[str, Any]] = []
        self.coaches: list[dict[str, Any]] = []
        self.roadmaps: list[dict[str, Any]] = []
        self.sessions: list[dict[str, Any]] = []
        self.progress_logs: list[dict[str, Any]] = []
        self.faqs: list[dict[str, Any]] = []
        self.meta: dict[str, Any] = {}
        self.now: datetime = datetime.now().astimezone()
        self._task_counter = 0
        self._feedback_counter = 0
        self._load_seed()
        self.reset()

    def _read_json(self, filename: str) -> Any:
        with open(self.data_dir / filename, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_seed(self) -> None:
        self._seed = {
            "students": self._read_json("students.json"),
            "parents": self._read_json("parents.json"),
            "coaches": self._read_json("coaches.json"),
            "roadmaps": self._read_json("roadmaps.json"),
            "sessions": self._read_json("sessions.json"),
            "progress_logs": self._read_json("progress_logs.json"),
            "faqs": self._read_json("faqs.json"),
            "meta": self._read_json("meta.json"),
        }

    def reset(self) -> None:
        with self._lock:
            self.students = copy.deepcopy(self._seed["students"])
            self.parents = copy.deepcopy(self._seed["parents"])
            self.coaches = copy.deepcopy(self._seed["coaches"])
            self.roadmaps = copy.deepcopy(self._seed["roadmaps"])
            self.sessions = copy.deepcopy(self._seed["sessions"])
            self.progress_logs = copy.deepcopy(self._seed["progress_logs"])
            self.faqs = copy.deepcopy(self._seed["faqs"])
            self.meta = copy.deepcopy(self._seed["meta"])
            self.now = parse_iso_datetime(self.meta["now"])
            self._task_counter = 0
            self._feedback_counter = 0
            if self.actions_log_path.exists():
                self.actions_log_path.unlink()

    def next_task_id(self) -> str:
        with self._lock:
            self._task_counter += 1
            return f"T-{self._task_counter:04d}"

    def next_feedback_id(self) -> str:
        with self._lock:
            self._feedback_counter += 1
            return f"FB-{self._feedback_counter:04d}"

    def append_action_log(self, entry: dict[str, Any]) -> None:
        with self._lock:
            with open(self.actions_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
