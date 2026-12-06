"""Compare two scheme versions over a synthetic eligibility corpus.

Usage::

    python scripts/eligibility_simulator.py --old path/to/old --new path/to/new

The report is deterministic: profiles are generated from a fixed seed unless a
JSON corpus is supplied. No worker data is read or written.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.models import Worker
from backend.services import eligibility
from backend.services.schemes import SchemeStore


def _profile(raw: dict[str, Any], index: int) -> Worker:
    return Worker(
        id=raw.get("id") or f"corpus-{index:04d}",
        phone=raw.get("phone") or f"9197{index:08d}"[:12],
        name=raw.get("name") or f"Corpus worker {index}",
        language=raw.get("language", "hi"),
        district=raw.get("district"),
        age=raw.get("age"),
        gender=raw.get("gender"),
        up_resident=raw.get("up_resident"),
        is_construction_worker=raw.get("is_construction_worker"),
        registered_worker=raw.get("registered_worker"),
        registration_active=raw.get("registration_active"),
        membership_days=raw.get("membership_days"),
        days_worked_12m=raw.get("days_worked_12m"),
        labour_card_no=raw.get("labour_card_no"),
        children=raw.get("children"),
        facts=raw.get("facts") or {},
        fact_meta=raw.get("fact_meta") or {},
    )


def load_corpus(path: str | Path) -> list[Worker]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload["profiles"] if isinstance(payload, dict) else payload
    return [_profile(row, index) for index, row in enumerate(rows)]


def _segment(worker: Worker) -> str:
    if worker.age is None:
        age = "unknown-age"
    elif worker.age < 18:
        age = "under-18"
    elif worker.age < 30:
        age = "18-29"
    elif worker.age < 45:
        age = "30-44"
    elif worker.age < 60:
        age = "45-59"
    else:
        age = "60+"
    return f"{worker.gender or 'unknown-gender'}/{age}/{worker.district or 'unknown-district'}"


def simulate(
    old_store: SchemeStore,
    new_store: SchemeStore,
    *,
    profiles: Iterable[Worker],
    sample_limit: int = 10,
) -> dict[str, Any]:
    profiles = list(profiles)
    changed = 0
    by_scheme: Counter[str] = Counter()
    by_segment: Counter[str] = Counter()
    status_moves: Counter[str] = Counter()
    examples: list[dict[str, Any]] = []
    old_schemes = {scheme["id"] for scheme in old_store.all(include_inactive=True)}
    new_schemes = {scheme["id"] for scheme in new_store.all(include_inactive=True)}

    for worker in profiles:
        old_results = {
            result["id"]: result
            for result in eligibility.evaluate_all(worker, worker.language or "hi", old_store, include_inactive=True)
        }
        new_results = {
            result["id"]: result
            for result in eligibility.evaluate_all(worker, worker.language or "hi", new_store, include_inactive=True)
        }
        for scheme_id in sorted(old_schemes | new_schemes):
            old = old_results.get(scheme_id)
            new = new_results.get(scheme_id)
            old_status = old["status"] if old else "missing"
            new_status = new["status"] if new else "retired"
            if old_status == new_status:
                continue
            changed += 1
            by_scheme[scheme_id] += 1
            by_segment[_segment(worker)] += 1
            status_moves[f"{old_status}->{new_status}"] += 1
            if len(examples) < sample_limit:
                examples.append(
                    {
                        "worker_id": worker.id,
                        "segment": _segment(worker),
                        "scheme_id": scheme_id,
                        "old_status": old_status,
                        "new_status": new_status,
                        "old_reason_codes": (old or {}).get("reason_codes", []),
                        "new_reason_codes": (new or {}).get("reason_codes", []),
                    }
                )

    total = len(profiles) * max(1, len(old_schemes | new_schemes))
    return {
        "profiles": len(profiles),
        "schemes": len(old_schemes | new_schemes),
        "comparisons": total,
        "changed": changed,
        "changed_share": round(changed / total, 4) if total else 0,
        "signoff_required": changed > max(5, int(total * 0.01)),
        "by_scheme": dict(by_scheme),
        "by_segment": dict(by_segment),
        "status_moves": dict(status_moves),
        "examples": examples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--corpus", help="JSON corpus; defaults to the seeded 500-profile corpus")
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--samples", type=int, default=10)
    args = parser.parse_args()

    from scripts.eligibility_corpus import generate_corpus

    if args.corpus:
        profiles = load_corpus(args.corpus)
    else:
        profiles = [_profile(row, index) for index, row in enumerate(generate_corpus(args.seed, 500))]
    report = simulate(SchemeStore(Path(args.old)), SchemeStore(Path(args.new)), profiles=profiles, sample_limit=args.samples)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
