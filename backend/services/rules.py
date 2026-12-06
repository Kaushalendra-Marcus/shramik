"""Typed, data-only rule DSL for eligibility.

Rules are JSON-shaped data, validated and interpreted by this module. Nothing is
passed to ``eval``, ``exec`` or a dynamic import. Three-state logic is explicit:
an unknown fact is never coerced to true.

Supported nodes
---------------
``{"field": "age", "op": "gte", "value": 18}``
    Comparison. ``op`` is one of eq, neq, gt, gte, lt, lte, between, in,
    not_in, truthy, falsy, contains, starts_with.
``{"all": [...]}`` / ``{"any": [...]}`` / ``{"not": {...}}``
    Boolean composition with unknown propagation.
``{"exists": {"field": "labour_card_no"}}``
    Fact existence.
``{"date_diff": {"field": "registered_on", "unit": "days", "op": "gte", "value": 365}}``
    Date arithmetic from a stored ISO date.
``{"membership": {"field": "district", "values": ["Lucknow"]}}``
    Membership alias.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

MET = "met"
UNMET = "unmet"
UNKNOWN = "unknown"

STATUSES = (MET, UNMET, UNKNOWN)
OPS = {
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "between",
    "in",
    "not_in",
    "truthy",
    "falsy",
    "contains",
    "starts_with",
}
DATE_OPS = {"before", "after", "on_or_before", "on_or_after"}
DATE_UNITS = {"days", "weeks", "months", "years"}
FIELD = re.compile(r"^[a-z][a-z0-9_]{1,60}$")
MAX_DEPTH = 12


class RuleError(ValueError):
    """A rule is malformed, unsafe or internally contradictory."""


@dataclass(frozen=True)
class Fact:
    value: Any
    source: str = "self_reported"
    confidence: float = 0.7
    conflicts: tuple[dict[str, Any], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "source": self.source,
            "confidence": round(self.confidence, 2),
            "conflicts": list(self.conflicts),
        }


@dataclass(frozen=True)
class Outcome:
    status: str
    value: Any = None
    op: str | None = None
    expected: Any = None
    reason_code: str = "ELIG_UNKNOWN"
    children: tuple["Outcome", ...] = field(default_factory=tuple)
    note: str | None = None

    @property
    def met(self) -> bool:
        return self.status == MET


Resolver = Callable[[str], Fact]


def _status_code(prefix: str, status: str) -> str:
    return f"ELIG_{prefix.upper()}_{status.upper()}"


def _to_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _compare(actual: Any, op: str, expected: Any) -> bool | None:
    """Return True/False, or None when the comparison is not meaningful."""

    if op in {"eq", "neq"}:
        if isinstance(expected, bool):
            matched = bool(actual) is expected
        elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
            number = _number(actual)
            if number is None:
                return None
            matched = number == float(expected)
        else:
            matched = actual == expected
        return matched if op == "eq" else not matched

    if op in {"gt", "gte", "lt", "lte", "between"}:
        number = _number(actual)
        if number is None:
            return None
        if op == "between":
            if not isinstance(expected, (list, tuple)) or len(expected) != 2:
                return None
            low, high = _number(expected[0]), _number(expected[1])
            if low is None or high is None:
                return None
            return low <= number <= high
        bound = _number(expected)
        if bound is None:
            return None
        return {
            "gt": number > bound,
            "gte": number >= bound,
            "lt": number < bound,
            "lte": number <= bound,
        }[op]

    if op in {"in", "not_in"}:
        if not isinstance(expected, (list, tuple, set)):
            return None
        matched = actual in expected
        return matched if op == "in" else not matched

    if op == "truthy":
        return bool(actual) is True
    if op == "falsy":
        return bool(actual) is False
    if op == "contains":
        if actual is None:
            return None
        return str(expected).lower() in str(actual).lower()
    if op == "starts_with":
        if actual is None:
            return None
        return str(actual).lower().startswith(str(expected).lower())
    return None


def evaluate_comparison(
    node_id: str,
    fact: Fact,
    op: str,
    expected: Any,
) -> Outcome:
    code = _status_code(node_id, "unknown")
    if fact.conflicts:
        return Outcome(
            status=UNKNOWN,
            value=fact.value,
            op=op,
            expected=expected,
            reason_code=code,
            note="contradictory_sources",
        )
    if fact.value is None:
        return Outcome(
            status=UNKNOWN,
            value=None,
            op=op,
            expected=expected,
            reason_code=code,
        )
    matched = _compare(fact.value, op, expected)
    if matched is None:
        return Outcome(
            status=UNKNOWN,
            value=fact.value,
            op=op,
            expected=expected,
            reason_code=code,
            note="uncomparable_value",
        )
    status = MET if matched else UNMET
    return Outcome(
        status=status,
        value=fact.value,
        op=op,
        expected=expected,
        reason_code=_status_code(node_id, status),
    )


def _and(children: list[Outcome], node_id: str) -> Outcome:
    if any(child.status == UNMET for child in children):
        status = UNMET
    elif any(child.status == UNKNOWN for child in children):
        status = UNKNOWN
    else:
        status = MET
    return Outcome(
        status=status,
        value=[child.value for child in children],
        op="all",
        expected=None,
        reason_code=_status_code(node_id, status),
        children=tuple(children),
    )


def _or(children: list[Outcome], node_id: str) -> Outcome:
    if any(child.status == MET for child in children):
        status = MET
    elif any(child.status == UNKNOWN for child in children):
        status = UNKNOWN
    else:
        status = UNMET
    return Outcome(
        status=status,
        value=[child.value for child in children],
        op="any",
        expected=None,
        reason_code=_status_code(node_id, status),
        children=tuple(children),
    )


def evaluate_rule(
    rule: dict[str, Any],
    resolve: Resolver,
    *,
    node_id: str = "rule",
    _depth: int = 0,
) -> Outcome:
    """Evaluate a compiled-by-validation rule tree."""

    if _depth > MAX_DEPTH:
        raise RuleError("rule nesting is too deep")
    if not isinstance(rule, dict):
        raise RuleError("rule must be an object")

    if "all" in rule or "any" in rule:
        key = "all" if "all" in rule else "any"
        items = rule[key]
        if not isinstance(items, list) or not items:
            raise RuleError(f"{key} requires a non-empty list")
        children = [
            evaluate_rule(item, resolve, node_id=node_id, _depth=_depth + 1)
            for item in items
        ]
        return _and(children, node_id) if key == "all" else _or(children, node_id)

    if "not" in rule:
        child = evaluate_rule(rule["not"], resolve, node_id=node_id, _depth=_depth + 1)
        if child.status == UNKNOWN:
            status = UNKNOWN
        else:
            status = UNMET if child.status == MET else MET
        return Outcome(
            status=status,
            value=child.value,
            op="not",
            expected=None,
            reason_code=_status_code(node_id, status),
            children=(child,),
        )

    if "exists" in rule:
        field = rule["exists"].get("field") if isinstance(rule["exists"], dict) else None
        _require_field(field)
        fact = resolve(field)
        status = UNKNOWN if fact.conflicts else (MET if fact.value is not None else UNMET)
        return Outcome(
            status=status,
            value=fact.value,
            op="exists",
            expected=True,
            reason_code=_status_code(node_id, status),
        )

    if "date_diff" in rule:
        spec = rule["date_diff"]
        if not isinstance(spec, dict):
            raise RuleError("date_diff must be an object")
        field = spec.get("field")
        _require_field(field)
        unit = spec.get("unit", "days")
        if unit not in DATE_UNITS:
            raise RuleError(f"unsupported date unit: {unit}")
        op = spec.get("op", "gte")
        if op not in OPS:
            raise RuleError(f"unsupported date comparison: {op}")
        fact = resolve(field)
        started = _to_date(fact.value)
        if fact.conflicts or started is None:
            return Outcome(
                status=UNKNOWN,
                value=fact.value,
                op=op,
                expected=spec.get("value"),
                reason_code=_status_code(node_id, UNKNOWN),
                note="invalid_or_conflicting_date",
            )
        days = (date.today() - started).days
        divisor = {"days": 1, "weeks": 7, "months": 30, "years": 365}[unit]
        amount = days / divisor
        matched = _compare(amount, op, spec.get("value"))
        if matched is None:
            return Outcome(
                status=UNKNOWN,
                value=amount,
                op=op,
                expected=spec.get("value"),
                reason_code=_status_code(node_id, UNKNOWN),
            )
        status = MET if matched else UNMET
        return Outcome(
            status=status,
            value=round(amount, 2),
            op=op,
            expected=spec.get("value"),
            reason_code=_status_code(node_id, status),
        )

    if "membership" in rule:
        spec = rule["membership"]
        if not isinstance(spec, dict):
            raise RuleError("membership must be an object")
        field = spec.get("field")
        _require_field(field)
        values = spec.get("values")
        if not isinstance(values, list) or not values:
            raise RuleError("membership.values must be a non-empty list")
        return evaluate_comparison(node_id, resolve(field), "in", values)

    field = rule.get("field")
    _require_field(field)
    op = rule.get("op", "eq")
    if op not in OPS:
        raise RuleError(f"unsupported operator: {op}")
    return evaluate_comparison(node_id, resolve(field), op, rule.get("value"))


def _require_field(field: Any) -> None:
    if not isinstance(field, str) or not FIELD.match(field):
        raise RuleError(f"invalid field name: {field!r}")


def validate_rule(rule: Any, *, path: str = "rule", _depth: int = 0) -> None:
    """Validate a rule tree without executing it."""

    if _depth > MAX_DEPTH:
        raise RuleError(f"{path}: nesting is too deep")
    if not isinstance(rule, dict):
        raise RuleError(f"{path}: rule must be an object")
    allowed = {
        "all",
        "any",
        "not",
        "exists",
        "date_diff",
        "membership",
        "field",
        "op",
        "value",
        "id",
        "label_hi",
        "label_en",
        "required",
        "format",
        "unknown_hint_hi",
        "unknown_hint_en",
        "remediation_hi",
        "remediation_en",
        "source_url",
        "source_label",
        "last_verified",
    }
    unknown = sorted(set(rule) - allowed)
    if unknown:
        raise RuleError(f"{path}: unknown keys {unknown}")

    composed = [key for key in ("all", "any", "not", "exists", "date_diff", "membership") if key in rule]
    if composed and ("field" in rule or "op" in rule):
        raise RuleError(f"{path}: cannot mix a composed node with field/op")
    if len(composed) > 1:
        raise RuleError(f"{path}: only one composed node is allowed")

    if "all" in rule or "any" in rule:
        key = "all" if "all" in rule else "any"
        items = rule[key]
        if not isinstance(items, list) or not items:
            raise RuleError(f"{path}.{key}: expected a non-empty list")
        for index, item in enumerate(items):
            validate_rule(item, path=f"{path}.{key}[{index}]", _depth=_depth + 1)
        return

    if "not" in rule:
        validate_rule(rule["not"], path=f"{path}.not", _depth=_depth + 1)
        return

    if "exists" in rule:
        spec = rule["exists"]
        if not isinstance(spec, dict):
            raise RuleError(f"{path}.exists: expected an object")
        _require_field(spec.get("field"))
        return

    if "date_diff" in rule:
        spec = rule["date_diff"]
        if not isinstance(spec, dict):
            raise RuleError(f"{path}.date_diff: expected an object")
        _require_field(spec.get("field"))
        if spec.get("unit", "days") not in DATE_UNITS:
            raise RuleError(f"{path}.date_diff: unsupported unit")
        if spec.get("op", "gte") not in OPS:
            raise RuleError(f"{path}.date_diff: unsupported comparison")
        if not isinstance(spec.get("value"), (int, float)):
            raise RuleError(f"{path}.date_diff: value must be numeric")
        return

    if "membership" in rule:
        spec = rule["membership"]
        if not isinstance(spec, dict):
            raise RuleError(f"{path}.membership: expected an object")
        _require_field(spec.get("field"))
        if not isinstance(spec.get("values"), list) or not spec["values"]:
            raise RuleError(f"{path}.membership: values must be a non-empty list")
        return

    _require_field(rule.get("field"))
    op = rule.get("op", "eq")
    if op not in OPS:
        raise RuleError(f"{path}: unsupported operator {op!r}")
    expected = rule.get("value")
    if op in {"eq", "neq"} and isinstance(expected, float):
        raise RuleError(f"{path}: floating-point equality is not allowed")
    if op in {"in", "not_in"} and not isinstance(expected, (list, tuple)):
        raise RuleError(f"{path}: {op} requires a list value")
    if op == "between" and (not isinstance(expected, (list, tuple)) or len(expected) != 2):
        raise RuleError(f"{path}: between requires two bounds")
    if op in {"gt", "gte", "lt", "lte"} and not isinstance(expected, (int, float)):
        raise RuleError(f"{path}: {op} requires a numeric bound")


def _flat_constraints(rule: dict[str, Any]) -> list[tuple[str, str, Any]]:
    if "field" in rule:
        return [(rule["field"], rule.get("op", "eq"), rule.get("value"))]
    if "not" in rule:
        return []
    for key in ("all", "any"):
        if key in rule:
            constraints: list[tuple[str, str, Any]] = []
            for item in rule[key]:
                constraints.extend(_flat_constraints(item))
            return constraints
    return []


def detect_conflicts(criteria: list[dict[str, Any]]) -> list[str]:
    """Return human-readable contradictions inside one rule set."""

    problems: list[str] = []
    seen_ids: set[str] = set()
    by_field: dict[str, list[tuple[str, str, Any]]] = {}
    for criterion in criteria:
        criterion_id = criterion.get("id")
        if criterion_id:
            if criterion_id in seen_ids:
                problems.append(f"duplicate criterion id: {criterion_id}")
            seen_ids.add(criterion_id)
        for field, op, value in _flat_constraints(criterion):
            by_field.setdefault(field, []).append((op, value, criterion_id or field))

    for field, constraints in by_field.items():
        equal_values = {json.dumps(value, sort_keys=True) for op, value, _ in constraints if op == "eq"}
        if len(equal_values) > 1:
            problems.append(f"{field}: conflicting equality values")
        lower = [
            (op, float(value))
            for op, value, _ in constraints
            if op in {"gt", "gte"} and isinstance(value, (int, float))
        ]
        upper = [
            (op, float(value))
            for op, value, _ in constraints
            if op in {"lt", "lte"} and isinstance(value, (int, float))
        ]
        for lower_op, low in lower:
            for upper_op, high in upper:
                if low > high or (low == high and ("gt" in {lower_op, upper_op})):
                    problems.append(f"{field}: lower bound {low} exceeds upper bound {high}")
        membership = [
            set(value)
            for op, value, _ in constraints
            if op == "in" and isinstance(value, (list, tuple))
        ]
        for left in range(len(membership)):
            for right in range(left + 1, len(membership)):
                if not (membership[left] & membership[right]):
                    problems.append(f"{field}: disjoint membership sets can never match")
    return problems


def validate_criteria(criteria: list[dict[str, Any]], *, scheme_id: str) -> None:
    if not isinstance(criteria, list) or not criteria:
        raise RuleError(f"{scheme_id}: eligibility must be a non-empty list")
    for index, criterion in enumerate(criteria):
        if not isinstance(criterion, dict):
            raise RuleError(f"{scheme_id}.eligibility[{index}]: expected an object")
        validate_rule(criterion, path=f"{scheme_id}.eligibility[{index}]")
        if not criterion.get("id"):
            raise RuleError(f"{scheme_id}.eligibility[{index}]: id is required")
    conflicts = detect_conflicts(criteria)
    if conflicts:
        raise RuleError(f"{scheme_id}: conflicting rules: {'; '.join(conflicts)}")


def validate_effective_dates(scheme: dict[str, Any]) -> None:
    start = scheme.get("effective_from")
    end = scheme.get("effective_to")
    for name, value in (("effective_from", start), ("effective_to", end)):
        if value is not None and _to_date(value) is None:
            raise RuleError(f"{scheme.get('id')}: {name} must be an ISO date")
    if start and end and _to_date(start) > _to_date(end):
        raise RuleError(f"{scheme.get('id')}: effective_from is after effective_to")


def is_effective(scheme: dict[str, Any], on: date | None = None) -> bool:
    on = on or date.today()
    start = _to_date(scheme.get("effective_from"))
    end = _to_date(scheme.get("effective_to"))
    if start and on < start:
        return False
    if end and on > end:
        return False
    return True


def rule_value(rule: dict[str, Any]) -> Any:
    """Return the expected value of a flat rule for explanation copy."""

    if "field" in rule:
        return rule.get("value")
    if "membership" in rule:
        return rule["membership"].get("values")
    if "date_diff" in rule:
        return rule["date_diff"].get("value")
    return None
