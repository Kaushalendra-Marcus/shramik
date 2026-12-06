"""Serialisation helpers shared by the web API, WhatsApp and staff views."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from backend.models import Application, Message, Worker
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services import eligibility as elig
from backend.services import memory
from backend.services.schemes import store

PII_ROLES = {"supervisor", "org-admin", "platform-admin"}


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    digits = "".join(character for character in phone if character.isdigit())
    if len(digits) < 4:
        return "****"
    prefix = "+91 " if len(digits) == 12 and digits.startswith("91") else ""
    return f"{prefix}******{digits[-4:]}"


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="seconds") + "Z"


def scheme_card(result: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    return {
        "scheme_id": result["id"],
        "name_hi": result["name_hi"],
        "name_en": result["name_en"],
        "short_hi": result["short_hi"],
        "short_en": result["short_en"],
        "category": result["category"],
        "icon": result["icon"],
        "percent": result["percent"],
        "met": result["met"],
        "unmet": result["unmet"],
        "unknown": result["unknown"],
        "total": result["total"],
        "status": result["status"],
        "status_hi": result["status_hi"],
        "status_en": result["status_en"],
        "benefit_hi": result.get("benefit_hi"),
        "benefit_en": result.get("benefit_en"),
        "next_question": result.get("next_question"),
        "reason_codes": result.get("reason_codes", []),
        "input_hash": result.get("input_hash"),
        "engine_version": result.get("engine_version"),
    }


def scheme_detail(result: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    return {
        **scheme_card(result, language),
        "criteria": result["criteria"],
        "required_documents": [
            {
                "doc_type": doc_type,
                "name_hi": store.document(doc_type).get("name_hi", doc_type),
                "name_en": store.document(doc_type).get("name_en", doc_type),
            }
            for doc_type in result["required_documents"]
        ],
        "source_url": result.get("source_url"),
        "source_label": result.get("source_label"),
        "last_verified": result.get("last_verified"),
        "version": result.get("version"),
    }


def worker_brief(
    worker: Worker,
    language: str | None = None,
    viewer_role: str | None = None,
) -> dict[str, Any]:
    language = language or worker.language or "hi"
    masked = viewer_role is not None and viewer_role not in PII_ROLES
    return {
        "id": worker.id,
        "phone": mask_phone(worker.phone) if masked else worker.phone,
        "phone_masked": masked,
        "name": worker.name,
        "language": worker.language,
        "district": worker.district,
        "age": worker.age,
        "gender": worker.gender,
        "days_worked_12m": worker.days_worked_12m,
        "registered_worker": worker.registered_worker,
        "registration_active": worker.registration_active,
        "membership_days": worker.membership_days,
        "children": worker.children or [],
        "profile_completion": memory.profile_completion(worker),
        "memory_summary": memory.build_memory_summary(worker, language),
        "last_active_at": iso(worker.last_active_at),
        "last_active_label": memory.format_last_active(worker.last_active_at, language),
        "source": worker.source,
        "up_resident": worker.up_resident,
        "is_construction_worker": worker.is_construction_worker,
    }


def worker_full(
    worker: Worker,
    language: str | None = None,
    viewer_role: str | None = None,
) -> dict[str, Any]:
    language = language or worker.language or "hi"
    results = elig.evaluate_all(worker, language)
    top = elig.recommend(worker, language, limit=3)
    return {
        **worker_brief(worker, language, viewer_role),
        "profile_items": memory.profile_items(worker, language),
        "documents": docs.all_document_rows(worker),
        "applications": [apps.application_summary(app) for app in worker.applications],
        "eligibility": [scheme_card(result, language) for result in results],
        "top_schemes": [scheme_card(result, language) for result in top],
        "open_application": (
            apps.application_block(worker, apps.open_application(worker), language)
            if apps.open_application(worker)
            else None
        ),
        "returning": memory.is_returning(worker),
    }


def application_detail(worker: Worker, application: Application, language: str = "hi") -> dict[str, Any]:
    return apps.application_block(worker, application, language)


def message_out(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "blocks": message.blocks or [],
        "channel": message.channel,
        "created_at": iso(message.created_at),
    }


def staff_row(worker: Worker, viewer_role: str | None = None) -> dict[str, Any]:
    language = worker.language or "hi"
    results = elig.evaluate_all(worker, language)
    top = results[0] if results else None
    application = apps.open_application(worker)
    app_summary = apps.application_summary(application) if application else None
    missing: list[dict[str, Any]] = []
    if application:
        scheme = store.require(application.scheme_id)
        missing = [
            {
                "doc_type": doc_type,
                "name_hi": store.document(doc_type).get("name_hi", doc_type),
                "status": docs.document_status(worker, doc_type),
                "status_hi": docs.DOC_STATUS_LABELS["hi"][docs.document_status(worker, doc_type)],
            }
            for doc_type in docs.missing_documents(worker, scheme)
        ]
    return {
        **worker_brief(worker, viewer_role=viewer_role),
        "top_scheme": scheme_card(top, language) if top else None,
        "application": app_summary,
        "missing_documents": missing,
        "documents_pending_verification": len(docs.pending_verification(worker)),
        "message_count": len(worker.messages),
        "open_applications": sum(1 for app in worker.applications if app.status != "approved"),
    }


def scheme_library(language: str = "hi") -> list[dict[str, Any]]:
    items = []
    for scheme in store.all():
        items.append(
            {
                "id": scheme["id"],
                "name_hi": scheme["name_hi"],
                "name_en": scheme["name_en"],
                "short_hi": scheme.get("short_hi", ""),
                "short_en": scheme.get("short_en", ""),
                "description_hi": scheme.get("description_hi", ""),
                "description_en": scheme.get("description_en", ""),
                "benefit_hi": scheme.get("benefit_hi", ""),
                "benefit_en": scheme.get("benefit_en", ""),
                "category": scheme.get("category"),
                "icon": scheme.get("icon"),
                "priority": scheme.get("priority", 100),
                "source_url": scheme.get("source_url"),
                "source_label": scheme.get("source_label"),
                "last_verified": scheme.get("last_verified"),
                "version": scheme.get("version"),
                "official_url": scheme.get("official_url"),
                "application_note_hi": scheme.get("application_note_hi"),
                "application_note_en": scheme.get("application_note_en"),
                "eligibility": [
                    {
                        "label_hi": criterion.get("label_hi"),
                        "label_en": criterion.get("label_en"),
                    }
                    for criterion in scheme.get("eligibility", [])
                ],
                "required_documents": [
                    {
                        "doc_type": doc_type,
                        "name_hi": store.document(doc_type).get("name_hi", doc_type),
                        "name_en": store.document(doc_type).get("name_en", doc_type),
                    }
                    for doc_type in scheme.get("required_documents", [])
                ],
                "application_steps": [
                    {
                        "key": step["key"],
                        "title_hi": step["title_hi"],
                        "title_en": step["title_en"],
                        "detail_hi": step.get("detail_hi", ""),
                        "detail_en": step.get("detail_en", ""),
                    }
                    for step in scheme.get("application_steps", [])
                ],
            }
        )
    return items
