from pydantic import BaseModel, Field


class DraftRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class DraftResponse(BaseModel):
    reply: str
    confidence: str
    handoff_required: bool


class ConversationState(BaseModel):
    phone: str
    mode: str
