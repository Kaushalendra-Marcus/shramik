"""Deterministic eligibility engine.

AI never decides eligibility. Every criterion is evaluated by normal Python
against the versioned JSON rules, and an unknown condition is never treated as
satisfied.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.models import Worker
from backend.services.schemes import SchemeStore, store

ENGINE_VERSION = "1.0.0"
MET = "met"
UNMET = "unmet"
UNKNOWN = "unknown"

REASON_CODES = {
    MET: "ELIG_MET",
    UNMET: "ELIG_UNMET",
    UNKNOWN: "ELIG_INFO_MISSING",
}

STATUS_LABELS = {
    "hi": {
        "eligible": "शर्तें पूरी",
        "needs_info": "कुछ जानकारी बाकी",
        "not_eligible": "अभी पात्र नहीं",
        "met": "पूरी",
        "unmet": "पूरी नहीं",
        "unknown": "जानकारी बाकी",
    },
    "en": {
        "eligible": "All conditions met",
        "needs_info": "More information needed",
        "not_eligible": "Not eligible yet",
        "met": "Met",
        "unmet": "Not met",
        "unknown": "Unknown",
    },
}


def _children(worker: Worker) -> list[dict[str, Any]] | None:
    return worker.children if isinstance(worker.children, list) else None


def _fact(worker: Worker, key: str) -> Any:
    facts = worker.facts or {}
    return facts.get(key)


def _any_child_flag(
    children: list[dict[str, Any]] | None,
    predicate,
) -> bool | None:
    """True if any child matches, False if all known children fail, None if
    the answer genuinely depends on missing child information."""

    if children is None:
        return None
    if not children:
        return False
    unknown = False
    for child in children:
        result = predicate(child)
        if result is True:
            return True
        if result is None:
            unknown = True
    return None if unknown else False


def resolve_field(worker: Worker, field: str) -> Any:
    direct = {
        "name": worker.name,
        "age": worker.age,
        "gender": worker.gender,
        "district": worker.district,
        "up_resident": worker.up_resident,
        "is_construction_worker": worker.is_construction_worker,
        "registered_worker": worker.registered_worker,
        "registration_active": worker.registration_active,
        "membership_days": worker.membership_days,
        "days_worked_12m": worker.days_worked_12m,
        "labour_card_no": worker.labour_card_no,
    }
    if field in direct:
        return direct[field]

    if field == "registered_active":
        if worker.registered_worker is False or worker.registration_active is False:
            return False
        if worker.registered_worker is None or worker.registration_active is None:
            return None
        return True

    children = _children(worker)

    if field == "children_count":
        return len(children) if children is not None else None

    if field == "child_in_school":
        return _any_child_flag(
            children,
            lambda child: True
            if child.get("in_school") is True
            else (None if child.get("in_school") is None else False),
        )

    if field == "school_child_age_ok":
        def school_age(child: dict[str, Any]) -> bool | None:
            in_school = child.get("in_school")
            if in_school is False:
                return False
            if in_school is None:
                return None
            age = child.get("age")
            if age is None:
                if child.get("class_level") is not None:
                    return 6 <= int(child["class_level"]) + 5 <= 25
                return None
            return 6 <= int(age) <= 25

        return _any_child_flag(children, school_age)

    if field == "has_daughter_18_plus":
        def daughter_18(child: dict[str, Any]) -> bool | None:
            gender = child.get("gender")
            if gender is None:
                return None
            if gender != "female":
                return False
            age = child.get("age")
            if age is None:
                return None
            return int(age) >= 18

        return _any_child_flag(children, daughter_18)

    if field == "child_age_6_14":
        def age_6_14(child: dict[str, Any]) -> bool | None:
            age = child.get("age")
            if age is None:
                return None
            return 6 <= int(age) <= 14

        return _any_child_flag(children, age_6_14)

    if field == "mother_age":
        if _fact(worker, "mother_age") is not None:
            return _fact(worker, "mother_age")
        if worker.gender == "female":
            return worker.age
        if _fact(worker, "spouse_age") is not None:
            return _fact(worker, "spouse_age")
        return None

    facts_fields = {
        "medical_treatment",
        "ayushman_covered",
        "hospital_empanelled",
        "recent_childbirth",
        "institutional_delivery",
        "birth_order",
        "death_disability_event",
        "not_suicide",
        "daughter_married",
        "daughter_marriage_event",
        "work_accident",
        "membership_365",
    }
    if field in facts_fields or field in (worker.facts or {}):
        return _fact(worker, field)

    return None


def _compare(actual: Any, op: str, expected: Any) -> bool:
    if op == "eq":
        if isinstance(expected, bool):
            return bool(actual) is expected
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "gte":
        return float(actual) >= float(expected)
    if op == "lte":
        return float(actual) <= float(expected)
    if op == "gt":
        return float(actual) > float(expected)
    if op == "lt":
        return float(actual) < float(expected)
    if op == "between":
        low, high = expected
        return low <= float(actual) <= high
    if op == "in":
        return actual in expected
    if op == "not_in":
        return actual not in expected
    if op == "truthy":
        return bool(actual) is True
    raise ValueError(f"Unsupported operator: {op}")


def format_value(value: Any, fmt: str | None, language: str = "hi") -> str:
    if value is None:
        return "—"
    if isinstance(value, bool) or fmt == "bool":
        if language == "hi":
            return "हाँ" if value else "नहीं"
        return "Yes" if value else "No"
    if fmt == "days":
        try:
            number = int(value)
            if number >= 365 and number % 30 == 0:
                return f"{number} दिन" if language == "hi" else f"{number} days"
            return f"{number} दिन" if language == "hi" else f"{number} days"
        except (TypeError, ValueError):
            return str(value)
    if fmt == "age":
        return f"{value} वर्ष" if language == "hi" else f"{value} years"
    if fmt == "count":
        return f"{value}"
    return str(value)


def evaluate_criterion(worker: Worker, criterion: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    actual = resolve_field(worker, criterion["field"])
    if actual is None:
        status = UNKNOWN
    else:
        try:
            status = MET if _compare(actual, criterion.get("op", "eq"), criterion.get("value")) else UNMET
        except (TypeError, ValueError):
            status = UNKNOWN

    label = criterion.get("label_hi" if language == "hi" else "label_en", criterion["field"])
    if status == MET:
        detail = (
            f"{label}: पूरी — {format_value(actual, criterion.get('format'), language)}"
            if language == "hi"
            else f"{label}: met — {format_value(actual, criterion.get('format'), language)}"
        )
    elif status == UNMET:
        detail = (
            f"{label}: पूरी नहीं — आपका मान {format_value(actual, criterion.get('format'), language)}"
            if language == "hi"
            else f"{label}: not met — your value is {format_value(actual, criterion.get('format'), language)}"
        )
    else:
        detail = (
            f"{label}: जानकारी बाकी — इसे पूरा नहीं माना गया है"
            if language == "hi"
            else f"{label}: unknown — not treated as satisfied"
        )

    return {
        "id": criterion.get("id", criterion["field"]),
        "field": criterion["field"],
        "label_hi": criterion.get("label_hi", label),
        "label_en": criterion.get("label_en", label),
        "status": status,
        "reason_code": REASON_CODES[status],
        "required": criterion.get("required", True),
        "value": actual,
        "display_value": format_value(actual, criterion.get("format"), language),
        "detail_hi": detail if language == "hi" else None,
        "detail_en": detail if language == "en" else None,
        "unknown_hint_hi": criterion.get("unknown_hint_hi"),
        "unknown_hint_en": criterion.get("unknown_hint_en"),
    }


def evaluate_scheme(worker: Worker, scheme: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    criteria = [
        evaluate_criterion(worker, criterion, language)
        for criterion in scheme.get("eligibility", [])
    ]
    met = sum(1 for c in criteria if c["status"] == MET)
    unmet = sum(1 for c in criteria if c["status"] == UNMET)
    unknown = sum(1 for c in criteria if c["status"] == UNKNOWN)
    total = len(criteria)
    percent = round((met / total) * 100) if total else 0

    limiting_unmet = any(c["status"] == UNMET and c["required"] for c in criteria)
    if limiting_unmet:
        status = "not_eligible"
    elif unknown > 0:
        status = "needs_info"
    else:
        status = "eligible"

    next_question = next(
        (
            {
                "field": c["field"],
                "question_hi": c["unknown_hint_hi"],
                "question_en": c["unknown_hint_en"],
            }
            for c in criteria
            if c["status"] == UNKNOWN and c.get("unknown_hint_hi")
        ),
        None,
    )

    input_snapshot = {
        criterion["field"]: criterion["value"]
        for criterion in criteria
    }
    input_hash = hashlib.sha256(
        json.dumps(input_snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()

    return {
        "id": scheme["id"],
        "name_hi": scheme["name_hi"],
        "name_en": scheme["name_en"],
        "short_hi": scheme.get("short_hi", ""),
        "short_en": scheme.get("short_en", ""),
        "category": scheme.get("category"),
        "icon": scheme.get("icon"),
        "benefit_hi": scheme.get("benefit_hi"),
        "benefit_en": scheme.get("benefit_en"),
        "percent": percent,
        "met": met,
        "unmet": unmet,
        "unknown": unknown,
        "total": total,
        "status": status,
        "status_hi": STATUS_LABELS["hi"][status],
        "status_en": STATUS_LABELS["en"][status],
        "criteria": criteria,
        "reason_codes": [
            {
                "code": criterion["reason_code"],
                "field": criterion["field"],
                "criterion_id": criterion["id"],
            }
            for criterion in criteria
        ],
        "input_hash": input_hash,
        "engine_version": ENGINE_VERSION,
        "next_question": next_question,
        "required_documents": scheme.get("required_documents", []),
        "source_url": scheme.get("source_url"),
        "source_label": scheme.get("source_label"),
        "last_verified": scheme.get("last_verified"),
        "version": scheme.get("version", "1.0"),
    }


def evaluate_all(worker: Worker, language: str = "hi", scheme_store: SchemeStore = store) -> list[dict[str, Any]]:
    results = [
        evaluate_scheme(worker, scheme, language)
        for scheme in scheme_store.all()
    ]
    rank = {"eligible": 0, "needs_info": 1, "not_eligible": 2}
    priority = {
        scheme["id"]: int(scheme.get("priority", 99))
        for scheme in scheme_store.schemes.values()
    }
    return sorted(
        results,
        key=lambda item: (rank[item["status"]], -item["percent"], priority.get(item["id"], 99), item["name_hi"]),
    )


def recommend(worker: Worker, language: str = "hi", limit: int = 3) -> list[dict[str, Any]]:
    results = evaluate_all(worker, language)
    possible = [r for r in results if r["status"] != "not_eligible"]
    if len(possible) < limit:
        possible.extend(r for r in results if r["status"] == "not_eligible")
    return possible[:limit]
