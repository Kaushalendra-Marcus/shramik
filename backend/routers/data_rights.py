"""Worker data access, correction, erasure and decision provenance."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker
from backend.services import auth, data_rights, provenance

router = APIRouter(tags=["data-rights"])


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: dict[str, Any] = Field(min_length=1)
    reason: str = Field(min_length=8, max_length=1000)


class ErasureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=8, max_length=1000)
    confirm: bool = False


def _worker(db: Session, worker_id: str) -> Worker:
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    return worker


@router.get("/workers/{worker_id}/export")
def export_worker(
    worker_id: str,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    payload = data_rights.export_payload(db, worker)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="shramik-saathi-{worker.id}-export.json"'
    )
    response.headers["Cache-Control"] = "no-store"
    return payload


@router.post("/workers/{worker_id}/corrections")
def correct_worker(
    worker_id: str,
    payload: CorrectionRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    session = auth.authorize_worker_id(request, db, worker.id)
    return {
        "request": data_rights.apply_correction(
            db,
            worker,
            payload.changes,
            reason=payload.reason,
            actor_id=session.worker_id if session else worker.id,
        )
    }


@router.post("/workers/{worker_id}/erasure")
def erase_worker(
    worker_id: str,
    payload: ErasureRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    session = auth.authorize_worker_id(request, db, worker.id)
    if not payload.confirm:
        raise HTTPException(status_code=422, detail="erasure must be explicitly confirmed")
    return {
        "request": data_rights.erase(
            db,
            worker,
            reason=payload.reason,
            actor_id=session.worker_id if session else worker.id,
        )
    }


@router.get("/workers/{worker_id}/data-requests")
def worker_requests(worker_id: str, request: Request, db: Session = Depends(get_db)):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    return {"requests": data_rights.list_requests(db, worker.id)}


@router.get("/workers/{worker_id}/decisions")
def worker_decisions(
    worker_id: str,
    request: Request,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    return {
        "decisions": provenance.decisions_for_worker(db, worker.id, limit=limit),
    }
