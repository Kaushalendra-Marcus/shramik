"""Worker OTP authentication and opaque session management.

Access and refresh tokens are random 256-bit values. Only SHA-256 digests are
stored, so a database leak does not expose live tokens. OTPs use Argon2id and
are never logged or returned by the API.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import (
    ACCESS_TOKEN_TTL_SECONDS,
    auth_required,
    OTP_DEMO_CODE,
    OTP_LOCK_SECONDS,
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_SECONDS,
    OTP_TTL_SECONDS,
    REFRESH_TOKEN_TTL_SECONDS,
    SESSION_ABSOLUTE_TTL_SECONDS,
    TOKEN_PEPPER,
)
from backend.models import AuthSession, OtpChallenge, Worker, utcnow
from backend.services import audit

_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_PHONE = re.compile(r"\D+")


def normalize_phone(phone: str) -> str:
    digits = _PHONE.sub("", phone or "")
    if digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    if not (11 <= len(digits) <= 15):
        raise HTTPException(status_code=422, detail="phone must contain 10 to 15 digits")
    return digits


def _digest(value: str) -> str:
    return hashlib.sha256((TOKEN_PEPPER + value).encode("utf-8")).hexdigest()


def generate_otp() -> str:
    # OTP_DEMO_CODE is only for local/test automation. Production leaves it empty.
    return OTP_DEMO_CODE or f"{secrets.randbelow(1_000_000):06d}"


def _ip_prefix(request: Request | None) -> str | None:
    if request is None or not request.client:
        return None
    host = request.client.host or ""
    if ":" in host:
        return ":".join(host.split(":")[:4]) + "::"
    parts = host.split(".")
    if len(parts) == 4:
        return ".".join(parts[:3]) + ".0"
    return host[:80]


def _token() -> str:
    return secrets.token_urlsafe(32)


def request_otp(
    db: Session,
    phone: str,
    *,
    purpose: str = "login",
    channel: str = "whatsapp",
    request: Request | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    normalized = normalize_phone(phone)
    now = utcnow()
    ip_prefix = _ip_prefix(request)

    recent = db.scalar(
        select(func.count(OtpChallenge.id)).where(
            OtpChallenge.phone == normalized,
            OtpChallenge.created_at >= now - timedelta(minutes=15),
        )
    ) or 0
    if recent >= 5:
        audit.record(
            db,
            "auth.otp.rate_limited",
            actor_type="worker",
            actor_id=normalized,
            action="request",
            request_id=request_id,
            ip_prefix=ip_prefix,
            payload={"reason": "phone_window"},
        )
        raise HTTPException(status_code=429, detail="too many OTP requests; retry later")

    latest = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.phone == normalized, OtpChallenge.purpose == purpose)
        .order_by(OtpChallenge.id.desc())
        .limit(1)
    )
    if latest and latest.locked_until and latest.locked_until > now:
        retry = max(1, int((latest.locked_until - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail="verification is temporarily locked",
            headers={"Retry-After": str(retry)},
        )
    if latest and latest.consumed_at is None and latest.resend_available_at > now:
        retry = max(1, int((latest.resend_available_at - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail="OTP already sent; wait before requesting another",
            headers={"Retry-After": str(retry)},
        )

    code = generate_otp()
    challenge = OtpChallenge(
        phone=normalized,
        purpose=purpose,
        code_hash=_hasher.hash(code),
        delivery_channel=channel,
        expires_at=now + timedelta(seconds=OTP_TTL_SECONDS),
        resend_available_at=now + timedelta(seconds=OTP_RESEND_SECONDS),
        max_attempts=OTP_MAX_ATTEMPTS,
        ip_prefix=ip_prefix,
    )
    db.add(challenge)
    db.flush()

    audit.record(
        db,
        "auth.otp.requested",
        actor_type="worker",
        actor_id=normalized,
        action="request",
        request_id=request_id,
        ip_prefix=ip_prefix,
        payload={"purpose": purpose, "channel": channel, "challenge_id": challenge.id},
    )
    return {
        "challenge_id": challenge.id,
        "expires_in": OTP_TTL_SECONDS,
        "resend_in": OTP_RESEND_SECONDS,
        "delivery": channel,
        "_code": code,  # consumed by the delivery adapter, never serialised
    }


def verify_otp(
    db: Session,
    phone: str,
    code: str,
    *,
    purpose: str = "login",
    request: Request | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    normalized = normalize_phone(phone)
    now = utcnow()
    challenge = db.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.phone == normalized,
            OtpChallenge.purpose == purpose,
            OtpChallenge.consumed_at.is_(None),
        )
        .order_by(OtpChallenge.id.desc())
        .limit(1)
    )
    if challenge is None:
        raise HTTPException(status_code=400, detail="request a new OTP")
    if challenge.locked_until and challenge.locked_until > now:
        retry = max(1, int((challenge.locked_until - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail="verification is temporarily locked",
            headers={"Retry-After": str(retry)},
        )
    if challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail="OTP expired; request a new one")

    try:
        _hasher.verify(challenge.code_hash, code)
    except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
        challenge.attempts += 1
        if challenge.attempts >= challenge.max_attempts:
            challenge.locked_until = now + timedelta(seconds=OTP_LOCK_SECONDS)
            audit.record(
                db,
                "auth.otp.locked",
                actor_type="worker",
                actor_id=normalized,
                action="verify",
                request_id=request_id,
                ip_prefix=_ip_prefix(request),
                payload={"challenge_id": challenge.id, "attempts": challenge.attempts},
            )
            db.commit()
            raise HTTPException(
                status_code=429,
                detail="too many incorrect attempts; verification locked for 15 minutes",
            ) from None
        audit.record(
            db,
            "auth.otp.failed",
            actor_type="worker",
            actor_id=normalized,
            action="verify",
            request_id=request_id,
            ip_prefix=_ip_prefix(request),
            payload={"challenge_id": challenge.id, "attempts": challenge.attempts},
        )
        db.commit()
        raise HTTPException(status_code=401, detail="incorrect OTP")

    challenge.consumed_at = now
    worker = db.scalar(select(Worker).where(Worker.phone == normalized))
    if worker is None:
        worker = Worker(
            phone=normalized,
            language="hi",
            source="web",
            state={"registered_via": "otp"},
        )
        db.add(worker)
        db.flush()

    session, tokens = create_session(db, worker=worker, request=request)
    audit.record(
        db,
        "auth.login.succeeded",
        actor_type="worker",
        actor_id=worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="verify",
        request_id=request_id,
        ip_prefix=_ip_prefix(request),
        payload={"session_id": session.id, "challenge_id": challenge.id},
    )
    db.commit()
    return {"worker": worker, "session": session, **tokens}


def create_session(
    db: Session,
    *,
    worker: Worker | None = None,
    staff_user_id: str | None = None,
    request: Request | None = None,
    rotated_from: str | None = None,
) -> tuple[AuthSession, dict[str, Any]]:
    now = utcnow()
    access = _token()
    refresh = _token()
    session = AuthSession(
        worker_id=worker.id if worker else None,
        staff_user_id=staff_user_id,
        access_hash=_digest(access),
        refresh_hash=_digest(refresh),
        access_expires_at=now + timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS),
        refresh_expires_at=now + timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS),
        absolute_expires_at=now + timedelta(seconds=SESSION_ABSOLUTE_TTL_SECONDS),
        ip_prefix=_ip_prefix(request),
        user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
        rotated_from=rotated_from,
    )
    db.add(session)
    db.flush()
    return session, {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
    }


def token_from_request(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return request.cookies.get("shramik_access")


def refresh_from_request(request: Request) -> str | None:
    return request.cookies.get("shramik_refresh")


def resolve_access(db: Session, token: str) -> AuthSession | None:
    now = utcnow()
    return db.scalar(
        select(AuthSession).where(
            AuthSession.access_hash == _digest(token),
            AuthSession.revoked_at.is_(None),
            AuthSession.access_expires_at > now,
            AuthSession.absolute_expires_at > now,
        )
    )


def resolve_refresh(db: Session, token: str) -> AuthSession | None:
    return db.scalar(
        select(AuthSession).where(AuthSession.refresh_hash == _digest(token))
    )


def require_worker(request: Request, db: Session) -> AuthSession:
    token = token_from_request(request)
    session = resolve_access(db, token) if token else None
    if session is None or session.worker_id is None:
        raise HTTPException(status_code=401, detail="authentication required")
    session.last_seen_at = utcnow()
    return session


def optional_worker(request: Request, db: Session) -> AuthSession | None:
    token = token_from_request(request)
    if not token:
        return None
    session = resolve_access(db, token)
    if session is not None:
        session.last_seen_at = utcnow()
    return session


def authorize_worker_id(request: Request, db: Session, worker_id: str) -> AuthSession | None:
    """Return the session, or None when auth is disabled for the demo."""

    from backend.config import auth_required

    if not auth_required():
        return None
    session = require_worker(request, db)
    if session.worker_id != worker_id:
        audit.record(
            db,
            "auth.cross_worker_denied",
            actor_type="worker",
            actor_id=session.worker_id,
            subject_type="worker",
            subject_id=worker_id,
            action="access",
            payload={"session_id": session.id},
        )
        db.commit()
        raise HTTPException(status_code=403, detail="forbidden for this worker")
    return session


def rotate_refresh(db: Session, token: str, request: Request | None = None) -> dict[str, Any]:
    session = resolve_refresh(db, token) if token else None
    if session is None:
        raise HTTPException(status_code=401, detail="invalid refresh token")
    now = utcnow()
    if session.revoked_at is not None or session.reuse_detected_at is not None:
        session.reuse_detected_at = now
        _revoke_subject_sessions(db, session, reason="refresh_reuse")
        audit.record(
            db,
            "auth.refresh.reuse_detected",
            actor_type="worker",
            actor_id=session.worker_id,
            subject_type="worker",
            subject_id=session.worker_id,
            action="refresh",
            payload={"session_id": session.id},
        )
        db.commit()
        raise HTTPException(status_code=401, detail="refresh token reuse detected")
    if session.refresh_expires_at <= now or session.absolute_expires_at <= now:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="refresh token expired")

    session.revoked_at = now
    worker = db.get(Worker, session.worker_id) if session.worker_id else None
    new_session, tokens = create_session(
        db,
        worker=worker,
        staff_user_id=session.staff_user_id,
        request=request,
        rotated_from=session.id,
    )
    audit.record(
        db,
        "auth.refresh.rotated",
        actor_type="worker" if worker else "staff",
        actor_id=session.worker_id or session.staff_user_id,
        subject_type="worker" if worker else "staff",
        subject_id=session.worker_id or session.staff_user_id,
        action="refresh",
        payload={"old_session_id": session.id, "new_session_id": new_session.id},
    )
    db.commit()
    return {"session": new_session, **tokens}


def revoke_session(db: Session, session: AuthSession, *, reason: str = "logout") -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
    audit.record(
        db,
        "auth.session.revoked",
        actor_type="worker" if session.worker_id else "staff",
        actor_id=session.worker_id or session.staff_user_id,
        subject_type="worker" if session.worker_id else "staff",
        subject_id=session.worker_id or session.staff_user_id,
        action="revoke",
        payload={"session_id": session.id, "reason": reason},
    )
    db.commit()


def revoke_all(db: Session, worker_id: str) -> int:
    sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.worker_id == worker_id,
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    now = utcnow()
    for session in sessions:
        session.revoked_at = now
    audit.record(
        db,
        "auth.logout_all",
        actor_type="worker",
        actor_id=worker_id,
        subject_type="worker",
        subject_id=worker_id,
        action="revoke_all",
        payload={"count": len(sessions)},
    )
    db.commit()
    return len(sessions)


def _revoke_subject_sessions(db: Session, session: AuthSession, *, reason: str) -> None:
    now = utcnow()
    if session.worker_id:
        sessions = db.scalars(
            select(AuthSession).where(
                AuthSession.worker_id == session.worker_id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
    else:
        sessions = db.scalars(
            select(AuthSession).where(
                AuthSession.staff_user_id == session.staff_user_id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
    for item in sessions:
        item.revoked_at = now


def sessions_for(db: Session, worker_id: str) -> list[dict[str, Any]]:
    sessions = db.scalars(
        select(AuthSession)
        .where(AuthSession.worker_id == worker_id)
        .order_by(AuthSession.created_at.desc())
    ).all()
    now = utcnow()
    return [
        {
            "id": session.id,
            "created_at": session.created_at.isoformat(timespec="seconds") + "Z",
            "last_seen_at": session.last_seen_at.isoformat(timespec="seconds") + "Z",
            "ip_prefix": session.ip_prefix,
            "user_agent": session.user_agent,
            "current": session.revoked_at is None and session.access_expires_at > now,
            "revoked_at": (
                session.revoked_at.isoformat(timespec="seconds") + "Z"
                if session.revoked_at
                else None
            ),
        }
        for session in sessions
    ]


def cleanup_expired(db: Session, older_than_days: int = 30) -> int:
    cutoff = utcnow() - timedelta(days=older_than_days)
    expired = db.scalars(
        select(AuthSession).where(
            AuthSession.refresh_expires_at < cutoff,
            AuthSession.revoked_at.isnot(None),
        )
    ).all()
    for item in expired:
        db.delete(item)
    return len(expired)
