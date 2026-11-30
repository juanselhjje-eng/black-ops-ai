from contextlib import asynccontextmanager
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from fastapi import Depends, FastAPI, HTTPException, Path, Query

from app.agent import draft_reply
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

settings = get_settings()
PHONE_PATTERN = r"^\+?[1-9][0-9]{7,14}$"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    init_bookings_db()
    yield


app = FastAPI(title=settings.app_name, version="0.6.0", lifespan=lifespan)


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


@app.post(
    "/api/v1/conversations/{phone}/messages/draft",
    dependencies=[Depends(require_admin)],
)
def create_conversation_draft(
    phone: str = Path(pattern=PHONE_PATTERN),
    payload: DraftRequest = ...,
):
    """Persist inbound messages and never store/allow an AI draft after takeover."""
    _phone(phone)
    try:
        mode, history = begin_customer_turn(phone, payload.message, limit=8)
        if mode == "human":
            return {
                "phone": phone, "mode": "human", "send_allowed": False,
                "reply": None, "reason": "Human takeover is active for this conversation.",
            }

        reply, confidence, handoff = draft_reply(payload.message, history=history)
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
    except sqlite3.OperationalError as exc:
        raise HTTPException(status_code=503, detail="Conversation storage is busy; retry safely") from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Business knowledge unavailable") from exc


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
