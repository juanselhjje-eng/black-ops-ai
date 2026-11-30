"""Small, fail-safe WhatsApp Cloud API client and owner handoff alerts."""

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def send_whatsapp_text(to_phone: str, text: str) -> bool:
    """Send a plain-text WhatsApp message; return False on configuration/API errors."""
    settings = get_settings()
    if not (
        settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_api_version
        and to_phone
        and text
    ):
        logger.warning("WhatsApp credentials or message details are missing; message not sent")
        return False

    url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "text",
        "text": {"preview_url": False, "body": text},
    }
    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=15.0)
        response.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        logger.warning("WhatsApp Cloud API request failed: %s", exc)
        return False


def notify_owner_handoff(
    customer_phone: str, customer_message: str, reason: str
) -> bool:
    """Notify the configured owner that this customer needs a human response."""
    owner_phone = get_settings().owner_whatsapp_phone
    if not owner_phone:
        logger.warning("Owner WhatsApp phone is not configured; handoff alert not sent")
        return False

    alert = (
        "🚨 BLACK OPS PAINTBALL — requiere intervención humana\n"
        f"Cliente: {customer_phone}\n"
        f"Motivo: {reason}\n"
        f"Mensaje del cliente: {customer_message[:1200]}\n"
        "La atención automática quedó pausada para esta conversación."
    )
    return send_whatsapp_text(owner_phone, alert)
