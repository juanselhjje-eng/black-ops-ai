from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Black Ops AI"
    # Reject unknown values instead of accidentally treating a typo as development.
    app_env: Literal["development", "test", "production"] = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    admin_api_key: str = ""
    knowledge_file: str = "knowledge/black_ops.json"
    database_path: str = "data/black_ops.sqlite3"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    evolution_api_url: str | None = None
    evolution_api_key: str | None = None
    evolution_instance_name: str = "blackops"
    evolution_webhook_secret: str | None = None
    owner_whatsapp_phone: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
