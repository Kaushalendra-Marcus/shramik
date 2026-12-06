"""Scheme library and deterministic eligibility views."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker
from backend.services import auth
from backend.services import eligibility as elig
from backend.services import provenance
from backend.services.schemes import store
from backend.services.serializers import scheme_detail, scheme_library

router = APIRouter(tags=["schemes"])


@router.get("/schemes")
def list_schemes(
    request: Request,
    worker_id: str | None = None,
    language: Literal["hi", "en"] = "hi",
    db: Session = Depends(get_db),
):
    library = scheme_library(language)
    matches: dict[str, dict] = {}
    worker = db.get(Worker, worker_id) if worker_id else None
    if worker is not None:
        auth.authorize_worker_id(request, db, worker.id)
        results = elig.evaluate_all(worker, language)
        provenance.record_all(
            db,
            worker,
            results,
            request_id=getattr(request.state, "request_id", None),
        )
        db.commit()
        for result in results:
            matches[result["id"]] = scheme_detail(result, language)
    for item in library:
        item["match"] = matches.get(item["id"])
    return {
        "schemes": library,
        "documents": store.documents,
        "version": store.version_stamp(),
    }


@router.get("/schemes/{scheme_id}")
def get_scheme(
    scheme_id: str,
    request: Request,
    worker_id: str | None = None,
    language: Literal["hi", "en"] = "hi",
    db: Session = Depends(get_db),
):
    scheme = store.get(scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="scheme not found")
    payload = {
        "scheme": scheme,
        "documents": {
            doc_type: store.document(doc_type)
            for doc_type in scheme.get("required_documents", []) + scheme.get("supporting_documents", [])
        },
    }
    if worker_id:
        worker = db.get(Worker, worker_id)
        if worker is None:
            raise HTTPException(status_code=404, detail="worker not found")
        auth.authorize_worker_id(request, db, worker.id)
        result = elig.evaluate_scheme(worker, scheme, language)
        provenance.record_decision(
            db,
            worker,
            result,
            request_id=getattr(request.state, "request_id", None),
        )
        db.commit()
        payload["match"] = scheme_detail(result, language)
    return payload


@router.get("/documents")
def document_catalogue():
    return {
        "documents": store.documents,
        "version": store.version_stamp(),
    }
