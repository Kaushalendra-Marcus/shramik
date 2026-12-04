"""Application journey tracking and deterministic stage transitions."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Application, Worker, utcnow
from backend.services import documents as docs
from backend.services.schemes import SchemeStore, store

APP_STATUS_LABELS = {
    "hi": {
        "documents_pending": "दस्तावेज़ बाकी",
        "ready_to_apply": "आवेदन के लिए तैयार",
        "submitted": "आवेदन जमा",
        "approved": "स्वीकृत",
    },
    "en": {
        "documents_pending": "Documents pending",
        "ready_to_apply": "Ready to apply",
        "submitted": "Submitted",
        "approved": "Approved",
    },
}

SUBMISSION_STEP_KEYS = {"upload", "submit", "portal", "verify", "track", "receive"}


def _step_records(scheme: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "key": step["key"],
            "title_hi": step["title_hi"],
            "title_en": step["title_en"],
            "detail_hi": step.get("detail_hi", ""),
            "detail_en": step.get("detail_en", ""),
            "status": "pending",
            "completed_at": None,
        }
        for step in scheme.get("application_steps", [])
    ]


def get_application(worker: Worker, scheme_id: str) -> Application | None:
    for application in worker.applications:
        if application.scheme_id == scheme_id:
            return application
    return None


def start_application(db: Session, worker: Worker, scheme_id: str) -> Application:
    scheme = store.require(scheme_id)
    application = get_application(worker, scheme_id)
    if application is not None:
        sync_application(db, worker, application)
        return application

    application = Application(
        worker_id=worker.id,
        scheme_id=scheme_id,
        status="documents_pending",
        current_step=0,
        steps=_step_records(scheme),
    )
    db.add(application)
    worker.applications.append(application)
    db.flush()
    sync_application(db, worker, application)
    return application


def _mark_step(application: Application, index: int, status: str) -> None:
    steps = [dict(step) for step in application.steps]
    steps[index]["status"] = status
    steps[index]["completed_at"] = utcnow().isoformat() if status == "done" else None
    application.steps = steps


def _step_index(application: Application, key: str) -> int | None:
    for index, step in enumerate(application.steps):
        if step.get("key") == key:
            return index
    return None


def sync_application(db: Session, worker: Worker, application: Application) -> Application:
    """Recompute the documents step and the current stage from the ledger."""

    scheme = store.require(application.scheme_id)
    missing = docs.missing_documents(worker, scheme)
    steps = [dict(step) for step in application.steps]
    if not steps:
        steps = _step_records(scheme)

    docs_index = 0
    if missing:
        steps[docs_index]["status"] = "pending"
        steps[docs_index]["completed_at"] = None
    else:
        if steps[docs_index].get("status") != "done":
            steps[docs_index]["status"] = "done"
            steps[docs_index]["completed_at"] = utcnow().isoformat()

    first_pending = next((i for i, step in enumerate(steps) if step.get("status") != "done"), None)
    if first_pending is None:
        application.current_step = len(steps) - 1
        application.status = "approved"
    else:
        application.current_step = first_pending
        done_keys = {step["key"] for step in steps[:first_pending] if step.get("status") == "done"}
        if missing:
            application.status = "documents_pending"
        elif done_keys & {"upload", "submit", "track", "receive"}:
            application.status = "submitted"
        else:
            application.status = "ready_to_apply"

    application.steps = steps
    application.last_action_at = utcnow()
    db.flush()
    return application


def mark_current_step_done(db: Session, worker: Worker, application: Application) -> tuple[bool, str]:
    scheme = store.require(application.scheme_id)
    sync_application(db, worker, application)
    if application.current_step >= len(application.steps):
        return False, "सभी कदम पहले ही पूरे हैं।" if worker.language == "hi" else "All steps are already complete."

    step = application.steps[application.current_step]
    if step.get("key") == "documents" and docs.missing_documents(worker, scheme):
        return False, "पहले बाकी दस्तावेज़ पूरे करें।" if worker.language == "hi" else "Complete the pending documents first."

    _mark_step(application, application.current_step, "done")
    sync_application(db, worker, application)
    return True, ""


def step_statuses(application: Application) -> list[dict[str, Any]]:
    scheme = store.require(application.scheme_id)
    definitions = {step["key"]: step for step in scheme.get("application_steps", [])}
    steps = []
    for index, step in enumerate(application.steps):
        if step.get("status") == "done":
            status = "done"
        elif index == application.current_step:
            status = "current"
        else:
            status = "pending"
        definition = definitions.get(step.get("key"), {})
        steps.append(
            {
                **definition,
                **step,
                "title_hi": step.get("title_hi") or definition.get("title_hi", ""),
                "title_en": step.get("title_en") or definition.get("title_en", ""),
                "detail_hi": step.get("detail_hi") or definition.get("detail_hi", ""),
                "detail_en": step.get("detail_en") or definition.get("detail_en", ""),
                "status": status,
            }
        )
    return steps


def application_block(worker: Worker, application: Application, language: str = "hi") -> dict[str, Any]:
    scheme = store.require(application.scheme_id)
    missing = docs.missing_documents(worker, scheme)
    received, total = docs.received_count(worker, scheme)
    return {
        "type": "application_tracker",
        "application_id": application.id,
        "scheme_id": application.scheme_id,
        "scheme_name_hi": scheme["name_hi"],
        "scheme_name_en": scheme["name_en"],
        "status": application.status,
        "status_hi": APP_STATUS_LABELS["hi"].get(application.status, application.status),
        "status_en": APP_STATUS_LABELS["en"].get(application.status, application.status),
        "current_step": application.current_step,
        "steps": step_statuses(application),
        "documents_received": received,
        "documents_total": total,
        "missing_documents": missing,
        "official_url": scheme.get("official_url"),
        "note_hi": scheme.get("application_note_hi", ""),
        "note_en": scheme.get("application_note_en", ""),
        "updated_at": application.updated_at.isoformat() if application.updated_at else None,
    }


def open_application(worker: Worker) -> Application | None:
    open_apps = [app for app in worker.applications if app.status != "approved"]
    if not open_apps:
        return None
    return sorted(open_apps, key=lambda app: app.last_action_at or app.updated_at, reverse=True)[0]


def sync_all_applications(db: Session, worker: Worker) -> None:
    for application in list(worker.applications):
        sync_application(db, worker, application)


def application_summary(application: Application) -> dict[str, Any]:
    scheme = store.get(application.scheme_id) or {}
    return {
        "id": application.id,
        "scheme_id": application.scheme_id,
        "scheme_name_hi": scheme.get("name_hi", application.scheme_id),
        "scheme_name_en": scheme.get("name_en", application.scheme_id),
        "status": application.status,
        "status_hi": APP_STATUS_LABELS["hi"].get(application.status, application.status),
        "status_en": APP_STATUS_LABELS["en"].get(application.status, application.status),
        "current_step": application.current_step,
        "steps_done": sum(1 for step in application.steps if step.get("status") == "done"),
        "steps_total": len(application.steps),
        "updated_at": application.updated_at.isoformat() if application.updated_at else None,
    }
