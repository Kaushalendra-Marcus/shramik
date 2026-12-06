"""Eligibility decision provenance.

The pure rule engine returns the criteria, reason codes and an input hash.
This module persists that result so any decision shown to a worker or staff
member can be reproduced later against the same scheme version.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import EligibilityDecision, Worker
from backend.services import audit


def record_decision(
    db: Session,
    worker: Worker,
    result: dict[str, Any],
    *,
    request_id: str | None = None,
) -> EligibilityDecision:
    decision = EligibilityDecision(
        worker_id=worker.id,
        scheme_id=result["id"],
        scheme_version=str(result.get("version", "1.0")),
        engine_version=result.get("engine_version", "1.0.0"),
        input_hash=result["input_hash"],
        criteria=[
            {
                "id": criterion["id"],
                "field": criterion["field"],
                "status": criterion["status"],
                "reason_code": criterion["reason_code"],
                "value": criterion["value"],
            }
            for criterion in result.get("criteria", [])
        ],
        status=result["status"],
        reason_codes=result.get("reason_codes", []),
        request_id=request_id,
    )
    db.add(decision)
    db.flush()
    audit.record(
        db,
        "eligibility.evaluated",
        actor_type="system",
        actor_id=worker.id,
        subject_type="worker",
        subject_id=worker.id,
        action="evaluate",
        request_id=request_id,
        payload={
            "decision_id": decision.id,
            "scheme_id": result["id"],
            "scheme_version": decision.scheme_version,
            "engine_version": decision.engine_version,
            "input_hash": decision.input_hash,
            "status": decision.status,
        },
    )
    return decision


def record_all(
    db: Session,
    worker: Worker,
    results: list[dict[str, Any]],
    *,
    request_id: str | None = None,
) -> list[EligibilityDecision]:
    return [record_decision(db, worker, result, request_id=request_id) for result in results]


def decisions_for_worker(db: Session, worker_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(EligibilityDecision)
        .where(EligibilityDecision.worker_id == worker_id)
        .order_by(EligibilityDecision.id.desc())
        .limit(max(1, min(limit, 500)))
    ).all()
    return [
        {
            "id": row.id,
            "scheme_id": row.scheme_id,
            "scheme_version": row.scheme_version,
            "engine_version": row.engine_version,
            "input_hash": row.input_hash,
            "status": row.status,
            "criteria": row.criteria,
            "reason_codes": row.reason_codes,
            "request_id": row.request_id,
            "created_at": row.created_at.isoformat(timespec="seconds") + "Z",
        }
        for row in rows
    ]


def reproduce(worker: Worker, result: dict[str, Any]) -> dict[str, Any]:
    """Return the facts needed to re-run a stored decision."""

    from backend.services import eligibility

    fresh = eligibility.evaluate_scheme(
        worker,
        {
            "id": result["scheme_id"],
            "name_hi": "",
            "name_en": "",
            "eligibility": [],
            "version": result["scheme_version"],
        },
        worker.language or "hi",
    )
    return {"stored_status": result["status"], "current_status": fresh["status"]}
