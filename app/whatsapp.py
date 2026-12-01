"""Evolution API v2 WhatsApp client and owner handoff alerts."""

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def send_whatsapp_text(to_phone: str, text: str) -> bool:
    """Send a plain-text WhatsApp message through Evolution API v2."""
    settings = get_settings()
    if not (settings.evolution_api_url and settings.evolution_api_key
            and settings.evolution_instance_name and to_phone and text):
        logger.warning("Evolution API credentials or message details are missing; message not sent")
        return False

    url = (f"{settings.evolution_api_url.rstrip('/')}/message/sendText/"
           f"{settings.evolution_instance_name}")
    headers = {"apikey": settings.evolution_api_key, "Content-Type": "application/json"}
    try:
        response = httpx.post(
            url, headers=headers, json={"number": to_phone, "text": text}, timeout=15.0
        )
        response.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        logger.warning("Evolution API request failed: %s", exc)
        return False


def notify_owner_handoff(customer_phone: str, customer_message: str, reason: str) -> bool:
    """Notify the configured owner that this customer needs a human response."""
    owner_phone = get_settings().owner_whatsapp_phone
    if not owner_phone:
        logger.warning("Owner WhatsApp phone is not configured; handoff alert not sent")
        return False
    alert = (
        "🚨 BLACK OPS PAINTBALL — requiere intervención humana\n"
        f"Cliente: {customer_phone}\nMotivo: {reason}\n"
        f"Mensaje del cliente: {customer_message[:1200]}\n"
        "La atención automática quedó pausada para esta conversación."
    )
    return send_whatsapp_text(owner_phone, alert)
