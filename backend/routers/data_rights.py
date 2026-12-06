"""Worker data access, correction, erasure and decision provenance."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker, utcnow
from backend.services import audit, auth, data_rights, eligibility, provenance

router = APIRouter(tags=["data-rights"])


class CorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: dict[str, Any] = Field(min_length=1)
    reason: str = Field(min_length=8, max_length=1000)


class ErasureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=8, max_length=1000)
    confirm: bool = False


class FactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    value: Any = None
    source: Literal["self_reported", "document", "staff", "government", "system"] = "self_reported"
    confidence: float | None = Field(default=None, ge=0, le=1)
    conflicts: list[dict[str, Any]] = Field(default_factory=list, max_length=10)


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


@router.get("/workers/{worker_id}/decisions/{decision_id}")
def worker_decision(
    worker_id: str,
    decision_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    decision = provenance.decision_by_id(db, decision_id, worker_id=worker.id)
    if decision is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return {"decision": decision}


@router.get("/workers/{worker_id}/questions")
def worker_questions(
    worker_id: str,
    request: Request,
    language: Literal["hi", "en"] = "hi",
    limit: int = 5,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    auth.authorize_worker_id(request, db, worker.id)
    return eligibility.plan_questions(worker, language, limit=max(1, min(limit, 10)))


@router.post("/workers/{worker_id}/facts")
def update_fact(
    worker_id: str,
    payload: FactUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    session = auth.authorize_worker_id(request, db, worker.id)
    facts = dict(worker.facts or {})
    facts[payload.field] = payload.value
    worker.facts = facts
    meta = dict(worker.fact_meta or {})
    existing = dict(meta.get(payload.field) or {})
    existing.update(
        {
            "source": payload.source,
            "confidence": payload.confidence
            if payload.confidence is not None
            else eligibility.DEFAULT_CONFIDENCE.get(payload.source, 0.7),
            "conflicts": payload.conflicts,
            "updated_at": utcnow().isoformat(timespec="seconds") + "Z",
            "actor_id": session.worker_id if session else worker.id,
        }
    )
    meta[payload.field] = existing
    worker.fact_meta = meta
    worker.updated_at = utcnow()
    results = eligibility.evaluate_all(worker, worker.language or "hi")
    provenance.record_all(db, worker, results)
    audit.record(
        db,
        "worker.fact.updated",
        actor_type="worker",
        actor_id=session.worker_id if session else worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="update",
        payload={
            "field": payload.field,
            "source": payload.source,
            "confidence": existing["confidence"],
            "conflict_count": len(payload.conflicts),
        },
    )
    db.commit()
    return {
        "field": payload.field,
        "fact_meta": existing,
        "eligibility": [
            {
                "scheme_id": result["id"],
                "status": result["status"],
                "reason_codes": result["reason_codes"],
            }
            for result in results
        ],
    }
