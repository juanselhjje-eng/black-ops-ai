from contextlib import asynccontextmanager
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import PlainTextResponse

from app.agent import draft_reply, normalize_text
from app.bookings import (
    BookingConflictError,
    create_booking,
    get_availability,
    init_bookings_db,
    list_bookings,
)
from app.config import get_settings
from app.conversations import (
    check_database,
    get_conversation,
    get_messages,
    get_mode,
    begin_customer_turn,
    init_database,
    record_assistant_if_automatic,
    record_message,
    set_mode,
)
from app.knowledge import public_business_info
from app.schemas import DraftRequest, DraftResponse
from app.security import require_admin
from app.whatsapp import notify_owner_handoff, send_whatsapp_text

settings = get_settings()
PHONE_PATTERN = r"^\+?[1-9][0-9]{7,14}$"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    init_bookings_db()
    yield


app = FastAPI(title=settings.app_name, version="0.7.0", lifespan=lifespan)


class BookingCreateRequest(BaseModel):
    phone: str = Field(pattern=PHONE_PATTERN)
    customer_name: str = Field(min_length=1, max_length=120)
    date: str = Field(min_length=10, max_length=10)
    time_slot: str = Field(min_length=5, max_length=5)
    package: Literal["Estándar", "Táctico", "Élite", "Personalizado"]
    players: int = Field(ge=2, le=10, strict=True)

    @field_validator("customer_name")
    @classmethod
    def customer_name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("customer_name must not be blank")
        return value.strip()


def _phone(value: str) -> str:
    if not re.fullmatch(PHONE_PATTERN, value):
        raise HTTPException(status_code=422, detail="Phone must use international format")
    return value


@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "stage": "reliability-hardening"}


@app.get("/health")
def health():
    try:
        check_database()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="Conversation storage unavailable") from exc
    return {"status": "ok", "environment": settings.app_env, "storage": "sqlite"}


@app.get("/api/v1/business")
def business():
    try:
        return public_business_info()
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Business knowledge unavailable") from exc


@app.post("/api/v1/messages/draft", response_model=DraftResponse)
def create_draft(payload: DraftRequest):
    try:
        reply, confidence, handoff = draft_reply(payload.message)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Business knowledge unavailable") from exc
    return DraftResponse(reply=reply, confidence=confidence, handoff_required=handoff)


def process_customer_message(phone: str, message: str) -> dict:
    """Shared atomic customer-turn flow for the admin API and WhatsApp webhook."""
    _phone(phone)
    mode, history = begin_customer_turn(phone, message, limit=8)
    if mode == "human":
        return {
            "phone": phone, "mode": "human", "send_allowed": False,
            "reply": None, "reason": "Human takeover is active for this conversation.",
        }

    normalized_message = normalize_text(message)
    payment_or_booking_intent = any(
        term in normalized_message
        for term in (
            "comprobante", "soporte de pago", "ya pague",
            "hice el pago", "transferi", "consignacion",
            "confirmar reserva", "confirmar mi reserva", "confirmar la reserva",
            "confirmar una reserva", "confirmo la reserva", "confirmo mi reserva",
            "quiero reservar", "hacer una reserva", "apartar",
        )
    )
    if payment_or_booking_intent:
        reply = (
            "¡Gracias! Tu solicitud o comprobante queda pendiente de verificación "
            "por un asesor de Black Ops Paintball. No se considera confirmada la "
            "reserva hasta que el equipo valide el pago y te confirme."
        )
        confidence, handoff = "high", True
    else:
        reply, confidence, handoff = draft_reply(message, history=history)
    if handoff:
        set_mode(phone, "human")
        record_message(phone, "system", "Escalación solicitada; atención automática pausada.")
        return {
            "phone": phone, "mode": "human", "send_allowed": False,
            "reply": reply, "confidence": confidence, "handoff_required": True,
        }

    # Recheck mode in the same write transaction as saving the draft.
    if not record_assistant_if_automatic(phone, reply):
        return {
            "phone": phone, "mode": "human", "send_allowed": False,
            "reply": None, "reason": "Human takeover became active while drafting.",
        }
    return {
        "phone": phone, "mode": get_mode(phone), "send_allowed": True,
        "reply": reply, "confidence": confidence, "handoff_required": False,
    }


@app.post(
    "/api/v1/conversations/{phone}/messages/draft",
    dependencies=[Depends(require_admin)],
)
def create_conversation_draft(
    phone: str = Path(pattern=PHONE_PATTERN),
    payload: DraftRequest = ...,
):
    """Persist inbound messages and never store/allow an AI draft after takeover."""
    try:
        return process_customer_message(phone, payload.message)
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Conversation storage is busy; retry safely") from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Business knowledge unavailable") from exc


