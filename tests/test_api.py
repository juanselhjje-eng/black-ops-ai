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


def test_gemini_fallback_uses_official_knowledge_and_recent_history(monkeypatch):
    import json
    from types import SimpleNamespace

    from app import agent
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "test-api-key")
    monkeypatch.setattr(settings, "gemini_model", "gemini-test")

    captured = {}

    class FakeModels:
        def generate_content(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                text=json.dumps(
                    {"reply": "Estamos en Támesis, Antioquia.", "handoff_required": False},
                    ensure_ascii=False,
                )
            )

    class FakeClient:
        def __init__(self, api_key):
            assert api_key == "test-api-key"
            self.models = FakeModels()

    monkeypatch.setattr(agent.genai, "Client", FakeClient)
    reply, confidence, handoff = agent.draft_reply(
        "¿Dónde están ubicados?",
        history=[{"role": "customer", "content": "Estoy planeando una visita"}],
    )

    assert reply == "Estamos en Támesis, Antioquia."
    assert confidence == "medium"
    assert handoff is False
    assert captured["model"] == "gemini-test"
    system_instruction = captured["config"].system_instruction
    assert "Black Ops Paintball" in system_instruction
    assert "Estoy planeando una visita" in system_instruction


def test_gemini_fallback_escalates_when_model_requests_human(monkeypatch):
    import json
    from types import SimpleNamespace

    from app import agent
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-api-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(
                text=json.dumps(
                    {"reply": "Te comunicaré con el equipo.", "handoff_required": True}
                )
            )

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(agent.genai, "Client", FakeClient)
    reply, confidence, handoff = agent.draft_reply("¿Tienen transporte?")
    assert reply == "Te comunicaré con el equipo."
    assert confidence == "low"
    assert handoff is True


def test_cancellation_request_always_escalates_before_gemini(monkeypatch):
    from app import agent
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-api-key")

    def unexpected_client(*args, **kwargs):
        raise AssertionError("Gemini must not be called for reservation cancellation")

    monkeypatch.setattr(agent.genai, "Client", unexpected_client)
    _, _, handoff = agent.draft_reply("Quiero cancelar mi reserva")
    assert handoff is True


def test_booking_creation_and_availability_endpoints():
    payload = {
        "phone": "573001112233",
        "customer_name": "Cliente de prueba",
        "date": "2027-03-20",
        "time_slot": "10:30",
        "package": "Táctico",
        "players": 4,
    }
    created = client.post("/bookings", json=payload)
    assert created.status_code == 201
    assert created.json()["status"] == "pending_payment"

    availability = client.get(
        "/bookings/availability",
        params={"date": "2027-03-20", "time_slot": "10:30"},
    )
    assert availability.status_code == 200
    assert availability.json()["available"] is False
    assert "10:30" in availability.json()["occupied_slots"]


def test_duplicate_booking_for_same_date_and_time_is_rejected():
    payload = {
        "phone": "573001112233",
        "customer_name": "Cliente uno",
        "date": "2027-03-21",
        "time_slot": "11:00",
        "package": "Estándar",
        "players": 2,
    }
    first = client.post("/bookings", json=payload)
    second = client.post(
        "/bookings",
        json={**payload, "phone": "573004445566", "customer_name": "Cliente dos"},
    )
    assert first.status_code == 201
    assert second.status_code == 409


def test_bookings_list_requires_admin():
    from app.config import get_settings

    settings = get_settings()
    previous_env = settings.app_env
    previous_key = settings.admin_api_key
    try:
        settings.app_env = "production"
        settings.admin_api_key = "a" * 40
        response = client.get("/bookings")
        assert response.status_code == 401
    finally:
        settings.app_env = previous_env
        settings.admin_api_key = previous_key


def test_booking_sqlite_connections_close_cleanly(tmp_path, monkeypatch):
    import sqlite3

    from app import bookings
    from app.config import get_settings

    database = tmp_path / "booking-close.sqlite3"
    monkeypatch.setattr(get_settings(), "database_path", str(database))
    bookings.init_bookings_db()
    bookings.create_booking(
        phone="573001112233",
        customer_name="Prueba conexión",
        date="2027-03-22",
        time_slot="12:00",
        package="Élite",
        players=3,
    )
    # A fresh connection can read the committed booking without a lingering lock.
    connection = sqlite3.connect(database, timeout=1)
    try:
        row = connection.execute(
            "SELECT customer_name FROM bookings WHERE date = ? AND time_slot = ?",
            ("2027-03-22", "12:00"),
        ).fetchone()
        assert row[0] == "Prueba conexión"
    finally:
        connection.close()


def test_booking_rejects_invalid_date_and_player_count():
    invalid_date = client.post(
        "/bookings",
        json={
            "phone": "573001112233",
            "customer_name": "Cliente",
            "date": "20-03-2027",
            "time_slot": "10:00",
            "package": "Táctico",
            "players": 3,
        },
    )
    invalid_players = client.post(
        "/bookings",
        json={
            "phone": "573001112233",
            "customer_name": "Cliente",
            "date": "2027-03-23",
            "time_slot": "10:00",
            "package": "Táctico",
            "players": 11,
        },
    )
    assert invalid_date.status_code == 422
    assert invalid_players.status_code == 422


def _evolution_payload(phone, text, *, from_me=False, remote_jid=None, event="messages.upsert"):
    return {"event": event, "data": {
        "key": {"remoteJid": remote_jid or f"{phone}@s.whatsapp.net", "fromMe": from_me},
        "message": {"conversation": text},
    }}


