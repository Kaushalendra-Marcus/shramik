"""Staff casework API and demo controls."""

from __future__ import annotations

import re

from tests.conftest import STAFF_HEADERS

RAM = "ram-singh-demo"


def test_staff_endpoints_require_a_key(client):
    assert client.get("/api/staff/overview").status_code == 401
    assert client.get("/api/staff/cases").status_code == 401
    assert client.get(f"/api/staff/workers/{RAM}").status_code == 401
    assert client.get("/api/staff/overview", params={"key": "wrong"}).status_code == 401


def test_staff_overview_and_cases(client):
    overview = client.get("/api/staff/overview", headers=STAFF_HEADERS)
    assert overview.status_code == 200
    numbers = overview.json()
    assert numbers["workers"] == 4
    assert numbers["open_applications"] >= 1
    assert numbers["pending_verification"] >= 1

    cases = client.get("/api/staff/cases", headers=STAFF_HEADERS)
    assert cases.status_code == 200
    rows = cases.json()["cases"]
    assert len(rows) == 4
    ram = next(row for row in rows if row["id"] == RAM)
    assert ram["top_scheme"]["scheme_id"] == "sant_ravidas_shiksha"
    assert ram["application"]["status"] == "documents_pending"
    assert any(doc["doc_type"] == "school_certificate" for doc in ram["missing_documents"])


def test_staff_case_detail_only_lists_relevant_documents(client):
    response = client.get(f"/api/staff/workers/{RAM}", headers=STAFF_HEADERS)
    assert response.status_code == 200
    data = response.json()
    assert data["worker"]["name"] == "राम सिंह"
    assert data["application"]["scheme_id"] == "sant_ravidas_shiksha"
    assert any(note["author"] == "CSC operator" for note in data["notes"])
    assert data["messages"]
    # The open application's required/supporting docs plus recorded docs, not
    # the union of every scheme's catalogue.
    assert 4 <= len(data["documents"]) <= 12
    assert any(doc["doc_type"] == "school_certificate" for doc in data["documents"])


def test_staff_can_verify_and_reject_documents(client):
    client.patch(
        f"/api/workers/{RAM}/documents/school_certificate",
        json={"status": "reported", "note": "Uploaded by worker."},
    )
    verified = client.post(
        f"/api/staff/workers/{RAM}/documents/school_certificate/verify",
        headers=STAFF_HEADERS,
        json={"note": "Seen and matched.", "verified_by": "Test officer"},
    )
    assert verified.status_code == 200
    assert verified.json()["document"]["status"] == "available"

    rejected = client.post(
        f"/api/staff/workers/{RAM}/documents/aadhaar/reject",
        headers=STAFF_HEADERS,
        json={"note": "Photo is blurred."},
    )
    assert rejected.status_code == 200

    detail = client.get(f"/api/staff/workers/{RAM}", headers=STAFF_HEADERS).json()
    aadhaar = next(doc for doc in detail["documents"] if doc["doc_type"] == "aadhaar")
    school = next(doc for doc in detail["documents"] if doc["doc_type"] == "school_certificate")
    assert aadhaar["status"] == "missing"
    assert school["status"] == "available"
    assert detail["application"]["status"] == "documents_pending"


def test_staff_notes_and_advance_application(client):
    note = client.post(
        f"/api/staff/workers/{RAM}/notes",
        headers=STAFF_HEADERS,
        json={"note": "Call worker after 4 pm.", "author": "Test officer"},
    )
    assert note.status_code == 201
    assert note.json()["author"] == "Test officer"

    client.patch(
        f"/api/workers/{RAM}/documents/school_certificate",
        json={"status": "reported", "note": "Received."},
    )
    advanced = client.post(
        f"/api/staff/workers/{RAM}/applications/sant_ravidas_shiksha/advance",
        headers=STAFF_HEADERS,
    )
    assert advanced.status_code == 200
    application = advanced.json()["application"]
    assert application["current_step"] >= 2
    assert application["steps"][0]["status"] == "done"

    detail = client.get(f"/api/staff/workers/{RAM}", headers=STAFF_HEADERS).json()
    assert detail["notes"][0]["note"] == "Call worker after 4 pm."


def test_demo_reset_restores_returning_ram(client):
    client.patch(f"/api/workers/{RAM}/documents/school_certificate", json={"status": "reported"})
    reset = client.post("/api/demo/reset")
    assert reset.status_code == 200
    payload = reset.json()
    assert payload["ok"] is True
    assert payload["bootstrap"]["worker"]["returning"] is True

    bootstrap = client.get("/api/bootstrap", params={"worker_id": RAM}).json()
    school = next(doc for doc in bootstrap["worker"]["documents"] if doc["doc_type"] == "school_certificate")
    assert school["status"] == "missing"
    assert bootstrap["worker"]["open_application"]["status"] == "documents_pending"


def test_health_and_public_api_smoke(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["langgraph"] is True
    assert body["schemes"]["loaded_schemes"] == 6

    documents = client.get("/api/documents")
    assert documents.status_code == 200
    assert len(documents.json()["documents"]) >= 20

    workers = client.get("/api/demo/workers")
    assert workers.status_code == 200
    assert len(workers.json()["workers"]) == 4


def test_spa_and_static_assets(client):
    index = client.get("/")
    assert index.status_code == 200
    assert "श्रमिक साथी AI" in index.text

    # Vite emits hashed asset names; follow whatever the built shell references.
    script = re.search(r'src="(/static/assets/[^"]+\.js)"', index.text)
    stylesheet = re.search(r'href="(/static/assets/[^"]+\.css)"', index.text)
    assert script, index.text
    assert stylesheet, index.text
    assert client.get(script.group(1)).status_code == 200
    assert client.get(stylesheet.group(1)).status_code == 200

    assert client.get("/static/favicon.svg").status_code == 200
    assert client.get("/static/manifest.webmanifest").status_code == 200

    # Unknown frontend paths fall back to the SPA shell.
    fallback = client.get("/schemes/anything")
    assert fallback.status_code == 200
    assert "श्रमिक साथी AI" in fallback.text

    assert client.get("/api/not-real").status_code == 404
