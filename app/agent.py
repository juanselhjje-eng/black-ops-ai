import re
import unicodedata

from app.knowledge import load_knowledge


HUMAN_KEYWORDS = (
    "asesor", "persona", "humano", "encargado", "dueno",
    "hablar con alguien", "hablar con una persona",
)


def normalize_text(value: str) -> str:
    """Normalize accents and punctuation for tolerant Spanish matching."""
    value = unicodedata.normalize("NFD", value.casefold())
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def draft_reply(message: str) -> tuple[str, str, bool]:
    text = normalize_text(message)

    if any(normalize_text(keyword) in text for keyword in HUMAN_KEYWORDS):
        return (
            "Claro. Voy a solicitar que una persona del equipo continúe contigo.",
            "high",
            True,
        )

    knowledge = load_knowledge()
    faq = knowledge.get("faq", [])

    for item in faq:
        keywords = [normalize_text(str(value)) for value in item.get("keywords", [])]
        if keywords and any(
            re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text)
            for keyword in keywords if keyword
        ):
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
