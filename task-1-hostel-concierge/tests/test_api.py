from fastapi.testclient import TestClient

from hostel_concierge.app import app

client = TestClient(app)


def test_unknown_guest_cannot_start_session():
    response = client.post("/api/session", json={"guest_id": "G-999"})
    assert response.status_code == 404


def test_unknown_session_cannot_chat_or_approve():
    chat = client.post(
        "/api/chat", json={"session_id": "not-a-session", "message": "show my booking"}
    )
    approval = client.post(
        "/api/approval",
        json={
            "session_id": "not-a-session",
            "approval_id": "not-an-approval",
            "approved": True,
        },
    )
    assert chat.status_code == 404
    assert approval.status_code == 400


def test_approval_cannot_be_replayed():
    login = client.post("/api/session", json={"guest_id": "G-305"})
    session_id = login.json()["session_id"]
    proposal = client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": "Check me out tomorrow at 7 am.",
        },
    ).json()
    assert proposal["paused"] is True

    first = client.post(
        "/api/approval",
        json={
            "session_id": session_id,
            "approval_id": proposal["pending_approval_id"],
            "approved": False,
        },
    )
    replay = client.post(
        "/api/approval",
        json={
            "session_id": session_id,
            "approval_id": proposal["pending_approval_id"],
            "approved": True,
        },
    )
    assert first.status_code == 200
    assert replay.status_code == 400
