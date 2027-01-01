"""Creates a company: tenant row -> schema + migrations -> seed data -> founding admin.

Every step checks whether it has already happened, so the whole function can be re-run
safely. That matters because Stripe may deliver the same webhook more than once, and a
crash halfway through must be recoverable by simply running it again.
"""

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.core.email import send_email
from app.core.migrations import migrate_tenant
from app.public.models import Tenant, TenantDomain, TenantStatus
from app.public.reservations import release
from app.tenant.models import (
    AuditLog,
    CompanySetting,
    StatusDefinition,
    User,
    UserRole,
    UserStatus,
)

DEFAULT_STATUSES: list[tuple[str, bool]] = [("Open", False), ("In Progress", False)]
COMPLETED_STATUS = "Completed"

DEFAULT_SETTINGS: dict[str, dict] = {
    "status_policy": {"enforced": False},
    "require_comment_on_status_change": {"enabled": False},
    "sso": {"enforced": False},
    "notification_defaults": {
        "status_changed": {"enabled": True, "locked": False},
        "assignee_changed": {"enabled": True, "locked": False},
        "comment_added": {"enabled": True, "locked": False},
        "sla_warnings": {"enabled": True, "locked": False},
    },
}


log = logging.getLogger(__name__)


@dataclass(frozen=True)
class NewCompany:
    name: str
    slug: str
    email_domain: str
    admin_email: str
    admin_name: str
    stripe_checkout_session_id: str | None = None
    pilot_ends_at: datetime | None = None  # a free pilot: no Stripe subscription


def _new_schema_name() -> str:
    return f"t_{secrets.token_hex(6)}"


def provision_tenant(company: NewCompany) -> Tenant:
    tenant = _get_or_create_tenant_row(company)
    if tenant.status == TenantStatus.ACTIVE:
        return tenant

    migrate_tenant(tenant.schema_name)
    _seed_company(tenant.schema_name, company)

    with PublicSession.begin() as session:
        # Compare-and-set: only the run that actually flips PROVISIONING -> ACTIVE sends the
        # welcome email, so a resent or concurrently delivered webhook can't send it twice.
        activated = session.execute(
            update(Tenant)
            .where(Tenant.id == tenant.id, Tenant.status == TenantStatus.PROVISIONING)
            .values(status=TenantStatus.ACTIVE)
            .returning(Tenant.id)
        ).first() is not None
        tenant = session.get_one(Tenant, tenant.id)
        session.expunge(tenant)
    if activated:
        _send_company_ready_email(tenant, company)
    return tenant


def _send_company_ready_email(tenant: Tenant, company: NewCompany) -> None:
    """Tell the founding admin where their company lives. A mail failure is logged, not
    raised: the company exists either way, and the founder can still sign in."""
    url = get_settings().company_url(tenant.slug)
    try:
        send_email(
            company.admin_email,
            f"{tenant.name} is ready on Tesserari",
            f"Hi {company.admin_name},\n\n"
            f"Your company's Tesserari space is ready:\n\n    {url}\n\n"
            f"Bookmark it. Sign in there with this email address ({company.admin_email}); "
            f"we'll send you a one-time code.\n\n"
            f"Next steps, from the admin console:\n"
            f"  1. Connect single sign-on, so your team can sign in with their work accounts.\n"
            f"  2. Set your business hours (SLA clocks use them).\n"
            f"  3. Approve people as they ask to join. Each active user is one billed seat.\n\n"
            f"— Tesserari\n",
        )
    except Exception:
        log.exception("Couldn't send the company-ready email for %s", tenant.slug)


def _get_or_create_tenant_row(company: NewCompany) -> Tenant:
    with PublicSession.begin() as session:
        lookup = (
            Tenant.stripe_checkout_session_id == company.stripe_checkout_session_id
            if company.stripe_checkout_session_id
            else Tenant.slug == company.slug
        )
        existing = session.scalars(select(Tenant).where(lookup)).first()
        if existing:
            return existing

        tenant = Tenant(
            slug=company.slug,
            name=company.name,
            schema_name=_new_schema_name(),
            home_region=get_settings().home_region,
            status=TenantStatus.PROVISIONING,
            stripe_checkout_session_id=company.stripe_checkout_session_id,
            subscription_status="pilot" if company.pilot_ends_at else "active",
            pilot_ends_at=company.pilot_ends_at,
        )
        session.add(tenant)
        session.flush()
        session.add(TenantDomain(domain=company.email_domain.lower(), tenant_id=tenant.id))
        # The company now owns the address and domain; drop the hold from Checkout.
        release(session, company.slug)
        return tenant


def _seed_company(schema_name: str, company: NewCompany) -> None:
    with tenant_session(schema_name) as session, session.begin():
        if session.scalars(select(StatusDefinition).limit(1)).first() is None:
            for position, (name, is_done) in enumerate(DEFAULT_STATUSES):
                session.add(StatusDefinition(name=name, position=position, is_done=is_done))
            session.add(
                StatusDefinition(
                    name=COMPLETED_STATUS,
                    position=len(DEFAULT_STATUSES),
                    is_done=True,
                    is_protected=True,
                )
            )

        for key, value in DEFAULT_SETTINGS.items():
            if session.get(CompanySetting, key) is None:
                session.add(CompanySetting(key=key, value=value))

        admin_email = company.admin_email.lower()
        admin = session.scalars(select(User).where(User.email == admin_email)).first()
        if admin is None:
            admin = User(
                email=admin_email,
                display_name=company.admin_name,
                role=UserRole.COMPANY_ADMIN,
                status=UserStatus.ACTIVE,
            )
            session.add(admin)
            session.flush()
            session.add(
                AuditLog(
                    actor_user_id=admin.id,
                    action="company.created",
                    details={"name": company.name, "slug": company.slug},
                )
            )
