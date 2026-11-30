import secrets

from fastapi import Header, HTTPException

from app.config import get_settings


def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    expected = settings.admin_api_key
    if not expected:
        if settings.app_env not in {"development", "test"}:
            raise HTTPException(status_code=503, detail="Admin API key is not configured")
        return
    if settings.app_env == "production" and len(expected) < 32:
        raise HTTPException(status_code=503, detail="Admin API key must contain at least 32 characters")
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
