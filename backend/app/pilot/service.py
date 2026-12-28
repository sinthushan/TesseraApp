"""Pilot companies: Tessera staff create them, and they use Tessera free until a date.

A pilot company has subscription_status "pilot" and no Stripe subscription, so seat and
API key syncs skip it. Its company admins are reminded 14 and 3 days before the pilot
ends, and told when it has ended. From then on the app answers 402 until an admin
subscribes under Admin → Billing (Stripe Checkout for the existing company).
"""

import logging
import math
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.core.email import send_email
from app.public.domains import SignupRejected, check_email_can_sign_up, check_slug_available
from app.public.models import Tenant, TenantStatus
from app.public.provisioning import NewCompany, provision_tenant
from app.public.reservations import slug_is_held
from app.tenant.models import User, UserRole, UserStatus

log = logging.getLogger(__name__)

PILOT = "pilot"
# Pilot dates are Canadian business dates: a pilot "until April 30" runs to the end of
# that day in Toronto.
PILOT_TZ = ZoneInfo("America/Toronto")
REMINDER_DAYS = (14, 3, 0)  # 0: the pilot has ended


class PilotError(ValueError):
    """A message safe to show to the Tessera staff member running the command."""


def now() -> datetime:
    return datetime.now(UTC)


def end_of(day: date) -> datetime:
    """The moment a pilot "until `day`" ends: midnight after it, Toronto time."""
    return datetime.combine(day + timedelta(days=1), time(), PILOT_TZ).astimezone(UTC)


def last_day(tenant: Tenant) -> date | None:
    """The last day of the pilot, as people say it ("until April 30")."""
    if tenant.pilot_ends_at is None:
        return None
    return (tenant.pilot_ends_at.astimezone(PILOT_TZ) - timedelta(microseconds=1)).date()


def pilot_ended(tenant: Tenant, at: datetime | None = None) -> bool:
    return (tenant.subscription_status == PILOT and tenant.pilot_ends_at is not None
            and tenant.pilot_ends_at <= (at or now()))


def _future(day: date) -> datetime:
    ends = end_of(day)
    if ends <= now():
        raise PilotError(f"{day:%B} {day.day}, {day.year} has already passed.")
    return ends


def create_pilot(*, name: str, slug: str, admin_email: str, admin_name: str,
                 until: date) -> Tenant:
    """Create a company on a free pilot. Its founding admin gets the usual "company is
    ready" email and signs in with an email code, then connects SSO."""
    ends = _future(until)
    admin_email = admin_email.strip().lower()
    try:
        with PublicSession.begin() as session:
            domain = check_email_can_sign_up(session, admin_email)
            slug = check_slug_available(session, slug)
            if slug_is_held(session, slug):
                raise PilotError("Someone is signing up with that address right now.")
    except SignupRejected as exc:
        raise PilotError(str(exc)) from exc
    return provision_tenant(NewCompany(
        name=name.strip(), slug=slug, email_domain=domain, admin_email=admin_email,
        admin_name=admin_name.strip(), pilot_ends_at=ends,
    ))


def _pilot(session, slug: str) -> Tenant:
    tenant = session.scalars(select(Tenant).where(Tenant.slug == slug.strip().lower())).first()
    if tenant is None:
        raise PilotError(f"There's no company at {slug}.")
    if tenant.subscription_status != PILOT:
        raise PilotError(f"{tenant.name} isn't on a pilot (it's {tenant.subscription_status}).")
    return tenant


def extend_pilot(slug: str, until: date) -> Tenant:
    """Move the end date (later or earlier). Reminders start again for the new date."""
    ends = _future(until)
    with PublicSession.begin() as session:
        tenant = _pilot(session, slug)
        tenant.pilot_ends_at, tenant.pilot_reminder_days = ends, None
        session.flush()
        session.expunge(tenant)
    return tenant


def end_pilot(slug: str) -> Tenant:
    """End the pilot now. Its admins are told by the next reminder run."""
    with PublicSession.begin() as session:
        tenant = _pilot(session, slug)
        tenant.pilot_ends_at = now()
        session.flush()
        session.expunge(tenant)
    return tenant


def pilots() -> list[Tenant]:
    with PublicSession() as session:
        return list(session.scalars(
            select(Tenant).where(Tenant.subscription_status == PILOT).order_by(Tenant.created_at)))


# ---------- reminders ----------


def _days_left(tenant: Tenant, at: datetime) -> int:
    assert tenant.pilot_ends_at is not None
    return max(0, math.ceil((tenant.pilot_ends_at - at) / timedelta(days=1)))


def _reminder_due(tenant: Tenant, at: datetime) -> int | None:
    """Which reminder (14, 3 or 0) is due now, if one hasn't been sent yet."""
    left = _days_left(tenant, at)
    due = min((d for d in REMINDER_DAYS if left <= d), default=None)
    if due is None:
        return None
    if tenant.pilot_reminder_days is not None and tenant.pilot_reminder_days <= due:
        return None
    return due


def _admins(schema_name: str) -> list[tuple[str, str]]:
    with tenant_session(schema_name) as db:
        return [(u.email, u.display_name or u.email) for u in db.scalars(select(User).where(
            User.role == UserRole.COMPANY_ADMIN, User.status == UserStatus.ACTIVE))]


def _reminder(tenant: Tenant, days: int, at: datetime) -> tuple[str, str]:
    day = last_day(tenant)
    assert day is not None
    when = f"{day:%B} {day.day}, {day.year}"
    billing = get_settings().company_url(tenant.slug, "/admin/billing")
    if days == 0:
        return ("Your Tessera pilot has ended: subscribe to keep using it",
                f"{tenant.name}'s Tessera pilot ended on {when}. Your teams' tickets and "
                f"history are kept, but nobody can use Tessera until a company admin "
                f"subscribes:\n\n    {billing}\n\n— Tessera\n")
    left = _days_left(tenant, at)
    return (f"Your Tessera pilot ends in {left} day{'s' if left != 1 else ''}",
            f"{tenant.name}'s Tessera pilot ends on {when}. To keep using Tessera after "
            f"that, a company admin can subscribe now (billing starts when you do):\n\n"
            f"    {billing}\n\n— Tessera\n")


def send_reminders(at: datetime | None = None) -> int:
    """Email each pilot company's admins the reminder that's due. Returns emails sent."""
    at = at or now()
    with PublicSession() as session:
        candidates = list(session.scalars(select(Tenant).where(
            Tenant.status == TenantStatus.ACTIVE, Tenant.subscription_status == PILOT,
            Tenant.pilot_ends_at.is_not(None))))
    sent = 0
    for tenant in candidates:
        due = _reminder_due(tenant, at)
        if due is None:
            continue
        subject, body = _reminder(tenant, due, at)
        for email, _name in _admins(tenant.schema_name):
            try:
                send_email(email, subject, body)
                sent += 1
            except Exception:
                log.exception("Couldn't send the pilot reminder to an admin of %s", tenant.slug)
        with PublicSession.begin() as session:
            session.get_one(Tenant, tenant.id).pilot_reminder_days = due
    return sent
