"""Integration registry, capability gates, adapters and submission recovery."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi import HTTPException

from backend.database import SessionLocal
from backend.models import ApplicationSubmission, Worker
from backend.services import adapters, consent, documents as docs, integrations
from backend.services.schemes import store
from tests.conftest import STAFF_HEADERS


def test_registry_and_tracker_validate_cleanly():
    registry = integrations.load_registry()
    tracker = integrations.load_tracker()
    assert registry["schema_version"]
    assert len(registry["providers"]) >= 30
    assert len(tracker["providers"]) == len(integrations.GOVERNMENT_PROVIDERS)
    assert integrations.validate_registry(registry, today=date(2026, 12, 6)) == []
    assert integrations.validate_tracker(
        tracker, registry, today=date(2026, 12, 6)
    ) == []


def test_registry_rejects_missing_owner_fallback_and_secret_literal():
    registry = integrations.load_registry()
    broken = {
        **registry,
        "providers": [
            {**registry["providers"][0], "owner": "", "fallback": "", "secret_ref": "abc123"}
        ],
    }
    problems = integrations.validate_registry(broken, today=date(2026, 12, 6))
    assert any("owner" in problem for problem in problems)
    assert any("fallback" in problem for problem in problems)
    assert any("secret_ref" in problem for problem in problems)


def test_no_live_submission_is_advertised_and_manual_fallback_is_explicit(client):
    capabilities = client.get("/api/capabilities", params={"language": "en"})
    assert capabilities.status_code == 200, capabilities.text
    payload = capabilities.json()
    assert payload["submission"]["available"] is False
    assert payload["submission"]["mode"] == "manual"
    assert "not approved" in payload["submission"]["reason_en"]
    assert payload["disclosure_en"]
    assert all(
        item["mode"] != "live"
        for item in payload["providers"]
        if item["id"] in integrations.APPLICATION_PROVIDERS
    )


def test_worker_submission_without_live_adapter_returns_manual_pack(client):
    response = client.post(
        "/api/workers/ram-singh-demo/applications/sant_ravidas_shiksha/submissions",
        json={
            "provider_id": "upbocw",
            "idempotency_key": "manual-fallback-1",
            "confirmed": True,
            "consent": True,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "manual_required"
    assert payload["submitted"] is False
    assert payload["manual_pack"]["can_submit"] is False
    assert payload["capability"]["mode"] == "guidance"


def test_submission_requires_explicit_human_confirmation_and_consent(client):
    missing_consent = client.post(
        "/api/workers/ram-singh-demo/applications/sant_ravidas_shiksha/submissions",
        json={
            "provider_id": "upbocw",
            "idempotency_key": "no-consent-123",
            "confirmed": True,
            "consent": False,
        },
    )
    assert missing_consent.status_code == 409
    assert missing_consent.json()["detail"]["code"] == "CONSENT_CONFIRMATION_REQUIRED"

    missing_confirmation = client.post(
        "/api/workers/ram-singh-demo/applications/sant_ravidas_shiksha/submissions",
        json={
            "provider_id": "upbocw",
            "idempotency_key": "no-confirm-123",
            "confirmed": False,
            "consent": True,
        },
    )
    assert missing_confirmation.status_code == 409
    assert missing_confirmation.json()["detail"]["code"] == "HUMAN_CONFIRMATION_REQUIRED"


def _prepare_sandbox_submission(db, worker_id: str, scheme_id: str) -> Worker:
    worker = db.get(Worker, worker_id)
    scheme = store.require(scheme_id)
    for doc_type in scheme.get("required_documents", []):
        docs.upsert_document(db, worker, doc_type, "available")
    if not consent.is_granted(db, worker.id, "application_submission"):
        consent.record_event(
            db,
            worker,
            "application_submission",
            "granted",
            actor_type="worker",
            actor_id=worker.id,
        )
    db.commit()
    db.refresh(worker)
    return worker


def test_each_sandbox_adapter_passes_its_contract(monkeypatch):
    monkeypatch.setenv("INTEGRATION_SANDBOX", "true")
    for provider_id in ("upbocw", "uplmis", "edistrict"):
        adapter = adapters.get_adapter(provider_id)
        assert adapter is not None
        verified = adapter.verify_worker("worker-ref")
        assert verified.status == "verified"
        assert verified.sandbox is True
        assert verified.receipt_id.startswith(provider_id.upper())
        status = adapter.scheme_status("application-ref")
        assert status.status == "processing"
        submitted = adapter.submit_application(
            {"scheme_id": "sant_ravidas_shiksha", "district": "Lucknow"},
            idempotency_key=f"contract-{provider_id}",
        )
        assert submitted.status == "submitted"
        assert submitted.sandbox is True
        assert "SANDBOX" in (submitted.receipt_id or "")
        polled = adapter.poll_status(submitted.receipt_id or "")
        assert polled.status in {"submitted", "approved"}
        assert polled.sandbox is True


def test_sandbox_submission_is_idempotent_and_persisted(client, monkeypatch):
    monkeypatch.setenv("INTEGRATION_SANDBOX", "true")
    with SessionLocal() as db:
        worker = _prepare_sandbox_submission(db, "ram-singh-demo", "sant_ravidas_shiksha")
        key = f"sandbox-{uuid.uuid4().hex[:12]}"
        first = integrations.submit_application(
            db,
            worker,
            "sant_ravidas_shiksha",
            "upbocw",
            idempotency_key=key,
            confirmed=True,
            sandbox=True,
        )
        assert first["status"] == "submitted"
        assert first["sandbox"] is True
        assert first["receipt_id"].startswith("UPBOCW-SANDBOX-")
        second = integrations.submit_application(
            db,
            worker,
            "sant_ravidas_shiksha",
            "upbocw",
            idempotency_key=key,
            confirmed=True,
            sandbox=True,
        )
        assert second["id"] == first["id"]
        assert second["replayed"] is True
        row = db.get(ApplicationSubmission, first["id"])
        assert row is not None and row.receipt_id == first["receipt_id"]

        with pytest.raises(HTTPException) as conflict:
            integrations.submit_application(
                db,
                worker,
                "sant_ravidas_shiksha",
                "upbocw",
                idempotency_key=key,
                confirmed=True,
                sandbox=True,
                simulate="failure",
            )
        assert conflict.value.status_code == 409


def test_failed_sandbox_submission_is_recoverable(client, monkeypatch):
    monkeypatch.setenv("INTEGRATION_SANDBOX", "true")
    with SessionLocal() as db:
        worker = _prepare_sandbox_submission(db, "ram-singh-demo", "sant_ravidas_shiksha")
        key = f"failure-{uuid.uuid4().hex[:12]}"
        with pytest.raises(HTTPException) as error:
            integrations.submit_application(
                db,
                worker,
                "sant_ravidas_shiksha",
                "upbocw",
                idempotency_key=key,
                confirmed=True,
                sandbox=True,
                simulate="failure",
            )
        assert error.value.status_code == 502
        detail = error.value.detail
        assert detail["code"] == "PORTAL_UNAVAILABLE"
        assert detail["retryable"] is True
        assert detail["next_action_en"]
        assert detail["fallback"]["can_submit"] is False
        row = db.get(ApplicationSubmission, detail["submission_id"])
        assert row is not None
        assert row.status == "failed"
        assert row.last_error == "PORTAL_UNAVAILABLE"
        assert row.next_action_en


def test_redaction_removes_personal_values_but_keeps_shape():
    redacted = integrations.redact_payload(
        {
            "name": "Ram Singh",
            "phone": "919800000001",
            "aadhaar": "1234",
            "scheme_id": "sant_ravidas_shiksha",
            "nested": {"account_number": "123", "status": "submitted"},
        }
    )
    assert redacted["name"] == "***"
    assert redacted["phone"] == "***"
    assert redacted["aadhaar"] == "***"
    assert redacted["scheme_id"] == "sant_ravidas_shiksha"
    assert redacted["nested"]["account_number"] == "***"
    assert redacted["nested"]["status"] == "submitted"


def test_staff_catalog_and_tracker_are_scoped(client):
    catalog = client.get("/api/staff/integrations", headers=STAFF_HEADERS)
    assert catalog.status_code == 200, catalog.text
    payload = catalog.json()
    assert payload["registry"]["schema_version"]
    assert payload["tracker"]["providers"]
    assert payload["contract_health"]["upbocw"]["contract_test"] == "tests/test_integrations.py"

    tracker = client.get("/api/staff/government-access", headers=STAFF_HEADERS)
    assert tracker.status_code == 200
    summary = tracker.json()["summary"]
    assert summary["total"] == len(integrations.GOVERNMENT_PROVIDERS)
    assert summary["blocked"]


def test_disabled_sandbox_is_not_reachable_from_staff(client):
    response = client.post(
        "/api/staff/integrations/upbocw/sandbox-submit",
        headers=STAFF_HEADERS,
        json={
            "worker_id": "ram-singh-demo",
            "scheme_id": "sant_ravidas_shiksha",
            "idempotency_key": "training-1234",
            "confirmed": True,
        },
    )
    assert response.status_code == 409
    assert "INTEGRATION_SANDBOX" in response.text
