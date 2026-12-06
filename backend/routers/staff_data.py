"""Staff queues for data rights, consent summaries and delegated access."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import AgentAssignment, StaffUser, Worker, utcnow
from backend.services import audit, consent, data_rights, integrations, provenance, search, staff_auth

router = APIRouter(prefix="/staff", tags=["staff-data"])


def require_staff(
    request: Request,
    x_staff_key: str | None = Header(default=None, alias="X-Staff-Key"),
    key: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> staff_auth.StaffPrincipal:
    principal = staff_auth.resolve_staff(db, request, x_staff_key or key)
    request.state.staff = principal
    return principal


def _worker(db: Session, worker_id: str) -> Worker:
    worker = db.get(Worker, worker_id)
    if worker is None:
        raise HTTPException(status_code=404, detail="worker not found")
    return worker


@router.get("/search")
def staff_search(
    q: str = Query(min_length=2, max_length=120),
    limit: int = 20,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    return search.staff_case_search(db, principal, q, limit=limit)


@router.get("/integrations")
def integration_catalog(
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
):
    staff_auth.require_permission(principal, "integration.read")
    return integrations.staff_catalog()


@router.get("/government-access")
def government_access(
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
):
    staff_auth.require_permission(principal, "integration.read")
    return {
        "tracker": integrations.load_tracker(),
        "summary": integrations.tracker_summary(),
    }


class SandboxSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    worker_id: str = Field(min_length=1, max_length=40)
    scheme_id: str = Field(min_length=1, max_length=80)
    idempotency_key: str = Field(min_length=8, max_length=120)
    confirmed: bool = False
    simulate: Literal["failure", "validation"] | None = None


@router.post("/integrations/{provider_id}/sandbox-submit")
def sandbox_submit(
    provider_id: str,
    payload: SandboxSubmission,
    request: Request,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "integration.submit")
    staff_auth.ensure_worker_access(db, principal, payload.worker_id, permission="staff.read")
    if not integrations.sandbox_enabled():
        raise HTTPException(
            status_code=409,
            detail="sandbox adapters are disabled; set INTEGRATION_SANDBOX=true for training",
        )
    worker = _worker(db, payload.worker_id)
    return integrations.submit_application(
        db,
        worker,
        payload.scheme_id,
        provider_id,
        idempotency_key=payload.idempotency_key,
        confirmed=payload.confirmed,
        request_id=getattr(request.state, "request_id", None),
        actor_id=principal.id,
        sandbox=True,
        simulate=payload.simulate,
    )


@router.get("/data-requests")
def data_requests(
    status: str | None = None,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "data.request.manage")
    rows = data_rights.list_requests(db)
    if status:
        rows = [row for row in rows if row["status"] == status]
    return {"requests": rows, "count": len(rows)}


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["received", "in_review", "completed", "rejected", "blocked_legal_hold"]
    response: dict[str, Any] = Field(default_factory=dict)


@router.post("/data-requests/{request_id}/resolve")
def resolve_data_request(
    request_id: str,
    payload: ResolveRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "data.request.manage")
    return {
        "request": data_rights.resolve(
            db,
            request_id,
            status=payload.status,
            response=payload.response,
            actor_id=principal.id,
        )
    }


@router.get("/workers/{worker_id}/consents")
def worker_consents(
    worker_id: str,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="consent.read")
    return {
        "worker_id": worker.id,
        "purposes": consent.summary(db, worker.id),
        "history": consent.history(db, worker.id),
    }


@router.get("/workers/{worker_id}/decisions")
def worker_decisions(
    worker_id: str,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="audit.read")
    return {"decisions": provenance.decisions_for_worker(db, worker.id)}


@router.get("/workers/{worker_id}/decisions/{decision_id}")
def worker_decision(
    worker_id: str,
    decision_id: int,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="audit.read")
    decision = provenance.decision_by_id(db, decision_id, worker_id=worker.id)
    if decision is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return {"decision": decision}


@router.get("/workers/{worker_id}/export")
def staff_export(
    worker_id: str,
    response: Response,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    worker = _worker(db, worker_id)
    staff_auth.ensure_worker_access(db, principal, worker.id, permission="export.bulk")
    payload = data_rights.export_payload(db, worker)
    audit.record(
        db,
        "data.export.staff",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="export",
        payload={"role": principal.role},
    )
    db.commit()
    response.headers["Content-Disposition"] = (
        f'attachment; filename="shramik-saathi-{worker.id}-staff-export.json"'
    )
    response.headers["Cache-Control"] = "no-store"
    return payload


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    staff_user_id: str = Field(min_length=1, max_length=36)
    relationship: Literal["caseworker", "supervisor", "agent"] = "caseworker"


@router.post("/workers/{worker_id}/assign")
def assign_worker(
    worker_id: str,
    payload: AssignmentRequest,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "staff.manage")
    worker = _worker(db, worker_id)
    staff = db.get(StaffUser, payload.staff_user_id)
    if staff is None or not staff.active:
        raise HTTPException(status_code=404, detail="staff user not found or inactive")
    assignment = db.scalar(
        select(AgentAssignment).where(
            AgentAssignment.staff_user_id == staff.id,
            AgentAssignment.worker_id == worker.id,
        )
    )
    if assignment is None:
        assignment = AgentAssignment(
            staff_user_id=staff.id,
            worker_id=worker.id,
            relationship=payload.relationship,
        )
        db.add(assignment)
    else:
        assignment.active = True
        assignment.relationship = payload.relationship
        assignment.revoked_at = None
    audit.record(
        db,
        "staff.assignment.created",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker.id,
        action="assign",
        payload={"staff_user_id": staff.id, "relationship": payload.relationship},
    )
    db.commit()
    return {
        "assignment": {
            "id": assignment.id,
            "staff_user_id": assignment.staff_user_id,
            "worker_id": assignment.worker_id,
            "relationship": assignment.relationship,
            "active": assignment.active,
        }
    }


@router.delete("/workers/{worker_id}/assign/{staff_user_id}")
def unassign_worker(
    worker_id: str,
    staff_user_id: str,
    principal: staff_auth.StaffPrincipal = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_auth.require_permission(principal, "staff.manage")
    assignment = db.scalar(
        select(AgentAssignment).where(
            AgentAssignment.staff_user_id == staff_user_id,
            AgentAssignment.worker_id == worker_id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="assignment not found")
    assignment.active = False
    assignment.revoked_at = utcnow()
    audit.record(
        db,
        "staff.assignment.revoked",
        actor_type="staff",
        actor_id=principal.id,
        subject_type="worker",
        subject_id=worker_id,
        action="unassign",
        payload={"staff_user_id": staff_user_id},
    )
    db.commit()
    return {"ok": True}
