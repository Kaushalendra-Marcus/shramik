"""Staff casework console: caseload, verification and notes.

A shared demo key protects these endpoints. It is deliberately a demo-grade
auth mechanism, not a production identity system.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import STAFF_KEY
from backend.database import get_db
from backend.models import Application, CaseNote, Document, Worker, utcnow
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services import eligibility as elig
from backend.services import memory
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
    x_staff_key: str | None = Header(default=None, alias="X-Staff-Key"),
    key: str | None = Query(default=None, description="Demo fallback for curl"),
) -> str:
    supplied = x_staff_key or key or ""
    if not supplied or not secrets.compare_digest(supplied, STAFF_KEY):
        raise HTTPException(status_code=401, detail="invalid staff key")
    return supplied


class VerifyRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)
    verified_by: str | None = Field(default=None, max_length=120)


class RejectRequest(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class NoteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    author: str = Field(default="Staff", max_length=120)


@router.get("/overview")
def overview(_: str = Depends(require_staff), db: Session = Depends(get_db)):
    workers = db.scalars(select(Worker)).all()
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
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    workers = db.scalars(select(Worker).order_by(Worker.last_active_at.desc())).all()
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
        rows.append(staff_row(worker))
    return {"cases": rows, "count": len(rows)}


@router.get("/workers/{worker_id}")
def staff_worker(
    worker_id: str,
    language: Literal["hi", "en"] = "hi",
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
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
        "worker": worker_full(worker, language),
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
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail="unknown document type")
    docs.upsert_document(
        db,
        worker,
        doc_type,
        "available",
        verified_by=payload.verified_by or "Staff",
        note=payload.note or "Verified by staff.",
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
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail="unknown document type")
    docs.upsert_document(db, worker, doc_type, "missing", note=payload.note)
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    db.commit()
    return {"ok": True}


@router.post("/workers/{worker_id}/notes", status_code=201)
def add_note(
    worker_id: str,
    payload: NoteRequest,
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    note = CaseNote(worker_id=worker.id, author=payload.author, note=payload.note)
    db.add(note)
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
    _: str = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    scheme = store.get(scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    application = apps.get_application(worker, scheme_id) or apps.start_application(db, worker, scheme_id)
    ok, error = apps.mark_current_step_done(db, worker, application)
    if not ok:
        raise HTTPException(status_code=400, detail=error)
    memory.refresh_memory(db, worker)
    db.commit()
    return {"ok": True, "application": application_detail(worker, application, "hi")}


@router.get("/workers/{worker_id}/messages")
def staff_messages(worker_id: str, _: str = Depends(require_staff), db: Session = Depends(get_db)):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    messages = sorted(worker.messages, key=lambda msg: msg.created_at)
    return {"messages": [message_out(message) for message in messages]}
