from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query

from app.agent import draft_reply
from app.config import get_settings
from app.conversations import (
    get_conversation,
    get_messages,
    get_mode,
    get_recent_context,
    init_database,
    record_message,
    set_mode,
)
from app.knowledge import public_business_info
from app.schemas import DraftRequest, DraftResponse
from app.security import require_admin

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(title=settings.app_name, version="0.4.0", lifespan=lifespan)


@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "stage": "contextual-memory"}


@app.get("/health")
def health():
    init_database()
    return {"status": "ok", "environment": settings.app_env, "storage": "sqlite"}


@app.get("/api/v1/business")
def business():
    return public_business_info()


@app.post("/api/v1/messages/draft", response_model=DraftResponse)
def create_draft(payload: DraftRequest):
    try:
        reply, confidence, handoff = draft_reply(payload.message)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="Knowledge base unavailable") from exc
    return DraftResponse(reply=reply, confidence=confidence, handoff_required=handoff)


@app.post(
    "/api/v1/conversations/{phone}/messages/draft",
    dependencies=[Depends(require_admin)],
)
def create_conversation_draft(phone: str, payload: DraftRequest):
    """Persist incoming messages and use bounded history only in automatic mode."""
    mode = get_mode(phone)
    history = get_recent_context(phone, limit=8)
    record_message(phone, "customer", payload.message)
    if mode == "human":
        return {
            "phone": phone,
            "mode": "human",
            "send_allowed": False,
            "reply": None,
            "reason": "Human takeover is active for this conversation.",
        }

    reply, confidence, handoff = draft_reply(payload.message, history=history)
    if handoff:
        set_mode(phone, "human")
        record_message(phone, "system", "Escalación solicitada; atención automática pausada.")
    else:
        record_message(phone, "assistant", reply)
    return {
        "phone": phone,
        "mode": get_mode(phone),
        "send_allowed": not handoff,
        "reply": reply,
        "confidence": confidence,
        "handoff_required": handoff,
    }


@app.get("/api/v1/conversations/{phone}/state", dependencies=[Depends(require_admin)])
def conversation_state(phone: str):
    return get_conversation(phone)


@app.get("/api/v1/conversations/{phone}/messages", dependencies=[Depends(require_admin)])
def conversation_history(phone: str, limit: int = Query(default=50, ge=1, le=200)):
    return {"phone": phone, "messages": get_messages(phone, limit)}


@app.post("/api/v1/conversations/{phone}/pause", dependencies=[Depends(require_admin)])
def pause_conversation(phone: str):
    set_mode(phone, "human")
    record_message(phone, "system", "El equipo tomó el control de la conversación.")
    return {"phone": phone, "mode": "human"}


@app.post("/api/v1/conversations/{phone}/resume", dependencies=[Depends(require_admin)])
def resume_conversation(phone: str):
    set_mode(phone, "automatic")
    record_message(phone, "system", "La atención automática fue reactivada.")
    return {"phone": phone, "mode": "automatic"}
