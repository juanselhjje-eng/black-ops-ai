import re

from pydantic import BaseModel, Field, field_validator


class DraftRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, strict=True)

    @field_validator("message")
    @classmethod
    def message_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value


class DraftResponse(BaseModel):
    reply: str
    confidence: str
    handoff_required: bool


class ConversationState(BaseModel):
    phone: str
    mode: str
