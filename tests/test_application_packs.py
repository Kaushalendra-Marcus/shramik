"""Versioned application packs: confirmation, goldens, download and rollback."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.database import SessionLocal
from backend.models import ApplicationPack, Worker
from backend.services import documents as docs, integrations
from backend.services.schemes import store
from tests.conftest import STAFF_HEADERS

GOLDEN_DIR = Path(__file__).parent / "golden" / "packs"


def _normalize(pack: dict) -> dict:
    pack = dict(pack)
    for key in ("generated_at", "pack_id", "version"):
        pack.pop(key, None)
    preflight = dict(pack["preflight"])
    preflight.pop("checked_at", None)
    pack["preflight"] = preflight
    return pack


def _make_worker(db, scheme: dict, *, suffix: str, phone_suffix: str) -> Worker:
    worker = Worker(
        id=f"pack-{scheme['id']}-{suffix}",
        phone=f"9198000100{phone_suffix}",
        name="Ram Singh",
        language="hi",
        district="Lucknow",
        age=35,
        gender="male",
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=True,
        membership_days=400,
        labour_card_no="UPBOCW-001",
        days_worked_12m=200,
        children=[{"name": "Aarav", "age": 10, "in_school": True}],
        facts={},
        fact_meta={},
        state={},
    )
    db.add(worker)
    db.flush()
    for doc_type in scheme.get("required_documents", []):
        docs.upsert_document(db, worker, doc_type, "available")
    for doc_type in scheme.get("supporting_documents", []):
        docs.upsert_document(db, worker, doc_type, "available")
    db.commit()
    db.refresh(worker)
    return worker


def test_every_scheme_matches_its_reviewed_golden_pack():
    reviewed = sorted(path.stem for path in GOLDEN_DIR.glob("*.json"))
    assert reviewed == sorted(scheme["id"] for scheme in store.all())
    with SessionLocal() as db:
        for index, scheme in enumerate(store.all(), start=1):
            worker = _make_worker(
                db, scheme, suffix="golden", phone_suffix=f"{index:02d}"
            )
            pack = integrations.generate_pack(
                db, worker, scheme, confirmed=True, language="hi", actor_id=worker.id
            )
            expected = json.loads(
                (GOLDEN_DIR / f"{scheme['id']}.json").read_text(encoding="utf-8")
            )
            assert _normalize(pack) == expected, scheme["id"]
            required = [field for field in pack["fields"] if field["required"]]
            assert required
            assert all(field["value"] not in (None, "") for field in required)


def test_generation_requires_explicit_confirmation_and_clean_preflight():
    scheme = store.require("sant_ravidas_shiksha")
    with SessionLocal() as db:
        worker = _make_worker(db, scheme, suffix="confirm", phone_suffix="91")
        with pytest.raises(HTTPException) as missing_confirmation:
            integrations.generate_pack(db, worker, scheme, confirmed=False)
        assert missing_confirmation.value.status_code == 409
        assert missing_confirmation.value.detail["code"] == "HUMAN_CONFIRMATION_REQUIRED"

        worker.labour_card_no = None
        db.commit()
        with pytest.raises(HTTPException) as failed_preflight:
            integrations.generate_pack(db, worker, scheme, confirmed=True)
        assert failed_preflight.value.status_code == 409
        assert failed_preflight.value.detail["code"] == "PREFLIGHT_FAILED"
        codes = {
            item["code"] for item in failed_preflight.value.detail["preflight"]["issues"]
        }
        assert "FIELD_MISSING" in codes


def test_regeneration_creates_a_new_version_and_keeps_the_old_pack():
    scheme = store.require("sant_ravidas_shiksha")
    with SessionLocal() as db:
        worker = _make_worker(db, scheme, suffix="versions", phone_suffix="92")
        first = integrations.generate_pack(
            db, worker, scheme, confirmed=True, language="hi", actor_id=worker.id
        )
        assert first["version"] == 1
        assert first["can_submit"] is False
        assert first["template_version"] == "1.0"

        worker.district = "Kanpur Nagar"
        db.commit()
        second = integrations.generate_pack(
            db, worker, scheme, confirmed=True, language="en", actor_id=worker.id
        )
        assert second["version"] == 2
        assert second["pack_id"] != first["pack_id"]
        assert second["input_hash"] != first["input_hash"]
        assert second["language"] == "en"

        stored = db.get(ApplicationPack, first["pack_id"])
        assert stored is not None
        assert stored.version == 1
        assert stored.payload["fields"][1]["value"] == "Lucknow"
        assert integrations.pack_view(stored)["input_hash"] == first["input_hash"]


def test_worker_can_download_a_pack_with_no_store_headers(client):
    scheme = store.require("sant_ravidas_shiksha")
    with SessionLocal() as db:
        worker = _make_worker(db, scheme, suffix="download", phone_suffix="93")
        pack = integrations.generate_pack(
            db, worker, scheme, confirmed=True, language="hi", actor_id=worker.id
        )
        response = client.get(f"/api/workers/{worker.id}/packs/{pack['pack_id']}")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]
    assert response.json()["scheme_id"] == "sant_ravidas_shiksha"
    assert response.json()["can_submit"] is False


def test_pack_endpoint_refuses_without_confirmation(client):
    scheme = store.require("sant_ravidas_shiksha")
    with SessionLocal() as db:
        worker = _make_worker(db, scheme, suffix="api", phone_suffix="94")
        worker_id = worker.id
    response = client.post(
        f"/api/workers/{worker_id}/applications/{scheme['id']}/packs",
        json={"confirmed": False},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "HUMAN_CONFIRMATION_REQUIRED"
