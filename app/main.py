from fastapi import Depends, FastAPI, HTTPException

from app.agent import draft_reply
from app.config import get_settings
from app.conversations import get_mode, set_mode
from app.knowledge import public_business_info
from app.schemas import DraftRequest, DraftResponse
from app.security import require_admin

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.2.0")


@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "stage": "foundation"}


@app.get("/health")
def health():
    return {"status": "ok", "environment": settings.app_env}


@app.get("/api/v1/business")
def business():
    return public_business_info()


@app.post("/api/v1/messages/draft", response_model=DraftResponse)
def create_draft(payload: DraftRequest):
    try:
        reply, confidence, handoff = draft_reply(payload.message)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="Knowledge base unavailable") from exc
    return DraftResponse(
        reply=reply,
        confidence=confidence,
        handoff_required=handoff,
    )


@app.post(
    "/api/v1/conversations/{phone}/messages/draft",
    dependencies=[Depends(require_admin)],
)
def create_conversation_draft(phone: str, payload: DraftRequest):
    """Prepare a reply only when the conversation is in automatic mode."""
    mode = get_mode(phone)
    if mode == "human":
        return {
            "phone": phone,
            "mode": "human",
            "send_allowed": False,
            "reply": None,
            "reason": "Human takeover is active for this conversation.",
        }

    reply, confidence, handoff = draft_reply(payload.message)
    if handoff:
        set_mode(phone, "human")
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
    return {"phone": phone, "mode": get_mode(phone)}


@app.post("/api/v1/conversations/{phone}/pause", dependencies=[Depends(require_admin)])
def pause_conversation(phone: str):
    return {"phone": phone, "mode": set_mode(phone, "human")}


@app.post("/api/v1/conversations/{phone}/resume", dependencies=[Depends(require_admin)])
def resume_conversation(phone: str):
    return {"phone": phone, "mode": set_mode(phone, "automatic")}
