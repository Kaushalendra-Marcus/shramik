"""Scheme library and deterministic eligibility views."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Worker
from backend.services import eligibility as elig
from backend.services.schemes import store
from backend.services.serializers import scheme_detail, scheme_library

router = APIRouter(tags=["schemes"])


@router.get("/schemes")
def list_schemes(
    worker_id: str | None = None,
    language: Literal["hi", "en"] = "hi",
    db: Session = Depends(get_db),
):
    library = scheme_library(language)
    matches: dict[str, dict] = {}
    worker = db.get(Worker, worker_id) if worker_id else None
    if worker is not None:
        for result in elig.evaluate_all(worker, language):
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
        payload["match"] = scheme_detail(elig.evaluate_scheme(worker, scheme, language), language)
    return payload


@router.get("/documents")
def document_catalogue():
    return {
        "documents": store.documents,
        "version": store.version_stamp(),
    }
