"""Integration registry, capability gates, preflight and submission service.

The registry in ``integrations/registry.json`` is the source of truth for which
external calls exist, who owns them, whether access is approved and what the
fallback is. Nothing here may advertise a live integration unless the registry
says ``live``, the adapter is allowlisted in ``INTEGRATION_ENABLED`` and the
contract test is present and recent.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import (
    BASE_DIR,
    INTEGRATION_CONTRACT_MAX_AGE_DAYS,
    INTEGRATION_ENABLED,
    INTEGRATION_MAX_RETRIES,
    INTEGRATION_RETRY_BACKOFF_SECONDS,
    INTEGRATION_SANDBOX,
    INTEGRATION_SCOPES,
    INTEGRATIONS_DIR,
)
from backend.models import ApplicationPack, ApplicationSubmission, Worker, utcnow
from backend.services import adapters, audit, consent
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services.adapters import AdapterError, AdapterResult, GovernmentAdapter
from backend.services.schemes import SchemeStore, store

logger = logging.getLogger(__name__)

REGISTRY_PATH = INTEGRATIONS_DIR / "registry.json"
TRACKER_PATH = INTEGRATIONS_DIR / "government_access.json"

STATUS_VALUES = {
    "proposed",
    "access_requested",
    "sandbox",
    "contract_tested",
    "approved",
    "live",
    "degraded",
    "retired",
}
DATA_CLASSES = {"public", "internal", "confidential", "restricted"}
TRACKER_REQUEST_STATUSES = {
    "not_started",
    "pack_preparing",
    "submitted",
    "in_review",
    "sandbox_granted",
    "approved",
    "live",
    "declined",
    "deferred",
}
APPLICATION_PROVIDERS = ("upbocw", "uplmis", "edistrict")
GOVERNMENT_PROVIDERS = {
    "uidai_aadhaar",
    "digilocker",
    "eshram",
    "uplmis",
    "upbocw",
    "edistrict",
    "bhulekh",
    "pan_verification",
    "bank_ifsc",
    "pmjay_abha",
    "pension",
    "insurance",
    "nsp_scholarship",
    "pmay",
    "pmmvy",
    "udid",
    "kanya_vivah",
    "death_disability",
    "lgd_pincode_udise",
    "data_gov_in",
    "cpgrams",
    "shram_suvidha",
}
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
PHONE = re.compile(r"[^0-9]")
_METRICS_LOCK = threading.Lock()
_METRICS: dict[str, Any] = {
    "calls": 0,
    "failures": 0,
    "timeouts": 0,
    "by_provider": Counter(),
    "by_operation": Counter(),
    "latencies_ms": [],
    "last_call_at": None,
}
_REGISTRY_CACHE: tuple[float, dict[str, Any]] | None = None
_TRACKER_CACHE: tuple[float, dict[str, Any]] | None = None


class RegistryError(ValueError):
    """The checked-in registry or tracker is invalid."""


def sandbox_enabled() -> bool:
    """Read at request time so tests and operators can toggle training mode."""

    return os.getenv("INTEGRATION_SANDBOX", str(INTEGRATION_SANDBOX)).lower() in {
        "1",
        "true",
        "yes",
    }


def enabled_allowlist() -> set[str]:
    raw = os.getenv("INTEGRATION_ENABLED")
    if raw is None:
        return INTEGRATION_ENABLED
    return {item.strip() for item in raw.split(",") if item.strip()}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_date(value: Any) -> date | None:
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


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RegistryError(f"missing registry file: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RegistryError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RegistryError(f"{path.name} must contain a JSON object")
    return payload


def load_registry(*, refresh: bool = False) -> dict[str, Any]:
    global _REGISTRY_CACHE
    mtime = REGISTRY_PATH.stat().st_mtime if REGISTRY_PATH.exists() else 0.0
    if not refresh and _REGISTRY_CACHE and _REGISTRY_CACHE[0] == mtime:
        return _REGISTRY_CACHE[1]
    payload = _read_json(REGISTRY_PATH)
    problems = validate_registry(payload)
    if problems:
        raise RegistryError("; ".join(problems))
    _REGISTRY_CACHE = (mtime, payload)
    return payload


def load_tracker(*, refresh: bool = False) -> dict[str, Any]:
    global _TRACKER_CACHE
    mtime = TRACKER_PATH.stat().st_mtime if TRACKER_PATH.exists() else 0.0
    if not refresh and _TRACKER_CACHE and _TRACKER_CACHE[0] == mtime:
        return _TRACKER_CACHE[1]
    payload = _read_json(TRACKER_PATH)
    problems = validate_tracker(payload, load_registry())
    if problems:
        raise RegistryError("; ".join(problems))
    _TRACKER_CACHE = (mtime, payload)
    return payload


def provider_index(payload: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    payload = payload or load_registry()
    return {item["id"]: item for item in payload.get("providers", [])}


def entry(provider_id: str) -> dict[str, Any] | None:
    return provider_index().get(provider_id)


def validate_registry(
    payload: dict[str, Any],
    *,
    base_dir: Path = BASE_DIR,
    today: date | None = None,
) -> list[str]:
    problems: list[str] = []
    today = today or date.today()
    if payload.get("schema_version") is None:
        problems.append("schema_version is required")
    values = set(payload.get("status_values") or [])
    if not STATUS_VALUES.issubset(values):
        problems.append("status_values must include every supported status")
    providers = payload.get("providers")
    if not isinstance(providers, list) or not providers:
        return problems + ["providers must be a non-empty list"]

    seen: set[str] = set()
    for index, provider in enumerate(providers):
        label = f"providers[{index}]"
        if not isinstance(provider, dict):
            problems.append(f"{label}: expected an object")
            continue
        provider_id = provider.get("id")
        if not isinstance(provider_id, str) or not provider_id:
            problems.append(f"{label}: id is required")
            continue
        label = provider_id
        if provider_id in seen:
            problems.append(f"{label}: duplicate id")
        seen.add(provider_id)
        for field in (
            "name",
            "provider",
            "purpose",
            "owner",
            "ticket",
            "environment",
            "auth",
            "data_classification",
            "rate_limit",
            "timeout_seconds",
            "sandbox",
            "status",
            "production_status",
            "fallback",
            "go_live",
        ):
            if provider.get(field) in (None, ""):
                problems.append(f"{label}: {field} is required")
        if provider.get("data_classification") not in DATA_CLASSES:
            problems.append(f"{label}: data_classification is invalid")
        if provider.get("status") not in STATUS_VALUES:
            problems.append(f"{label}: status is invalid")
        if not isinstance(provider.get("go_live"), list) or not provider.get("go_live"):
            problems.append(f"{label}: go_live checklist is required")
        timeout = provider.get("timeout_seconds")
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= 120:
            problems.append(f"{label}: timeout_seconds must be between 0 and 120")
        secret_ref = provider.get("secret_ref")
        if secret_ref is not None and (
            not isinstance(secret_ref, str) or not secret_ref.startswith("env:")
        ):
            problems.append(f"{label}: secret_ref must be an env: reference, never a secret")

        contract = provider.get("contract_test")
        status = provider.get("status")
        if contract and contract != "not implemented":
            path = base_dir / contract
            if not path.is_file():
                problems.append(f"{label}: contract_test does not exist: {contract}")
            if status in {"live", "approved", "degraded"} and not provider.get("last_run"):
                problems.append(f"{label}: last_run is required for {status}")
        elif status in {"live", "approved", "degraded", "contract_tested"}:
            problems.append(f"{label}: {status} requires a contract test")
        if status == "live":
            last_run = _parse_date(provider.get("last_run"))
            if last_run is None:
                problems.append(f"{label}: live provider needs a dated last_run")
            elif today - last_run > timedelta(days=INTEGRATION_CONTRACT_MAX_AGE_DAYS):
                problems.append(
                    f"{label}: contract test is older than {INTEGRATION_CONTRACT_MAX_AGE_DAYS} days"
                )
            if not provider.get("owner") or not provider.get("fallback"):
                problems.append(f"{label}: live provider needs an owner and a fallback")
    return problems


def validate_tracker(
    payload: dict[str, Any],
    registry: dict[str, Any],
    *,
    today: date | None = None,
) -> list[str]:
    problems: list[str] = []
    today = today or date.today()
    rows = payload.get("providers")
    if not isinstance(rows, list) or not rows:
        return ["tracker providers must be a non-empty list"]
    registry_ids = {
        item.get("id") for item in registry.get("providers", []) if isinstance(item, dict)
    }
    seen: set[str] = set()
    for index, row in enumerate(rows):
        label = f"tracker[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{label}: expected an object")
            continue
        provider_id = row.get("provider_id")
        if not provider_id:
            problems.append(f"{label}: provider_id is required")
            continue
        label = provider_id
        if provider_id in seen:
            problems.append(f"{label}: duplicate tracker row")
        seen.add(provider_id)
        if provider_id in GOVERNMENT_PROVIDERS and provider_id not in registry_ids:
            problems.append(f"{label}: tracker row has no registry entry")
        for field in (
            "department",
            "scheme",
            "legal_basis",
            "agreement_type",
            "access_path",
            "business_owner",
            "technical_owner",
            "request_status",
            "sandbox_status",
            "production_status",
            "next_action",
            "next_action_due",
            "fallback",
            "documents",
            "decision_log",
        ):
            if row.get(field) in (None, "", []):
                problems.append(f"{label}: {field} is required")
        if row.get("request_status") not in TRACKER_REQUEST_STATUSES:
            problems.append(f"{label}: request_status is invalid")
        due = _parse_date(row.get("next_action_due"))
        if row.get("request_status") not in {"live", "approved", "declined"}:
            if due is None:
                problems.append(f"{label}: next_action_due must be an ISO date while blocked")
        if not isinstance(row.get("documents"), list):
            problems.append(f"{label}: documents must be a list")
        if not isinstance(row.get("decision_log"), list):
            problems.append(f"{label}: decision_log must be a list")
    missing = sorted(GOVERNMENT_PROVIDERS - seen)
    for provider_id in missing:
        if provider_id in registry_ids:
            problems.append(f"{provider_id}: missing government access tracker row")
    return problems


def contract_health(provider: dict[str, Any]) -> dict[str, Any]:
    contract = provider.get("contract_test")
    exists = bool(contract and contract != "not implemented" and (BASE_DIR / contract).is_file())
    last_run = _parse_date(provider.get("last_run"))
    age_days = (date.today() - last_run).days if last_run else None
    stale = bool(age_days is not None and age_days > INTEGRATION_CONTRACT_MAX_AGE_DAYS)
    return {
        "contract_test": contract,
        "exists": exists,
        "last_run": provider.get("last_run"),
        "age_days": age_days,
        "stale": stale,
        "ok": exists and not stale,
    }


def _scope_allows(provider_id: str, district: str | None, scheme_id: str | None) -> bool:
    scope = INTEGRATION_SCOPES.get(provider_id)
    if not scope:
        return True
    districts = scope.get("districts") or []
    schemes = scope.get("schemes") or []
    if districts and district not in districts:
        return False
    if schemes and scheme_id not in schemes:
        return False
    return True


def provider_enabled(
    provider_id: str,
    *,
    district: str | None = None,
    scheme_id: str | None = None,
    sandbox: bool = False,
) -> bool:
    provider = entry(provider_id)
    if provider is None:
        return False
    if not _scope_allows(provider_id, district, scheme_id):
        return False
    adapter = adapters.get_adapter(provider_id)
    if sandbox:
        return bool(sandbox_enabled() and adapter is not None)
    if provider.get("status") != "live":
        return False
    if provider_id not in enabled_allowlist():
        return False
    return adapter is not None and contract_health(provider)["ok"]


def provider_mode(provider_id: str, *, sandbox: bool = False) -> str:
    provider = entry(provider_id)
    if provider is None:
        return "missing"
    if provider_enabled(provider_id, sandbox=sandbox):
        return "sandbox" if sandbox else "live"
    if adapters.get_adapter(provider_id) is not None:
        return "sandbox_available" if sandbox_enabled() else "guidance"
    return "guidance"


def provider_capability(
    provider_id: str,
    *,
    district: str | None = None,
    scheme_id: str | None = None,
    sandbox: bool = False,
) -> dict[str, Any]:
    provider = entry(provider_id)
    if provider is None:
        raise KeyError(provider_id)
    enabled = provider_enabled(
        provider_id,
        district=district,
        scheme_id=scheme_id,
        sandbox=sandbox,
    )
    health = contract_health(provider)
    mode = "live" if enabled and not sandbox else "sandbox" if enabled else "guidance"
    if mode == "live":
        reason_hi = "सरकारी पोर्टल से सत्यापित कनेक्शन उपलब्ध है।"
        reason_en = "A verified government connection is available."
    elif mode == "sandbox":
        reason_hi = "यह केवल स्टाफ प्रशिक्षण का सैंडबॉक्स है; सरकारी जमा नहीं है।"
        reason_en = "Staff-training sandbox only; this is not a government submission."
    else:
        reason_hi = "सरकारी API/अनुमति अभी उपलब्ध नहीं है; मैनुअल रास्ता उपलब्ध है।"
        reason_en = "Government API access is not approved yet; the manual path is available."
    return {
        "provider_id": provider_id,
        "name": provider.get("name"),
        "ticket": provider.get("ticket"),
        "status": provider.get("status"),
        "production_status": provider.get("production_status"),
        "mode": mode,
        "available": enabled,
        "sandbox": mode == "sandbox",
        "operations": list(adapters.adapter_operations(provider_id)),
        "data_classification": provider.get("data_classification"),
        "reason_hi": reason_hi,
        "reason_en": reason_en,
        "fallback_hi": provider.get("fallback"),
        "fallback_en": provider.get("fallback"),
        "last_verified": provider.get("last_run"),
        "contract_ok": health["ok"],
        "contract_test": provider.get("contract_test"),
    }


def ui_capabilities(language: str = "hi") -> dict[str, Any]:
    """Small, public capability view consumed by the worker app.

    It deliberately exposes no owners, tickets, internal statuses beyond what
    the UI needs to label a feature, and no credential references.
    """

    submission_candidates = [
        provider_id
        for provider_id in APPLICATION_PROVIDERS
        if provider_enabled(provider_id)
    ]
    submission_provider = submission_candidates[0] if submission_candidates else "upbocw"
    submission = provider_capability(submission_provider)
    submission_copy = {
        "available": bool(submission_candidates),
        "mode": "live" if submission_candidates else "manual",
        "provider_id": submission_provider,
        "provider_name": submission["name"],
        "label_hi": "सरकारी पोर्टल पर ऑनलाइन जमा" if submission_candidates else "मैनुअल आवेदन",
        "label_en": "Online government submission" if submission_candidates else "Manual application",
        "reason_hi": submission["reason_hi"],
        "reason_en": submission["reason_en"],
        "fallback_hi": (
            "आवेदन पैक और दस्तावेज़ चेकलिस्ट तैयार करें; CSC या श्रम कार्यालय में जमा करें।"
        ),
        "fallback_en": (
            "Prepare the application pack and document checklist; submit at a CSC or labour office."
        ),
        "last_verified": submission["last_verified"],
    }
    channels = {}
    for key, provider_id in (
        ("whatsapp", "whatsapp_cloud"),
        ("voice", "bhashini"),
        ("document_extraction", "ocr_tesseract"),
        ("search", "search_index"),
    ):
        item = provider_capability(provider_id)
        channels[key] = {
            "available": item["available"],
            "mode": item["mode"],
            "label_hi": entry(provider_id).get("name") if entry(provider_id) else provider_id,
            "label_en": entry(provider_id).get("name") if entry(provider_id) else provider_id,
            "reason_hi": item["reason_hi"],
            "reason_en": item["reason_en"],
        }
    providers = []
    for provider in load_registry().get("providers", []):
        capability = provider_capability(provider["id"])
        providers.append(
            {
                "id": provider["id"],
                "name": provider.get("name"),
                "ticket": provider.get("ticket"),
                "status": provider.get("status"),
                "mode": capability["mode"],
                "available": capability["available"],
                "operations": capability["operations"],
            }
        )
    return {
        "version": load_registry().get("schema_version", "1.0"),
        "generated_at": _now().isoformat(timespec="seconds") + "Z",
        "language": language,
        "submission": submission_copy,
        "channels": channels,
        "providers": providers,
        "disclosure_hi": "जो एकीकरण स्वीकृत नहीं है, ऐप उसे उपलब्ध नहीं बताता।",
        "disclosure_en": "The app never advertises an integration that is not approved.",
    }


def staff_catalog() -> dict[str, Any]:
    registry = load_registry()
    tracker = load_tracker()
    health = {
        provider["id"]: contract_health(provider)
        for provider in registry.get("providers", [])
    }
    return {
        "registry": registry,
        "tracker": tracker,
        "contract_health": health,
        "metrics": metrics_snapshot(),
        "capability_rules": {
            "live_requires": [
                "registry status live",
                "INTEGRATION_ENABLED allowlist",
                "contract test present and fresh",
                "owner, fallback and data classification",
            ],
            "sandbox_only": "INTEGRATION_SANDBOX gates mock adapters; workers never see them",
            "scope_filter": "INTEGRATION_SCOPES can restrict a provider by district and scheme",
        },
    }


def _record_metric(
    provider_id: str,
    operation: str,
    status: str,
    latency_ms: float,
    attempts: int,
) -> None:
    with _METRICS_LOCK:
        _METRICS["calls"] += 1
        if status != "ok":
            _METRICS["failures"] += 1
        if status == "timeout":
            _METRICS["timeouts"] += 1
        _METRICS["by_provider"][provider_id] += 1
        _METRICS["by_operation"][operation] += 1
        _METRICS["latencies_ms"].append(round(latency_ms, 2))
        _METRICS["latencies_ms"] = _METRICS["latencies_ms"][-500:]
        _METRICS["last_call_at"] = _now().isoformat(timespec="seconds") + "Z"
    logger.info(
        "integration_call provider=%s operation=%s status=%s latency_ms=%.1f attempts=%s",
        provider_id,
        operation,
        status,
        latency_ms,
        attempts,
    )


def metrics_snapshot() -> dict[str, Any]:
    with _METRICS_LOCK:
        latencies = sorted(_METRICS["latencies_ms"])
        p95 = latencies[int(len(latencies) * 0.95) - 1] if latencies else None
        return {
            "calls": _METRICS["calls"],
            "failures": _METRICS["failures"],
            "timeouts": _METRICS["timeouts"],
            "by_provider": dict(_METRICS["by_provider"]),
            "by_operation": dict(_METRICS["by_operation"]),
            "p95_latency_ms": p95,
            "last_call_at": _METRICS["last_call_at"],
        }


def reset_metrics() -> None:
    with _METRICS_LOCK:
        _METRICS.update(
            {
                "calls": 0,
                "failures": 0,
                "timeouts": 0,
                "by_provider": Counter(),
                "by_operation": Counter(),
                "latencies_ms": [],
                "last_call_at": None,
            }
        )


def call_adapter(
    adapter: GovernmentAdapter,
    operation: str,
    func: Callable[[], AdapterResult],
    *,
    request_id: str | None = None,
    max_retries: int | None = None,
    backoff: float | None = None,
) -> AdapterResult:
    provider = entry(adapter.provider_id) or {}
    timeout = float(provider.get("timeout_seconds") or 20)
    retries = INTEGRATION_MAX_RETRIES if max_retries is None else max_retries
    delay = INTEGRATION_RETRY_BACKOFF_SECONDS if backoff is None else backoff
    attempts = 0
    started = time.perf_counter()
    while True:
        attempts += 1
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(func)
                result = future.result(timeout=timeout)
            _record_metric(
                adapter.provider_id,
                operation,
                "ok",
                (time.perf_counter() - started) * 1000,
                attempts,
            )
            return result
        except TimeoutError:
            error = AdapterError(
                "TIMEOUT",
                f"{adapter.provider_id} timed out after {timeout:g}s",
                retryable=True,
                next_action_hi="कुछ देर बाद फिर कोशिश करें या मैनुअल आवेदन करें।",
                next_action_en="Retry later or use the manual application path.",
            )
        except AdapterError as exc:
            error = exc
        except Exception as exc:  # noqa: BLE001 - adapters must not crash the request
            logger.exception(
                "integration_unexpected provider=%s operation=%s request_id=%s",
                adapter.provider_id,
                operation,
                request_id,
            )
            error = AdapterError(
                "ADAPTER_ERROR",
                str(exc) or "adapter failed",
                retryable=False,
                next_action_hi="मैनुअल आवेदन करें या सहायता से संपर्क करें।",
                next_action_en="Use the manual path or contact support.",
            )
        if not error.retryable or attempts > retries:
            _record_metric(
                adapter.provider_id,
                operation,
                "timeout" if error.code == "TIMEOUT" else "error",
                (time.perf_counter() - started) * 1000,
                attempts,
            )
            raise error
        if delay:
            time.sleep(delay * attempts)


def redact_payload(payload: Mapping[str, Any] | list[Any] | None) -> Any:
    """Return a log-safe copy: structure only, never personal values."""

    sensitive = re.compile(
        r"aadhaar|phone|mobile|account|ifsc|pan|name|address|dob|birth|otp|"
        r"token|secret|password|authorization|email",
        re.IGNORECASE,
    )

    def walk(value: Any, key: str | None = None) -> Any:
        if key and sensitive.search(key):
            return "***"
        if isinstance(value, Mapping):
            return {str(item_key): walk(item, str(item_key)) for item_key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, tuple):
            return [walk(item) for item in value]
        return value

    return walk(payload)


def _issue(
    code: str,
    field: str,
    message_hi: str,
    message_en: str,
    *,
    severity: str = "blocking",
) -> dict[str, Any]:
    return {
        "code": code,
        "field": field,
        "severity": severity,
        "message_hi": message_hi,
        "message_en": message_en,
    }


def preflight(worker: Worker, scheme: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    for field, label_hi, label_en in (
        ("name", "नाम", "name"),
        ("district", "जिला", "district"),
        ("age", "आयु", "age"),
        ("labour_card_no", "श्रमिक कार्ड संख्या", "labour card number"),
    ):
        if getattr(worker, field, None) in (None, ""):
            issues.append(
                _issue(
                    "FIELD_MISSING",
                    field,
                    f"{label_hi} की जानकारी बाकी है।",
                    f"{label_en} is missing.",
                )
            )
    if worker.age is not None and worker.age < 18:
        issues.append(
            _issue(
                "GUARDIAN_CONSENT_REQUIRED",
                "age",
                "अठारह वर्ष से कम आयु के लिए अभिभावक की सहमति ज़रूरी है।",
                "A guardian consent is required below age eighteen.",
            )
        )
    scheme_districts = scheme.get("districts") or []
    if scheme_districts and worker.district and worker.district not in scheme_districts:
        issues.append(
            _issue(
                "DISTRICT_NOT_COVERED",
                "district",
                "यह योजना आपके जिले के लिए सूचीबद्ध नहीं है; श्रम कार्यालय से पुष्टि करें।",
                "This scheme is not listed for your district; confirm at the labour office.",
            )
        )
    for doc_type in docs.missing_documents(worker, scheme):
        meta = store.document(doc_type)
        issues.append(
            _issue(
                "DOCUMENT_MISSING",
                doc_type,
                f"{meta.get('name_hi', doc_type)} अभी नहीं मिला।",
                f"{meta.get('name_en', doc_type)} is still missing.",
            )
        )
    facts = worker.facts or {}
    if facts.get("bank_ifsc"):
        ifsc = str(facts["bank_ifsc"]).strip().upper()
        if not IFSC.match(ifsc):
            issues.append(
                _issue(
                    "IFSC_INVALID",
                    "bank_ifsc",
                    "बैंक IFSC का प्रारूप गलत है (उदाहरण SBIN0001234)।",
                    "The bank IFSC format is invalid (example SBIN0001234).",
                )
            )
    name_on_document = facts.get("name_on_document")
    if worker.name and name_on_document:
        def normalize(value: str) -> str:
            return re.sub(r"[^a-z0-9\u0900-\u097f]", "", str(value).lower())

        if normalize(worker.name) != normalize(name_on_document):
            issues.append(
                _issue(
                    "NAME_MISMATCH",
                    "name",
                    "प्रोफ़ाइल का नाम दस्तावेज़ के नाम से मेल नहीं खाता।",
                    "The profile name does not match the name on the document.",
                )
            )
    dob = facts.get("date_of_birth")
    if dob and worker.age is not None:
        parsed = _parse_date(dob)
        if parsed is not None:
            today = date.today()
            computed = today.year - parsed.year - ((today.month, today.day) < (parsed.month, parsed.day))
            if abs(computed - int(worker.age)) > 1:
                issues.append(
                    _issue(
                        "AGE_DOB_MISMATCH",
                        "date_of_birth",
                        "जन्मतिथि और उम्र में अंतर है; दस्तावेज़ जाँचें।",
                        "Date of birth and age disagree; check the document.",
                    )
                )
    blocking = [item for item in issues if item["severity"] == "blocking"]
    return {
        "ready": not blocking,
        "issues": issues,
        "blocking_count": len(blocking),
        "checked_at": _now().isoformat(timespec="seconds") + "Z",
        "scheme_id": scheme.get("id"),
    }


def _stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def _mask_phone(phone: str | None) -> str | None:
    digits = PHONE.sub("", phone or "")
    return f"******{digits[-4:]}" if len(digits) >= 4 else None


def _pack_fields(worker: Worker) -> list[dict[str, Any]]:
    return [
        {
            "key": "name",
            "label_hi": "नाम",
            "label_en": "Name",
            "value": worker.name,
            "required": True,
        },
        {
            "key": "district",
            "label_hi": "जिला",
            "label_en": "District",
            "value": worker.district,
            "required": True,
        },
        {
            "key": "age",
            "label_hi": "आयु",
            "label_en": "Age",
            "value": worker.age,
            "required": True,
        },
        {
            "key": "gender",
            "label_hi": "लिंग",
            "label_en": "Gender",
            "value": worker.gender,
            "required": False,
        },
        {
            "key": "labour_card_no",
            "label_hi": "श्रमिक कार्ड संख्या",
            "label_en": "Labour card number",
            "value": worker.labour_card_no,
            "required": True,
        },
        {
            "key": "phone",
            "label_hi": "मोबाइल (अंतिम 4)",
            "label_en": "Mobile (last 4)",
            "value": _mask_phone(worker.phone),
            "required": False,
        },
    ]


def manual_pack(
    worker: Worker,
    scheme: dict[str, Any],
    language: str | None = None,
) -> dict[str, Any]:
    """Preview the pack without persisting it or issuing a version."""

    lang = language or worker.language or "hi"
    checks = preflight(worker, scheme)
    fields = _pack_fields(worker)
    checklist = docs.checklist_for_scheme(worker, scheme, lang)
    payload = {
        "scheme_id": scheme["id"],
        "scheme_version": scheme.get("version", "1.0"),
        "template_version": scheme.get("pack_template_version", "1.0"),
        "language": lang,
        "fields": fields,
        "checklist": checklist,
        "missing_documents": docs.missing_documents(worker, scheme),
        "preflight": checks,
        "steps": scheme.get("application_steps", []),
        "official_url": scheme.get("official_url"),
        "source_url": scheme.get("source_url"),
        "source_label": scheme.get("source_label"),
        "instructions_hi": (
            "यह पैक केवल तैयारी के लिए है। श्रमिक साथी सरकारी फॉर्म जमा नहीं करता। "
            "सभी जानकारी जाँचें, फिर CSC या श्रम कार्यालय में जमा करें और रसीद संभालें।"
        ),
        "instructions_en": (
            "This pack is for preparation only. Shramik Saathi does not submit government forms. "
            "Check every field, submit at a CSC or labour office and keep the receipt."
        ),
        "can_submit": False,
        "submission_available": any(provider_enabled(provider) for provider in APPLICATION_PROVIDERS),
        "generated_at": _now().isoformat(timespec="seconds") + "Z",
        "pack_version": "1.0",
    }
    payload["input_hash"] = _stable_hash(
        {
            "scheme_id": scheme["id"],
            "scheme_version": payload["scheme_version"],
            "fields": {field["key"]: field["value"] for field in fields},
        }
    )
    return payload


def pack_summary(row: ApplicationPack) -> dict[str, Any]:
    payload = row.payload or {}
    return {
        "pack_id": row.id,
        "version": row.version,
        "scheme_id": row.scheme_id,
        "scheme_version": row.scheme_version,
        "template_version": row.template_version,
        "language": row.language,
        "input_hash": row.input_hash,
        "generated_at": row.created_at.isoformat(timespec="seconds") + "Z",
        "missing_documents": payload.get("missing_documents", []),
        "field_count": len(payload.get("fields", [])),
        "can_submit": False,
    }


def pack_view(row: ApplicationPack) -> dict[str, Any]:
    payload = dict(row.payload or {})
    payload.update(
        {
            "pack_id": row.id,
            "version": row.version,
            "scheme_id": row.scheme_id,
            "scheme_version": row.scheme_version,
            "template_version": row.template_version,
            "language": row.language,
            "input_hash": row.input_hash,
            "generated_at": row.created_at.isoformat(timespec="seconds") + "Z",
            "can_submit": False,
        }
    )
    return payload


def generate_pack(
    db: Session,
    worker: Worker,
    scheme: dict[str, Any],
    *,
    confirmed: bool,
    language: str | None = None,
    actor_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Persist an immutable pack version after explicit human confirmation."""

    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "HUMAN_CONFIRMATION_REQUIRED",
                "message": "Confirm every field before generating the application pack.",
                "fallback_hi": "जानकारी जाँचें और स्पष्ट पुष्टि के बाद पैक बनाएँ।",
                "fallback_en": "Review the fields and confirm explicitly before generating the pack.",
            },
        )
    checks = preflight(worker, scheme)
    if not checks["ready"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PREFLIGHT_FAILED",
                "message": "Resolve the blocking preflight issues before generating a pack.",
                "preflight": checks,
                "fallback_hi": "पहले अधूरी जानकारी और दस्तावेज़ पूरे करें।",
                "fallback_en": "Complete the missing fields and documents first.",
            },
        )
    payload = manual_pack(worker, scheme, language)
    blanks = [
        field["key"]
        for field in payload["fields"]
        if field["required"] and field["value"] in (None, "")
    ]
    if blanks:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "PACK_FIELD_REQUIRED",
                "fields": blanks,
                "message": "The pack cannot contain a blank required field.",
            },
        )

    previous = db.scalar(
        select(func.max(ApplicationPack.version)).where(
            ApplicationPack.worker_id == worker.id,
            ApplicationPack.scheme_id == scheme["id"],
        )
    )
    version = int(previous or 0) + 1
    row = ApplicationPack(
        worker_id=worker.id,
        scheme_id=scheme["id"],
        scheme_version=payload["scheme_version"],
        template_version=payload["template_version"],
        version=version,
        input_hash=payload["input_hash"],
        language=payload["language"],
        payload=payload,
        created_by=actor_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        "application.pack.generated",
        actor_type="worker" if actor_id is None or actor_id == worker.id else "staff",
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="generate_pack",
        request_id=request_id,
        payload={
            "pack_id": row.id,
            "scheme_id": scheme["id"],
            "scheme_version": payload["scheme_version"],
            "template_version": payload["template_version"],
            "version": version,
            "input_hash": payload["input_hash"],
        },
    )
    db.commit()
    db.refresh(row)
    return pack_view(row)