@app.get("/webhook/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    configured_token = get_settings().whatsapp_verify_token
    if mode == "subscribe" and configured_token and verify_token == configured_token and challenge is not None:
        return PlainTextResponse(content=challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


@app.post("/webhook/whatsapp")
async def receive_whatsapp_webhook(request: Request):
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    entries = payload.get("entry", []) if isinstance(payload, dict) else []
    inbound_messages = []
    has_statuses = False
    for entry in entries if isinstance(entries, list) else []:
        for change in entry.get("changes", []) if isinstance(entry, dict) else []:
            value = change.get("value", {}) if isinstance(change, dict) else {}
            if value.get("statuses"):
                has_statuses = True
            messages = value.get("messages", [])
            if isinstance(messages, list):
                inbound_messages.extend(messages)

    if not inbound_messages:
        return {"status": "ignored" if has_statuses else "accepted"}

    results = []
    for message in inbound_messages:
        if not isinstance(message, dict) or message.get("type") != "text":
            results.append({"status": "ignored"})
            continue
        customer_phone = message.get("from")
        text_body = (message.get("text") or {}).get("body")
        if not isinstance(customer_phone, str) or not isinstance(text_body, str) or not text_body.strip():
            results.append({"status": "ignored"})
            continue
        try:
            result = process_customer_message(customer_phone, text_body.strip())
        except (sqlite3.Error, FileNotFoundError, ValueError):
            # Return a retryable error rather than acknowledging an unprocessed inbound message.
            raise HTTPException(status_code=503, detail="Could not process inbound WhatsApp message")

        if result.get("handoff_required"):
            notify_owner_handoff(
                customer_phone,
                text_body.strip(),
                reason="El agente detectó que se necesita atención del equipo.",
            )
            sent = send_whatsapp_text(customer_phone, result.get("reply") or "Un asesor continuará contigo.")
            results.append({"status": "human_handoff", "customer_notified": sent})
        elif result.get("send_allowed") and result.get("reply"):
            sent = send_whatsapp_text(customer_phone, result["reply"])
            results.append({"status": "replied" if sent else "reply_not_sent"})
        else:
            # A human has taken over; never send another automated reply.
            results.append({"status": "human_takeover_active"})

    return {"status": "processed", "results": results}


@app.get("/api/v1/conversations/{phone}/state", dependencies=[Depends(require_admin)])
def conversation_state(phone: str = Path(pattern=PHONE_PATTERN)):
    return get_conversation(_phone(phone))


@app.get("/api/v1/conversations/{phone}/messages", dependencies=[Depends(require_admin)])
def conversation_history(
    phone: str = Path(pattern=PHONE_PATTERN),
    limit: int = Query(default=50, ge=1, le=200),
):
    return {"phone": _phone(phone), "messages": get_messages(phone, limit)}


@app.post("/api/v1/conversations/{phone}/pause", dependencies=[Depends(require_admin)])
def pause_conversation(phone: str = Path(pattern=PHONE_PATTERN)):
    phone = _phone(phone)
    set_mode(phone, "human")
    record_message(phone, "system", "El equipo tomó el control de la conversación.")
    return {"phone": phone, "mode": "human"}


@app.post("/api/v1/conversations/{phone}/resume", dependencies=[Depends(require_admin)])
def resume_conversation(phone: str = Path(pattern=PHONE_PATTERN)):
    phone = _phone(phone)
    set_mode(phone, "automatic")
    record_message(phone, "system", "La atención automática fue reactivada.")
    return {"phone": phone, "mode": "automatic"}


@app.get("/bookings/availability")
def booking_availability(
    date: str = Query(..., min_length=10, max_length=10),
    time_slot: str | None = Query(default=None, min_length=5, max_length=5),
):
    try:
        return get_availability(date, time_slot)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Booking storage is unavailable") from exc


@app.post("/bookings", status_code=201)
def booking_create(payload: BookingCreateRequest):
    try:
        return create_booking(
            phone=payload.phone,
            customer_name=payload.customer_name,
            date=payload.date,
            time_slot=payload.time_slot,
            package=payload.package,
            players=payload.players,
        )
    except BookingConflictError as exc:
        raise HTTPException(status_code=409, detail="That date and time slot is already occupied") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Booking storage is unavailable") from exc


@app.get("/bookings", dependencies=[Depends(require_admin)])
def bookings_list(date: str | None = Query(default=None, min_length=10, max_length=10)):
    try:
        return {"bookings": list_bookings(date)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Booking storage is unavailable") from exc
