"""Authentication, consent, RBAC, audit and upload-hardening behaviour."""

from __future__ import annotations

import io
import secrets

import pytest
from PIL import Image
from sqlalchemy import select, update

from backend.database import SessionLocal
from backend.models import AuditEvent, StaffUser, Worker
from backend.services import staff_auth
from backend.services.serializers import worker_full
from tests.conftest import STAFF_HEADERS


def phone() -> str:
    return "9" + "".join(str(secrets.randbelow(10)) for _ in range(9))


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def login(client, monkeypatch, number: str | None = None):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    number = number or phone()
    requested = client.post("/api/auth/otp/request", json={"phone": number})
    assert requested.status_code == 202, requested.text
    assert "123456" not in requested.text
    verified = client.post(
        "/api/auth/otp/verify",
        json={"phone": number, "code": "123456"},
    )
    assert verified.status_code == 200, verified.text
    return verified.json()


def test_worker_auth_ownership_session_and_refresh_rotation(client, monkeypatch):
    client.cookies.clear()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    assert client.get("/api/bootstrap").status_code == 401
    assert client.get("/api/workers/ram-singh-demo").status_code == 401
    assert client.post("/api/chat", json={"message": "नमस्ते"}).status_code == 401

    data = login(client, monkeypatch)
    worker_id = data["worker"]["id"]
    refresh = data["refresh_token"]
    assert data["access_token"]
    assert client.get(f"/api/workers/{worker_id}").status_code == 200
    assert client.get("/api/bootstrap").status_code == 200
    assert client.get("/api/workers/ram-singh-demo").status_code == 403
    assert client.get("/api/workers/ram-singh-demo/documents").status_code == 403

    client.cookies.clear()
    rotated = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["refresh_token"] != refresh
    client.cookies.clear()
    reused = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert reused.status_code == 401
    client.cookies.clear()
    monkeypatch.setenv("AUTH_REQUIRED", "false")


def test_six_wrong_otps_lock_verification_and_audit(client, monkeypatch):
    number = phone()
    requested = client.post("/api/auth/otp/request", json={"phone": number})
    assert requested.status_code == 202
    last = None
    for _ in range(6):
        last = client.post(
            "/api/auth/otp/verify",
            json={"phone": number, "code": "000000"},
        )
    assert last is not None
    assert last.status_code == 429
    locked = client.post(
        "/api/auth/otp/verify",
        json={"phone": number, "code": "123456"},
    )
    assert locked.status_code == 429
    events = client.get(
        "/api/staff/audit",
        params={"event_type": "auth.otp.locked"},
        headers=STAFF_HEADERS,
    )
    assert events.status_code == 200
    assert events.json()["events"]


