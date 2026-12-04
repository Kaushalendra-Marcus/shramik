"""WhatsApp webhook verification, simulator and reply rendering."""

from __future__ import annotations

import hashlib
import hmac
import json

from backend.services.whatsapp import render_reply


def test_webhook_rejects_bad_signature_when_secret_is_configured(client, monkeypatch):
    from backend.routers import whatsapp as whatsapp_router

    monkeypatch.setattr(whatsapp_router, "WHATSAPP_APP_SECRET", "test-secret")
    raw = json.dumps({"entry": []}, separators=(",", ":")).encode()
    headers = {"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=wrong"}
    assert client.post("/api/whatsapp/webhook", content=raw, headers=headers).status_code == 403

    signature = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
    headers["X-Hub-Signature-256"] = signature
    ok = client.post("/api/whatsapp/webhook", content=raw, headers=headers)
    assert ok.status_code == 200
    assert ok.json()["processed"] == 0

    # Without a configured secret the demo webhook stays open.
    monkeypatch.setattr(whatsapp_router, "WHATSAPP_APP_SECRET", "")
    assert client.post("/api/whatsapp/webhook", json={"entry": []}).status_code == 200


def test_webhook_verification(client):
    ok = client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "test-verify", "hub.challenge": "challenge-123"},
    )
    assert ok.status_code == 200
    assert ok.text == "challenge-123"

    bad = client.get(
        "/api/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "x"},
    )
    assert bad.status_code == 403


def test_simulator_creates_and_reuses_whatsapp_worker(client):
    first = client.post(
        "/api/whatsapp/simulate",
        json={"phone": "919900001111", "message": "मेरा नाम रमेश कुमार है"},
    )
    assert first.status_code == 200
    payload = first.json()
    assert payload["worker_id"]
    assert payload["language"] == "hi"
    assert "रमेश कुमार" in payload["text"]
    worker_id = payload["worker_id"]

    second = client.post(
        "/api/whatsapp/simulate",
        json={"phone": "919900001111", "message": "दस्तावेज़ सूची दिखाइए"},
    )
    assert second.status_code == 200
    assert second.json()["worker_id"] == worker_id
    assert "*दस्तावेज़ सूची*" in second.json()["text"]


def test_webhook_processes_text_message_and_returns_demo_reply(client):
    webhook_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "123",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "messages": [
                                {
                                    "from": "919900002222",
                                    "id": "wamid.test",
                                    "timestamp": "1700000000",
                                    "type": "text",
                                    "text": {"body": "नमस्ते"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    response = client.post("/api/whatsapp/webhook", json=webhook_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["processed"] == 1
    assert data["mode"] == "demo"
    result = data["results"][0]
    assert result["from"] == "919900002222"
    assert result["sent"] is False
    assert result["worker_id"]
    assert result["reply"]


def test_webhook_ignores_non_text_and_empty_payloads(client):
    assert client.post("/api/whatsapp/webhook", json={"entry": []}).json()["processed"] == 0
    assert client.post("/api/whatsapp/webhook", json={}).json()["processed"] == 0


def test_render_reply_includes_blocks():
    blocks = [
        {
            "type": "scheme_cards",
            "title": "Possible schemes",
            "schemes": [
                {
                    "name_hi": "संत रविदास शिक्षा प्रोत्साहन योजना",
                    "name_en": "Sant Ravidas Education Scheme",
                    "percent": 100,
                    "status_hi": "शर्तें पूरी",
                    "status_en": "All conditions met",
                }
            ],
        },
        {
            "type": "application_tracker",
            "scheme_name_hi": "संत रविदास शिक्षा प्रोत्साहन योजना",
            "scheme_name_en": "Sant Ravidas Education Scheme",
            "steps": [
                {"title_hi": "दस्तावेज़ तैयार करें", "title_en": "Prepare documents", "status": "done"},
                {"title_hi": "पोर्टल खोलें", "title_en": "Open portal", "status": "current"},
            ],
        },
    ]
    text = render_reply("Hello", blocks, "en")
    assert "Hello" in text
    assert "Sant Ravidas Education Scheme" in text
    assert "100%" in text
    assert "Open portal" in text
    assert "▶" in text
