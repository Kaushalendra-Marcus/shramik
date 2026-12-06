"""Seedable synthetic eligibility corpus.

The corpus is deliberately boring to read: named boundaries, seeded random
combinations and no real worker data. It is used by the regression test and the
change simulator.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DISTRICTS = ["Lucknow", "Kanpur Nagar", "Varanasi", "Prayagraj", "Gorakhpur", None]
AGES = [None, 5, 6, 10, 17, 18, 19, 25, 26, 35, 44, 45, 59, 60, 75, 100]
MEMBERSHIP = [None, 0, 30, 179, 180, 364, 365, 366, 729, 730, 1200]
GENDERS = ["male", "female", "other", None]
SCHOOLS = [None, True, False]
CHILD_GENDERS = ["male", "female", None]


def _child(rng: random.Random, index: int) -> dict[str, Any]:
    return {
        "name": f"Child {index}",
        "age": rng.choice([None, 4, 5, 6, 10, 14, 15, 17, 18, 20, 25, 26]),
        "gender": rng.choice(CHILD_GENDERS),
        "in_school": rng.choice(SCHOOLS),
        "class_level": rng.choice([None, 1, 5, 8, 10, 12, 15]),
    }


def _facts(rng: random.Random, index: int) -> tuple[dict[str, Any], dict[str, Any]]:
    facts: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    for key in ("medical_treatment", "ayushman_covered", "hospital_empanelled"):
        if rng.random() < 0.65:
            facts[key] = rng.choice([True, False])
    for key in ("recent_childbirth", "institutional_delivery", "daughter_married", "daughter_marriage_event"):
        if rng.random() < 0.55:
            facts[key] = rng.choice([True, False])
    if rng.random() < 0.7:
        facts["birth_order"] = rng.choice([1, 2, 3, 4])
    for key in ("death_disability_event", "not_suicide", "work_accident"):
        if rng.random() < 0.5:
            facts[key] = rng.choice([True, False])
    if rng.random() < 0.8:
        facts["membership_365"] = rng.choice([True, False])
    if rng.random() < 0.5:
        facts["spouse_age"] = rng.choice([18, 25, 35, 50])
    if index % 17 == 0:
        facts["mother_age"] = rng.choice([17, 18, 19, 35, 50])

    source = rng.choice(["self_reported", "document", "staff", "government"])
    confidence = {"self_reported": 0.65, "document": 0.85, "staff": 0.95, "government": 1.0}[source]
    for key in list(facts)[:2]:
        meta[key] = {"source": source, "confidence": confidence}
    if index % 23 == 0 and facts:
        key = sorted(facts)[0]
        meta[key] = {
            "source": source,
            "confidence": confidence,
            "conflicts": [{"source": "self_reported", "value": not bool(facts[key])}],
        }
    return facts, meta


def generate_corpus(seed: int = 20261206, count: int = 500) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    rows: list[dict[str, Any]] = []
    for index in range(count):
        facts, meta = _facts(rng, index)
        children = None
        if rng.random() < 0.8:
            children = [_child(rng, child_index) for child_index in range(rng.choice([0, 1, 1, 2, 3]))]
        registered = rng.choice([None, True, False])
        active = rng.choice([None, True, False]) if registered is not False else False
        rows.append(
            {
                "id": f"corpus-{index:04d}",
                "name": f"Synthetic worker {index}",
                "language": "hi" if index % 2 == 0 else "en",
                "district": rng.choice(DISTRICTS),
                "age": rng.choice(AGES),
                "gender": rng.choice(GENDERS),
                "up_resident": rng.choice([None, True, False]),
                "is_construction_worker": rng.choice([None, True, False]),
                "registered_worker": registered,
                "registration_active": active,
                "membership_days": rng.choice(MEMBERSHIP),
                "days_worked_12m": rng.choice([None, 0, 30, 90, 180, 300, 365]),
                "labour_card_no": rng.choice([None, f"UPBOCW-{index:05d}"]),
                "children": children,
                "facts": facts,
                "fact_meta": meta,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--out", help="Write JSON here instead of stdout")
    args = parser.parse_args()
    payload = {
        "format": "shramik-saathi.eligibility-corpus.v1",
        "seed": args.seed,
        "count": args.count,
        "profiles": generate_corpus(args.seed, args.count),
    }
    text = json.dumps(payload, indent=1, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"Wrote {args.count} profiles to {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
