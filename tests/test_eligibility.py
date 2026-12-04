"""Deterministic eligibility tests, independent of the HTTP layer."""

from __future__ import annotations

from backend.models import Worker
from backend.services import eligibility as elig
from backend.services.schemes import store


def make_worker(**overrides) -> Worker:
    values = {
        "id": "unit-worker",
        "name": "टेस्ट श्रमिक",
        "language": "hi",
        "children": None,
        "facts": {},
        "state": {},
    }
    values.update(overrides)
    return Worker(**values)


def test_six_versioned_schemes_are_loaded():
    assert len(store.all()) == 6
    for scheme in store.all():
        assert scheme["version"] == "1.0"
        assert scheme["last_verified"]
        assert scheme["source_url"]
        assert scheme["eligibility"]
        assert scheme["required_documents"]
        assert scheme["application_steps"]
    assert store.version_stamp()["loaded_schemes"] == 6


def test_unknown_is_never_counted_as_met():
    worker = make_worker(children=None)
    result = elig.evaluate_scheme(worker, store.require("sant_ravidas_shiksha"))

    assert result["met"] == 0
    assert result["unknown"] == result["total"]
    assert result["percent"] == 0
    assert result["status"] == "needs_info"
    assert all(criterion["status"] == "unknown" for criterion in result["criteria"])


def test_percent_is_met_over_total_and_unknown_stays_unknown():
    worker = make_worker(
        up_resident=True,
        is_construction_worker=None,
        registered_worker=True,
        registration_active=True,
        membership_days=900,
        children=[{"in_school": True, "age": 10, "gender": "male"}],
    )
    result = elig.evaluate_scheme(worker, store.require("sant_ravidas_shiksha"))

    assert result["total"] == 6
    assert result["met"] == 5
    assert result["unknown"] == 1
    assert result["unmet"] == 0
    assert result["percent"] == 83
    assert result["percent"] == round(result["met"] / result["total"] * 100)
    assert result["status"] == "needs_info"


def test_one_required_unmet_makes_scheme_not_eligible_even_with_unknowns():
    worker = make_worker(
        up_resident=True,
        is_construction_worker=False,
        registered_worker=True,
        registration_active=True,
        membership_days=900,
        children=[{"in_school": True, "age": 10}],
    )
    result = elig.evaluate_scheme(worker, store.require("sant_ravidas_shiksha"))
    assert result["unmet"] == 1
    assert result["status"] == "not_eligible"
    assert result["percent"] < 100


def test_fully_met_scheme_is_eligible():
    worker = make_worker(
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=True,
        membership_days=900,
        children=[{"in_school": True, "age": 10}],
    )
    result = elig.evaluate_scheme(worker, store.require("sant_ravidas_shiksha"))
    assert result["met"] == result["total"] == 6
    assert result["unknown"] == 0
    assert result["percent"] == 100
    assert result["status"] == "eligible"


def test_child_gender_unknown_is_unknown_not_a_false_daughter():
    worker = make_worker(
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=True,
        membership_days=900,
        days_worked_12m=120,
        children=[{"gender": None, "age": None, "in_school": None}],
    )
    result = elig.evaluate_scheme(worker, store.require("kanya_vivah"))
    assert result["status"] == "needs_info"
    daughter = next(c for c in result["criteria"] if c["field"] == "has_daughter_18_plus")
    assert daughter["status"] == "unknown"


def test_ram_demo_is_eligible_for_sant_ravidas(client):
    response = client.get("/api/schemes", params={"worker_id": "ram-singh-demo"})
    assert response.status_code == 200
    schemes = {item["id"]: item for item in response.json()["schemes"]}
    sant = schemes["sant_ravidas_shiksha"]["match"]
    assert sant["percent"] == 100
    assert sant["status"] == "eligible"
    assert sant["unknown"] == 0
