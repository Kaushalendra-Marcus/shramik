"""Staff identity, roles and per-action permissions.

The shared demo key remains available for the public demo, but it resolves to
a role-bearing principal. Production deployments set STAFF_SESSION_ONLY=true
and use OIDC-backed staff sessions; every route then checks the same central
permission matrix.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import STAFF_DEMO_ROLE, STAFF_KEY, STAFF_SESSION_ONLY
from backend.models import AgentAssignment, StaffUser
from backend.services import auth

ROLES = ("viewer", "caseworker", "supervisor", "org-admin", "platform-admin")

PERMISSIONS: dict[str, set[str]] = {
    "viewer": {"staff.read", "audit.read"},
    "caseworker": {
        "staff.read",
        "audit.read",
        "document.verify",
        "document.reject",
        "note.create",
        "application.advance",
        "consent.read",
    },
    "supervisor": {
        "staff.read",
        "audit.read",
        "document.verify",
        "document.reject",
        "note.create",
        "application.advance",
        "consent.read",
        "override.approve",
        "case.reopen",
        "data.request.manage",
        "pii.reveal",
        "integration.read",
    },
    "org-admin": {
        "staff.read",
        "audit.read",
        "document.verify",
        "document.reject",
        "note.create",
        "application.advance",
        "consent.read",
        "override.approve",
        "case.reopen",
        "data.request.manage",
        "pii.reveal",
        "staff.manage",
        "export.bulk",
        "integration.read",
    },
    "platform-admin": {
        "staff.read",
        "audit.read",
        "document.verify",
        "document.reject",
        "note.create",
        "application.advance",
        "consent.read",
        "override.approve",
        "case.reopen",
        "data.request.manage",
        "pii.reveal",
        "staff.manage",
        "export.bulk",
        "platform.manage",
        "integration.read",
        "integration.submit",
    },
}


@dataclass(frozen=True)
class StaffPrincipal:
    id: str
    role: str
    org_id: str | None
    name: str | None = None
    auth_method: str = "session"

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS.get(self.role, set())


def _demo_principal(db: Session) -> StaffPrincipal:
    staff = db.scalar(
        select(StaffUser).where(StaffUser.issuer == "demo", StaffUser.subject == "shared-key")
    )
    if staff is None:
        staff = StaffUser(
            issuer="demo",
            subject="shared-key",
            email=None,
            name="Demo staff",
            role=STAFF_DEMO_ROLE if STAFF_DEMO_ROLE in ROLES else "platform-admin",
            active=True,
        )
        db.add(staff)
        db.flush()
    if not staff.active:
        raise HTTPException(status_code=401, detail="staff account is deactivated")
    return StaffPrincipal(
        id=staff.id,
        role=staff.role,
        org_id=staff.org_id,
        name=staff.name,
        auth_method="demo-key",
    )


def resolve_staff(
    db: Session,
    request: Request,
    shared_key: str | None = None,
) -> StaffPrincipal:
    token = auth.token_from_request(request)
    if token:
        session = auth.resolve_access(db, token)
        if session and session.staff_user_id:
            staff = db.get(StaffUser, session.staff_user_id)
            if staff is None or not staff.active:
                raise HTTPException(status_code=401, detail="staff account is not active")
            return StaffPrincipal(
                id=staff.id,
                role=staff.role,
                org_id=staff.org_id,
                name=staff.name,
                auth_method="session",
            )

    if STAFF_SESSION_ONLY:
        raise HTTPException(status_code=401, detail="staff SSO session required")
    if shared_key and secrets.compare_digest(shared_key, STAFF_KEY):
        return _demo_principal(db)
    raise HTTPException(status_code=401, detail="invalid staff credentials")


def require_permission(principal: StaffPrincipal, permission: str) -> None:
    if not principal.can(permission):
        raise HTTPException(
            status_code=403,
            detail=f"role {principal.role} cannot perform {permission}",
        )


def assigned(db: Session, principal: StaffPrincipal, worker_id: str) -> bool:
    if principal.role in {"platform-admin", "org-admin"}:
        return True
    return (
        db.scalar(
            select(AgentAssignment.id).where(
                AgentAssignment.staff_user_id == principal.id,
                AgentAssignment.worker_id == worker_id,
                AgentAssignment.active.is_(True),
            )
        )
        is not None
    )


def ensure_worker_access(
    db: Session,
    principal: StaffPrincipal,
    worker_id: str,
    *,
    permission: str = "staff.read",
) -> None:
    require_permission(principal, permission)
    if not assigned(db, principal, worker_id):
        raise HTTPException(status_code=403, detail="worker is outside your caseload")


def public_principal(principal: StaffPrincipal) -> dict[str, object]:
    return {
        "id": principal.id,
        "role": principal.role,
        "org_id": principal.org_id,
        "name": principal.name,
        "auth_method": principal.auth_method,
        "permissions": sorted(PERMISSIONS.get(principal.role, set())),
    }
