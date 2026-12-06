"""Document ledger, gap detection and acquisition guidance."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.models import Document, Worker
from backend.services.schemes import SchemeStore, store

RECEIVED_STATUSES = {"available", "reported"}
DOC_STATUS_LABELS = {
    "hi": {
        "available": "उपलब्ध",
        "reported": "मिला — जाँच बाकी",
        "pending_verification": "जाँच बाकी",
        "missing": "नहीं है",
    },
    "en": {
        "available": "Available",
        "reported": "Received — verification pending",
        "pending_verification": "Verification pending",
        "missing": "Missing",
    },
}


def get_document(worker: Worker, doc_type: str) -> Document | None:
    for document in worker.documents:
        if document.doc_type == doc_type:
            return document
    return None


def document_status(worker: Worker, doc_type: str) -> str:
    document = get_document(worker, doc_type)
    if document is None:
        return "missing"
    return document.status if document.status in DOC_STATUS_LABELS["hi"] else "missing"


def is_received(worker: Worker, doc_type: str) -> bool:
    return document_status(worker, doc_type) in RECEIVED_STATUSES


def upsert_document(
    db: Session,
    worker: Worker,
    doc_type: str,
    status: str,
    *,
    file_name: str | None = None,
    file_path: str | None = None,
    ocr_text: str | None = None,
    note: str | None = None,
    verified_by: str | None = None,
    mime_type: str | None = None,
    sha256: str | None = None,
    scan_status: str | None = None,
) -> Document:
    document = get_document(worker, doc_type)
    if document is None:
        document = Document(worker_id=worker.id, doc_type=doc_type, status=status)
        db.add(document)
        worker.documents.append(document)
    document.status = status
    if file_name is not None:
        document.file_name = file_name
    if file_path is not None:
        document.file_path = file_path
    if ocr_text is not None:
        document.ocr_text = ocr_text
    if note is not None:
        document.note = note
    if verified_by is not None:
        document.verified_by = verified_by
    if mime_type is not None:
        document.mime_type = mime_type
    if sha256 is not None:
        document.sha256 = sha256
    if scan_status is not None:
        document.scan_status = scan_status
    db.flush()
    return document


def document_catalog() -> dict[str, dict[str, Any]]:
    return store.documents


def checklist_for_scheme(worker: Worker, scheme: dict[str, Any], language: str = "hi") -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for doc_type in scheme.get("required_documents", []):
        meta = store.document(doc_type)
        status = document_status(worker, doc_type)
        document = get_document(worker, doc_type)
        items.append(
            {
                "doc_type": doc_type,
                "name_hi": meta.get("name_hi", doc_type),
                "name_en": meta.get("name_en", doc_type),
                "where_hi": meta.get("where_hi", ""),
                "where_en": meta.get("where_en", ""),
                "fallback_hi": meta.get("fallback_hi", ""),
                "fallback_en": meta.get("fallback_en", ""),
                "official_url": meta.get("official_url", ""),
                "status": status,
                "status_hi": DOC_STATUS_LABELS["hi"][status],
                "status_en": DOC_STATUS_LABELS["en"][status],
                "required": True,
                "file_name": document.file_name if document else None,
                "note": document.note if document else None,
            }
        )
    for doc_type in scheme.get("supporting_documents", []):
        meta = store.document(doc_type)
        status = document_status(worker, doc_type)
        items.append(
            {
                "doc_type": doc_type,
                "name_hi": meta.get("name_hi", doc_type),
                "name_en": meta.get("name_en", doc_type),
                "where_hi": meta.get("where_hi", ""),
                "where_en": meta.get("where_en", ""),
                "fallback_hi": meta.get("fallback_hi", ""),
                "fallback_en": meta.get("fallback_en", ""),
                "official_url": meta.get("official_url", ""),
                "status": status,
                "status_hi": DOC_STATUS_LABELS["hi"][status],
                "status_en": DOC_STATUS_LABELS["en"][status],
                "required": False,
                "file_name": document.file_name if document else None,
                "note": document.note if document else None,
            }
        )
    return items


def missing_documents(worker: Worker, scheme: dict[str, Any], *, required_only: bool = True) -> list[str]:
    return [
        doc_type
        for doc_type in scheme.get("required_documents", [])
        if document_status(worker, doc_type) not in RECEIVED_STATUSES
    ]


def received_count(worker: Worker, scheme: dict[str, Any]) -> tuple[int, int]:
    required = scheme.get("required_documents", [])
    received = sum(1 for doc_type in required if is_received(worker, doc_type))
    return received, len(required)


def pending_verification(worker: Worker) -> list[Document]:
    return [doc for doc in worker.documents if doc.status in {"reported", "pending_verification"}]


def all_document_rows(worker: Worker) -> list[dict[str, Any]]:
    """A compact profile-level document ledger, including missing required docs."""

    all_types: list[str] = []
    for scheme in store.all():
        for doc_type in scheme["required_documents"]:
            if doc_type not in all_types:
                all_types.append(doc_type)
    for document in worker.documents:
        if document.doc_type not in all_types:
            all_types.append(document.doc_type)

    rows = []
    for doc_type in all_types:
        meta = store.document(doc_type)
        status = document_status(worker, doc_type)
        document = get_document(worker, doc_type)
        rows.append(
            {
                "doc_type": doc_type,
                "name_hi": meta.get("name_hi", doc_type),
                "name_en": meta.get("name_en", doc_type),
                "status": status,
                "status_hi": DOC_STATUS_LABELS["hi"][status],
                "status_en": DOC_STATUS_LABELS["en"][status],
                "file_name": document.file_name if document else None,
                "mime_type": document.mime_type if document else None,
                "sha256": document.sha256 if document else None,
                "scan_status": document.scan_status if document else None,
                "note": document.note if document else None,
                "where_hi": meta.get("where_hi", ""),
                "where_en": meta.get("where_en", ""),
                "fallback_hi": meta.get("fallback_hi", ""),
            }
        )
    return rows


def guidance_for_document(doc_type: str, language: str = "hi") -> str | None:
    meta = store.document(doc_type)
    if not meta:
        return None
    if language == "hi":
        text = f"{meta.get('name_hi')}: {meta.get('where_hi')}"
        if meta.get("fallback_hi"):
            text += f"\nविकल्प: {meta['fallback_hi']}"
        return text
    text = f"{meta.get('name_en')}: {meta.get('where_en')}"
    if meta.get("fallback_en"):
        text += f"\nFallback: {meta['fallback_en']}"
    return text


def find_document_in_text(text: str) -> str | None:
    """Small deterministic alias resolver for chat questions about documents."""

    lower = text.lower()
    aliases = {
        "school_certificate": [
            "school certificate", "स्कूल प्रमाण", "स्कूल सर्टिफिकेट", "bonafide",
            "बोनाफाइड", "study certificate", "school proof",
        ],
        "labour_card": ["labour card", "labor card", "लेबर कार्ड", "श्रमिक कार्ड", "labour", "लेबर"],
        "aadhaar": ["aadhaar", "aadhar", "आधार"],
        "bank_passbook": ["bank passbook", "passbook", "बैंक पासबुक", "खाता"],
        "marksheet": ["marksheet", "mark sheet", "मार्कशीट", "अंकतालिका"],
        "daughter_age_proof": ["daughter age", "बेटी की उम्र", "आयु प्रमाण"],
        "marriage_card": ["marriage card", "विवाह कार्ड", "शादी का कार्ड"],
        "medical_certificate": ["doctor certificate", "medical certificate", "डॉक्टर", "मेडिकल"],
        "hospital_estimate": ["estimate", "अनुमान"],
        "hospital_bill": ["hospital bill", "बिल"],
        "discharge_summary": ["discharge", "डिस्चार्ज"],
        "birth_certificate": ["birth certificate", "जन्म प्रमाण"],
        "death_certificate": ["death certificate", "मृत्यु प्रमाण"],
        "disability_certificate": ["disability certificate", "दिव्यांगता"],
        "fir_police_report": ["fir", "police report", "पुलिस रिपोर्ट"],
        "self_declaration": ["self declaration", "स्व-घोषणा", "स्वघोषणा"],
        "passport_photo": ["photo", "फोटो"],
    }
    for doc_type, words in aliases.items():
        if any(word in lower for word in words):
            return doc_type
    return None
