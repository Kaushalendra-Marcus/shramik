"""Conversation endpoints and the web bootstrap payload."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.agent import graph as agent
from backend.config import auth_required
from backend.database import get_db
from backend.models import Worker
from backend.services import auth
from backend.services import eligibility as elig
from backend.services import provenance
from backend.services.serializers import message_out, worker_full

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    worker_id: str | None = Field(default=None, max_length=36)
    phone: str | None = Field(default=None, max_length=20)
    channel: Literal["web", "whatsapp", "voice", "staff"] = "web"
    language: Literal["hi", "en"] | None = None


@router.get("/bootstrap")
def bootstrap(
    request: Request,
    worker_id: str | None = None,
    language: Literal["hi", "en"] | None = None,
    db: Session = Depends(get_db),
):
    session = auth.optional_worker(request, db)
    if auth_required():
        if session is None:
            raise HTTPException(status_code=401, detail="authentication required")
        if worker_id and worker_id != session.worker_id:
            raise HTTPException(status_code=403, detail="forbidden for this worker")
        worker_id = worker_id or session.worker_id
    payload = agent.bootstrap(db, worker_id=worker_id, language=language)
    return payload


@router.post("/chat")
def chat(payload: ChatRequest, request: Request, db: Session = Depends(get_db)):
    session = auth.optional_worker(request, db)
    if auth_required():
        if session is None:
            raise HTTPException(status_code=401, detail="authentication required")
        if payload.worker_id and payload.worker_id != session.worker_id:
            raise HTTPException(status_code=403, detail="forbidden for this worker")
        worker = db.get(Worker, session.worker_id)
        if worker is None:
            raise HTTPException(status_code=404, detail="worker not found")
        if payload.phone and payload.phone != worker.phone:
            raise HTTPException(status_code=403, detail="phone does not match the session")
        payload = payload.model_copy(update={"worker_id": session.worker_id, "phone": None})

    if payload.worker_id:
        worker = db.get(Worker, payload.worker_id)
        if worker is None:
            raise HTTPException(status_code=404, detail="worker not found")
    try:
        result = agent.run_agent(
            db,
            payload.message,
            worker_id=payload.worker_id,
            phone=payload.phone,
            channel=payload.channel,
            language=payload.language,
        )
    except Exception as exc:  # pragma: no cover - surfaced to the UI
        db.rollback()
        raise HTTPException(status_code=500, detail=f"agent error: {exc}") from exc

    results = elig.evaluate_all(result.worker, result.worker.language or "hi")
    provenance.record_all(
        db,
        result.worker,
        results,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()

    return {
        "worker": worker_full(result.worker, result.worker.language),
        "message": message_out(result.message),
        "suggestions": result.suggestions,
        "langgraph": result.langgraph,
        "decisions": [
            {
                "scheme_id": item["id"],
                "status": item["status"],
                "input_hash": item["input_hash"],
                "reason_codes": item["reason_codes"],
            }
            for item in results
        ],
    }


@router.get("/workers/{worker_id}/messages")
def messages(
    worker_id: str,
    request: Request,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    ordered = sorted(worker.messages, key=lambda item: item.created_at)
    return {"messages": [message_out(message) for message in ordered[-max(1, min(limit, 200)):]]}
