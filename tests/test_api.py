from fastapi.testclient import TestClient

from app.main import app
from app.conversations import _states

client = TestClient(app)


def setup_function():
    _states.clear()


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_business_info():
    response = client.get("/api/v1/business")
    assert response.status_code == 200
    assert response.json()["business"]["name"] == "Black Ops Paintball"


def test_package_answer_with_accent():
    response = client.post(
        "/api/v1/messages/draft",
        json={"message": "¿Cuánto cuesta el paquete táctico?"},
    )
    assert response.status_code == 200
    assert "$50.000" in response.json()["reply"]


def test_package_answer_without_accent():
    response = client.post(
        "/api/v1/messages/draft",
        json={"message": "Cuanto cuesta el paquete estandar"},
    )
    assert response.status_code == 200
    assert "$35.000" in response.json()["reply"]


def test_human_handoff():
    response = client.post(
        "/api/v1/messages/draft",
        json={"message": "Quiero hablar con un asesor"},
    )
    assert response.status_code == 200
    assert response.json()["handoff_required"] is True


def test_unknown_question_requests_help():
    response = client.post(
        "/api/v1/messages/draft",
        json={"message": "¿Tienen transporte desde Medellín?"},
    )
    assert response.status_code == 200
    assert response.json()["handoff_required"] is True


def test_pause_and_resume_in_development():
    paused = client.post("/api/v1/conversations/573000000000/pause")
    assert paused.status_code == 200
    assert paused.json()["mode"] == "human"

    resumed = client.post("/api/v1/conversations/573000000000/resume")
    assert resumed.status_code == 200
    assert resumed.json()["mode"] == "automatic"


def test_conversation_draft_is_blocked_during_human_takeover():
    phone = "573000000000"
    client.post(f"/api/v1/conversations/{phone}/pause")
    response = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "¿Cuánto cuesta el paquete táctico?"},
    )
    assert response.status_code == 200
    assert response.json()["send_allowed"] is False
    assert response.json()["reply"] is None


def test_unknown_question_switches_conversation_to_human():
    phone = "573000000000"
    response = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "¿Tienen transporte desde Medellín?"},
    )
    assert response.status_code == 200
    assert response.json()["handoff_required"] is True
    assert response.json()["mode"] == "human"
