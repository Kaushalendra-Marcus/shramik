"""Preflight catches the seeded mismatch, IFSC, document and district errors."""

from __future__ import annotations

from backend.models import Worker
from backend.services import integrations
from backend.services.schemes import store


def person(**overrides) -> Worker:
    values = {
        "id": "preflight-worker",
        "phone": "919800000099",
        "name": "Ram Singh",
        "language": "hi",
        "district": "Lucknow",
        "age": 35,
        "gender": "male",
        "up_resident": True,
        "is_construction_worker": True,
        "registered_worker": True,
        "registration_active": True,
        "membership_days": 400,
        "labour_card_no": "UPBOCW-001",
        "children": [],
        "facts": {},
        "fact_meta": {},
    }
    values.update(overrides)
    return Worker(**values)


def codes(result):
    return {item["code"] for item in result["issues"]}


def test_preflight_flags_missing_fields_and_documents():
    worker = person(name=None, district=None, age=None)
    result = integrations.preflight(worker, store.require("sant_ravidas_shiksha"))
    assert result["ready"] is False
    assert {"FIELD_MISSING", "DOCUMENT_MISSING"} <= codes(result)
    assert result["blocking_count"] >= 2


def test_preflight_flags_invalid_ifsc_and_name_mismatch():
    worker = person(
        facts={
            "bank_ifsc": "BAD",
            "name_on_document": "Shyam Singh",
        }
    )
    result = integrations.preflight(worker, store.require("sant_ravidas_shiksha"))
    assert {"IFSC_INVALID", "NAME_MISMATCH"} <= codes(result)


def test_preflight_flags_district_outside_scheme_scope():
    scheme = store.require("kanya_vivah")
    scheme["districts"] = ["Kanpur Nagar"]
    worker = person(district="Lucknow")
    result = integrations.preflight(worker, scheme)
    assert "DISTRICT_NOT_COVERED" in codes(result)


def test_preflight_flags_guardian_requirement():
    worker = person(age=16)
    result = integrations.preflight(worker, store.require("sant_ravidas_shiksha"))
    assert "GUARDIAN_CONSENT_REQUIRED" in codes(result)


def test_manual_pack_never_claims_submission():
    pack = integrations.manual_pack(person(), store.require("sant_ravidas_shiksha"))
    assert pack["can_submit"] is False
    assert pack["submission_available"] is False
    assert pack["fields"]
    assert pack["checklist"]
    assert pack["input_hash"]
    assert "does not submit" in pack["instructions_en"]
    assert pack["preflight"]["ready"] in {True, False}
