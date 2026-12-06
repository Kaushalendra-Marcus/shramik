"""WhatsApp Cloud API webhook and a local simulator.

The webhook always acknowledges Meta quickly. When WHATSAPP_TOKEN and
WHATSAPP_PHONE_NUMBER_ID are configured, replies are sent through the Graph
API; otherwise the generated reply is returned for the simulator/audit log.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent import graph as agent
from backend.config import (
    WHATSAPP_API_VERSION,
    WHATSAPP_APP_SECRET,
    WHATSAPP_PHONE_NUMBER_ID,
    WHATSAPP_TOKEN,
    WHATSAPP_VERIFY_TOKEN,
)
from backend.database import get_db
from backend.models import Worker
from backend.services import audit, consent
from backend.services.whatsapp import render_reply

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


@router.get("/webhook")
def verify_webhook(request: Request):
    params = request.query_params
    if params.get("hub.mode") == "subscribe" and params.get("hub.verify_token") == WHATSAPP_VERIFY_TOKEN:
        return PlainTextResponse(params.get("hub.challenge", "ok"))
    raise HTTPException(status_code=403, detail="verification failed")


def _extract_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    extracted: list[dict[str, str]] = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            for message in value.get("messages", []) or []:
                sender = message.get("from")
                if not sender:
                    continue
                text = ""
                if message.get("type") == "text":
                    text = (message.get("text") or {}).get("body", "")
                elif message.get("type") == "button":
                    text = (message.get("button") or {}).get("text", "")
                elif message.get("type") == "interactive":
                    interactive = message.get("interactive") or {}
                    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    text = reply.get("title", "")
                if text:
                    extracted.append({"from": sender, "text": text, "id": message.get("id", "")})
    return extracted


async def _send_whatsapp(to: str, text: str) -> bool:
    if not (WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID):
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
        logger.warning("WhatsApp send failed for %s: %s", to, exc)
        return False


@router.post("/webhook")
async def receive_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    if WHATSAPP_APP_SECRET:
        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(
            WHATSAPP_APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(status_code=403, detail="invalid signature")
    try:
        payload = json.loads(raw_body) if raw_body else {}
    except Exception:
        return Response(status_code=200)

    results = []
    for message in _extract_messages(payload):
        sender = message["from"]
        worker = db.scalar(select(Worker).where(Worker.phone == sender))
        try:
            result = agent.run_agent(
                db,
                message["text"],
                phone=sender,
                channel="whatsapp",
                language=worker.language if worker else "hi",
            )
            reply = render_reply(result.text, result.blocks, result.worker.language)
            allowed = consent.is_granted(db, result.worker.id, "whatsapp_messaging")
            if not allowed:
                audit.record(
                    db,
                    "whatsapp.outbound.blocked",
                    actor_type="system",
                    actor_id=sender,
                    subject_type="worker",
                    subject_id=result.worker.id,
                    action="send",
                    payload={"reason": "consent_required"},
                )
                db.commit()
            sent = await _send_whatsapp(sender, reply) if allowed else False
            results.append(
                {
                    "from": sender,
                    "reply": reply,
                    "sent": sent,
                    "worker_id": result.worker.id,
                    "reason": None if allowed else "whatsapp_messaging consent is not granted",
                }
            )
        except Exception as exc:  # pragma: no cover - webhook resilience
            logger.exception("WhatsApp agent failure: %s", exc)
            db.rollback()
            results.append({"from": sender, "error": str(exc), "sent": False})

    return {
        "ok": True,
        "processed": len(results),
        "mode": "live" if (WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID) else "demo",
        "results": results,
    }


class SimulateRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=20)
    message: str = Field(min_length=1, max_length=1000)


@router.post("/simulate")
def simulate(payload: SimulateRequest, db: Session = Depends(get_db)):
    """Local channel simulator: shows exactly what WhatsApp would receive."""

    worker = db.scalar(select(Worker).where(Worker.phone == payload.phone))
    result = agent.run_agent(
        db,
        payload.message,
        phone=payload.phone,
        channel="whatsapp",
        language=worker.language if worker else "hi",
    )
    return {
        "worker_id": result.worker.id,
        "language": result.worker.language,
        "text": render_reply(result.text, result.blocks, result.worker.language),
        "raw_text": result.text,
        "blocks": result.blocks,
        "suggestions": result.suggestions,
        "consent_granted": consent.is_granted(db, result.worker.id, "whatsapp_messaging"),
    }
