"""Worker export, correction, erasure, legal hold and decision provenance."""

from __future__ import annotations

import secrets

from sqlalchemy import select

from backend.database import SessionLocal
from backend.models import Application, Worker
from tests.conftest import STAFF_HEADERS


def _new_worker(client) -> str:
    response = client.post("/api/workers", json={"name": "Data rights test", "language": "hi"})
    assert response.status_code == 201, response.text
    return response.json()["worker"]["id"]


def test_export_contains_profile_consents_and_requests(client):
    response = client.get("/api/workers/ram-singh-demo/export")
    assert response.status_code == 200, response.text
    assert "attachment" in response.headers["content-disposition"]
    payload = response.json()
    assert payload["format"] == "shramik-saathi.worker-export.v1"
    assert payload["worker"]["id"] == "ram-singh-demo"
    assert payload["consents"]
    assert payload["request_id"]
    assert payload["backup_expiry_days"] == 35

    requests = client.get("/api/workers/ram-singh-demo/data-requests")
    assert requests.status_code == 200
    assert any(row["kind"] == "export" for row in requests.json()["requests"])


def test_correction_updates_source_and_recomputes_eligibility(client):
    response = client.post(
        "/api/workers/ram-singh-demo/corrections",
        json={"changes": {"name": "Ram Singh Corrected"}, "reason": "Spelling correction"},
    )
    assert response.status_code == 200, response.text
    request = response.json()["request"]
    assert request["status"] == "completed"
    assert "name" in request["response"]["applied"]
    assert request["response"]["eligibility_recomputed"] == 6

    worker = client.get("/api/workers/ram-singh-demo")
    assert worker.json()["worker"]["name"] == "Ram Singh Corrected"
    decisions = client.get("/api/workers/ram-singh-demo/decisions")
    assert decisions.status_code == 200
    assert len(decisions.json()["decisions"]) >= 6
    assert decisions.json()["decisions"][0]["reason_codes"]


def test_erasure_anonymises_worker_and_keeps_ticket(client):
    worker_id = _new_worker(client)
    response = client.post(
        f"/api/workers/{worker_id}/erasure",
        json={"reason": "No longer using the service", "confirm": True},
    )
    assert response.status_code == 200, response.text
    request = response.json()["request"]
    assert request["status"] == "completed"
    assert request["response"]["backup_expiry_days"] == 35

    worker = client.get(f"/api/workers/{worker_id}")
    assert worker.status_code == 200
    assert worker.json()["worker"]["name"] == "Anonymised worker"
    assert worker.json()["worker"]["phone"].startswith("deleted-")


def test_erasure_obeys_legal_hold(client):
    worker_id = _new_worker(client)
    with SessionLocal() as db:
        application = db.scalar(select(Application).where(Application.worker_id == worker_id))
        if application is None:
            from backend.services import applications as apps

            worker = db.get(Worker, worker_id)
            assert worker is not None
            application = apps.start_application(db, worker, "sant_ravidas_shiksha")
        application.status = "submitted"
        db.commit()

    response = client.post(
        f"/api/workers/{worker_id}/erasure",
        json={"reason": "Please erase my data", "confirm": True},
    )
    assert response.status_code == 200, response.text
    request = response.json()["request"]
    assert request["status"] == "blocked_legal_hold"
    assert request["legal_hold"] is True

    worker = client.get(f"/api/workers/{worker_id}")
    assert worker.json()["worker"]["name"] == "Data rights test"


def test_staff_data_request_queue_and_resolution(client):
    created = client.post(
        "/api/workers/ram-singh-demo/corrections",
        json={"changes": {"district": "Lucknow"}, "reason": "Moved to Lucknow"},
    )
    assert created.status_code == 200
    request_id = created.json()["request"]["id"]

    queue = client.get("/api/staff/data-requests", headers=STAFF_HEADERS)
    assert queue.status_code == 200
    assert any(row["id"] == request_id for row in queue.json()["requests"])

    resolved = client.post(
        f"/api/staff/data-requests/{request_id}/resolve",
        json={"status": "completed", "response": {"note": "verified"}},
        headers=STAFF_HEADERS,
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["request"]["response"]["note"] == "verified"


def test_staff_can_read_consent_summary_and_decisions(client):
    consents = client.get(
        "/api/staff/workers/ram-singh-demo/consents",
        headers=STAFF_HEADERS,
    )
    assert consents.status_code == 200
    assert consents.json()["purposes"]

    client.get("/api/schemes", params={"worker_id": "ram-singh-demo"})
    decisions = client.get(
        "/api/staff/workers/ram-singh-demo/decisions",
        headers=STAFF_HEADERS,
    )
    assert decisions.status_code == 200
    assert decisions.json()["decisions"]


def test_assignment_enables_caseworker_scope(client):
    with SessionLocal() as db:
        from backend.models import StaffUser

        staff = StaffUser(
            issuer="test",
            subject=f"caseworker-{secrets.token_hex(4)}",
            name="Assigned officer",
            role="caseworker",
            active=True,
        )
        db.add(staff)
        db.commit()
        staff_id = staff.id

    assigned = client.post(
        "/api/staff/workers/ram-singh-demo/assign",
        json={"staff_user_id": staff_id, "relationship": "caseworker"},
        headers=STAFF_HEADERS,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assignment"]["active"] is True

    revoked = client.delete(
        f"/api/staff/workers/ram-singh-demo/assign/{staff_id}",
        headers=STAFF_HEADERS,
    )
    assert revoked.status_code == 200