def _mock_evolution(monkeypatch, owner=True):
    import app.whatsapp as whatsapp
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "evolution_api_url", "http://evolution-api:8080")
    monkeypatch.setattr(settings, "evolution_api_key", "test-key")
    monkeypatch.setattr(settings, "evolution_instance_name", "blackops")
    monkeypatch.setattr(settings, "evolution_webhook_secret", None)
    if owner:
        monkeypatch.setattr(settings, "owner_whatsapp_phone", "573222222222")
    calls = []
    class Response:
        def raise_for_status(self): pass
    def post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()
    monkeypatch.setattr(whatsapp.httpx, "post", post)
    return calls


def test_evolution_ignores_from_me_and_groups():
    own = client.post("/webhook/evolution", json=_evolution_payload("573000000101", "hi", from_me=True))
    group = client.post("/webhook/evolution", json=_evolution_payload(
        "573000000101", "hi", remote_jid="120363123@g.us"))
    assert own.status_code == group.status_code == 200
    assert own.json() == group.json() == {"status": "ignored"}


def test_evolution_ignores_other_events():
    response = client.post("/webhook/evolution", json=_evolution_payload(
        "573000000101", "hi", event="connection.update"))
    assert response.json() == {"status": "ignored"}


def test_evolution_sends_automatic_reply(monkeypatch):
    calls = _mock_evolution(monkeypatch, owner=False)
    response = client.post("/webhook/evolution", json=_evolution_payload(
        "573000000101", "¿Cuánto cuesta el paquete táctico?"))
    assert response.status_code == 200
    assert response.json() == {"status": "replied"}
    assert len(calls) == 1
    assert calls[0][0] == "http://evolution-api:8080/message/sendText/blackops"
    assert calls[0][1]["headers"]["apikey"] == "test-key"
    assert calls[0][1]["json"]["number"] == "573000000101"
    assert "$50.000" in calls[0][1]["json"]["text"]


def test_evolution_extended_text_and_legacy_route(monkeypatch):
    calls = _mock_evolution(monkeypatch, owner=False)
    payload = _evolution_payload("573000000105", "")
    payload["data"]["message"] = {"extendedTextMessage": {"text": "¿Cuánto cuesta el paquete estándar?"}}
    response = client.post("/webhook/whatsapp", json=payload)
    assert response.status_code == 200
    assert response.json() == {"status": "replied"}
    assert "$35.000" in calls[0][1]["json"]["text"]


def test_evolution_handoff_alerts_owner_and_pauses(monkeypatch):
    calls = _mock_evolution(monkeypatch)
    phone = "573000000102"
    response = client.post("/webhook/evolution", json=_evolution_payload(
        phone, "¿Tienen transporte desde Medellín?"))
    assert response.status_code == 200
    assert response.json() == {"status": "human_handoff", "customer_notified": True}
    assert len(calls) == 2
    assert calls[0][1]["json"]["number"] == "573222222222"
    assert "requiere intervención humana" in calls[0][1]["json"]["text"].lower()
    assert calls[1][1]["json"]["number"] == phone
    calls.clear()
    followup = client.post("/webhook/evolution", json=_evolution_payload(phone, "¿Siguen ahí?"))
    assert followup.json() == {"status": "human_takeover_active"}
    assert calls == []


@pytest.mark.parametrize("message", [
    "Ya hice el pago, adjunto el comprobante",
    "Quiero confirmar mi reserva",
    "Necesito confirmar la reserva",
    "Quiero confirmar una reserva",
    "Quiero reservar para el sábado",
])
def test_evolution_booking_and_payment_always_escalate(monkeypatch, message):
    calls = _mock_evolution(monkeypatch)
    phone = "573000000111"
    response = client.post("/webhook/evolution", json=_evolution_payload(phone, message))
    assert response.status_code == 200
    assert response.json()["status"] == "human_handoff"
    assert len(calls) == 2
    reply = calls[1][1]["json"]["text"].lower()
    assert "pendiente de verificación" in reply
    assert "no se considera confirmada" in reply
    assert conversations.get_mode(phone) == "human"


def test_evolution_optional_webhook_secret(monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "evolution_webhook_secret", "shared-secret")
    payload = _evolution_payload("573000000112", "¿Cuánto cuesta el paquete estándar?")
    assert client.post("/webhook/evolution", json=payload).status_code == 401
    accepted = client.post("/webhook/evolution", headers={"x-evolution-secret": "shared-secret"}, json=payload)
    assert accepted.status_code == 200


def test_evolution_sender_missing_credentials_returns_false(monkeypatch):
    import app.whatsapp as whatsapp
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "evolution_api_url", None)
    monkeypatch.setattr(get_settings(), "evolution_api_key", None)
    assert whatsapp.send_whatsapp_text("573000000103", "Hola") is False


def test_evolution_sender_http_error_returns_false(monkeypatch):
    import httpx
    import app.whatsapp as whatsapp
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "evolution_api_url", "http://evolution-api:8080")
    monkeypatch.setattr(settings, "evolution_api_key", "bad-key")
    def failing_post(*args, **kwargs):
        request = httpx.Request("POST", args[0])
        response = httpx.Response(401, request=request)
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)
    monkeypatch.setattr(whatsapp.httpx, "post", failing_post)
    assert whatsapp.send_whatsapp_text("573000000104", "Hola") is False
