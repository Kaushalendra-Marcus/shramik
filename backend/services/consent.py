"""Purpose-bound consent ledger.

Consent is stored as an append-only event stream. The latest event for a
purpose is the current state; there are no mutable boolean columns. Every
optional processing path calls :func:`require` before doing work.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import ConsentEvent, Worker, utcnow
from backend.services import audit

NOTICE_VERSION = "2026-12-05"

PURPOSES: dict[str, dict[str, Any]] = {
    "core_service": {
        "required": True,
        "hi": "सहायक सेवा चलाने के लिए आपकी प्रोफ़ाइल, दस्तावेज़ और बातचीत का उपयोग।",
        "en": "Use your profile, documents and conversations to run the assistant.",
    },
    "whatsapp_messaging": {
        "required": False,
        "hi": "WhatsApp पर योजना सूचनाएँ, अनुस्मारक और सहायता संदेश भेजने के लिए।",
        "en": "Send scheme updates, reminders and support messages on WhatsApp.",
    },
    "digilocker_fetch": {
        "required": False,
        "hi": "DigiLocker से सत्यापित दस्तावेज़ लाने के लिए।",
        "en": "Fetch verified documents from DigiLocker.",
    },
    "staff_casework": {
        "required": False,
        "hi": "किसी सहायता कर्मी को आपका केस देखने और दस्तावेज़ सत्यापित करने देने के लिए।",
        "en": "Let a support caseworker view your case and verify documents.",
    },
    "application_submission": {
        "required": False,
        "hi": "आपकी पुष्टि के बाद आवेदन जानकारी सरकारी पोर्टल या अधिकृत साझेदार को भेजने के लिए।",
        "en": "Send your confirmed application details to a government portal or authorised partner.",
    },
    "identity_verification": {
        "required": False,
        "hi": "आधार, पैन या बैंक जैसी पहचान की जाँच के लिए।",
        "en": "Verify identity details such as Aadhaar, PAN or bank account.",
    },
    "government_verification": {
        "required": False,
        "hi": "सरकारी डेटा स्रोत से आपकी पंजीकरण या सदस्यता की पुष्टि के लिए।",
        "en": "Confirm your registration or membership against an official government source.",
    },
    "document_processing": {
        "required": False,
        "hi": "अपलोड किए गए दस्तावेज़ को पढ़ने, जाँचने और सुरक्षित रखने के लिए।",
        "en": "Read, verify and store a document you upload.",
    },
    "voice_processing": {
        "required": False,
        "hi": "आपकी आवाज़ को पाठ में बदलने और जवाब सुनाने के लिए।",
        "en": "Convert your voice to text and read replies aloud.",
    },
    "bank_verification": {
        "required": False,
        "hi": "लाभ भेजने से पहले बैंक खाते की जाँच के लिए।",
        "en": "Verify the bank account before a benefit is sent.",
    },
    "health_verification": {
        "required": False,
        "hi": "स्वास्थ्य योजना या स्वास्थ्य आईडी की स्थिति जाँचने के लिए।",
        "en": "Check health-scheme or health-ID status.",
    },
    "notifications": {
        "required": False,
        "hi": "आवेदन की स्थिति और समय-सीमा की याद दिलाने के लिए।",
        "en": "Send application-status and deadline reminders.",
    },
    "grievance": {
        "required": False,
        "hi": "शिकायत दर्ज करने और उसकी स्थिति देखने के लिए।",
        "en": "Register a grievance and track its status.",
    },
    "esign": {
        "required": False,
        "hi": "घोषणा पत्र पर डिजिटल हस्ताक्षर करने के लिए।",
        "en": "Sign a declaration digitally.",
    },
    "partner_access": {
        "required": False,
        "hi": "किसी अधिकृत CSC या साझेदार को सीमित केस पहुँच देने के लिए।",
        "en": "Give an authorised CSC or partner limited case access.",
    },
    "analytics": {
        "required": False,
        "hi": "गुमनाम उपयोग आँकड़ों से सेवा सुधारने के लिए।",
        "en": "Use privacy-safe usage analytics to improve the service.",
    },
    "model_improvement": {
        "required": False,
        "hi": "आपकी बातचीत के अनाम नमूनों से भाषा समझ सुधारने के लिए।",
        "en": "Use anonymised conversation samples to improve language understanding.",
    },
    "child_guardian": {
        "required": False,
        "hi": "अठारह वर्ष से कम आयु के आश्रित के लिए अभिभावक की अनुमति।",
        "en": "Guardian permission for a dependant under eighteen.",
    },
}


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def notice(purpose: str) -> dict[str, Any]:
    if purpose not in PURPOSES:
        raise HTTPException(status_code=422, detail=f"unknown consent purpose: {purpose}")
    item = PURPOSES[purpose]
    body_hi = f"संस्करण {NOTICE_VERSION}: {item['hi']}"
    body_en = f"Version {NOTICE_VERSION}: {item['en']}"
    return {
        "purpose": purpose,
        "version": NOTICE_VERSION,
        "required": item["required"],
        "title_hi": "सहमति सूचना",
        "title_en": "Consent notice",
        "body_hi": body_hi,
        "body_en": body_en,
        "content_hash": _hash(body_hi + "\n" + body_en),
    }


def notices() -> list[dict[str, Any]]:
    return [notice(purpose) for purpose in PURPOSES]


def current(db: Session, worker_id: str, purpose: str) -> dict[str, Any]:
    event = db.scalar(
        select(ConsentEvent)
        .where(ConsentEvent.worker_id == worker_id, ConsentEvent.purpose == purpose)
        .order_by(ConsentEvent.id.desc())
        .limit(1)
    )
    now = utcnow()
    granted = bool(
        event
        and event.action == "granted"
        and (event.expires_at is None or event.expires_at > now)
    )
    return {
        "purpose": purpose,
        "granted": granted,
        "notice": notice(purpose),
        "event": public_event(event) if event else None,
    }


def public_event(event: ConsentEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "purpose": event.purpose,
        "action": event.action,
        "notice_version": event.notice_version,
        "notice_hash": event.notice_hash,
        "channel": event.channel,
        "actor_type": event.actor_type,
        "created_at": event.created_at.isoformat(timespec="seconds") + "Z",
        "expires_at": (
            event.expires_at.isoformat(timespec="seconds") + "Z" if event.expires_at else None
        ),
    }


def summary(db: Session, worker_id: str) -> list[dict[str, Any]]:
    return [current(db, worker_id, purpose) for purpose in PURPOSES]


def history(db: Session, worker_id: str) -> list[dict[str, Any]]:
    events = db.scalars(
        select(ConsentEvent)
        .where(ConsentEvent.worker_id == worker_id)
        .order_by(ConsentEvent.id.desc())
    ).all()
    return [public_event(event) for event in events]


def is_granted(db: Session, worker_id: str, purpose: str) -> bool:
    return current(db, worker_id, purpose)["granted"]


def require(db: Session, worker_id: str, purpose: str) -> None:
    if not is_granted(db, worker_id, purpose):
        raise HTTPException(
            status_code=403,
            detail=f"consent required for purpose: {purpose}",
        )


def record_event(
    db: Session,
    worker: Worker,
    purpose: str,
    action: str,
    *,
    actor_type: str = "worker",
    actor_id: str | None = None,
    channel: str = "web",
    version: str | None = None,
    content_hash: str | None = None,
    expires_in_days: int | None = None,
    guardian_name: str | None = None,
    guardian_relation: str | None = None,
    guardian_phone: str | None = None,
    request_id: str | None = None,
    ip_prefix: str | None = None,
) -> ConsentEvent:
    if action not in {"granted", "withdrawn", "expired"}:
        raise HTTPException(status_code=422, detail="action must be granted, withdrawn or expired")
    item = notice(purpose)
    if version and version != item["version"]:
        raise HTTPException(status_code=409, detail="consent notice changed; re-consent required")
    if content_hash and content_hash != item["content_hash"]:
        raise HTTPException(status_code=409, detail="consent notice hash does not match")

    if purpose == "child_guardian":
        if not (guardian_name and guardian_relation and guardian_phone):
            raise HTTPException(
                status_code=422,
                detail="guardian name, relation and phone are required",
            )

    now = utcnow()
    event = ConsentEvent(
        worker_id=worker.id,
        purpose=purpose,
        action=action,
        notice_version=item["version"],
        notice_hash=item["content_hash"],
        channel=channel,
        actor_type=actor_type,
        actor_id=actor_id,
        expires_at=now + timedelta(days=expires_in_days) if expires_in_days else None,
        guardian_name=guardian_name,
        guardian_relation=guardian_relation,
        guardian_phone=guardian_phone,
        details={"locale": worker.language or "hi"},
        created_at=now,
    )
    db.add(event)
    db.flush()

    audit.record(
        db,
        "consent.granted" if action == "granted" else "consent.withdrawn",
        actor_type=actor_type,
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action=action,
        request_id=request_id,
        ip_prefix=ip_prefix,
        payload={"purpose": purpose, "notice_version": item["version"]},
    )

    if action == "withdrawn":
        _propagate_withdrawal(db, worker, purpose, actor_type, actor_id, request_id)
    return event


def _propagate_withdrawal(
    db: Session,
    worker: Worker,
    purpose: str,
    actor_type: str,
    actor_id: str | None,
    request_id: str | None,
) -> None:
    """Stop optional processing immediately.

    Channel delivery and analytics read the ledger on every send, so the
    withdrawal is effective before this transaction commits. The audit event
    records the propagation so operators can reconcile downstream providers.
    """

    state = dict(worker.state or {})
    blocked = set(state.get("withdrawn_purposes") or [])
    blocked.add(purpose)
    state["withdrawn_purposes"] = sorted(blocked)
    worker.state = state
    audit.record(
        db,
        "consent.propagation",
        actor_type=actor_type,
        actor_id=actor_id,
        subject_type="worker",
        subject_id=worker.id,
        action="withdraw",
        request_id=request_id,
        payload={"purpose": purpose, "targets": ["whatsapp", "analytics", "model_improvement"]},
    )


def guardian_required(worker: Worker) -> bool:
    return worker.age is not None and worker.age < 18


def require_guardian_consent(db: Session, worker: Worker) -> None:
    if guardian_required(worker) and not is_granted(db, worker.id, "child_guardian"):
        raise HTTPException(
            status_code=403,
            detail="guardian consent is required for a worker under 18",
        )


def assert_optional_processing(db: Session, worker_id: str, purpose: str) -> None:
    if purpose in {"analytics", "model_improvement", "whatsapp_messaging", "digilocker_fetch"}:
        require(db, worker_id, purpose)
