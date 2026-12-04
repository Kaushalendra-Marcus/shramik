"""Conversation endpoints and the web bootstrap payload."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.agent import graph as agent
from backend.database import get_db
from backend.models import Worker
from backend.services.serializers import message_out, worker_full

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    worker_id: str | None = None
    phone: str | None = None
    channel: Literal["web", "whatsapp", "voice", "staff"] = "web"
    language: Literal["hi", "en"] | None = None


@router.get("/bootstrap")
def bootstrap(
    worker_id: str | None = None,
    language: Literal["hi", "en"] | None = None,
    db: Session = Depends(get_db),
):
    payload = agent.bootstrap(db, worker_id=worker_id, language=language)
    return payload


@router.post("/chat")
def chat(request: ChatRequest, db: Session = Depends(get_db)):
    if request.worker_id:
        worker = db.get(Worker, request.worker_id)
        if worker is None:
            raise HTTPException(status_code=404, detail="worker not found")
    try:
        result = agent.run_agent(
            db,
            request.message,
            worker_id=request.worker_id,
            phone=request.phone,
            channel=request.channel,
            language=request.language,
        )
    except Exception as exc:  # pragma: no cover - surfaced to the UI
        db.rollback()
        raise HTTPException(status_code=500, detail=f"agent error: {exc}") from exc

    return {
        "worker": worker_full(result.worker, result.worker.language),
        "message": message_out(result.message),
        "suggestions": result.suggestions,
        "langgraph": result.langgraph,
    }


@router.get("/workers/{worker_id}/messages")
def messages(worker_id: str, limit: int = 100, db: Session = Depends(get_db)):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    ordered = sorted(worker.messages, key=lambda item: item.created_at)
    return {"messages": [message_out(message) for message in ordered[-max(1, min(limit, 200)):]]}
