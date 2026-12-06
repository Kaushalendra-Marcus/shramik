"""Worker access, correction and erasure workflows."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from backend.config import TOKEN_PEPPER
from backend.models import (
    AgentAssignment,
    AuthSession,
    CaseNote,
    ConsentEvent,
    DataRequest,
    Document,
    EligibilityDecision,
    IdentityLink,
    Message,
    Worker,
    utcnow,
)
from backend.services import audit
from backend.services import eligibility as elig
from backend.services import provenance
from backend.services.serializers import iso, worker_full

SLA_DAYS = 30
BACKUP_EXPIRY_DAYS = 35

SAFE_CORRECTIONS = {
    "name",
    "district",
    "age",
    "gender",
    "language",
    "children",
    "facts",
    "up_resident",
    "is_construction_worker",
    "registered_worker",
    "registration_active",
    "membership_days",
    "days_worked_12m",
    "labour_card_no",
}


def _request(
    db: Session,
    worker: Worker,
    kind: str,
    *,
    details: dict[str, Any] | None = None,
    actor_type: str = "worker",
    actor_id: str | None = None,
) -> DataRequest:
    now = utcnow()
    row = DataRequest(
        worker_id=worker.id,
        kind=kind,
        status="received",
        details=details or {},
        sla_due_at=now + timedelta(days=SLA_DAYS),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        f"data.{kind}.requested",
        actor_type=actor_type,
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action=kind,
        payload={"request_id": row.id, "sla_due_at": row.sla_due_at.isoformat()},
    )
    return row


def export_payload(db: Session, worker: Worker) -> dict[str, Any]:
    from backend.services import consent as consent_service
    from backend.services import provenance as provenance_service

    request = _request(db, worker, "export")
    request.status = "completed"
    request.resolved_at = utcnow()
    request.response = {"format": "json", "backup_expiry_days": BACKUP_EXPIRY_DAYS}
    payload = {
        "format": "shramik-saathi.worker-export.v1",
        "generated_at": iso(utcnow()),
        "worker": worker_full(worker, worker.language),
        "documents": [
            {
                "doc_type": document.doc_type,
                "status": document.status,
                "file_name": document.file_name,
                "note": document.note,
                "updated_at": iso(document.updated_at),
            }
            for document in worker.documents
        ],
        "applications": [
            {
                "scheme_id": application.scheme_id,
                "status": application.status,
                "current_step": application.current_step,
                "steps": application.steps,
                "notes": application.notes,
                "created_at": iso(application.created_at),
            }
            for application in worker.applications
        ],
        "messages": [
            {
                "role": message.role,
                "content": message.content,
                "channel": message.channel,
                "created_at": iso(message.created_at),
            }
            for message in worker.messages
        ],
        "consents": consent_service.history(db, worker.id),
        "decisions": provenance_service.decisions_for_worker(db, worker.id, limit=500),
        "request_id": request.id,
        "backup_expiry_days": BACKUP_EXPIRY_DAYS,
        "notice": "Local exports are generated on demand. Backups containing this record age out within 35 days.",
    }
    db.commit()
    return payload


def apply_correction(
    db: Session,
    worker: Worker,
    changes: dict[str, Any],
    *,
    reason: str,
    actor_type: str = "worker",
    actor_id: str | None = None,
) -> dict[str, Any]:
    if not changes:
        raise HTTPException(status_code=422, detail="at least one correction is required")
    unknown = sorted(set(changes) - SAFE_CORRECTIONS)
    request = _request(
        db,
        worker,
        "correction",
        details={"changes": changes, "reason": reason},
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if unknown:
        request.status = "pending_review"
        request.response = {
            "applied": [],
            "pending_fields": unknown,
            "message": "These fields require staff verification.",
        }
        db.commit()
        return _request_out(request)

    for field, value in changes.items():
        if field == "language" and value not in {"hi", "en"}:
            raise HTTPException(status_code=422, detail="language must be hi or en")
        if field == "age" and value is not None and (int(value) < 0 or int(value) > 120):
            raise HTTPException(status_code=422, detail="age is out of range")
        setattr(worker, field, value)
    worker.updated_at = utcnow()

    results = elig.evaluate_all(worker, worker.language or "hi")
    provenance.record_all(db, worker, results)
    request.status = "completed"
    request.resolved_at = utcnow()
    request.response = {
        "applied": sorted(changes),
        "pending_fields": [],
        "eligibility_recomputed": len(results),
    }
    audit.record(
        db,
        "data.correction.applied",
        actor_type=actor_type,
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="correct",
        payload={"request_id": request.id, "fields": sorted(changes)},
    )
    db.commit()
    return _request_out(request)


def erase(
    db: Session,
    worker: Worker,
    *,
    reason: str,
    actor_type: str = "worker",
    actor_id: str | None = None,
) -> dict[str, Any]:
    request = _request(
        db,
        worker,
        "erasure",
        details={"reason": reason},
        actor_type=actor_type,
        actor_id=actor_id,
    )
    hold = any(
        application.status in {"submitted", "approved"}
        for application in worker.applications
    )
    if hold:
        request.legal_hold = True
        request.status = "blocked_legal_hold"
        request.response = {
            "message": "An application is under a statutory retention period. Personal data is retained until the legal hold ends.",
            "retention": "7 years after the final application decision",
        }
        audit.record(
            db,
            "data.erasure.blocked",
            actor_type=actor_type,
            actor_id=actor_id or worker.id,
            subject_type="worker",
            subject_id=worker.id,
            action="erase",
            payload={"request_id": request.id, "reason": "legal_hold"},
        )
        db.commit()
        return _request_out(request)

    original_phone = worker.phone
    pseudonym = "deleted-" + hashlib.sha256((TOKEN_PEPPER + original_phone).encode()).hexdigest()[:20]

    for document in list(worker.documents):
        if document.file_path:
            try:
                Path(document.file_path).unlink(missing_ok=True)
            except OSError:
                pass
    for model in (Document, Message, CaseNote, AgentAssignment, IdentityLink, EligibilityDecision):
        db.execute(delete(model).where(model.worker_id == worker.id))
    for application in worker.applications:
        application.notes = None
        application.steps = []
    worker.name = "Anonymised worker"
    worker.phone = pseudonym
    worker.language = "hi"
    worker.district = None
    worker.age = None
    worker.gender = None
    worker.up_resident = None
    worker.is_construction_worker = None
    worker.registered_worker = None
    worker.registration_active = None
    worker.membership_days = None
    worker.labour_card_no = None
    worker.days_worked_12m = None
    worker.children = None
    worker.facts = {}
    worker.state = {"erased": True}
    worker.memory_summary = ""
    worker.updated_at = utcnow()

    # Consent history is append-only, but guardian identifiers must go.
    db.execute(
        update(ConsentEvent)
        .where(ConsentEvent.worker_id == worker.id)
        .values(guardian_name=None, guardian_relation=None, guardian_phone=None, details={})
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.worker_id == worker.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )

    request.status = "completed"
    request.resolved_at = utcnow()
    request.response = {
        "message": "Personal data was erased or irreversibly anonymised.",
        "backup_expiry_days": BACKUP_EXPIRY_DAYS,
        "retained": [
            "anonymised application outcome",
            "minimal consent and audit events",
        ],
    }
    audit.record(
        db,
        "data.erasure.completed",
        actor_type=actor_type,
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="erase",
        payload={"request_id": request.id, "backup_expiry_days": BACKUP_EXPIRY_DAYS},
    )
    db.commit()
    return _request_out(request)


def _request_out(row: DataRequest) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "details": row.details,
        "response": row.response,
        "legal_hold": row.legal_hold,
        "sla_due_at": iso(row.sla_due_at),
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
        "resolved_at": iso(row.resolved_at),
    }


def list_requests(db: Session, worker_id: str | None = None) -> list[dict[str, Any]]:
    query = select(DataRequest).order_by(DataRequest.created_at.desc())
    if worker_id:
        query = query.where(DataRequest.worker_id == worker_id)
    return [_request_out(row) for row in db.scalars(query).all()]


def resolve(
    db: Session,
    request_id: str,
    *,
    status: str,
    response: dict[str, Any] | None = None,
    actor_id: str | None = None,
) -> dict[str, Any]:
    row = db.get(DataRequest, request_id)
    if row is None:
        raise HTTPException(status_code=404, detail="data request not found")
    if status not in {"received", "in_review", "completed", "rejected", "blocked_legal_hold"}:
        raise HTTPException(status_code=422, detail="unknown status")
    row.status = status
    row.response = response or row.response
    if status in {"completed", "rejected", "blocked_legal_hold"}:
        row.resolved_at = utcnow()
    row.updated_at = utcnow()
    audit.record(
        db,
        "data.request.resolved",
        actor_type="staff",
        actor_id=actor_id,
        subject_type="worker",
        subject_id=row.worker_id,
        action=status,
        payload={"request_id": row.id},
    )
    db.commit()
    return _request_out(row)
