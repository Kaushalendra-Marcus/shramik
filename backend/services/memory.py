"""Long-term memory, profile completeness and the returning-worker recap."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from backend.config import RETURNING_WORKER_HOURS
from backend.models import Worker, utcnow
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services.names import display_worker_name
from backend.services.schemes import store

PROFILE_FIELDS = [
    ("name", "नाम", "Name"),
    ("district", "जिला", "District"),
    ("age", "उम्र", "Age"),
    ("days_worked_12m", "पिछले 12 महीनों में काम", "Work in last 12 months"),
    ("registered_worker", "श्रमिक कार्ड", "Labour card"),
    ("children", "बच्चे", "Children"),
]


def profile_completion(worker: Worker) -> int:
    done = 0
    if worker.name:
        done += 1
    if worker.district:
        done += 1
    if worker.age is not None:
        done += 1
    if worker.days_worked_12m is not None:
        done += 1
    if worker.registered_worker is not None:
        done += 1
    if worker.children is not None:
        done += 1
    return round(done / len(PROFILE_FIELDS) * 100)


def profile_items(worker: Worker, language: str = "hi") -> list[dict[str, Any]]:
    children = worker.children or []
    if language == "en":
        from backend.services.districts import find_district

        district = worker.district
        found = find_district(district) if district else None
        if found:
            district = found[0]
        registered = (
            "Yes" if worker.registered_worker and worker.registration_active else
            ("Yes, renewal due" if worker.registered_worker else ("No" if worker.registered_worker is False else None))
        )
        child_count = (
            f"{len(children)}" + (" children" if len(children) != 1 else " child")
            if worker.children is not None else None
        )
        if worker.children is not None and not children:
            child_count = "none"
    else:
        district = worker.district
        registered = (
            "हाँ" if worker.registered_worker and worker.registration_active else
            ("हाँ, नवीनीकरण बाकी" if worker.registered_worker else ("नहीं" if worker.registered_worker is False else None))
        )
        child_count = (
            f"{len(children)}" + (" बच्चे" if children else " (कोई नहीं)")
            if worker.children is not None else None
        )
    values = {
        "name": display_worker_name(worker, language),
        "district": district,
        "age": f"{worker.age}" if worker.age is not None else None,
        "days_worked_12m": f"{worker.days_worked_12m}" if worker.days_worked_12m is not None else None,
        "registered_worker": registered,
        "children": child_count,
    }
    items = []
    for key, label_hi, label_en in PROFILE_FIELDS:
        items.append(
            {
                "key": key,
                "label_hi": label_hi,
                "label_en": label_en,
                "value": values.get(key),
                "complete": values.get(key) is not None,
            }
        )
    return items


def build_memory_summary(worker: Worker, language: str = "hi") -> str:
    if language == "en":
        children = worker.children
        if children is None:
            child_text = "children details pending"
        elif not children:
            child_text = "no children"
        else:
            child_bits = []
            for child in children:
                gender = "daughter" if child.get("gender") == "female" else ("son" if child.get("gender") == "male" else "child")
                age = child.get("age")
                child_bits.append(f"{gender} ({age} yrs)" if age is not None else gender)
            child_text = f"{len(children)} children — " + ", ".join(child_bits)
        card = "labour card active" if worker.registered_worker and worker.registration_active else (
            "labour card renewal due" if worker.registered_worker else
            ("no labour card" if worker.registered_worker is False else "labour card details pending")
        )
        from backend.services.districts import find_district

        found = find_district(worker.district) if worker.district else None
        district = found[0] if found else (worker.district or "district unknown")
        bits = [
            display_worker_name(worker, "en"),
            district,
            f"age {worker.age}" if worker.age is not None else "age pending",
            child_text,
            f"{worker.days_worked_12m} days worked" if worker.days_worked_12m is not None else "work days pending",
            card,
        ]
        application = apps.open_application(worker)
        if application:
            scheme = store.get(application.scheme_id) or {}
            missing = docs.missing_documents(worker, scheme)
            missing_names = [store.document_name(doc, "en") for doc in missing]
            status = apps.APP_STATUS_LABELS["en"].get(application.status, application.status)
            app_bit = f"open application: {scheme.get('name_en', application.scheme_id)} — {status}"
            if missing_names:
                app_bit += f"; missing documents: {', '.join(missing_names)}"
            bits.append(app_bit)
        return "; ".join(bits) + "."

    name = worker.name or "श्रमिक"
    children = worker.children
    if children is None:
        child_text = "बच्चों की जानकारी बाकी"
    elif not children:
        child_text = "कोई बच्चा नहीं"
    else:
        child_bits = []
        for child in children:
            gender = "बेटी" if child.get("gender") == "female" else ("बेटा" if child.get("gender") == "male" else "बच्चा")
            age = child.get("age")
            if age is not None:
                child_bits.append(f"{gender} ({age} वर्ष)")
            else:
                child_bits.append(gender)
        child_text = f"{len(children)} बच्चे — " + ", ".join(child_bits)

    card = "लेबर कार्ड सक्रिय" if worker.registered_worker and worker.registration_active else (
        "लेबर कार्ड नवीनीकरण बाकी" if worker.registered_worker else
        ("लेबर कार्ड नहीं" if worker.registered_worker is False else "लेबर कार्ड की जानकारी बाकी")
    )
    bits = [
        f"{name} जी",
        f"{worker.district or 'जिला अज्ञात'}",
        f"{worker.age} वर्ष" if worker.age is not None else "उम्र बाकी",
        child_text,
        f"{worker.days_worked_12m} दिन काम" if worker.days_worked_12m is not None else "काम के दिन बाकी",
        card,
    ]

    application = apps.open_application(worker)
    if application:
        scheme = store.get(application.scheme_id) or {}
        missing = docs.missing_documents(worker, scheme)
        missing_names = [store.document_name(doc, "hi") for doc in missing]
        status = apps.APP_STATUS_LABELS["hi"].get(application.status, application.status)
        app_bit = f"सक्रिय आवेदन: {scheme.get('name_hi', application.scheme_id)} — {status}"
        if missing_names:
            app_bit += f"; बाकी दस्तावेज़: {', '.join(missing_names)}"
        bits.append(app_bit)
    return "; ".join(bits) + "।"


def refresh_memory(db: Session, worker: Worker) -> str:
    summary = build_memory_summary(worker)
    worker.memory_summary = summary
    db.flush()
    return summary


def is_returning(worker: Worker) -> bool:
    if worker.last_active_at is None:
        return False
    return worker.last_active_at < utcnow() - timedelta(hours=RETURNING_WORKER_HOURS)


def returning_context(worker: Worker, language: str | None = None) -> dict[str, Any] | None:
    language = language or worker.language or "hi"
    if not is_returning(worker):
        return None
    application = apps.open_application(worker)
    if application is None:
        return None
    scheme = store.get(application.scheme_id)
    if scheme is None:
        return None
    missing = docs.missing_documents(worker, scheme)
    received = [doc for doc in scheme["required_documents"] if doc not in missing]
    return {
        "application": application,
        "scheme": scheme,
        "missing": missing,
        "received": received,
        "missing_names": [store.document_name(doc, language) for doc in missing],
        "received_names": [store.document_name(doc, language) for doc in received],
        "days_away": max(0, (utcnow() - worker.last_active_at).days) if worker.last_active_at else 0,
        "status_hi": apps.APP_STATUS_LABELS["hi"].get(application.status, application.status),
    }


def format_last_active(value: datetime | None, language: str = "hi") -> str:
    if value is None:
        return "—"
    delta = utcnow() - value
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now" if language == "en" else "अभी"
    if seconds < 3600:
        return f"{seconds // 60} min ago" if language == "en" else f"{seconds // 60} मिनट पहले"
    if seconds < 86400:
        return f"{seconds // 3600} hr ago" if language == "en" else f"{seconds // 3600} घंटे पहले"
    if seconds < 86400 * 30:
        return f"{seconds // 86400} days ago" if language == "en" else f"{seconds // 86400} दिन पहले"
    return value.strftime("%d %b %Y")
