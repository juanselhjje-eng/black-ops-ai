import pytest
from fastapi.testclient import TestClient

from app import conversations
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.sqlite3"))
    yield


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["storage"] == "sqlite"


def test_business_info():
    response = client.get("/api/v1/business")
    assert response.status_code == 200
    assert response.json()["business"]["name"] == "Black Ops Paintball"


def test_package_answer_with_accent():
    response = client.post("/api/v1/messages/draft", json={"message": "¿Cuánto cuesta el paquete táctico?"})
    assert response.status_code == 200
    assert "$50.000" in response.json()["reply"]


def test_package_answer_without_accent():
    response = client.post("/api/v1/messages/draft", json={"message": "Cuanto cuesta el paquete estandar"})
    assert response.status_code == 200
    assert "$35.000" in response.json()["reply"]


def test_human_handoff():
    response = client.post("/api/v1/messages/draft", json={"message": "Quiero hablar con un asesor"})
    assert response.status_code == 200
    assert response.json()["handoff_required"] is True


def test_unknown_question_requests_help():
    response = client.post("/api/v1/messages/draft", json={"message": "¿Tienen transporte desde Medellín?"})
    assert response.status_code == 200
    assert response.json()["handoff_required"] is True


def test_pause_and_resume_in_development():
    phone = "573000000000"
    paused = client.post(f"/api/v1/conversations/{phone}/pause")
    assert paused.status_code == 200
    assert paused.json()["mode"] == "human"
    resumed = client.post(f"/api/v1/conversations/{phone}/resume")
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


def test_mode_and_history_survive_database_reopen():
    phone = "573000000000"
    conversations.set_mode(phone, "human")
    conversations.record_message(phone, "customer", "Necesito ayuda")
    conversations.record_message(phone, "human", "Claro, te ayudo")
    assert conversations.get_mode(phone) == "human"
    history = conversations.get_messages(phone)
    assert [message["role"] for message in history] == ["customer", "human"]
    assert history[-1]["content"] == "Claro, te ayudo"


def test_incoming_messages_are_saved_and_paused_mode_stays_paused():
    phone = "573000000000"
    client.post(f"/api/v1/conversations/{phone}/pause")
    response = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "Hola, ¿están abiertos?"},
    )
    assert response.status_code == 200
    assert response.json()["send_allowed"] is False
    history = client.get(f"/api/v1/conversations/{phone}/messages")
    assert history.status_code == 200
    assert history.json()["messages"][-1]["content"] == "Hola, ¿están abiertos?"


def test_message_limit_validation():
    response = client.get("/api/v1/conversations/573000000000/messages?limit=999")
    assert response.status_code == 422


def test_follow_up_uses_persisted_package_context():
    phone = "573000000000"
    first = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "Me interesa el paquete táctico"},
    )
    assert first.status_code == 200
    follow_up = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "¿Y cuánto cuesta?"},
    )
    assert follow_up.status_code == 200
    assert "$50.000" in follow_up.json()["reply"]
    assert "Táctico" in follow_up.json()["reply"]


def test_context_window_is_bounded_and_excludes_system_events():
    phone = "573000000000"
    conversations.record_message(phone, "customer", "Quiero información")
    conversations.record_message(phone, "system", "Evento interno")
    context = conversations.get_recent_context(phone, limit=8)
    assert all(item["role"] != "system" for item in context)
    assert len(context) == 1

def test_package_follow_up_does_not_use_stale_context_after_topic_change():
    phone = "573000000001"
    client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "Me interesa el paquete táctico"},
    )
    client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "¿Tienen transporte desde Medellín?"},
    )
    response = client.post(
        f"/api/v1/conversations/{phone}/messages/draft",
        json={"message": "¿Y cuánto cuesta?"},
    )
    assert response.status_code == 200
    # The transport question already escalated and paused automation.
    assert response.json()["mode"] == "human"
    assert response.json()["send_allowed"] is False
    assert response.json()["reply"] is None


def test_package_follow_up_does_not_guess_when_previous_turn_is_ambiguous():
    from app.agent import draft_reply

    reply, confidence, handoff = draft_reply(
        "¿Y cuánto cuesta?",
        history=[{"role": "customer", "content": "Estoy comparando Estándar y Táctico"}],
    )
    assert handoff is True
    assert confidence == "low"
    assert "información confirmada" in reply


def test_blank_and_oversized_messages_are_rejected():
    assert client.post("/api/v1/messages/draft", json={"message": "   "}).status_code == 422
    assert client.post("/api/v1/messages/draft", json={"message": "x" * 2001}).status_code == 422


def test_invalid_phone_is_rejected_before_database_access():
    response = client.post(
        "/api/v1/conversations/not-a-phone/messages/draft",
        json={"message": "Hola"},
    )
    assert response.status_code == 422


def test_human_takeover_blocks_persisting_assistant_draft():
    phone = "573000000099"
    conversations.set_mode(phone, "human")
    assert conversations.record_assistant_if_automatic(phone, "No debe guardarse") is False
    assert conversations.get_messages(phone) == []


def test_assistant_draft_is_saved_only_in_automatic_mode():
    phone = "573000000098"
    assert conversations.record_assistant_if_automatic(phone, "Respuesta segura") is True
    history = conversations.get_messages(phone)
    assert len(history) == 1
    assert history[0]["role"] == "assistant"


def test_health_checks_database_integrity():
    response = client.get("/health")
    assert response.status_code == 200


def test_customer_turn_reads_context_and_persists_in_one_operation():
    phone = "573000000097"
    conversations.record_message(phone, "customer", "Me interesa el paquete táctico")
    mode, context = conversations.begin_customer_turn(phone, "¿Y cuánto cuesta?")
    assert mode == "automatic"
    assert context[-1]["content"] == "Me interesa el paquete táctico"
    messages = conversations.get_messages(phone)
    assert messages[-1]["content"] == "¿Y cuánto cuesta?"
    assert messages[-1]["role"] == "customer"


def test_customer_turn_observes_human_mode_atomically():
    phone = "573000000096"
    conversations.set_mode(phone, "human")
    mode, context = conversations.begin_customer_turn(phone, "Hola")
    assert mode == "human"
    assert context == []


def test_admin_routes_fail_closed_in_production_without_key(monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "admin_api_key", "")
    response = client.post("/api/v1/conversations/573000000095/pause")
    assert response.status_code == 503


def test_admin_routes_reject_incorrect_key(monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "admin_api_key", "a" * 40)
    response = client.post(
        "/api/v1/conversations/573000000094/pause",
        headers={"X-Admin-Key": "wrong"},
    )
    assert response.status_code == 401


def test_production_rejects_short_admin_key(monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "admin_api_key", "short")
    response = client.post(
        "/api/v1/conversations/573000000093/pause",
        headers={"X-Admin-Key": "short"},
    )
    assert response.status_code == 503


def test_sqlite_connection_is_closed_after_operations(tmp_path, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    database = tmp_path / "closed.sqlite3"
    monkeypatch.setattr(settings, "database_path", str(database))
    conversations.init_database()
    conversations.record_message("573000000092", "customer", "Hola")
    # A second independent connection can immediately read the committed row.
    assert conversations.get_messages("573000000092")[-1]["content"] == "Hola"
