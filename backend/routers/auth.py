"""Worker authentication: OTP, rotating sessions and device management."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.config import (
    ACCESS_TOKEN_TTL_SECONDS,
    REFRESH_TOKEN_TTL_SECONDS,
    cookie_secure,
)
from backend.database import get_db
from backend.models import Worker
from backend.services import auth, notifications
from backend.services.serializers import worker_full

router = APIRouter(prefix="/auth", tags=["auth"])


class OtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str = Field(min_length=6, max_length=20)
    purpose: Literal["login", "recovery"] = "login"
    channel: Literal["whatsapp", "sms", "voice"] = "whatsapp"


class OtpVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str = Field(min_length=6, max_length=20)
    code: str = Field(pattern=r"^\d{6}$")
    purpose: Literal["login", "recovery"] = "login"


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=20, max_length=300)


def _set_cookies(response: Response, tokens: dict) -> None:
    common = {
        "httponly": True,
        "secure": cookie_secure(),
        "samesite": "none" if cookie_secure() else "lax",
    }
    response.set_cookie(
        "shramik_access",
        tokens["access_token"],
        max_age=ACCESS_TOKEN_TTL_SECONDS,
        path="/",
        **common,
    )
    response.set_cookie(
        "shramik_refresh",
        tokens["refresh_token"],
        max_age=REFRESH_TOKEN_TTL_SECONDS,
        path="/api/auth",
        **common,
    )


def _clear_cookies(response: Response) -> None:
    response.delete_cookie("shramik_access", path="/")
    response.delete_cookie("shramik_refresh", path="/api/auth")


@router.post("/otp/request", status_code=202)
async def request_otp(payload: OtpRequest, request: Request, db: Session = Depends(get_db)):
    result = await _request(db, payload, request)
    return result


async def _request(db: Session, payload: OtpRequest, request: Request):
    challenge = auth.request_otp(
        db,
        payload.phone,
        purpose=payload.purpose,
        channel=payload.channel,
        request=request,
        request_id=getattr(request.state, "request_id", None),
    )
    code = challenge.pop("_code")
    delivered = await notifications.deliver_otp(
        auth.normalize_phone(payload.phone),
        code,
        "hi",
    )
    db.commit()
    return {
        **challenge,
        "delivery": delivered,
        "message": "If this number can receive messages, an OTP has been sent.",
    }


@router.post("/otp/verify")
def verify_otp(payload: OtpVerify, request: Request, response: Response, db: Session = Depends(get_db)):
    result = auth.verify_otp(
        db,
        payload.phone,
        payload.code,
        purpose=payload.purpose,
        request=request,
        request_id=getattr(request.state, "request_id", None),
    )
    worker: Worker = result.pop("worker")
    result.pop("session")
    _set_cookies(response, result)
    return {
        "worker": worker_full(worker, worker.language),
        **result,
    }


@router.post("/refresh")
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
):
    token = auth.refresh_from_request(request) or (payload.refresh_token if payload else None)
    result = auth.rotate_refresh(db, token, request)
    result.pop("session")
    _set_cookies(response, result)
    return result


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = auth.token_from_request(request)
    session = auth.resolve_access(db, token) if token else None
    if session is None:
        raise HTTPException(status_code=401, detail="authentication required")
    auth.revoke_session(db, session, reason="logout")
    _clear_cookies(response)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, db: Session = Depends(get_db)):
    session = auth.require_worker(request, db)
    count = auth.revoke_all(db, session.worker_id)
    _clear_cookies(response)
    return {"ok": True, "revoked_sessions": count}


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    session = auth.require_worker(request, db)
    worker = db.get(Worker, session.worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    return {
        "worker": worker_full(worker, worker.language),
        "session": {
            "id": session.id,
            "expires_at": session.access_expires_at.isoformat(timespec="seconds") + "Z",
        },
    }


@router.get("/sessions")
def sessions(request: Request, db: Session = Depends(get_db)):
    session = auth.require_worker(request, db)
    return {"sessions": auth.sessions_for(db, session.worker_id), "current_session_id": session.id}


@router.delete("/sessions/{session_id}")
def revoke_device(session_id: str, request: Request, db: Session = Depends(get_db)):
    current = auth.require_worker(request, db)
    target = db.get(auth.AuthSession, session_id)
    if target is None or target.worker_id != current.worker_id:
        raise HTTPException(status_code=404, detail="session not found")
    auth.revoke_session(db, target, reason="device_revoked")
    return {"ok": True}
