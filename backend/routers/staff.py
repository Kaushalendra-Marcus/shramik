"""Staff casework console: caseload, verification and notes.

A shared demo key protects these endpoints. It is deliberately a demo-grade
auth mechanism, not a production identity system.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Application, CaseNote, Document, Worker, utcnow
from backend.services import applications as apps
from backend.services import audit
from backend.services import documents as docs
from backend.services import eligibility as elig
from backend.services import memory
from backend.services import staff_auth
from backend.services.schemes import store
from backend.services.serializers import (
    application_detail,
    message_out,
    scheme_card,
    staff_row,
    worker_brief,
    worker_full,
)

router = APIRouter(prefix="/staff", tags=["staff"])


def require_staff(
    request: Request,
    x_staff_key: str | None = Header(default=None, alias="X-Staff-Key"),
    key: str | None = Query(default=None, description="Demo fallback for curl"),
    db: Session = Depends(get_db),
) -> staff_auth.StaffPrincipal:
    principal = staff_auth.resolve_staff(db, request, x_staff_key or key)
    request.state.staff = principal
    return principal


class VerifyRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)
    verified_by: str | None = Field(default=None, max_length=120)


class RejectRequest(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class NoteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    author: str = Field(default="Staff", max_length=120)


@router.get("/overview")
def overview(
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "staff.read")
    workers = [
        worker
        for worker in db.scalars(select(Worker)).all()
        if staff_auth.assigned(db, principal, worker.id)
    ]
    applications = db.scalars(select(Application)).all()
    pending = db.scalars(
        select(Document).where(Document.status.in_(["reported", "pending_verification"]))
    ).all()
    eligible = 0
    registered = 0
    for worker in workers:
        results = elig.evaluate_all(worker, worker.language or "hi")
        if results and results[0]["status"] == "eligible":
            eligible += 1
        if worker.registered_worker and worker.registration_active:
            registered += 1
    return {
        "workers": len(workers),
        "open_applications": sum(1 for app in applications if app.status != "approved"),
        "pending_verification": len(pending),
        "eligible_workers": eligible,
        "registered_workers": registered,
        "documents": len(pending),
        "generated_at": utcnow().isoformat(timespec="seconds") + "Z",
    }


@router.get("/cases")
def cases(
    query: str | None = None,
    status: Literal["all", "documents_pending", "ready_to_apply", "submitted", "approved"] = "all",
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "staff.read")
    workers = [
        worker
        for worker in db.scalars(select(Worker).order_by(Worker.last_active_at.desc())).all()
        if staff_auth.assigned(db, principal, worker.id)
    ]
    needle = (query or "").strip().lower()
    rows = []
    for worker in workers:
        if needle:
            haystack = " ".join(
                filter(None, [worker.name, worker.district, worker.phone, worker.id])
            ).lower()
            if needle not in haystack:
                continue
        application = apps.open_application(worker)
        if status != "all" and (application is None or application.status != status):
            continue
        rows.append(staff_row(worker, viewer_role=principal.role))
    return {"cases": rows, "count": len(rows)}


@router.get("/workers/{worker_id}")
def staff_worker(
    worker_id: str,
    language: Literal["hi", "en"] = "hi",
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id)
    application = apps.open_application(worker)
    applications = []
    for item in worker.applications:
        applications.append(
            {
                **application_detail(worker, item, language),
                "notes": item.notes,
                "created_at": item.created_at.isoformat(timespec="seconds") if item.created_at else None,
            }
        )
    messages = sorted(worker.messages, key=lambda msg: msg.created_at)
    all_documents = docs.all_document_rows(worker)
    if application:
        scheme = store.require(application.scheme_id)
        wanted = set(scheme.get("required_documents", []) + scheme.get("supporting_documents", []))
        visible_documents = [
            row
            for row in all_documents
            if row["doc_type"] in wanted or row["status"] != "missing" or row.get("file_name") or row.get("note")
        ]
    else:
        visible_documents = [
            row
            for row in all_documents
            if row["status"] != "missing" or row.get("file_name") or row.get("note")
        ]
    return {
        "worker": worker_full(worker, language, viewer_role=principal.role),
        "application": application_detail(worker, application, language) if application else None,
        "applications": applications,
        "notes": [
            {
                "id": note.id,
                "author": note.author,
                "note": note.note,
                "created_at": note.created_at.isoformat(timespec="seconds") if note.created_at else None,
            }
            for note in sorted(worker.notes, key=lambda item: item.created_at, reverse=True)
        ],
        "messages": [message_out(message) for message in messages[-30:]],
        "documents": visible_documents,
        "pending_verification": [doc.doc_type for doc in docs.pending_verification(worker)],
    }


@router.post("/workers/{worker_id}/documents/{doc_type}/verify")
def verify_document(
    worker_id: str,
    doc_type: str,
    payload: VerifyRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="document.verify")
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail="unknown document type")
    docs.upsert_document(
        db,
        worker,
        doc_type,
        "available",
        verified_by=payload.verified_by or principal.name or "Staff",
        note=payload.note or "Verified by staff.",
    )
    audit.record(
        db,
        "document.verified",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="verify",
        payload={"doc_type": doc_type, "role": principal.role, "note": payload.note},
    )
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    db.commit()
    return {"ok": True, "document": next(r for r in docs.all_document_rows(worker) if r["doc_type"] == doc_type)}


@router.post("/workers/{worker_id}/documents/{doc_type}/reject")
def reject_document(
    worker_id: str,
    doc_type: str,
    payload: RejectRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="document.reject")
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail="unknown document type")
    docs.upsert_document(db, worker, doc_type, "missing", note=payload.note)
    audit.record(
        db,
        "document.rejected",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="reject",
        payload={"doc_type": doc_type, "role": principal.role, "note": payload.note},
    )
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    db.commit()
    return {"ok": True}


@router.post("/workers/{worker_id}/notes", status_code=201)
def add_note(
    worker_id: str,
    payload: NoteRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="note.create")
    note = CaseNote(
        worker_id=worker.id,
        author=payload.author or principal.name or "Staff",
        note=payload.note,
    )
    db.add(note)
    audit.record(
        db,
        "case.note.created",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="note",
        payload={"note_id": note.id, "role": principal.role},
    )
    db.commit()
    db.refresh(note)
    return {
        "id": note.id,
        "author": note.author,
        "note": note.note,
        "created_at": note.created_at.isoformat(timespec="seconds") if note.created_at else None,
    }


@router.post("/workers/{worker_id}/applications/{scheme_id}/advance")
def advance_application(
    worker_id: str,
    scheme_id: str,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="application.advance")
    scheme = store.get(scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    application = apps.get_application(worker, scheme_id) or apps.start_application(db, worker, scheme_id)
    ok, error = apps.mark_current_step_done(db, worker, application)
    if not ok:
        raise HTTPException(status_code=400, detail=error)
    audit.record(
        db,
        "application.advanced",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="advance",
        payload={"scheme_id": scheme_id, "status": application.status, "role": principal.role},
    )
    memory.refresh_memory(db, worker)
    db.commit()
    return {"ok": True, "application": application_detail(worker, application, "hi")}


@router.get("/workers/{worker_id}/messages")
def staff_messages(
    worker_id: str,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id)
    messages = sorted(worker.messages, key=lambda msg: msg.created_at)
    return {"messages": [message_out(message) for message in messages]}


@router.get("/me")
def staff_me(principal: staff_auth.StaffPrincipal = Depends(require_staff)):
    return {"staff": staff_auth.public_principal(principal)}


@router.get("/permissions")
def permission_matrix(principal: staff_auth.StaffPrincipal = Depends(require_staff)):
    return {
        "roles": {
            role: sorted(permissions)
            for role, permissions in staff_auth.PERMISSIONS.items()
        },
        "current": staff_auth.public_principal(principal),
    }


class RevealRequest(BaseModel):
    field: Literal["phone"]
    reason: str = Field(min_length=8, max_length=500)


@router.post("/workers/{worker_id}/reveal")
def reveal_pii(
    worker_id: str,
    payload: RevealRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="pii.reveal")
    value = worker.phone if payload.field == "phone" else None
    audit.record(
        db,
        "pii.revealed",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="reveal",
        payload={"field": payload.field, "reason": payload.reason, "role": principal.role},
    )
    db.commit()
    return {"field": payload.field, "value": value, "expires_in": 60}


@router.get("/audit")
def audit_events(
    worker_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "audit.read")
    query = select(audit.AuditEvent).order_by(audit.AuditEvent.id.desc()).limit(max(1, min(limit, 500)))
    if worker_id:
        query = query.where(audit.AuditEvent.subject_id == worker_id)
    if event_type:
        query = query.where(audit.AuditEvent.event_type == event_type)
    events = db.scalars(query).all()
    return {
        "events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "event_version": event.event_version,
                "actor_type": event.actor_type,
                "actor_id": event.actor_id,
                "subject_type": event.subject_type,
                "subject_id": event.subject_id,
                "action": event.action,
                "request_id": event.request_id,
                "payload": event.payload,
                "prev_hash": event.prev_hash,
                "event_hash": event.event_hash,
                "created_at": event.created_at.isoformat(timespec="seconds") + "Z",
            }
            for event in events
        ]
    }


@router.get("/audit/verify")
def audit_verify(
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "audit.read")
    return audit.verify_chain(db)
