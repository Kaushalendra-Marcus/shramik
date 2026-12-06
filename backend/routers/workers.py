"""Worker profile, document upload and document status endpoints."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.graph import create_worker
from backend.config import MAX_UPLOAD_BYTES, UPLOAD_DIR
from backend.database import get_db
from backend.models import Worker
from backend.services import applications as apps
from backend.services import auth
from backend.services import documents as docs
from backend.services import memory
from backend.services import ocr
from backend.services import uploads
from backend.services.memory import format_last_active
from backend.services.schemes import store
from backend.services.serializers import worker_full

router = APIRouter(tags=["workers"])


class WorkerCreate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    language: Literal["hi", "en"] = "hi"
    source: Literal["web", "whatsapp", "voice"] = "web"


class DocumentUpdate(BaseModel):
    status: Literal["reported", "missing", "pending_verification"]
    note: str | None = Field(default=None, max_length=500)


class LanguageUpdate(BaseModel):
    language: Literal["hi", "en"]


@router.get("/workers")
def list_workers(request: Request, db: Session = Depends(get_db)):
    session = auth.optional_worker(request, db)
    if auth.auth_required() and session is None:
        raise HTTPException(status_code=401, detail="authentication required")
    workers = db.scalars(select(Worker).order_by(Worker.created_at)).all()
    if session is not None and session.worker_id:
        workers = [worker for worker in workers if worker.id == session.worker_id]
    return {
        "workers": [
            {
                "id": worker.id,
                "name": worker.name,
                "district": worker.district,
                "language": worker.language,
                "last_active_label": format_last_active(worker.last_active_at),
                "profile_completion": memory.profile_completion(worker),
            }
            for worker in workers
        ]
    }


@router.post("/workers", status_code=201)
def new_worker(payload: WorkerCreate, db: Session = Depends(get_db)):
    worker = create_worker(db, name=payload.name, language=payload.language, source=payload.source)
    return {"worker": worker_full(worker, worker.language)}


@router.get("/workers/{worker_id}")
def get_worker(
    worker_id: str,
    request: Request,
    language: Literal["hi", "en"] | None = None,
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    return {"worker": worker_full(worker, language)}


@router.post("/workers/{worker_id}/documents/{doc_type}/upload")
def upload_document(
    worker_id: str,
    doc_type: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail=f"unknown document type: {doc_type}")

    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large (max 10 MB)")
    validated = uploads.validate_upload(file.filename, file.content_type, raw)

    target_dir = UPLOAD_DIR / worker.id
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{doc_type}-{uuid.uuid4().hex[:10]}{validated.suffix}"
    target = target_dir / stored_name
    target.write_bytes(validated.data)
    try:
        target.chmod(0o600)
    except OSError:
        pass

    text = ocr.extract_text(target, validated.mime_type)
    note = "Worker uploaded a file; staff verification pending."
    if validated.reencoded:
        note += " Image metadata was removed before storage."
    if validated.scan_status == "not_configured":
        note += " Malware scanning adapter is not configured."
    if text:
        note += " OCR text captured."
    docs.upsert_document(
        db,
        worker,
        doc_type,
        "reported",
        file_name=file.filename,
        file_path=str(target),
        ocr_text=text,
        note=note,
        mime_type=validated.mime_type,
        sha256=validated.sha256,
        scan_status=validated.scan_status,
    )
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    db.commit()
    db.refresh(worker)

    scheme_hint = None
    for application in worker.applications:
        if doc_type in store.require(application.scheme_id).get("required_documents", []):
            scheme_hint = application.scheme_id
            break
    return {
        "worker": worker_full(worker, worker.language),
        "document": next(
            (row for row in docs.all_document_rows(worker) if row["doc_type"] == doc_type),
            None,
        ),
        "ocr_text": text,
        "scheme_id": scheme_hint,
    }


@router.patch("/workers/{worker_id}/documents/{doc_type}")
def update_document(
    worker_id: str,
    doc_type: str,
    payload: DocumentUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    if doc_type not in store.documents:
        raise HTTPException(status_code=404, detail=f"unknown document type: {doc_type}")

    docs.upsert_document(db, worker, doc_type, payload.status, note=payload.note or "Updated by worker")
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    db.commit()
    db.refresh(worker)
    return {"worker": worker_full(worker, worker.language)}


@router.get("/workers/{worker_id}/documents")
def worker_documents(worker_id: str, request: Request, db: Session = Depends(get_db)):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    return {"documents": docs.all_document_rows(worker)}


@router.patch("/workers/{worker_id}/language")
def update_language(
    worker_id: str,
    payload: LanguageUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    auth.authorize_worker_id(request, db, worker.id)
    worker.language = payload.language
    memory.refresh_memory(db, worker)
    db.commit()
    db.refresh(worker)
    return {"worker": worker_full(worker, payload.language)}
