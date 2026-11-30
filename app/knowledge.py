import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings


@lru_cache
def load_knowledge() -> dict[str, Any]:
    path = Path(get_settings().knowledge_file)
    if not path.exists():
        raise FileNotFoundError(f"Knowledge file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def public_business_info() -> dict[str, Any]:
    data = load_knowledge()
    return {
        "business": data.get("business", {}),
        "packages": data.get("packages", []),
        "reservation_policy": data.get("reservation_policy", {}),
    }
