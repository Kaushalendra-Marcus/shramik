"""Tamper-evident, append-only audit trail.

Events are hash-chained in insertion order. The application never exposes an
update or delete path, and ORM listeners reject mutation of stored rows.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import AuditEvent, utcnow

GENESIS_HASH = "0" * 64


def _canonical(
    *,
    event_type: str,
    event_version: int,
    actor_type: str,
    actor_id: str | None,
    subject_type: str | None,
    subject_id: str | None,
    action: str | None,
    request_id: str | None,
    ip_prefix: str | None,
    payload: dict[str, Any],
    created_at,
) -> str:
    return json.dumps(
        {
            "event_type": event_type,
            "event_version": event_version,
            "actor_type": actor_type,
            "actor_id": actor_id,
            "subject_type": subject_type,
            "subject_id": subject_id,
            "action": action,
            "request_id": request_id,
            "ip_prefix": ip_prefix,
            "payload": payload,
            "created_at": created_at.isoformat(),
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def record(
    db: Session,
    event_type: str,
    *,
    actor_type: str = "system",
    actor_id: str | None = None,
    subject_type: str | None = None,
    subject_id: str | None = None,
    action: str | None = None,
    request_id: str | None = None,
    ip_prefix: str | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append one audit event and flush it inside the caller's transaction."""

    payload = payload or {}
    previous = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
    prev_hash = previous.event_hash if previous else GENESIS_HASH
    created_at = utcnow()
    canonical = _canonical(
        event_type=event_type,
        event_version=1,
        actor_type=actor_type,
        actor_id=actor_id,
        subject_type=subject_type,
        subject_id=subject_id,
        action=action,
        request_id=request_id,
        ip_prefix=ip_prefix,
        payload=payload,
        created_at=created_at,
    )
    event_hash = hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()
    event = AuditEvent(
        event_type=event_type,
        event_version=1,
        actor_type=actor_type,
        actor_id=actor_id,
        subject_type=subject_type,
        subject_id=subject_id,
        action=action,
        request_id=request_id,
        ip_prefix=ip_prefix,
        payload=payload,
        prev_hash=prev_hash,
        event_hash=event_hash,
        created_at=created_at,
    )
    db.add(event)
    db.flush()
    return event


def record_safely(event_type: str, **kwargs: Any) -> None:
    """Best-effort audit write for middleware; never breaks the request."""

    from backend.database import SessionLocal

    try:
        with SessionLocal() as db:
            record(db, event_type, **kwargs)
            db.commit()
    except Exception:  # pragma: no cover - audit outage must not take down API
        pass


def verify_chain(db: Session) -> dict[str, Any]:
    previous_hash = GENESIS_HASH
    count = 0
    for event in db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all():
        count += 1
        if event.prev_hash != previous_hash:
            return {"valid": False, "count": count, "first_bad_id": event.id, "reason": "broken_link"}
        canonical = _canonical(
            event_type=event.event_type,
            event_version=event.event_version,
            actor_type=event.actor_type,
            actor_id=event.actor_id,
            subject_type=event.subject_type,
            subject_id=event.subject_id,
            action=event.action,
            request_id=event.request_id,
            ip_prefix=event.ip_prefix,
            payload=event.payload or {},
            created_at=event.created_at,
        )
        expected = hashlib.sha256((event.prev_hash + canonical).encode("utf-8")).hexdigest()
        if event.event_hash != expected:
            return {"valid": False, "count": count, "first_bad_id": event.id, "reason": "hash_mismatch"}
        previous_hash = event.event_hash
    return {"valid": True, "count": count, "first_bad_id": None, "reason": None}