def test_consent_ledger_grant_withdraw_and_whatsapp_gate(client, monkeypatch):
    notices = client.get("/api/consent-notices")
    assert notices.status_code == 200
    assert notices.json()["notices"]

    current = client.get("/api/workers/ram-singh-demo/consents")
    assert current.status_code == 200
    core = next(item for item in current.json()["purposes"] if item["purpose"] == "core_service")
    assert core["granted"] is True

    granted = client.post(
        "/api/workers/ram-singh-demo/consents",
        json={"purpose": "whatsapp_messaging", "action": "granted"},
    )
    assert granted.status_code == 200, granted.text
    whatsapp = next(
        item for item in granted.json()["purposes"] if item["purpose"] == "whatsapp_messaging"
    )
    assert whatsapp["granted"] is True

    withdrawn = client.post(
        "/api/workers/ram-singh-demo/consents",
        json={"purpose": "whatsapp_messaging", "action": "withdrawn"},
    )
    assert withdrawn.status_code == 200
    whatsapp = next(
        item for item in withdrawn.json()["purposes"] if item["purpose"] == "whatsapp_messaging"
    )
    assert whatsapp["granted"] is False
    assert withdrawn.json()["history"][0]["action"] == "withdrawn"

    webhook = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "919811112222",
                                    "id": "wamid.consent",
                                    "type": "text",
                                    "text": {"body": "नमस्ते"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    blocked = client.post("/api/whatsapp/webhook", json=webhook)
    assert blocked.status_code == 200
    result = blocked.json()["results"][0]
    assert result["sent"] is False
    assert "consent" in result["reason"]

    worker_id = result["worker_id"]
    client.post(
        f"/api/workers/{worker_id}/consents",
        json={"purpose": "whatsapp_messaging", "action": "granted"},
    )

    async def fake_send(_to, _text):
        return True

    monkeypatch.setattr("backend.routers.whatsapp._send_whatsapp", fake_send)
    allowed = client.post("/api/whatsapp/webhook", json=webhook)
    assert allowed.status_code == 200
    result = allowed.json()["results"][0]
    assert result["sent"] is True
    assert result["reason"] is None


def test_guardian_consent_for_minor(client):
    with SessionLocal() as db:
        worker = Worker(
            phone="9198" + str(secrets.randbelow(10**8)).zfill(8),
            name="Minor worker",
            age=16,
            language="hi",
            source="web",
        )
        db.add(worker)
        db.commit()
        worker_id = worker.id

    denied = client.post(
        f"/api/workers/{worker_id}/consents",
        json={"purpose": "core_service", "action": "granted"},
    )
    assert denied.status_code == 403
    guardian = client.post(
        f"/api/workers/{worker_id}/consents",
        json={
            "purpose": "child_guardian",
            "action": "granted",
            "guardian_name": "Guardian",
            "guardian_relation": "mother",
            "guardian_phone": "919800000000",
        },
    )
    assert guardian.status_code == 200, guardian.text
    allowed = client.post(
        f"/api/workers/{worker_id}/consents",
        json={"purpose": "core_service", "action": "granted"},
    )
    assert allowed.status_code == 200, allowed.text


def test_staff_rbac_masking_and_read_audit(client):
    assert client.get("/api/staff/me", headers=STAFF_HEADERS).status_code == 200
    with SessionLocal() as db:
        staff = db.scalar(
            select(StaffUser).where(StaffUser.issuer == "demo", StaffUser.subject == "shared-key")
        )
        assert staff is not None
        staff_id = staff.id
        db.execute(update(StaffUser).where(StaffUser.id == staff_id).values(role="viewer"))
        db.commit()
    try:
        assert (
            client.get("/api/staff/workers/ram-singh-demo", headers=STAFF_HEADERS).status_code
            == 403
        )
        assert (
            client.post(
                "/api/staff/workers/ram-singh-demo/documents/aadhaar/verify",
                json={"note": "ok"},
                headers=STAFF_HEADERS,
            ).status_code
            == 403
        )
    finally:
        with SessionLocal() as db:
            db.execute(
                update(StaffUser)
                .where(StaffUser.id == staff_id)
                .values(role="platform-admin")
            )
            db.commit()

    response = client.get("/api/staff/workers/ram-singh-demo", headers=STAFF_HEADERS)
    assert response.status_code == 200
    events = client.get(
        "/api/staff/audit",
        params={"event_type": "staff.record.read", "worker_id": "ram-singh-demo"},
        headers=STAFF_HEADERS,
    )
    assert events.status_code == 200
    assert events.json()["events"]

    with SessionLocal() as db:
        worker = db.get(Worker, "ram-singh-demo")
        assert worker is not None
        masked = worker_full(worker, "hi", viewer_role="caseworker")
        full = worker_full(worker, "hi", viewer_role="platform-admin")
    assert masked["phone_masked"] is True
    assert masked["phone"].endswith("XXXX") or masked["phone"].startswith("+91 ******")
    assert full["phone_masked"] is False
    assert full["phone"] == "919876543210"


def test_upload_magic_bytes_and_reencode(client):
    executable = client.post(
        "/api/workers/ram-singh-demo/documents/school_certificate/upload",
        files={"file": ("invoice.png", b"MZ\x90\x00fake executable", "image/png")},
    )
    assert executable.status_code == 415

    uploaded = client.post(
        "/api/workers/ram-singh-demo/documents/school_certificate/upload",
        files={"file": ("school.png", png(), "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    document = uploaded.json()["document"]
    assert document["scan_status"] == "not_configured"
    assert document["mime_type"] == "image/png"
    assert document["sha256"]


def test_audit_chain_detects_tampering(client):
    client.post("/api/demo/reset")
    with SessionLocal() as db:
        event = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
        assert event is not None
        event_id = event.id
        original_hash = event.event_hash
        db.execute(
            update(AuditEvent).where(AuditEvent.id == event_id).values(event_hash="0" * 64)
        )
        db.commit()
    broken = client.get("/api/staff/audit/verify", headers=STAFF_HEADERS)
    assert broken.status_code == 200
    assert broken.json()["valid"] is False
    with SessionLocal() as db:
        db.execute(
            update(AuditEvent)
            .where(AuditEvent.id == event_id)
            .values(event_hash=original_hash)
        )
        db.commit()
    repaired = client.get("/api/staff/audit/verify", headers=STAFF_HEADERS)
    assert repaired.json()["valid"] is True


def test_append_only_audit_rows_reject_orm_mutation(client):
    with SessionLocal() as db:
        event = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
        assert event is not None
        event.payload = {"tampered": True}
        with pytest.raises(Exception) as error:
            db.commit()
        assert "Append-only" in str(error.value)
        db.rollback()
