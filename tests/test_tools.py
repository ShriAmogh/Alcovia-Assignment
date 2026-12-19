from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.repository import DATA_DIR, DataRepository


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    log_path = tmp_path / "actions_log.jsonl"
    repo = DataRepository(data_dir=DATA_DIR, actions_log_path=log_path)
    app = create_app(repo=repo)
    return TestClient(app)


def test_health_endpoint(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_auth_login_endpoint(client: TestClient) -> None:
    ok_resp = client.post("/auth/login", json={"caller_id": "P001", "role": "parent"})
    assert ok_resp.status_code == 200
    assert ok_resp.json()["ok"] is True
    assert ok_resp.json()["user"]["caller_id"] == "P001"

    bad_resp = client.post("/auth/login", json={"caller_id": "P999", "role": "parent"})
    assert bad_resp.status_code == 200
    assert bad_resp.json()["ok"] is False
    assert bad_resp.json()["error"]["code"] == "forbidden"


def test_get_tools_discovery(client: TestClient) -> None:
    resp = client.get("/tools")
    assert resp.status_code == 200
    body = resp.json()
    names = {t["name"] for t in body["tools"]}
    assert names == {
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    }
    for tool in body["tools"]:
        assert isinstance(tool["description"], str) and len(tool["description"]) > 10
        assert "input_schema" in tool


def test_sample_calls_match_expected(client: TestClient) -> None:
    with open(DATA_DIR / "sample_calls.json", "r", encoding="utf-8") as f:
        samples = json.load(f)

    for sample in samples:
        tool = sample["tool"]
        resp = client.post(f"/tools/{tool}", json=sample["request"])
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        if tool == "search_faqs":
            expected_first = sample["response"]["data"]["results"][0]
            assert body["data"]["results"][0]["faq_id"] == expected_first["faq_id"]
        else:
            assert body == sample["response"]


def test_unknown_tool_returns_not_found(client: TestClient) -> None:
    resp = client.post(
        "/tools/nonexistent_tool",
        json={"caller_id": "ST001", "role": "teen", "args": {}},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert resp.json()["error"]["code"] == "not_found"


def test_invalid_role_and_unknown_caller(client: TestClient) -> None:
    resp_role = client.post(
        "/tools/list_students",
        json={"caller_id": "ST001", "role": "admin", "args": {}},
    )
    assert resp_role.json()["error"]["code"] == "invalid_request"

    resp_unknown = client.post(
        "/tools/list_students",
        json={"caller_id": "ST999", "role": "teen", "args": {}},
    )
    assert resp_unknown.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize(
    "tool,payload",
    [
        ("get_roadmap", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST002"}}),
        ("list_sessions", {"caller_id": "P001", "role": "parent", "args": {"student_id": "ST002"}}),
        ("get_progress", {"caller_id": "C01", "role": "coach", "args": {"student_id": "ST003"}}),
        (
            "reschedule_session",
            {
                "caller_id": "P001",
                "role": "parent",
                "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"},
            },
        ),
        (
            "escalate_to_coach",
            {
                "caller_id": "ST001",
                "role": "teen",
                "args": {"student_id": "ST002", "reason": "other", "summary": "Help"},
            },
        ),
        (
            "log_feedback",
            {
                "caller_id": "C01",
                "role": "coach",
                "args": {"student_id": "ST003", "text": "Feedback"},
            },
        ),
    ],
)
def test_cross_student_access_forbidden(client: TestClient, tool: str, payload: dict) -> None:
    resp = client.post(f"/tools/{tool}", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "forbidden"


def test_privacy_redaction_and_internal_faqs(client: TestClient) -> None:
    # list_students must not leak phone, parent_ids, joined_on
    st_resp = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "parent", "args": {}},
    ).json()
    student = st_resp["data"]["students"][0]
    assert set(student.keys()) == {"student_id", "name", "grade", "coach_id", "status"}

    # list_sessions must not leak internal_note or mentor_id
    sess_resp = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}},
    ).json()
    for sess in sess_resp["data"]["sessions"]:
        assert "internal_note" not in sess
        assert "mentor_id" not in sess
        assert "summary" in sess

    # get_progress must not leak logged_by
    prog_resp = client.post(
        "/tools/get_progress",
        json={"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012"}},
    ).json()
    for entry in prog_resp["data"]["entries"]:
        assert "logged_by" not in entry

    # internal FAQs excluded for teen/parent, visible for coach
    with open(DATA_DIR / "faqs.json", "r", encoding="utf-8") as f:
        internal_ids = {faq["faq_id"] for faq in json.load(f) if faq.get("audience") == "internal"}

    teen_faqs = client.post(
        "/tools/search_faqs",
        json={"caller_id": "ST001", "role": "teen", "args": {"query": "internal escalation"}},
    ).json()["data"]["results"]
    assert all(r["faq_id"] not in internal_ids for r in teen_faqs)


def test_missing_roadmap_and_validation_errors(client: TestClient) -> None:
    # ST015 has no roadmap in data/roadmaps.json
    rm_resp = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015"}},
    ).json()
    assert rm_resp["ok"] is False
    assert rm_resp["error"]["code"] == "not_found"

    # Invalid date range in get_progress
    prog_resp = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "ST012",
            "role": "teen",
            "args": {"student_id": "ST012", "from": "2026-12-20", "to": "2026-11-01"},
        },
    ).json()
    assert prog_resp["ok"] is False
    assert prog_resp["error"]["code"] == "invalid_request"

    # Naive datetime and past datetime in reschedule_session
    naive_resp = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00"},
        },
    ).json()
    assert naive_resp["ok"] is False
    assert naive_resp["error"]["code"] == "invalid_request"

    past_resp = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": "2026-12-20T17:30:00+05:30"},
        },
    ).json()
    assert past_resp["ok"] is False
    assert past_resp["error"]["code"] == "invalid_request"


def test_reschedule_persists_and_reset_restores(client: TestClient) -> None:
    new_time = "2026-12-29T19:00:00+05:30"
    res = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": new_time},
        },
    ).json()
    assert res["ok"] is True
    assert res["data"]["session"]["start"] == new_time

    # Subsequent list_sessions reflects new time
    listed = client.post(
        "/tools/list_sessions",
        json={"caller_id": "P014", "role": "parent", "args": {"student_id": "ST014", "status": "upcoming"}},
    ).json()
    s005 = next(s for s in listed["data"]["sessions"] if s["session_id"] == "S005")
    assert s005["start"] == new_time

    # Reset restores original state
    reset_resp = client.post("/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json() == {"ok": True}

    listed_after = client.post(
        "/tools/list_sessions",
        json={"caller_id": "P014", "role": "parent", "args": {"student_id": "ST014", "status": "upcoming"}},
    ).json()
    s005_after = next(s for s in listed_after["data"]["sessions"] if s["session_id"] == "S005")
    assert s005_after["start"] != new_time
