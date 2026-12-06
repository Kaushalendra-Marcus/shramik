"""Rule DSL, explainability, fact provenance and question planning."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.database import SessionLocal
from backend.models import Worker
from backend.services import eligibility, provenance, rules
from backend.services.schemes import SchemeStore, store


def worker(**overrides) -> Worker:
    values = {
        "phone": "919800000001",
        "name": "Rule test",
        "language": "hi",
        "up_resident": True,
        "is_construction_worker": True,
        "registered_worker": True,
        "registration_active": True,
        "membership_days": 400,
        "age": 35,
        "district": "Lucknow",
        "facts": {},
        "fact_meta": {},
        "children": [
            {"name": "Child", "age": 10, "gender": "female", "in_school": True}
        ],
    }
    values.update(overrides)
    return Worker(**values)


def resolve_map(values: dict):
    def resolver(field: str) -> rules.Fact:
        return rules.Fact(value=values.get(field), source="self_reported")

    return resolver


def test_all_any_not_and_unknown_propagation():
    values = {"aa": True, "bb": None, "cc": False}
    resolver = resolve_map(values)

    assert rules.evaluate_rule({"all": [{"field": "aa", "op": "eq", "value": True}]}, resolver).status == rules.MET
    assert rules.evaluate_rule({"all": [{"field": "aa", "op": "eq", "value": True}, {"field": "bb", "op": "eq", "value": True}]}, resolver).status == rules.UNKNOWN
    assert rules.evaluate_rule({"all": [{"field": "aa", "op": "eq", "value": True}, {"field": "cc", "op": "eq", "value": True}]}, resolver).status == rules.UNMET
    assert rules.evaluate_rule({"any": [{"field": "cc", "op": "eq", "value": True}, {"field": "bb", "op": "eq", "value": True}]}, resolver).status == rules.UNKNOWN
    assert rules.evaluate_rule({"any": [{"field": "aa", "op": "eq", "value": True}, {"field": "bb", "op": "eq", "value": True}]}, resolver).status == rules.MET
    assert rules.evaluate_rule({"not": {"field": "cc", "op": "eq", "value": True}}, resolver).status == rules.MET
    assert rules.evaluate_rule({"not": {"field": "bb", "op": "eq", "value": True}}, resolver).status == rules.UNKNOWN


def test_comparison_boundaries_membership_and_strings():
    resolver = resolve_map(
        {
            "age": 18,
            "days": 365,
            "district": "Lucknow",
            "name": "Ram Singh",
        }
    )
    assert rules.evaluate_rule({"field": "age", "op": "gte", "value": 18}, resolver).status == rules.MET
    assert rules.evaluate_rule({"field": "age", "op": "gt", "value": 18}, resolver).status == rules.UNMET
    assert rules.evaluate_rule({"field": "days", "op": "between", "value": [365, 730]}, resolver).status == rules.MET
    assert rules.evaluate_rule({"membership": {"field": "district", "values": ["Lucknow", "Kanpur"]}}, resolver).status == rules.MET
    assert rules.evaluate_rule({"field": "name", "op": "contains", "value": "ram"}, resolver).status == rules.MET
    assert rules.evaluate_rule({"field": "name", "op": "starts_with", "value": "Ram"}, resolver).status == rules.MET


def test_date_arithmetic_and_effective_dates():
    resolver = resolve_map({"registered_on": (date.today() - timedelta(days=400)).isoformat()})
    result = rules.evaluate_rule(
        {"date_diff": {"field": "registered_on", "unit": "days", "op": "gte", "value": 365}},
        resolver,
    )
    assert result.status == rules.MET
    assert rules.evaluate_rule(
        {"date_diff": {"field": "registered_on", "unit": "years", "op": "gte", "value": 2}},
        resolver,
    ).status == rules.UNMET

    scheme = {"id": "x", "effective_from": "2026-01-01", "effective_to": "2026-12-31"}
    assert rules.is_effective(scheme, date(2026, 6, 1)) is True
    assert rules.is_effective(scheme, date(2027, 1, 1)) is False


def test_validation_rejects_unsafe_or_contradictory_rules():
    with pytest.raises(rules.RuleError):
        rules.validate_rule({"field": "age", "op": "eq", "value": 18.0})
    with pytest.raises(rules.RuleError):
        rules.validate_rule({"field": "age", "op": "eval", "value": 18})
    with pytest.raises(rules.RuleError):
        rules.validate_rule({"field": "age", "op": "eq", "value": 18, "exec": "x"})
    with pytest.raises(rules.RuleError):
        rules.validate_criteria(
            [
                {"id": "a", "field": "age", "op": "eq", "value": 18},
                {"id": "b", "field": "age", "op": "eq", "value": 21},
            ],
            scheme_id="conflict",
        )
    with pytest.raises(rules.RuleError):
        rules.validate_criteria(
            [
                {"id": "a", "field": "days", "op": "gte", "value": 500},
                {"id": "b", "field": "days", "op": "lt", "value": 100},
            ],
            scheme_id="bounds",
        )


def test_scheme_validation_and_six_schemes_load():
    assert len(store.all()) == 6
    for scheme in store.all(include_inactive=True):
        rules.validate_criteria(scheme["eligibility"], scheme_id=scheme["id"])


def test_unknown_never_becomes_met_and_explanation_has_reason_codes():
    blank = worker(
        name=None,
        up_resident=None,
        is_construction_worker=None,
        registered_worker=None,
        registration_active=None,
        membership_days=None,
        children=None,
    )
    result = eligibility.evaluate_scheme(blank, store.require("sant_ravidas_shiksha"), "en")
    assert result["status"] != "eligible"
    assert result["unknown"] == result["total"]
    assert result["reason_codes"]
    assert all(code["code"].startswith("ELIG_") for code in result["reason_codes"])
    assert result["explanation"]["reasons"]
    assert result["explanation"]["summary_en"]
    assert result["explanation"]["what_would_change"]
    for reason in result["explanation"]["reasons"]:
        assert reason["code"]
        assert reason["remediation_en"]


def test_explanation_is_bilingual_and_reproducible():
    person = worker()
    result_hi = eligibility.evaluate_scheme(person, store.require("sant_ravidas_shiksha"), "hi")
    result_en = eligibility.evaluate_scheme(person, store.require("sant_ravidas_shiksha"), "en")
    assert result_hi["status"] == "eligible"
    assert result_hi["explanation"]["summary_hi"]
    assert result_en["explanation"]["summary_en"]
    assert result_hi["input_hash"] == result_en["input_hash"]
    assert result_hi["engine_version"] == eligibility.ENGINE_VERSION


def test_fact_provenance_confidence_and_contradiction():
    person = worker(
        registered_worker=None,
        registration_active=None,
        fact_meta={
            "registered_worker": {
                "source": "document",
                "confidence": 0.85,
                "conflicts": [{"source": "self_reported", "value": False}],
            }
        },
    )
    fact = eligibility.resolve_fact(person, "registered_worker")
    assert fact.source == "document"
    assert fact.conflicts
    result = eligibility.evaluate_scheme(person, store.require("sant_ravidas_shiksha"), "hi")
    criterion = next(item for item in result["criteria"] if item["id"] == "registered_active")
    assert criterion["status"] == rules.UNKNOWN
    assert "conflict" in (criterion["detail_en"] or "").lower() or criterion["source"] == "derived"


def test_question_plan_ranks_high_gain_fields():
    person = worker(
        membership_days=None,
        children=None,
        registered_worker=None,
        registration_active=None,
    )
    plan = eligibility.plan_questions(person, "hi")
    assert plan["questions"]
    fields = [item["field"] for item in plan["questions"]]
    assert "child_in_school" in fields or "membership_days" in fields
    assert plan["policy_version"].startswith(eligibility.ENGINE_VERSION)
    assert plan["questions"][0]["gain"] >= plan["questions"][-1]["gain"]
    assert plan["questions"][0]["why_hi"]


def test_stored_decision_round_trip(client):
    response = client.get("/api/workers/ram-singh-demo/decisions")
    assert response.status_code == 200
    decisions = response.json()["decisions"]
    if not decisions:
        client.get("/api/schemes", params={"worker_id": "ram-singh-demo"})
        decisions = client.get("/api/workers/ram-singh-demo/decisions").json()["decisions"]
    assert decisions
    decision = decisions[0]
    assert decision["explanation"]["version"] == eligibility.EXPLANATION_VERSION
    assert decision["input_snapshot"]

    detail = client.get(f"/api/workers/ram-singh-demo/decisions/{decision['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["decision"]["id"] == decision["id"]

    with SessionLocal() as db:
        person = db.get(Worker, "ram-singh-demo")
        assert person is not None
        comparison = provenance.reproduce(person, decision)
    assert comparison["stored_status"] == decision["status"]
    assert comparison["current_available"] is True


def test_fact_update_endpoint_records_source(client):
    response = client.post(
        "/api/workers/ram-singh-demo/facts",
        json={
            "field": "days_worked_12m",
            "value": 280,
            "source": "staff",
            "confidence": 0.95,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["fact_meta"]["source"] == "staff"
    assert payload["eligibility"]


def test_simulator_compares_rule_versions(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    base = store.require("sant_ravidas_shiksha")
    base["effective_from"] = None
    documents = __import__("json").dumps(store.documents, ensure_ascii=False)
    (first / "documents.json").write_text(documents, encoding="utf-8")
    (second / "documents.json").write_text(documents, encoding="utf-8")
    (first / "scheme.json").write_text(__import__("json").dumps(base), encoding="utf-8")
    changed = dict(base)
    changed["version"] = "9.9"
    changed["eligibility"] = [
        dict(criterion, value=999) if criterion["field"] == "membership_days" else criterion
        for criterion in base["eligibility"]
    ]
    (second / "scheme.json").write_text(__import__("json").dumps(changed), encoding="utf-8")

    from scripts.eligibility_simulator import simulate

    report = simulate(SchemeStore(first), SchemeStore(second), profiles=[worker()])
    assert report["profiles"] == 1
    assert report["changed"] == 1
    assert report["examples"]
