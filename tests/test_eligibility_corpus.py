"""Eligibility regression corpus, property tests and change simulator."""

from __future__ import annotations

import hashlib
import json

from backend.models import Worker
from backend.services import eligibility
from backend.services.schemes import SchemeStore, store
from scripts.eligibility_corpus import generate_corpus
from scripts.eligibility_simulator import simulate

# Reviewed snapshot for seed 20261206 and the six-scheme catalogue. Update only
# with an approved scheme change and an attached simulator report.
EXPECTED_DIGEST = "ac2436cac079af05356cbd34899c547130450d2377dfc3832ebd843b477ff43b"
EXPECTED_COUNTS = {"not_eligible": 2707, "needs_info": 291, "eligible": 2}


def _worker(row: dict) -> Worker:
    return Worker(
        id=row["id"],
        phone=f"9197{row['id'][-6:]}",
        name=row["name"],
        language=row["language"],
        district=row["district"],
        age=row["age"],
        gender=row["gender"],
        up_resident=row["up_resident"],
        is_construction_worker=row["is_construction_worker"],
        registered_worker=row["registered_worker"],
        registration_active=row["registration_active"],
        membership_days=row["membership_days"],
        days_worked_12m=row["days_worked_12m"],
        labour_card_no=row["labour_card_no"],
        children=row["children"],
        facts=row["facts"],
        fact_meta=row["fact_meta"],
    )


def _snapshot(rows: list[dict]) -> tuple[str, dict[str, int]]:
    payload = []
    counts: dict[str, int] = {}
    for row in rows:
        worker = _worker(row)
        results = eligibility.evaluate_all(worker, worker.language or "hi", store)
        payload.append(
            [
                worker.id,
                [
                    (
                        result["id"],
                        result["status"],
                        result["percent"],
                        result["input_hash"],
                        sorted(code["code"] for code in result["reason_codes"]),
                    )
                    for result in results
                ],
            ]
        )
        for result in results:
            counts[result["status"]] = counts.get(result["status"], 0) + 1
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return digest, counts


def test_corpus_is_deterministic_and_matches_reviewed_snapshot():
    first = generate_corpus()
    second = generate_corpus()
    assert first == second
    assert len(first) == 500
    digest, counts = _snapshot(first)
    assert digest == EXPECTED_DIGEST, (
        "Eligibility decisions changed. Run scripts/eligibility_simulator.py and "
        "attach the impact report before updating EXPECTED_DIGEST."
    )
    assert counts == EXPECTED_COUNTS


def test_property_unknown_never_becomes_met():
    for row in generate_corpus(count=80):
        blank = _worker(
            {
                **row,
                "up_resident": None,
                "is_construction_worker": None,
                "registered_worker": None,
                "registration_active": None,
                "membership_days": None,
                "children": None,
                "facts": {},
                "fact_meta": {},
            }
        )
        results = eligibility.evaluate_all(blank, "hi", store)
        assert all(result["status"] != "eligible" for result in results)
        assert all(result["unknown"] > 0 for result in results)


def test_property_evaluation_is_deterministic():
    for row in generate_corpus(count=40):
        worker = _worker(row)
        first = eligibility.evaluate_all(worker, "hi", store)
        second = eligibility.evaluate_all(worker, "en", store)
        assert [item["input_hash"] for item in first] == [item["input_hash"] for item in second]
        assert [item["status"] for item in first] == [item["status"] for item in second]


def test_property_satisfied_fact_does_not_unset_a_met_criterion():
    worker = _worker(generate_corpus(count=1)[0])
    scheme = store.require("sant_ravidas_shiksha")
    before = eligibility.evaluate_scheme(worker, scheme, "hi")
    met_fields = {item["field"] for item in before["criteria"] if item["status"] == "met"}
    after = eligibility.evaluate_scheme(
        worker,
        scheme,
        "hi",
        fact_overrides={field: eligibility.resolve_field(worker, field) for field in met_fields},
    )
    for field in met_fields:
        old = next(item for item in before["criteria"] if item["field"] == field)
        new = next(item for item in after["criteria"] if item["field"] == field)
        assert old["status"] == new["status"] == "met"


def test_simulator_reports_no_changes_for_identical_versions():
    profiles = [_worker(row) for row in generate_corpus(count=30)]
    report = simulate(store, store, profiles=profiles)
    assert report["changed"] == 0
    assert report["signoff_required"] is False
    assert report["profiles"] == 30


def test_simulator_reports_signoff_candidate_for_a_rule_flip(tmp_path):
    changed_dir = tmp_path / "changed"
    changed_dir.mkdir()
    scheme = store.require("sant_ravidas_shiksha")
    scheme["eligibility"] = [
        dict(criterion, value=999) if criterion["field"] == "membership_days" else criterion
        for criterion in scheme["eligibility"]
    ]
    (changed_dir / "sant_ravidas_shiksha.json").write_text(
        json.dumps(scheme), encoding="utf-8"
    )
    # The alternate store needs the full catalogue for a fair comparison.
    for item in store.all(include_inactive=True):
        if item["id"] == "sant_ravidas_shiksha":
            continue
        (changed_dir / f"{item['id']}.json").write_text(json.dumps(item), encoding="utf-8")
    (changed_dir / "documents.json").write_text(
        json.dumps(store.documents, ensure_ascii=False), encoding="utf-8"
    )
    profiles = [_worker(row) for row in generate_corpus(count=60)]
    report = simulate(store, SchemeStore(changed_dir), profiles=profiles)
    assert report["changed"] > 0
    assert report["examples"]
    assert report["by_scheme"]["sant_ravidas_shiksha"] > 0
