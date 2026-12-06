"""Deterministic eligibility engine.

AI never decides eligibility. Rules are validated data interpreted by
``backend.services.rules``; unknown facts are never treated as satisfied.
Every decision carries stable reason codes, an input hash, the scheme version,
the engine version and a structured explanation that chat, web, WhatsApp and
staff views can share.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from backend.models import Worker
from backend.services import rules
from backend.services.schemes import SchemeStore, store

ENGINE_VERSION = "2.0.0"
EXPLANATION_VERSION = "1.0"
EXPLANATION_COPY_VERSION = "2026-12-06"

MET = rules.MET
UNMET = rules.UNMET
UNKNOWN = rules.UNKNOWN

DEFAULT_CONFIDENCE = {
    "self_reported": 0.65,
    "document": 0.85,
    "staff": 0.95,
    "government": 1.0,
    "derived": 0.6,
    "seed": 0.7,
    "system": 0.7,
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

REMEDIATION = {
    "hi": {
        "unknown": "यह जानकारी पूरी करें; अधूरी जानकारी को पूरा नहीं माना जाता।",
        "unmet": "यह शर्त अभी पूरी नहीं है। बदलाव के लिए संबंधित दस्तावेज़ या पंजीकरण देखें।",
        "met": "यह शर्त पूरी है।",
    },
    "en": {
        "unknown": "Provide this detail; unknown information is not treated as satisfied.",
        "unmet": "This condition is not met yet. Check the related document or registration.",
        "met": "This condition is met.",
    },
}


def _children(worker: Worker) -> list[dict[str, Any]] | None:
    return worker.children if isinstance(worker.children, list) else None


def _fact_meta(worker: Worker, field: str) -> dict[str, Any]:
    meta = getattr(worker, "fact_meta", None) or {}
    value = meta.get(field) if isinstance(meta, dict) else None
    return value if isinstance(value, dict) else {}


def _make_fact(value: Any, source: str, *, conflicts: Any = None) -> rules.Fact:
    confidence = DEFAULT_CONFIDENCE.get(source, 0.7)
    conflict_list = tuple(conflicts) if isinstance(conflicts, list) else ()
    return rules.Fact(
        value=value,
        source=source,
        confidence=confidence,
        conflicts=conflict_list,
    )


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


def resolve_fact(worker: Worker, field: str) -> rules.Fact:
    """Resolve a field plus its provenance for one decision."""

    meta = _fact_meta(worker, field)
    source = str(meta.get("source") or "self_reported")
    conflicts = meta.get("conflicts")

    if field == "registered_active":
        if worker.registered_worker is False or worker.registration_active is False:
            return _make_fact(False, source, conflicts=conflicts)
        if worker.registered_worker is None or worker.registration_active is None:
            return _make_fact(None, "derived")
        return _make_fact(True, "derived")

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
        value = direct[field]
        if isinstance(value, dict) and "value" in value:
            source = str(value.get("source") or source)
            conflicts = value.get("conflicts", conflicts)
            value = value["value"]
        return _make_fact(value, source, conflicts=conflicts)

    children = _children(worker)

    if field == "children_count":
        return _make_fact(len(children) if children is not None else None, "derived")

    if field == "child_in_school":
        value = _any_child_flag(
            children,
            lambda child: True
            if child.get("in_school") is True
            else (None if child.get("in_school") is None else False),
        )
        return _make_fact(value, "document" if value is True else "derived")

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

        value = _any_child_flag(children, school_age)
        return _make_fact(value, "document" if value is True else "derived")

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

        value = _any_child_flag(children, daughter_18)
        return _make_fact(value, "document" if value is True else "derived")

    if field == "child_age_6_14":
        def age_6_14(child: dict[str, Any]) -> bool | None:
            age = child.get("age")
            if age is None:
                return None
            return 6 <= int(age) <= 14

        value = _any_child_flag(children, age_6_14)
        return _make_fact(value, "document" if value is True else "derived")

    if field == "mother_age":
        fact_value = (worker.facts or {}).get("mother_age")
        if fact_value is not None:
            return _make_fact(fact_value, source, conflicts=conflicts)
        if worker.gender == "female":
            return _make_fact(worker.age, "derived")
        spouse = (worker.facts or {}).get("spouse_age")
        if spouse is not None:
            return _make_fact(spouse, source, conflicts=conflicts)
        return _make_fact(None, "derived")

    facts = worker.facts or {}
    if field in facts:
        value = facts[field]
        if isinstance(value, dict) and "value" in value:
            source = str(value.get("source") or source)
            conflicts = value.get("conflicts", conflicts)
            value = value["value"]
        return _make_fact(value, source, conflicts=conflicts)

    return _make_fact(None, "derived")


def resolve_field(worker: Worker, field: str) -> Any:
    return resolve_fact(worker, field).value


def format_value(value: Any, fmt: str | None, language: str = "hi") -> str:
    if value is None:
        return "—"
    if isinstance(value, (list, tuple)):
        return ", ".join(format_value(item, fmt, language) for item in value)
    if isinstance(value, bool) or fmt == "bool":
        if language == "hi":
            return "हाँ" if value else "नहीं"
        return "Yes" if value else "No"
    if fmt == "days":
        try:
            number = int(value)
            return f"{number} दिन" if language == "hi" else f"{number} days"
        except (TypeError, ValueError):
            return str(value)
    if fmt == "age":
        return f"{value} वर्ष" if language == "hi" else f"{value} years"
    if fmt == "count":
        return f"{value}"
    return str(value)


def _slug(value: str) -> str:
    return "".join(character if character.isalnum() else "_" for character in value).upper()


def _criterion_fields(rule: dict[str, Any]) -> list[str]:
    if isinstance(rule.get("field"), str):
        return [rule["field"]]
    if "membership" in rule and isinstance(rule["membership"], dict):
        field = rule["membership"].get("field")
        return [field] if isinstance(field, str) else []
    if "date_diff" in rule and isinstance(rule["date_diff"], dict):
        field = rule["date_diff"].get("field")
        return [field] if isinstance(field, str) else []
    if "exists" in rule and isinstance(rule["exists"], dict):
        field = rule["exists"].get("field")
        return [field] if isinstance(field, str) else []
    fields: list[str] = []
    for key in ("all", "any"):
        for item in rule.get(key, []):
            fields.extend(_criterion_fields(item))
    if "not" in rule:
        fields.extend(_criterion_fields(rule["not"]))
    return fields


def _fact_summary(worker: Worker, criterion: dict[str, Any]) -> dict[str, Any]:
    fields = _criterion_fields(criterion)
    if len(fields) == 1:
        return resolve_fact(worker, fields[0]).as_dict()
    return {
        "value": None,
        "source": "derived",
        "confidence": min(
            (resolve_fact(worker, field).confidence for field in fields),
            default=0.6,
        ),
        "conflicts": [
            conflict
            for field in fields
            for conflict in resolve_fact(worker, field).conflicts
        ],
    }


def _remediation(criterion: dict[str, Any], status: str, language: str) -> str | None:
    if status == MET:
        return None
    specific = criterion.get(f"remediation_{language}")
    if specific:
        return specific
    return REMEDIATION[language][status]


def _what_would_change(
    criterion: dict[str, Any],
    status: str,
    language: str,
) -> dict[str, Any] | None:
    if status == MET:
        return None
    field = _criterion_fields(criterion)
    expected = rules.rule_value(criterion)
    if language == "hi":
        copy = (
            f"यदि {criterion.get('label_hi', field[0] if field else 'यह जानकारी')} "
            f"की स्थिति बदलती है, तो नतीजा बदल सकता है।"
        )
    else:
        copy = (
            f"If the value for {criterion.get('label_en', field[0] if field else 'this fact')} "
            f"changes, the result may change."
        )
    return {
        "fields": field,
        "expected": expected,
        "op": criterion.get("op"),
        "copy_hi": copy if language == "hi" else None,
        "copy_en": copy if language == "en" else None,
    }


def evaluate_criterion(
    worker: Worker,
    criterion: dict[str, Any],
    language: str = "hi",
    *,
    fact_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    def resolver(field: str) -> rules.Fact:
        if fact_overrides and field in fact_overrides:
            return rules.Fact(value=fact_overrides[field], source="simulated", confidence=1.0)
        return resolve_fact(worker, field)

    label = criterion.get("label_hi" if language == "hi" else "label_en", criterion.get("field", criterion.get("id", "rule")))
    try:
        outcome = rules.evaluate_rule(
            criterion,
            resolver,
            node_id=str(criterion.get("id") or criterion.get("field") or "rule"),
        )
        status = outcome.status
        actual = outcome.value if not isinstance(outcome.value, list) else None
        reason_code = outcome.reason_code
        note = outcome.note
    except rules.RuleError:
        status = UNKNOWN
        actual = None
        reason_code = f"ELIG_{_slug(str(criterion.get('id') or 'rule'))}_INVALID"
        note = "invalid_rule"

    display = format_value(actual, criterion.get("format"), language)
    if status == MET:
        detail = (
            f"{label}: पूरी — {display}"
            if language == "hi"
            else f"{label}: met — {display}"
        )
    elif status == UNMET:
        detail = (
            f"{label}: पूरी नहीं — आपका मान {display}"
            if language == "hi"
            else f"{label}: not met — your value is {display}"
        )
    elif note == "contradictory_sources":
        detail = (
            f"{label}: स्रोतों में जानकारी टकरा रही है — इसे पूरा नहीं माना गया है"
            if language == "hi"
            else f"{label}: sources conflict — not treated as satisfied"
        )
    else:
        detail = (
            f"{label}: जानकारी बाकी — इसे पूरा नहीं माना गया है"
            if language == "hi"
            else f"{label}: unknown — not treated as satisfied"
        )

    fact = _fact_summary(worker, criterion)
    remediation_hi = _remediation(criterion, status, "hi")
    remediation_en = _remediation(criterion, status, "en")
    return {
        "id": criterion.get("id", criterion.get("field", "rule")),
        "field": criterion.get("field") or (_criterion_fields(criterion) or [None])[0],
        "label_hi": criterion.get("label_hi", label),
        "label_en": criterion.get("label_en", label),
        "status": status,
        "reason_code": reason_code,
        "reason_codes": [
            {
                "code": reason_code,
                "status": status,
                "criterion_id": criterion.get("id"),
            }
        ],
        "required": criterion.get("required", True),
        "value": actual,
        "display_value": display,
        "fact": fact,
        "rule": {
            "op": criterion.get("op"),
            "value": rules.rule_value(criterion),
        },
        "citation": {
            "source_url": criterion.get("source_url"),
            "source_label": criterion.get("source_label"),
            "last_verified": criterion.get("last_verified"),
        },
        "remediation_hi": remediation_hi,
        "remediation_en": remediation_en,
        "what_would_change": _what_would_change(criterion, status, language),
        "detail_hi": detail if language == "hi" else None,
        "detail_en": detail if language == "en" else None,
        "unknown_hint_hi": criterion.get("unknown_hint_hi"),
        "unknown_hint_en": criterion.get("unknown_hint_en"),
        "source": fact.get("source"),
        "confidence": fact.get("confidence"),
    }


def _summary(result: dict[str, Any], language: str) -> str:
    if language == "hi":
        if result["status"] == "eligible":
            return "सभी ज़रूरी शर्तें पूरी हैं। यह अंतिम स्वीकृति नहीं है; विभाग की जाँच के बाद पुष्टि होगी।"
        if result["status"] == "needs_info":
            return (
                f"{result['unknown']} शर्तों की जानकारी बाकी है। "
                "अधूरी जानकारी को पूरा नहीं माना गया है।"
            )
        return (
            f"{result['unmet']} शर्तें पूरी नहीं हैं। "
            "आप दूसरी योजनाएँ देख सकते हैं या बदलाव के लिए दस्तावेज़ देखें।"
        )
    if result["status"] == "eligible":
        return "All required conditions are met. This is not final approval; the department will verify."
    if result["status"] == "needs_info":
        return (
            f"{result['unknown']} conditions still need information. "
            "Unknown information is not treated as satisfied."
        )
    return (
        f"{result['unmet']} conditions are not met. "
        "You can explore other schemes or check the related documents."
    )


def evaluate_scheme(
    worker: Worker,
    scheme: dict[str, Any],
    language: str = "hi",
    *,
    fact_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    criteria = [
        evaluate_criterion(worker, criterion, language, fact_overrides=fact_overrides)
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
                "reason_code": c["reason_code"],
            }
            for c in criteria
            if c["status"] == UNKNOWN and c.get("unknown_hint_hi")
        ),
        None,
    )

    input_snapshot = {
        c["field"]: c["value"]
        for c in criteria
        if c["field"] is not None
    }
    input_hash = hashlib.sha256(
        json.dumps(input_snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()

    result = {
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
                "status": criterion["status"],
            }
            for criterion in criteria
            if criterion["status"] != MET
        ],
        "input_hash": input_hash,
        "engine_version": ENGINE_VERSION,
        "next_question": next_question,
        "required_documents": scheme.get("required_documents", []),
        "supporting_documents": scheme.get("supporting_documents", []),
        "source_url": scheme.get("source_url"),
        "source_label": scheme.get("source_label"),
        "last_verified": scheme.get("last_verified"),
        "version": scheme.get("version", "1.0"),
        "effective_from": scheme.get("effective_from"),
        "effective_to": scheme.get("effective_to"),
        "effective": rules.is_effective(scheme),
        "rule_citations": [
            {
                "criterion_id": criterion["id"],
                "source_url": criterion["citation"]["source_url"] or scheme.get("source_url"),
                "source_label": criterion["citation"]["source_label"] or scheme.get("source_label"),
                "last_verified": criterion["citation"]["last_verified"] or scheme.get("last_verified"),
            }
            for criterion in criteria
        ],
    }
    result["explanation"] = {
        "version": EXPLANATION_VERSION,
        "copy_version": EXPLANATION_COPY_VERSION,
        "scheme_id": scheme["id"],
        "scheme_version": result["version"],
        "engine_version": ENGINE_VERSION,
        "status": status,
        "summary_hi": _summary(result, "hi"),
        "summary_en": _summary(result, "en"),
        "reasons": [
            {
                "code": criterion["reason_code"],
                "criterion_id": criterion["id"],
                "field": criterion["field"],
                "status": criterion["status"],
                "fact": criterion["fact"],
                "rule": criterion["rule"],
                "citation": criterion["citation"],
                "remediation_hi": criterion["remediation_hi"],
                "remediation_en": criterion["remediation_en"],
                "what_would_change": criterion["what_would_change"],
            }
            for criterion in criteria
            if criterion["status"] != MET
        ],
        "what_would_change": [
            criterion["what_would_change"]
            for criterion in criteria
            if criterion["what_would_change"]
        ],
    }
    return result


def evaluate_all(
    worker: Worker,
    language: str = "hi",
    scheme_store: SchemeStore = store,
    *,
    include_inactive: bool = False,
    fact_overrides: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    results = [
        evaluate_scheme(worker, scheme, language, fact_overrides=fact_overrides)
        for scheme in scheme_store.all(include_inactive=include_inactive)
    ]
    rank = {"eligible": 0, "needs_info": 1, "not_eligible": 2}
    priority = {
        scheme["id"]: int(scheme.get("priority", 99))
        for scheme in scheme_store.schemes.values()
    }
    return sorted(
        results,
        key=lambda item: (
            rank[item["status"]],
            -item["percent"],
            priority.get(item["id"], 99),
            item["name_hi"],
        ),
    )


def recommend(worker: Worker, language: str = "hi", limit: int = 3) -> list[dict[str, Any]]:
    results = evaluate_all(worker, language)
    possible = [r for r in results if r["status"] != "not_eligible"]
    if len(possible) < limit:
        possible.extend(r for r in results if r["status"] == "not_eligible")
    return possible[:limit]


def _expected_for_question(criterion: dict[str, Any]) -> Any:
    expected = rules.rule_value(criterion)
    if isinstance(expected, list):
        return expected[0] if expected else None
    return expected


def plan_questions(
    worker: Worker,
    language: str = "hi",
    limit: int = 5,
    scheme_store: SchemeStore = store,
) -> dict[str, Any]:
    """Rank missing questions by how many decisions they could change."""

    schemes = scheme_store.all(include_inactive=True)
    results = [evaluate_scheme(worker, scheme, language) for scheme in schemes]
    questions: dict[str, dict[str, Any]] = {}
    for scheme, result in zip(schemes, results):
        for criterion, evaluated in zip(scheme.get("eligibility", []), result["criteria"]):
            if evaluated["status"] != UNKNOWN:
                continue
            field = evaluated["field"]
            if not field:
                continue
            entry = questions.setdefault(
                field,
                {
                    "field": field,
                    "question_hi": criterion.get("unknown_hint_hi"),
                    "question_en": criterion.get("unknown_hint_en"),
                    "reason_code": evaluated["reason_code"],
                    "affected_schemes": [],
                    "current_confidence": evaluated.get("confidence"),
                    "source": evaluated.get("source"),
                },
            )
            if scheme["id"] not in entry["affected_schemes"]:
                entry["affected_schemes"].append(scheme["id"])
            if criterion.get("unknown_hint_hi") and not entry["question_hi"]:
                entry["question_hi"] = criterion["unknown_hint_hi"]
            if criterion.get("unknown_hint_en") and not entry["question_en"]:
                entry["question_en"] = criterion["unknown_hint_en"]

    for field, entry in questions.items():
        expected = None
        for scheme in schemes:
            for criterion in scheme.get("eligibility", []):
                if field in _criterion_fields(criterion):
                    expected = _expected_for_question(criterion)
                    break
            if expected is not None:
                break
        potential = 0
        if expected is not None:
            for scheme, result in zip(schemes, results):
                if result["status"] == "eligible":
                    continue
                hypothetical = evaluate_scheme(
                    worker,
                    scheme,
                    language,
                    fact_overrides={field: expected},
                )
                if hypothetical["status"] == "eligible":
                    potential += 1
        confidence = entry.get("current_confidence")
        gap = 1.0 - float(confidence) if isinstance(confidence, (int, float)) else 0.5
        entry["expected"] = expected
        entry["could_make_eligible"] = potential
        entry["gain"] = len(entry["affected_schemes"]) * 2 + potential * 5 + round(gap, 2)

    ranked = sorted(
        questions.values(),
        key=lambda item: (-item["gain"], item["field"]),
    )[:limit]
    for index, item in enumerate(ranked, start=1):
        item["rank"] = index
        item["why_hi"] = (
            f"यह जानकारी {len(item['affected_schemes'])} योजनाओं के नतीजे को प्रभावित कर सकती है।"
        )
        item["why_en"] = (
            f"This detail can affect {len(item['affected_schemes'])} scheme decisions."
        )

    top = results[:3]
    stable = all(item["status"] == "eligible" for item in top) if top else False
    return {
        "questions": ranked,
        "stable_top_three": stable,
        "top_three": [item["id"] for item in top],
        "policy_version": f"{ENGINE_VERSION}:info-gain-1",
        "stop_reason": (
            "top_three_eligible"
            if stable
            else "no_high_gain_question"
            if not ranked
            else "more_information_can_change_result"
        ),
    }


def today() -> date:
    return date.today()