def packs_for_worker(
    db: Session,
    worker_id: str,
    *,
    scheme_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    query = select(ApplicationPack).where(ApplicationPack.worker_id == worker_id)
    if scheme_id:
        query = query.where(ApplicationPack.scheme_id == scheme_id)
    rows = db.scalars(
        query.order_by(ApplicationPack.created_at.desc()).limit(max(1, min(limit, 200)))
    ).all()
    return [pack_summary(row) for row in rows]


def get_pack(db: Session, worker: Worker, pack_id: str) -> ApplicationPack:
    row = db.get(ApplicationPack, pack_id)
    if row is None or row.worker_id != worker.id:
        raise HTTPException(status_code=404, detail="application pack not found")
    return row


def _submission_view(row: ApplicationSubmission) -> dict[str, Any]:
    return {
        "id": row.id,
        "worker_id": row.worker_id,
        "scheme_id": row.scheme_id,
        "provider_id": row.provider_id,
        "status": row.status,
        "receipt_id": row.receipt_id,
        "sandbox": row.sandbox,
        "attempts": row.attempts,
        "last_error": row.last_error,
        "next_action_hi": row.next_action_hi,
        "next_action_en": row.next_action_en,
        "response": row.response,
        "created_at": row.created_at.isoformat(timespec="seconds") + "Z",
        "updated_at": row.updated_at.isoformat(timespec="seconds") + "Z",
    }


def _submission_request(worker: Worker, scheme: dict[str, Any], provider_id: str) -> dict[str, Any]:
    return {
        "worker_ref": hashlib.sha256(worker.id.encode("utf-8")).hexdigest()[:24],
        "scheme_id": scheme["id"],
        "scheme_version": scheme.get("version", "1.0"),
        "provider_id": provider_id,
        "district": worker.district,
        "fields": {
            "name": worker.name,
            "age": worker.age,
            "gender": worker.gender,
            "labour_card_no": worker.labour_card_no,
        },
        "document_types": scheme.get("required_documents", []),
        "consent_purpose": "application_submission",
    }


def submit_application(
    db: Session,
    worker: Worker,
    scheme_id: str,
    provider_id: str,
    *,
    idempotency_key: str,
    confirmed: bool,
    request_id: str | None = None,
    actor_id: str | None = None,
    sandbox: bool = False,
    simulate: str | None = None,
) -> dict[str, Any]:
    if provider_id not in APPLICATION_PROVIDERS:
        raise HTTPException(status_code=422, detail="provider does not support applications")
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "HUMAN_CONFIRMATION_REQUIRED",
                "message": "Every field must be confirmed by a human before submission.",
                "fallback_hi": "जानकारी जाँचें और स्पष्ट पुष्टि के बाद ही जमा करें।",
                "fallback_en": "Review the fields and confirm explicitly before submitting.",
            },
        )
    if not idempotency_key or len(idempotency_key) < 8:
        raise HTTPException(status_code=422, detail="idempotency_key must be at least 8 characters")
    scheme = store.require(scheme_id)
    if not provider_enabled(
        provider_id,
        district=worker.district,
        scheme_id=scheme_id,
        sandbox=sandbox,
    ):
        capability = provider_capability(
            provider_id,
            district=worker.district,
            scheme_id=scheme_id,
            sandbox=sandbox,
        )
        return {
            "status": "manual_required",
            "submitted": False,
            "provider_id": provider_id,
            "capability": capability,
            "message_hi": "ऑनलाइन जमा अभी उपलब्ध नहीं है। मैनुअल आवेदन पैक तैयार है।",
            "message_en": "Online submission is not available yet. The manual application pack is ready.",
            "manual_pack": manual_pack(worker, scheme),
        }
    checks = preflight(worker, scheme)
    if not checks["ready"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PREFLIGHT_FAILED",
                "message": "Resolve the blocking preflight issues first.",
                "preflight": checks,
            },
        )
    if not consent.is_granted(db, worker.id, "application_submission"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "CONSENT_REQUIRED",
                "message": "Consent is required for application submission.",
                "purpose": "application_submission",
            },
        )

    request_payload = _submission_request(worker, scheme, provider_id)
    request_payload["simulate"] = simulate
    request_hash = _stable_hash(request_payload)
    existing = db.scalar(
        select(ApplicationSubmission).where(
            ApplicationSubmission.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail="idempotency key was already used for a different request",
            )
        return {**_submission_view(existing), "replayed": True}

    adapter = adapters.get_adapter(provider_id)
    if adapter is None:
        raise HTTPException(status_code=503, detail="no adapter implementation for provider")

    application = apps.start_application(db, worker, scheme_id)
    row = ApplicationSubmission(
        worker_id=worker.id,
        scheme_id=scheme_id,
        provider_id=provider_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        status="submitting",
        sandbox=sandbox,
        attempts=0,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        "application.submission.started",
        actor_type="worker",
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="submit",
        request_id=request_id,
        payload={
            "submission_id": row.id,
            "scheme_id": scheme_id,
            "provider_id": provider_id,
            "sandbox": sandbox,
            "request_hash": request_hash,
        },
    )
    try:
        result = call_adapter(
            adapter,
            "submit_application",
            lambda: adapter.submit_application(
                request_payload,
                idempotency_key=idempotency_key,
                request_id=request_id,
            ),
            request_id=request_id,
        )
    except AdapterError as exc:
        row.status = "failed"
        row.last_error = exc.code
        row.next_action_hi = exc.next_action_hi
        row.next_action_en = exc.next_action_en
        row.attempts = 1
        row.response = {"error": exc.code, "message": str(exc), "sandbox": sandbox}
        audit.record(
            db,
            "application.submission.failed",
            actor_type="worker",
            actor_id=actor_id or worker.id,
            subject_type="worker",
            subject_id=worker.id,
            action="submit",
            request_id=request_id,
            payload={
                "submission_id": row.id,
                "scheme_id": scheme_id,
                "provider_id": provider_id,
                "error_code": exc.code,
                "sandbox": sandbox,
            },
        )
        db.commit()
        raise HTTPException(
            status_code=502,
            detail={
                "code": exc.code,
                "submission_id": row.id,
                "message": str(exc),
                "next_action_hi": exc.next_action_hi,
                "next_action_en": exc.next_action_en,
                "retryable": exc.retryable,
                "fallback": manual_pack(worker, scheme),
            },
        ) from exc

    row.status = result.status
    row.receipt_id = result.receipt_id
    row.sandbox = result.sandbox
    row.attempts = 1
    row.response = result.as_dict()
    row.next_action_hi = result.next_action_hi
    row.next_action_en = result.next_action_en
    if result.status in {"submitted", "approved"} and not result.sandbox:
        steps = [dict(step) for step in application.steps]
        for step in steps:
            if step.get("key") in {"submit", "portal"}:
                step["status"] = "done"
                step["completed_at"] = utcnow().isoformat()
        application.steps = steps
        apps.sync_application(db, worker, application)
    audit.record(
        db,
        "application.submission.succeeded",
        actor_type="worker",
        actor_id=actor_id or worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="submit",
        request_id=request_id,
        payload={
            "submission_id": row.id,
            "scheme_id": scheme_id,
            "provider_id": provider_id,
            "status": result.status,
            "sandbox": result.sandbox,
            "receipt_id": result.receipt_id,
        },
    )
    db.commit()
    return {**_submission_view(row), "replayed": False}


def poll_submission(
    db: Session,
    worker: Worker,
    submission_id: str,
    *,
    request_id: str | None = None,
) -> dict[str, Any]:
    row = db.get(ApplicationSubmission, submission_id)
    if row is None or row.worker_id != worker.id:
        raise HTTPException(status_code=404, detail="submission not found")
    if not row.receipt_id:
        raise HTTPException(status_code=409, detail="submission has no receipt to poll")
    adapter = adapters.get_adapter(row.provider_id)
    if adapter is None:
        raise HTTPException(status_code=503, detail="no adapter implementation for provider")
    result = call_adapter(
        adapter,
        "poll_status",
        lambda: adapter.poll_status(row.receipt_id, request_id=request_id),
        request_id=request_id,
    )
    row.status = result.status
    row.response = result.as_dict()
    row.next_action_hi = result.next_action_hi
    row.next_action_en = result.next_action_en
    audit.record(
        db,
        "application.submission.polled",
        actor_type="system",
        actor_id="integration",
        subject_type="worker",
        subject_id=worker.id,
        action="poll",
        request_id=request_id,
        payload={
            "submission_id": row.id,
            "provider_id": row.provider_id,
            "status": result.status,
            "sandbox": result.sandbox,
        },
    )
    db.commit()
    return _submission_view(row)


def submissions_for_worker(
    db: Session,
    worker_id: str,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ApplicationSubmission)
        .where(ApplicationSubmission.worker_id == worker_id)
        .order_by(ApplicationSubmission.created_at.desc())
        .limit(max(1, min(limit, 100)))
    ).all()
    return [_submission_view(row) for row in rows]


def tracker_summary() -> dict[str, Any]:
    tracker = load_tracker()
    rows = tracker.get("providers", [])
    counts = Counter(row.get("request_status") for row in rows)
    blocked = [
        {
            "provider_id": row["provider_id"],
            "business_owner": row.get("business_owner"),
            "next_action": row.get("next_action"),
            "next_action_due": row.get("next_action_due"),
            "blockers": row.get("blockers", []),
        }
        for row in rows
        if row.get("request_status") not in {"live", "approved", "declined"}
    ]
    return {
        "reviewed_on": tracker.get("reviewed_on"),
        "review_cadence": tracker.get("review_cadence"),
        "counts": dict(counts),
        "blocked": blocked,
        "total": len(rows),
    }
