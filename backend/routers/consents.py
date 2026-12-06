"""Worker-facing consent centre and privacy notices."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker
from backend.services import auth, consent

router = APIRouter(tags=["consent"])


class ConsentChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str = Field(min_length=3, max_length=40)
    action: Literal["granted", "withdrawn"]
    notice_version: str | None = Field(default=None, max_length=30)
    content_hash: str | None = Field(default=None, max_length=64)
    channel: Literal["web", "whatsapp", "voice", "staff", "paper"] = "web"
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    guardian_name: str | None = Field(default=None, max_length=160)
    guardian_relation: str | None = Field(default=None, max_length=60)
    guardian_phone: str | None = Field(default=None, max_length=20)


def _worker(db: Session, worker_id: str) -> Worker:
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    return worker


@router.get("/consent-notices")
def list_notices():
    return {
        "version": consent.NOTICE_VERSION,
        "notices": consent.notices(),
    }


@router.get("/workers/{worker_id}/consents")
def get_consents(worker_id: str, request: Request, db: Session = Depends(get_db)):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    return {
        "worker_id": worker.id,
        "purposes": consent.summary(db, worker.id),
        "history": consent.history(db, worker.id),
        "guardian_required": consent.guardian_required(worker),
    }


@router.post("/workers/{worker_id}/consents")
def change_consent(
    worker_id: str,
    payload: ConsentChange,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    session = auth.authorize_worker_id(request, db, worker.id)
    if payload.purpose not in consent.PURPOSES:
        raise HTTPException(status_code=422, detail="unknown consent purpose")

    if payload.action == "granted" and consent.guardian_required(worker):
        if payload.purpose != "child_guardian":
            consent.require_guardian_consent(db, worker)
        elif not (payload.guardian_name and payload.guardian_relation and payload.guardian_phone):
            raise HTTPException(
                status_code=422,
                detail="guardian details are required for a worker under 18",
            )

    consent.record_event(
        db,
        worker,
        payload.purpose,
        payload.action,
        actor_type="worker",
        actor_id=session.worker_id if session else worker.id,
        channel=payload.channel,
        version=payload.notice_version,
        content_hash=payload.content_hash,
        expires_in_days=payload.expires_in_days,
        guardian_name=payload.guardian_name,
        guardian_relation=payload.guardian_relation,
        guardian_phone=payload.guardian_phone,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return {
        "worker_id": worker.id,
        "purposes": consent.summary(db, worker.id),
        "history": consent.history(db, worker.id),
    }
