import re
import unicodedata
from typing import Any

from app.knowledge import load_knowledge


HUMAN_KEYWORDS = (
    "asesor", "persona", "humano", "encargado", "dueno",
    "hablar con alguien", "hablar con una persona",
)
FOLLOW_UP_KEYWORDS = (
    "cuanto", "cuesta", "precio", "vale", "incluye", "duracion",
    "dura", "y ese", "y esa", "ese paquete", "esa opcion", "y el", "y la",
)
PACKAGE_ALIASES = {"estandar": "Estándar", "tactico": "Táctico", "elite": "Élite"}


def normalize_text(value: str) -> str:
    """Normalize accents and punctuation for tolerant Spanish matching."""
    value = unicodedata.normalize("NFD", value.casefold())
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _contains(text: str, term: str) -> bool:
    normalized = normalize_text(term)
    return bool(normalized) and bool(
        re.search(rf"(?<![a-z0-9]){re.escape(normalized)}(?![a-z0-9])", text)
    )


def _contextual_package_reply(
    text: str, history: list[dict[str, Any]] | None, knowledge: dict[str, Any]
) -> str | None:
    """Resolve a package follow-up only when recent customer context is unambiguous."""
    if not history or not any(_contains(text, term) for term in FOLLOW_UP_KEYWORDS):
        return None

    # Only use the latest customer turn. Older package mentions become stale
    # as soon as the customer changes topic; guessing could quote the wrong price.
    latest_customer = next(
        (entry for entry in reversed(history) if entry.get("role") == "customer"),
        None,
    )
    if latest_customer is None:
        return None
    previous = normalize_text(str(latest_customer.get("content", "")))
    matches = [alias for alias in PACKAGE_ALIASES if _contains(previous, alias)]
    if len(matches) != 1:
        return None
    package_key = matches[0]

    package = next(
        (item for item in knowledge.get("packages", [])
         if normalize_text(str(item.get("name", ""))) == package_key),
        None,
    )
    if not package:
        return None

    duration = package.get("duration_hours")
    balls = package.get("balls_per_person")
    price = package.get("price_cop_per_person")
    if duration is None or balls is None or price is None:
        return None
    display_name = PACKAGE_ALIASES[package_key]
    if duration == 1.5:
        duration_text = "1 hora y media"
    elif duration == 1:
        duration_text = "1 hora"
    else:
        duration_text = f"{duration:g} horas"
    formatted_price = f"{price:,}".replace(",", ".")
    return (
        f"Claro, seguimos hablando del paquete {display_name}. "
        f"Dura {duration_text}, incluye {balls} bolas por persona "
        f"y cuesta ${formatted_price} COP por persona."
    )


def draft_reply(
    message: str, history: list[dict[str, Any]] | None = None
) -> tuple[str, str, bool]:
    text = normalize_text(message)

    if any(_contains(text, keyword) for keyword in HUMAN_KEYWORDS):
        return (
            "Claro. Voy a solicitar que una persona del equipo continúe contigo.",
            "high",
            True,
        )

    knowledge = load_knowledge()
    contextual = _contextual_package_reply(text, history, knowledge)
    if contextual:
        return contextual, "high", False

    for item in knowledge.get("faq", []):
        keywords = [normalize_text(str(value)) for value in item.get("keywords", [])]
        if keywords and any(_contains(text, keyword) for keyword in keywords if keyword):
            answer = item.get("answer", "").strip()
            if answer:
                return answer, "medium", False

    return (
        "¡Gracias por escribir a Black Ops Paintball! No tengo información "
        "confirmada para responder eso con seguridad. Voy a solicitar ayuda "
        "del equipo para darte una respuesta correcta.",
        "low",
        True,
    )
