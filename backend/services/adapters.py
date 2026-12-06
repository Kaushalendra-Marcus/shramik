"""Government adapter contract and deterministic sandbox implementations.

Adapters are deliberately thin. They never decide eligibility, never store
portal credentials and never submit without an explicit human confirmation.
The sandbox adapters in this module are the only implementations shipped in the
repository; a live adapter must be added behind the same interface, be listed
as ``live`` in ``integrations/registry.json`` and pass its contract test.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Mapping

SUPPORTED_OPERATIONS = (
    "verify_worker",
    "scheme_status",
    "submit_application",
    "poll_status",
)


class AdapterError(RuntimeError):
    """A provider call failed in a way the caller can surface and recover from."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        next_action_hi: str | None = None,
        next_action_en: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.next_action_hi = next_action_hi
        self.next_action_en = next_action_en


@dataclass(frozen=True)
class AdapterResult:
    provider_id: str
    operation: str
    status: str
    receipt_id: str | None = None
    sandbox: bool = True
    data: dict[str, Any] = field(default_factory=dict)
    next_action_hi: str | None = None
    next_action_en: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "operation": self.operation,
            "status": self.status,
            "receipt_id": self.receipt_id,
            "sandbox": self.sandbox,
            "data": self.data,
            "next_action_hi": self.next_action_hi,
            "next_action_en": self.next_action_en,
        }


class GovernmentAdapter(ABC):
    """The only interface the submission service is allowed to call."""

    provider_id: str
    label: str
    sandbox: bool = True
    operations: tuple[str, ...] = SUPPORTED_OPERATIONS

    @abstractmethod
    def verify_worker(self, worker_ref: str, *, request_id: str | None = None) -> AdapterResult:
        raise NotImplementedError

    @abstractmethod
    def scheme_status(
        self, application_ref: str, *, request_id: str | None = None
    ) -> AdapterResult:
        raise NotImplementedError

    @abstractmethod
    def submit_application(
        self,
        payload: Mapping[str, Any],
        *,
        idempotency_key: str,
        request_id: str | None = None,
    ) -> AdapterResult:
        raise NotImplementedError

    @abstractmethod
    def poll_status(self, receipt_id: str, *, request_id: str | None = None) -> AdapterResult:
        raise NotImplementedError


class SandboxAdapter(GovernmentAdapter):
    """Deterministic mock used by contract tests and staff training.

    The receipt is derived from the idempotency key so retries are stable. It is
    visibly prefixed with ``SANDBOX`` and never resembles a government
    acknowledgement number.
    """

    sandbox = True

    def __init__(self, provider_id: str, label: str) -> None:
        self.provider_id = provider_id
        self.label = label

    @staticmethod
    def _digest(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _receipt(self, seed: str) -> str:
        return f"{self.provider_id.upper()}-SANDBOX-{self._digest(seed)[:12].upper()}"

    def verify_worker(self, worker_ref: str, *, request_id: str | None = None) -> AdapterResult:
        if not worker_ref:
            raise AdapterError(
                "WORKER_REF_REQUIRED",
                "worker reference is required",
                next_action_hi="श्रमिक संदर्भ भेजें।",
                next_action_en="Provide a worker reference.",
            )
        digest = self._digest(worker_ref)
        return AdapterResult(
            provider_id=self.provider_id,
            operation="verify_worker",
            status="verified",
            receipt_id=f"{self.provider_id.upper()}-SANDBOX-{digest[:10].upper()}",
            sandbox=True,
            data={
                "worker_ref_hash": digest,
                "identity_status": "sandbox_verified",
                "checks": ["name_present", "district_present"],
                "note": "Sandbox identity check only; not a government verification.",
            },
        )

    def scheme_status(
        self, application_ref: str, *, request_id: str | None = None
    ) -> AdapterResult:
        if not application_ref:
            raise AdapterError("APPLICATION_REF_REQUIRED", "application reference is required")
        return AdapterResult(
            provider_id=self.provider_id,
            operation="scheme_status",
            status="processing",
            receipt_id=None,
            sandbox=True,
            data={
                "application_ref": application_ref,
                "status": "processing",
                "note": "Sandbox status; no government record was queried.",
            },
            next_action_hi="स्थिति 24 घंटे बाद फिर देखें।",
            next_action_en="Check the status again after 24 hours.",
        )

    def submit_application(
        self,
        payload: Mapping[str, Any],
        *,
        idempotency_key: str,
        request_id: str | None = None,
    ) -> AdapterResult:
        if not idempotency_key:
            raise AdapterError("IDEMPOTENCY_KEY_REQUIRED", "idempotency key is required")
        if payload.get("simulate") == "failure":
            raise AdapterError(
                "PORTAL_UNAVAILABLE",
                "sandbox portal is unavailable",
                retryable=True,
                next_action_hi="कुछ देर बाद फिर कोशिश करें या CSC/श्रम कार्यालय से मैनुअल जमा करें।",
                next_action_en="Retry later or submit manually at a CSC/labour office.",
            )
        if payload.get("simulate") == "validation":
            raise AdapterError(
                "PROVIDER_VALIDATION_FAILED",
                "sandbox provider rejected a field",
                next_action_hi="फ़ॉर्म की जानकारी सुधारें और फिर जमा करें।",
                next_action_en="Correct the form detail and submit again.",
            )
        receipt = self._receipt(f"{self.provider_id}:{idempotency_key}")
        return AdapterResult(
            provider_id=self.provider_id,
            operation="submit_application",
            status="submitted",
            receipt_id=receipt,
            sandbox=True,
            data={
                "scheme_id": payload.get("scheme_id"),
                "submitted_fields": sorted(str(key) for key in payload if key != "simulate"),
                "note": "Sandbox submission. This is not a government acknowledgement.",
            },
            next_action_hi="यह सैंडबॉक्स रसीद है; सरकारी पोर्टल पर अलग से जमा करना होगा।",
            next_action_en="This is a sandbox receipt; the government portal still needs a manual submission.",
        )

    def poll_status(self, receipt_id: str, *, request_id: str | None = None) -> AdapterResult:
        if not receipt_id:
            raise AdapterError("RECEIPT_REQUIRED", "receipt id is required")
        digest = self._digest(receipt_id)
        status = "approved" if int(digest[-2:], 16) % 3 == 0 else "submitted"
        return AdapterResult(
            provider_id=self.provider_id,
            operation="poll_status",
            status=status,
            receipt_id=receipt_id,
            sandbox=True,
            data={
                "status": status,
                "note": "Sandbox status only; no government record was queried.",
            },
            next_action_hi="स्थिति बदलने पर फिर जाँचें।",
            next_action_en="Check again when the status changes.",
        )


_SANDBOX_ADAPTERS: dict[str, SandboxAdapter] = {
    "upbocw": SandboxAdapter("upbocw", "UPBOCW application sandbox"),
    "uplmis": SandboxAdapter("uplmis", "UPLMIS membership sandbox"),
    "edistrict": SandboxAdapter("edistrict", "e-District certificate sandbox"),
}


def get_adapter(provider_id: str) -> GovernmentAdapter | None:
    """Return a shipped adapter for a provider, if one exists.

    A live provider without an implementation deliberately returns ``None``;
    callers must fall back to guidance rather than invent a success.
    """

    return _SANDBOX_ADAPTERS.get(provider_id)


def adapter_operations(provider_id: str) -> tuple[str, ...]:
    adapter = get_adapter(provider_id)
    return adapter.operations if adapter else ()
