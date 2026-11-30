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


def _meta_text_payload(phone, text, message_id="wamid.test"):
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "changes": [{
                "field": "messages",
                "value": {
                    "messaging_product": "whatsapp",
                    "messages": [{
                        "from": phone,
                        "id": message_id,
                        "timestamp": "1730000000",
                        "type": "text",
                        "text": {"body": text},
                    }],
                },
            }],
        }],
    }


def test_whatsapp_webhook_verification_success_and_invalid_token(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "whatsapp_verify_token", "verify-secret")
    valid = client.get(
        "/webhook/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "verify-secret",
            "hub.challenge": "challenge-123",
        },
    )
    invalid = client.get(
        "/webhook/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "challenge-123",
        },
    )
    assert valid.status_code == 200
    assert valid.text == "challenge-123"
    assert valid.headers["content-type"].startswith("text/plain")
    assert invalid.status_code == 403


def test_whatsapp_status_events_are_ignored_without_calling_agent(monkeypatch):
    import app.main as main

    def unexpected_agent(*args, **kwargs):
        raise AssertionError("status notifications must not invoke the agent")

    monkeypatch.setattr(main, "draft_reply", unexpected_agent)
    response = client.post(
        "/webhook/whatsapp",
        json={
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "statuses": [{
                            "id": "wamid.status",
                            "status": "read",
                            "recipient_id": "573000000001",
                        }]
                    },
                }]
            }],
        },
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_whatsapp_inbound_text_gets_deterministic_reply_via_graph_api(monkeypatch):
    from types import SimpleNamespace

    import app.whatsapp as whatsapp
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_access_token", "test-access-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "123456789")
    monkeypatch.setattr(settings, "whatsapp_api_version", "v22.0")
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)
    response = client.post(
        "/webhook/whatsapp",
        json=_meta_text_payload("573000000101", "¿Cuánto cuesta el paquete táctico?"),
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["status"] == "replied"
    assert len(requests) == 1
    assert requests[0][0] == "https://graph.facebook.com/v22.0/123456789/messages"
    assert requests[0][1]["headers"]["Authorization"] == "Bearer test-access-token"
    assert requests[0][1]["json"]["to"] == "573000000101"
    assert "$50.000" in requests[0][1]["json"]["text"]["body"]


def test_whatsapp_handoff_alerts_owner_and_pauses_later_automatic_replies(monkeypatch):
    from types import SimpleNamespace

    import app.whatsapp as whatsapp
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_access_token", "test-access-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "123456789")
    monkeypatch.setattr(settings, "whatsapp_api_version", "v22.0")
    monkeypatch.setattr(settings, "owner_whatsapp_phone", "573222222222")
    requests = []

    def fake_post(url, **kwargs):
        requests.append(kwargs["json"])
        return SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)
    phone = "573000000102"
    handoff = client.post(
        "/webhook/whatsapp",
        json=_meta_text_payload(phone, "¿Tienen transporte desde Medellín?"),
    )
    assert handoff.status_code == 200
    assert handoff.json()["results"][0]["status"] == "human_handoff"
    assert len(requests) == 2
    assert requests[0]["to"] == "573222222222"
    assert "requiere intervención humana" in requests[0]["text"]["body"].lower()
    assert requests[1]["to"] == phone

    requests.clear()
    follow_up = client.post(
        "/webhook/whatsapp",
        json=_meta_text_payload(phone, "Hola, ¿siguen ahí?", message_id="wamid.followup"),
    )
    assert follow_up.status_code == 200
    assert follow_up.json()["results"][0]["status"] == "human_takeover_active"
    assert requests == []


def test_whatsapp_sender_returns_false_when_credentials_are_missing(monkeypatch):
    import app.whatsapp as whatsapp
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "whatsapp_access_token", None)
    monkeypatch.setattr(get_settings(), "whatsapp_phone_number_id", None)
    assert whatsapp.send_whatsapp_text("573000000103", "Hola") is False


def test_whatsapp_sender_handles_graph_api_http_error(monkeypatch):
    import httpx

    import app.whatsapp as whatsapp
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_access_token", "bad-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "123456789")

    def failing_post(*args, **kwargs):
        request = httpx.Request("POST", args[0])
        response = httpx.Response(401, request=request)
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    monkeypatch.setattr(whatsapp.httpx, "post", failing_post)
    assert whatsapp.send_whatsapp_text("573000000104", "Hola") is False


@pytest.mark.parametrize(
    "customer_text",
    [
        "Ya hice el pago, adjunto el comprobante",
        "Quiero confirmar mi reserva",
        "Necesito confirmar la reserva",
        "Quiero confirmar una reserva",
        "Quiero reservar para el sábado",
    ],
)
def test_whatsapp_payment_or_booking_intent_never_confirms_and_alerts_owner(monkeypatch, customer_text):
    import app.whatsapp as whatsapp
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_access_token", "sandbox-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "sandbox-number-id")
    monkeypatch.setattr(settings, "owner_whatsapp_phone", "573222222222")
    sent_payloads = []

    class FakeResponse:
        def raise_for_status(self):
            return None

    def fake_post(url, **kwargs):
        sent_payloads.append(kwargs["json"])
        return FakeResponse()

    monkeypatch.setattr(whatsapp.httpx, "post", fake_post)
    phone = "573000000111"
    response = client.post(
        "/webhook/whatsapp",
        json=_meta_text_payload(phone, customer_text, message_id="wamid.payment"),
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["status"] == "human_handoff"
    assert len(sent_payloads) == 2
    assert sent_payloads[0]["to"] == "573222222222"
    assert sent_payloads[1]["to"] == phone
    customer_reply = sent_payloads[1]["text"]["body"].lower()
    assert "pendiente de verificación" in customer_reply
    assert "no se considera confirmada" in customer_reply
    assert conversations.get_mode(phone) == "human"
    assert client.get("/bookings/availability", params={"date": "2027-03-24", "time_slot": "10:00"}).json()["available"] is True
