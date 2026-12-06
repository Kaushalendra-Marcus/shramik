"""Conversation, memory and document-ledger behaviour."""

from __future__ import annotations

import io

from PIL import Image

from tests.conftest import chat

RAM = "ram-singh-demo"


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_returning_worker_bootstrap_has_memory_and_greeting(client):
    response = client.get("/api/bootstrap", params={"worker_id": RAM})
    assert response.status_code == 200
    data = response.json()

    assert data["worker"]["id"] == RAM
    assert data["worker"]["returning"] is True
    assert data["greeting"]["show"] is True
    assert data["greeting"]["blocks"][0]["type"] == "memory_recap"
    assert "हाँ, मिल गया" in data["greeting"]["suggestions"]
    assert data["worker"]["top_schemes"][0]["scheme_id"] == "sant_ravidas_shiksha"


def test_returning_worker_acknowledges_missing_school_certificate(client):
    data = chat(client, RAM, "हाँ, मिल गया")

    school = next(doc for doc in data["worker"]["documents"] if doc["doc_type"] == "school_certificate")
    assert school["status"] == "reported"

    application = data["worker"]["open_application"]
    assert application["scheme_id"] == "sant_ravidas_shiksha"
    assert application["status"] == "ready_to_apply"
    assert application["current_step"] == 1
    assert application["missing_documents"] == []

    block_types = [block["type"] for block in data["message"]["blocks"]]
    assert "document_checklist" in block_types
    assert "application_tracker" in block_types
    assert "स्टाफ़ जाँच" in data["message"]["content"]


def test_returning_worker_not_received_keeps_gap_and_shows_guidance(client):
    data = chat(client, RAM, "नहीं, अभी नहीं")

    school = next(doc for doc in data["worker"]["documents"] if doc["doc_type"] == "school_certificate")
    assert school["status"] == "missing"
    assert data["worker"]["open_application"]["status"] == "documents_pending"
    assert "कोई बात नहीं" in data["message"]["content"]
    assert "स्कूल" in data["message"]["content"]
    block_types = [block["type"] for block in data["message"]["blocks"]]
    assert "document_checklist" in block_types
    assert "application_tracker" in block_types


def test_new_worker_onboarding_builds_profile_and_ranked_schemes(client):
    created = client.post("/api/workers", json={"language": "hi"})
    assert created.status_code == 201
    worker = created.json()["worker"]
    worker_id = worker["id"]
    assert worker["profile_completion"] == 0

    steps = [
        ("मेरा नाम सुरेश कुमार है", {"name": "सुरेश कुमार"}),
        ("कानपुर", {"district": "कानपुर"}),
        ("35 साल", {"age": 35}),
        ("120 दिन", {"days_worked_12m": 120}),
        ("हाँ, लेबर कार्ड है", {"registered_worker": True}),
        ("2 बच्चे हैं", {"children": 2}),
    ]
    latest = None
    for message, expected in steps:
        latest = chat(client, worker_id, message)
        for key, value in expected.items():
            if key == "children":
                assert len(latest["worker"]["children"]) == value
            else:
                assert latest["worker"][key] == value

    assert latest is not None
    assert latest["worker"]["profile_completion"] == 100
    assert latest["worker"]["eligibility"]
    assert latest["worker"]["top_schemes"]
    assert latest["worker"]["open_application"] is None

    # The final onboarding turn should present deterministic scheme cards.
    block_types = [block["type"] for block in latest["message"]["blocks"]]
    assert "scheme_cards" in block_types


def test_new_worker_bootstrap_does_not_duplicate_active_conversation(client):
    created = client.post("/api/workers", json={"language": "hi"})
    worker_id = created.json()["worker"]["id"]
    chat(client, worker_id, "मेरा नाम सुरेश कुमार है")

    response = client.get("/api/bootstrap", params={"worker_id": worker_id, "language": "hi"})
    assert response.status_code == 200
    data = response.json()
    assert data["greeting"]["show"] is False
    assert data["worker"]["name"] == "सुरेश कुमार"
    assert data["worker"]["district"] is None
    last = data["messages"][-1]
    assert last["role"] == "assistant"
    assert "जिल" in last["content"]


