"""API access in the UI.

Team space (members see their team's keys, never secrets):
- request access, create or rotate a secret: the team's own admins only
- revoke: the team's admins, or a company admin
Admin console: approve or reject requests, list every key, revoke.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_access import service
from app.auth.sessions import require_company_admin
from app.billing.stripe_service import try_sync_api_key_count
from app.public.models import Tenant
from app.teams.permissions import TeamContext, require_team_manager, require_team_member
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import (
    ApiAccessRequest,
    ApiKey,
    RequestStatus,
    TeamRole,
    TeamSpace,
    User,
)

router = APIRouter(prefix="/api")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, service.ApiAccessNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, dict[str, str]]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {u.id: {"id": str(u.id), "display_name": u.display_name, "email": u.email}
            for u in db.scalars(select(User).where(User.id.in_(wanted)))}


def _team(space: TeamSpace) -> dict[str, str]:
    return {"id": str(space.id), "name": space.name, "acronym": space.acronym}


def key_dict(key: ApiKey, space: TeamSpace, who: dict[uuid.UUID, dict[str, str]]) -> dict[str, Any]:
    state = "revoked" if key.revoked_at else "active" if key.secret_hash else "needs_secret"
    return {
        "id": str(key.id),
        "name": key.name,
        "team": _team(space),
        "state": state,
        "prefix": key.prefix,
        "created_at": _iso(key.created_at),
        "secret_created_at": _iso(key.revealed_at),
        "secret_created_by": who.get(key.revealed_by) if key.revealed_by else None,
        "last_used_at": _iso(key.last_used_at),
        "revoked_at": _iso(key.revoked_at),
        "revoked_by": who.get(key.revoked_by) if key.revoked_by else None,
    }


def _request_dict(req: ApiAccessRequest, space: TeamSpace,
                  who: dict[uuid.UUID, dict[str, str]]) -> dict[str, Any]:
    return {
        "id": str(req.id),
        "name": req.name,
        "reason": req.reason,
        "team": _team(space),
        "status": req.status.value,
        "requested_at": _iso(req.created_at),
        "requested_by": who.get(req.requested_by),
        "decided_at": _iso(req.decided_at),
    }


def _require_team_admin(ctx: TeamContext) -> None:
    if ctx.team_role != TeamRole.TEAM_ADMIN:
        raise HTTPException(status_code=403, detail=(
            "Only this team's admins can do that. An API key acts as the team's members, "
            "so it stays with the team."))


# ---------- team space ----------


class RequestIn(BaseModel):
    name: str = Field(max_length=200)
    reason: str = Field(default="", max_length=1000)


@router.get("/teams/{space_id}/api-keys")
def team_keys(
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    keys = db.scalars(select(ApiKey).where(ApiKey.team_space_id == ctx.space.id)
                      .order_by(ApiKey.created_at)).all()
    requests = db.scalars(select(ApiAccessRequest).where(
        ApiAccessRequest.team_space_id == ctx.space.id,
        ApiAccessRequest.status != RequestStatus.APPROVED,
    ).order_by(ApiAccessRequest.created_at.desc()).limit(20)).all()
    who = _people(db, {k.revealed_by for k in keys} | {k.revoked_by for k in keys}
                  | {r.requested_by for r in requests})
    return {
        "can_request": ctx.team_role == TeamRole.TEAM_ADMIN,
        "keys": [key_dict(k, ctx.space, who) for k in keys],
        "requests": [_request_dict(r, ctx.space, who) for r in requests],
    }


@router.post("/teams/{space_id}/api-access-requests")
def request_access(
    body: RequestIn,
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    _require_team_admin(ctx)
    try:
        req = service.request_access(db, ctx.space, ctx.user, body.name, body.reason)
    except service.ApiAccessError as exc:
        raise _http(exc) from exc
    db.commit()
    return _request_dict(req, ctx.space, _people(db, {req.requested_by}))


@router.post("/teams/{space_id}/api-keys/{key_id}/secret")
def create_secret(
    key_id: uuid.UUID,
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    """Create the key's secret, or rotate it. The answer is the only place it ever appears."""
    _require_team_admin(ctx)
    try:
        key = service.live_key(db, key_id, ctx.space.id)
        secret = service.create_secret(db, key, ctx.user)
    except (service.ApiAccessError, service.ApiAccessNotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    return {"secret": secret, "key": key_dict(key, ctx.space, _people(db, {key.revealed_by}))}


@router.post("/teams/{space_id}/api-keys/{key_id}/revoke")
def revoke_team_key(
    key_id: uuid.UUID,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    try:
        key = service.live_key(db, key_id, ctx.space.id)
        service.revoke(db, key, ctx.user)
    except (service.ApiAccessError, service.ApiAccessNotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    try_sync_api_key_count(tenant)
    return key_dict(key, ctx.space, _people(db, {key.revoked_by}))


# ---------- admin console ----------


@router.get("/admin/api-access-requests")
def admin_requests(
    status: RequestStatus = RequestStatus.PENDING,
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ApiAccessRequest, TeamSpace)
        .join(TeamSpace, TeamSpace.id == ApiAccessRequest.team_space_id)
        .where(ApiAccessRequest.status == status)
        .order_by(ApiAccessRequest.created_at)
    ).all()
    who = _people(db, {req.requested_by for req, _ in rows})
    return [_request_dict(req, space, who) for req, space in rows]


@router.post("/admin/api-access-requests/{request_id}/approve")
def approve_request(
    request_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    """Approving adds the key to the company's subscription ($50/month, prorated)."""
    try:
        key = service.approve(db, request_id, admin)
    except (service.ApiAccessError, service.ApiAccessNotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    try_sync_api_key_count(tenant)
    return key_dict(key, db.get_one(TeamSpace, key.team_space_id), {})


@router.post("/admin/api-access-requests/{request_id}/reject")
def reject_request(
    request_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        service.reject(db, request_id, admin)
    except (service.ApiAccessError, service.ApiAccessNotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    return {"status": "rejected"}


@router.get("/admin/api-keys")
def admin_keys(
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ApiKey, TeamSpace).join(TeamSpace, TeamSpace.id == ApiKey.team_space_id)
        .order_by(ApiKey.revoked_at.is_not(None), TeamSpace.name, ApiKey.created_at)
    ).all()
    who = _people(db, {k.revealed_by for k, _ in rows} | {k.revoked_by for k, _ in rows})
    return [key_dict(key, space, who) for key, space in rows]


@router.post("/admin/api-keys/{key_id}/revoke")
def admin_revoke(
    key_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    try:
        key = service.live_key(db, key_id)
        service.revoke(db, key, admin)
    except (service.ApiAccessError, service.ApiAccessNotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    try_sync_api_key_count(tenant)
    return key_dict(key, db.get_one(TeamSpace, key.team_space_id), _people(db, {admin.id}))
