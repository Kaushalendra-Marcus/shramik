"""Capability registry, preflight and adapter submission endpoints.

The worker-facing endpoints never claim a live integration unless the registry
allows it. When no live adapter is enabled they return the manual pack and a
clear next step instead of a false success.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker
from backend.services import auth, integrations
from backend.services.schemes import store

router = APIRouter(tags=["integrations"])


class SubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: Literal["upbocw", "uplmis", "edistrict"]
    idempotency_key: str = Field(min_length=8, max_length=120)
    confirmed: bool = False
    consent: bool = False
    simulate: Literal["failure", "validation"] | None = None


def _worker(db: Session, worker_id: str) -> Worker:
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    return worker


@router.get("/capabilities")
def capabilities(language: Literal["hi", "en"] = "hi"):
    return integrations.ui_capabilities(language)


@router.get("/workers/{worker_id}/applications/{scheme_id}/preflight")
def application_preflight(
    worker_id: str,
    scheme_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    scheme = store.get(scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    return integrations.preflight(worker, scheme)


@router.get("/workers/{worker_id}/applications/{scheme_id}/manual-pack")
def application_manual_pack(
    worker_id: str,
    scheme_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    scheme = store.get(scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    return integrations.manual_pack(worker, scheme)


@router.post("/workers/{worker_id}/applications/{scheme_id}/submissions")
def create_submission(
    worker_id: str,
    scheme_id: str,
    payload: SubmissionRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    session = auth.authorize_worker_id(request, db, worker.id)
    if not payload.consent:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONSENT_CONFIRMATION_REQUIRED",
                "message": "Explicit consent confirmation is required before submission.",
            },
        )
    return integrations.submit_application(
        db,
        worker,
        scheme_id,
        payload.provider_id,
        idempotency_key=payload.idempotency_key,
        confirmed=payload.confirmed,
        request_id=getattr(request.state, "request_id", None),
        actor_id=session.worker_id if session else worker.id,
        simulate=payload.simulate,
    )


@router.get("/workers/{worker_id}/submissions")
def list_submissions(
    worker_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    rows = integrations.submissions_for_worker(db, worker.id)
    return {"submissions": rows, "count": len(rows)}


@router.post("/workers/{worker_id}/submissions/{submission_id}/poll")
def poll_submission(
    worker_id: str,
    submission_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    return integrations.poll_submission(
        db,
        worker,
        submission_id,
        request_id=getattr(request.state, "request_id", None),
    )
