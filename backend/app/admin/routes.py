"""Company admin console: SSO setup, billing portal, access requests, team space requests,
and users. Every route needs a signed-in company admin and a CSRF header on writes."""

import logging
import uuid
from datetime import datetime
from typing import Any

import stripe
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.sessions import require_company_admin, require_company_admin_any_subscription
from app.billing.stripe_service import create_subscribe_session, try_sync_seat_count
from app.core.config import get_settings
from app.core.crypto import encrypt
from app.core.email import send_email
from app.public.models import Tenant
from app.tenant import access
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import (
    AccessRequest,
    AuditLog,
    CompanySetting,
    RequestStatus,
    SsoConfig,
    TeamSpaceRequest,
    User,
)

router = APIRouter(prefix="/api/admin")
logger = logging.getLogger(__name__)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, access.NotFound):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# ---------- SSO ----------


class SsoConfigIn(BaseModel):
    issuer: str = Field(min_length=8, max_length=500, pattern=r"^https?://")
    client_id: str = Field(min_length=1, max_length=500)
    client_secret: str | None = Field(default=None, max_length=1000)


@router.get("/sso")
def get_sso(
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    cfg = db.get(SsoConfig, 1)
    setting = db.get(CompanySetting, "sso")
    return {
        "configured": cfg is not None,
        "issuer": cfg.issuer if cfg else None,
        "client_id": cfg.client_id if cfg else None,
        "has_client_secret": bool(cfg and cfg.client_secret_encrypted),
        "verified_at": _iso(cfg.verified_at) if cfg else None,
        "enforced": bool(setting and setting.value.get("enforced")),
    }


@router.put("/sso")
def put_sso(
    body: SsoConfigIn,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    """Saving new settings un-verifies SSO and turns enforcement off until the admin
    completes a fresh test sign-in, so a typo can't lock everyone out."""
    cfg = db.get(SsoConfig, 1)
    if cfg is None:
        if not body.client_secret:
            raise HTTPException(status_code=400, detail="A client secret is required.")
        cfg = SsoConfig(
            id=1,
            issuer=body.issuer,
            client_id=body.client_id,
            client_secret_encrypted=encrypt(body.client_secret, context=str(tenant.id)),
        )
        db.add(cfg)
    else:
        cfg.issuer, cfg.client_id = body.issuer, body.client_id
        if body.client_secret:
            cfg.client_secret_encrypted = encrypt(body.client_secret, context=str(tenant.id))
    cfg.verified_at = None
    setting = db.get(CompanySetting, "sso")
    if setting is not None:
        setting.value = {**setting.value, "enforced": False}
    db.add(
        AuditLog(actor_user_id=admin.id, action="sso.configured", details={"issuer": body.issuer})
    )
    db.commit()
    return {"status": "saved", "next": "/api/auth/oidc/login?test=true"}


# ---------- billing ----------


@router.post("/billing/portal")
def billing_portal(
    _admin: User = Depends(require_company_admin_any_subscription),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    if not tenant.stripe_customer_id:
        raise HTTPException(status_code=400, detail="No billing account found for this company.")
    settings = get_settings()
    portal_args: dict[str, Any] = {}
    if settings.stripe_portal_configuration_id:
        portal_args["configuration"] = settings.stripe_portal_configuration_id
    session = stripe.billing_portal.Session.create(
        customer=tenant.stripe_customer_id,
        return_url=settings.company_url(tenant.slug, "/admin/billing"),
        api_key=settings.stripe_secret_key,
        **portal_args,
    )
    return {"url": session["url"]}


@router.post("/billing/subscribe")
def subscribe(
    admin: User = Depends(require_company_admin_any_subscription),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    """Start paying: for a pilot company, before or after its pilot ends."""
    if tenant.stripe_subscription_id:
        raise HTTPException(status_code=409, detail=(
            "Your company already has a subscription. Manage it in Stripe's billing portal."))
    if not get_settings().stripe_secret_key:
        raise HTTPException(status_code=503, detail="Billing isn't set up on this server.")
    return {"url": create_subscribe_session(tenant, admin.email)}


# ---------- access requests ----------


@router.get("/access-requests")
def list_access_requests(
    status: RequestStatus = RequestStatus.PENDING,
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    rows = db.execute(
        select(AccessRequest, User)
        .join(User, User.id == AccessRequest.user_id)
        .where(AccessRequest.status == status)
        .order_by(AccessRequest.created_at)
    ).all()
    return [
        {
            "id": str(req.id),
            "status": req.status.value,
            "requested_at": _iso(req.created_at),
            "user": {"id": str(user.id), "email": user.email, "display_name": user.display_name},
        }
        for req, user in rows
    ]


@router.post("/access-requests/{request_id}/approve")
def approve_access_request(
    request_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, object]:
    try:
        user = access.approve_access(db, request_id, admin)
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    seats = try_sync_seat_count(tenant)
    return {"status": "approved", "user_id": str(user.id), "billed_seats": seats}


@router.post("/access-requests/{request_id}/reject")
def reject_access_request(
    request_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        access.reject_access(db, request_id, admin)
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    return {"status": "rejected"}


# ---------- team space requests ----------


class ApproveSpaceIn(BaseModel):
    acronym: str | None = Field(default=None, max_length=5)


@router.get("/team-space-requests")
def list_team_space_requests(
    status: RequestStatus = RequestStatus.PENDING,
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    rows = db.execute(
        select(TeamSpaceRequest, User)
        .join(User, User.id == TeamSpaceRequest.requested_by)
        .where(TeamSpaceRequest.status == status)
        .order_by(TeamSpaceRequest.created_at)
    ).all()
    return [
        {
            "id": str(req.id),
            "name": req.name,
            "acronym": req.acronym,
            "reason": req.reason,
            "status": req.status.value,
            "requested_at": _iso(req.created_at),
            "requested_by": {
                "id": str(user.id),
                "email": user.email,
                "display_name": user.display_name,
            },
        }
        for req, user in rows
    ]


@router.post("/team-space-requests/{request_id}/approve")
def approve_team_space_request(
    request_id: uuid.UUID,
    body: ApproveSpaceIn | None = None,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    try:
        space = access.approve_team_space(
            db, request_id, admin, acronym=body.acronym if body else None
        )
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    try_sync_seat_count(tenant)  # the requester joins the new team as its admin
    return {"status": "approved", "team_space_id": str(space.id), "acronym": space.acronym}


@router.post("/team-space-requests/{request_id}/reject")
def reject_team_space_request(
    request_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        access.reject_team_space(db, request_id, admin)
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    return {"status": "rejected"}


# ---------- users ----------


@router.get("/users")
def list_users(
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    users = db.scalars(select(User).order_by(User.display_name)).all()
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "display_name": u.display_name,
            "role": u.role.value,
            "status": u.status.value,
            "created_at": _iso(u.created_at),
        }
        for u in users
    ]


class InviteIn(BaseModel):
    email: EmailStr
    display_name: str | None = Field(default=None, max_length=200)


def _invitation(tenant: Tenant, admin: User, user: User, *, sso_ready: bool) -> tuple[str, str]:
    """(subject, body) of the invitation email."""
    how = (
        'Choose "Sign in with SSO" and use your company account.'
        if sso_ready
        else f"Enter {user.email} and we'll email you a one-time sign-in code."
    )
    body = "\n".join([
        f"Hi {user.display_name},",
        "",
        f"{admin.display_name} added you to {tenant.name} on Tesserari, where teams send",
        "each other requests and track them to done.",
        "",
        f"Sign in: {get_settings().company_url(tenant.slug, '/login')}",
        how,
        "",
        "If you weren't expecting this, you can ignore this email.",
    ])
    return f"{admin.display_name} invited you to {tenant.name} on Tesserari", body


@router.post("/users/invite", status_code=201)
def invite_user(
    body: InviteIn,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, object]:
    """Add someone by email. They're saved first; seats and the email follow, so a failed
    Stripe call or email never undoes the invitation (the response says what happened)."""
    try:
        user = access.invite_user(
            db, email=str(body.email), display_name=body.display_name, admin=admin
        )
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    cfg = db.get(SsoConfig, 1)
    subject, text = _invitation(
        tenant, admin, user, sso_ready=cfg is not None and cfg.verified_at is not None
    )
    db.commit()
    seats = try_sync_seat_count(tenant)
    try:
        send_email(user.email, subject, text)
        emailed = True
    except Exception:  # SMTP or network: the person is in; the admin can tell them directly
        logger.exception("invitation_email_failed")
        emailed = False
    return {"status": "invited", "user_id": str(user.id), "billed_seats": seats,
            "emailed": emailed}


@router.post("/users/{user_id}/deactivate")
def deactivate_user(
    user_id: uuid.UUID,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, object]:
    try:
        access.deactivate_user(db, user_id, admin)
    except (access.AccessError, access.NotFound) as exc:
        raise _http(exc) from exc
    db.commit()
    seats = try_sync_seat_count(tenant)
    return {"status": "deactivated", "billed_seats": seats}
