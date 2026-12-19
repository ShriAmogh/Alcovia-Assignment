# Alcovia Assistant Tool Layer

Secure FastAPI backend implementing the 8 assistant tools, tool discovery (`GET /tools`), deterministic state reset (`POST /reset`), and a React + Tailwind Gemini chat UI (`frontend/`).

## Backend Setup & Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app/main.py
```

The backend runs on `http://127.0.0.1:8000` (`GET /health`, `GET /tools`, `POST /tools/{tool_name}`, `POST /reset`).

## Frontend Setup & Run (Optional Demo UI)

Requires `GEMINI_KEY` in `.env` at the repository root.

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and sign in with a sample ID (e.g. `P001` / `parent`, `ST001` / `teen`, `C01` / `coach`).

## Tests

```bash
.venv/bin/python -m pytest -v
```

## Tools (`POST /tools/{tool_name}`)

### Read-Only Tools
- `list_students`: List students the caller is authorized to act for, optionally filtered by `name`.
- `get_roadmap`: Fetch goals and milestones for an authorized `student_id`.
- `list_sessions`: List sessions for an authorized `student_id` (`status`: `upcoming`, `past`, or omitted).
- `get_progress`: Fetch dated progress entries for an authorized `student_id` (optional inclusive `from` / `to` dates).
- `search_faqs`: Search program FAQs by `query` (excludes `internal` FAQs for `teen` and `parent` callers).

### Action Tools (appended to `actions_log.jsonl`)
- `reschedule_session`: Move a `scheduled` session to a future timezone-aware ISO-8601 `new_datetime`.
- `escalate_to_coach`: Create a task for the student's assigned coach with `reason` and `summary`.
- `log_feedback`: Record program feedback or a complaint for an authorized `student_id`.

## Architecture

- `app/main.py`: Thin FastAPI routes (`GET /health`, `GET /tools`, `POST /tools/{tool_name}`, `POST /reset`, plus `/auth/login`, `/chat`, `/chat/stream`, and `/coach/tasks` for the UI).
- `app/schemas.py`: Pydantic request/response/error envelopes.
- `app/repository.py`: Loads seed JSON from `data/`, maintains in-memory working state, appends mutations to `actions_log.jsonl`, and supports `reset()` without modifying `data/*.json`.
- `app/permissions.py`: Server-side identity verification (`teen`, `parent`, `coach`) and least-privilege student authorization.
- `app/tools.py`: Implementations and model-facing schemas/descriptions for all 8 tools.
- `app/chat.py`: Gemini tool-calling & SSE streaming integration.
- `frontend/`: React + Tailwind CSS login and chat interface.
- `tests/test_tools.py`: `pytest` suite using FastAPI `TestClient`.

## Data Findings & Assumptions

1. **Missing Roadmap (`ST015`):** `students.json` has 15 students while `roadmaps.json` has 14; `get_roadmap` returns `not_found` for `ST015`.
2. **Messy Dates:** `progress_logs.json` includes `DD/MM/YYYY` dates (e.g. `17/12/2026`); `get_progress` normalizes them for filtering/sorting without mutating source records.
3. **Sensitive Fields:** `sessions.json` contains `internal_note` and `mentor_id`; `students.json` contains `phone`, `parent_ids`, `joined_on`; `progress_logs.json` contains `logged_by`. All responses use explicit field allowlists.
4. **FAQ Audience Filtering:** `faqs.json` includes `audience: "internal"` entries, excluded for `teen` and `parent` callers.
5. **Time & Timezones:** All comparisons use `meta.json`'s `now` (`2026-12-21T10:00:00+05:30`) rather than the system clock.

## Sample Screenshots

![Parent Chat View](docs/screenshots/parent-chat.png)
![Coach View with Escalated Tasks](docs/screenshots/coach-view.png)
