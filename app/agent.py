from app.knowledge import load_knowledge


HUMAN_KEYWORDS = (
    "asesor", "persona", "humano", "encargado", "dueño",
    "hablar con alguien", "hablar con una persona",
)


def draft_reply(message: str) -> tuple[str, str, bool]:
    text = message.casefold().strip()

    if any(keyword in text for keyword in HUMAN_KEYWORDS):
        return (
            "Claro. Voy a solicitar que una persona del equipo continúe contigo.",
            "high",
            True,
        )

    knowledge = load_knowledge()
    faq = knowledge.get("faq", [])

    for item in faq:
        keywords = [str(value).casefold() for value in item.get("keywords", [])]
        if keywords and any(keyword in text for keyword in keywords):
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
