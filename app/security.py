import secrets

from fastapi import Header, HTTPException

from app.config import get_settings


def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_api_key
    if not expected:
        if get_settings().app_env == "production":
            raise HTTPException(status_code=503, detail="Admin API key is not configured")
        return
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
