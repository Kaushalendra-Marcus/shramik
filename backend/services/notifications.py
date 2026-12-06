"""Delivery adapters shared by OTP, reminders and notifications.

Without provider credentials the service runs in demo mode: the message is
recorded as not delivered and never contains a secret in logs or responses.
"""

from __future__ import annotations

import logging

import httpx

from backend.config import (
    WHATSAPP_API_VERSION,
    WHATSAPP_PHONE_NUMBER_ID,
    WHATSAPP_TOKEN,
)

logger = logging.getLogger(__name__)


def whatsapp_configured() -> bool:
    return bool(WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID)


async def send_whatsapp_text(to: str, text: str) -> bool:
    if not whatsapp_configured():
        return False
    url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"},
                json={
                    "messaging_product": "whatsapp",
                    "to": to,
                    "type": "text",
                    "text": {"body": text[:4000]},
                },
            )
            response.raise_for_status()
        return True
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("WhatsApp delivery failed for %s: %s", to[-4:], exc)
        return False


async def deliver_otp(phone: str, code: str, language: str = "hi") -> str:
    text = (
        f"श्रमिक साथी AI: आपका सत्यापन कोड {code} है। यह 5 मिनट में समाप्त होगा। "
        "किसी को यह कोड न बताएँ।"
        if language == "hi"
        else f"Shramik Saathi AI: your verification code is {code}. "
        "It expires in 5 minutes. Never share this code."
    )
    if await send_whatsapp_text(phone, text):
        return "whatsapp"
    return "demo"
