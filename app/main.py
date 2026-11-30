from contextlib import asynccontextmanager
import sqlite3

from fastapi import Depends, FastAPI, HTTPException, Path, Query

from app.agent import draft_reply
from app.config import get_settings
from app.conversations import (
    check_database,
    get_conversation,
    get_messages,
    get_mode,
    get_recent_context,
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
    yield


app = FastAPI(title=settings.app_name, version="0.5.0", lifespan=lifespan)


def _phone(value: str) -> str:
    if not __import__("re").fullmatch(PHONE_PATTERN, value):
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
        mode = get_mode(phone)
        history = get_recent_context(phone, limit=8)
        record_message(phone, "customer", payload.message)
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
