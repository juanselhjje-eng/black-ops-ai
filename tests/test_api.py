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


def test_package_answer():
    response = client.post(
        "/api/v1/messages/draft",
        json={"message": "¿Cuánto cuesta el paquete táctico?"},
    )
    assert response.status_code == 200
    assert "$50.000" in response.json()["reply"]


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