def test_informational_request_during_onboarding_preserves_pending_question(client):
    created = client.post("/api/workers", json={"language": "hi"})
    worker_id = created.json()["worker"]["id"]
    chat(client, worker_id, "मेरा नाम सुरेश कुमार है")

    docs_reply = chat(client, worker_id, "दस्तावेज़ सूची दिखाइए")
    assert "उम्र" not in docs_reply["message"]["content"]
    assert any(block["type"] == "document_checklist" for block in docs_reply["message"]["blocks"])
    # The request must not be stored as the answer to "district".
    assert docs_reply["worker"]["district"] is None

    district_reply = chat(client, worker_id, "कानपुर")
    assert district_reply["worker"]["district"] == "कानपुर"
    assert "उम्र" in district_reply["message"]["content"]


def test_language_switch_changes_assistant_copy_and_worker_setting(client):
    response = client.patch(f"/api/workers/{RAM}/language", json={"language": "en"})
    assert response.status_code == 200
    assert response.json()["worker"]["language"] == "en"

    bootstrap = client.get("/api/bootstrap", params={"worker_id": RAM})
    assert bootstrap.status_code == 200
    payload = bootstrap.json()
    assert payload["worker"]["language"] == "en"
    assert "Welcome back" in payload["greeting"]["text"]

    reply = chat(client, RAM, "My schemes", language="en")
    assert "Thank you" in reply["message"]["content"]
    assert reply["worker"]["language"] == "en"

    back = client.patch(f"/api/workers/{RAM}/language", json={"language": "hi"})
    assert back.json()["worker"]["language"] == "hi"


def test_document_status_changes_recompute_application(client):
    response = client.patch(
        f"/api/workers/{RAM}/documents/school_certificate",
        json={"status": "reported", "note": "Worker says it is at home."},
    )
    assert response.status_code == 200
    application = response.json()["worker"]["open_application"]
    assert application["status"] == "ready_to_apply"
    assert application["missing_documents"] == []

    response = client.patch(
        f"/api/workers/{RAM}/documents/aadhaar",
        json={"status": "missing", "note": "Lost."},
    )
    assert response.status_code == 200
    application = response.json()["worker"]["open_application"]
    assert application["status"] == "documents_pending"
    assert "aadhaar" in application["missing_documents"]

    aadhaar = next(doc for doc in response.json()["worker"]["documents"] if doc["doc_type"] == "aadhaar")
    assert aadhaar["status"] == "missing"


def test_upload_marks_document_reported(client):
    response = client.post(
        f"/api/workers/{RAM}/documents/school_certificate/upload",
        files={"file": ("school-certificate.png", _png(), "image/png")},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["document"]["status"] == "reported"
    assert data["document"]["file_name"] == "school-certificate.png"
    assert data["scheme_id"] == "sant_ravidas_shiksha"

    school = next(doc for doc in data["worker"]["documents"] if doc["doc_type"] == "school_certificate")
    assert school["status"] == "reported"
    application = data["worker"]["open_application"]
    assert application["status"] == "ready_to_apply"


def test_document_upload_validation(client):
    assert client.post(
        f"/api/workers/{RAM}/documents/not_a_document/upload",
        files={"file": ("x.png", b"x", "image/png")},
    ).status_code == 404
    assert client.post(
        f"/api/workers/{RAM}/documents/school_certificate/upload",
        files={"file": ("empty.png", b"", "image/png")},
    ).status_code == 400


def test_unknown_worker_and_message_validation(client):
    assert client.get("/api/workers/does-not-exist").status_code == 404
    assert client.post("/api/chat", json={"worker_id": "does-not-exist", "message": "hi"}).status_code == 404
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
