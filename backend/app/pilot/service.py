"""Pilot companies: Tesserari staff create them, and they use Tesserari free until a date.

A pilot company has subscription_status "pilot" and no Stripe subscription, so seat and
API key syncs skip it. Its company admins are reminded 14 and 3 days before the pilot
ends, and told when it has ended. From then on the app answers 402 until an admin
subscribes under Admin → Billing (Stripe Checkout for the existing company).
"""

import logging
import math
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text

from app.core.config import get_settings
from app.core.db import PublicSession, assert_valid_schema_name, tenant_session
from app.core.email import send_email
from app.core.storage import get_storage
from app.public.domains import SignupRejected, check_email_can_sign_up, check_slug_available
from app.public.models import Tenant, TenantDomain, TenantStatus
from app.public.provisioning import NewCompany, provision_tenant
from app.public.reservations import slug_is_held
from app.tenant.models import Attachment, User, UserRole, UserStatus

log = logging.getLogger(__name__)

PILOT = "pilot"
# Pilot dates are Canadian business dates: a pilot "until April 30" runs to the end of
# that day in Toronto.
PILOT_TZ = ZoneInfo("America/Toronto")
REMINDER_DAYS = (14, 3, 0)  # 0: the pilot has ended


class PilotError(ValueError):
    """A message safe to show to the Tesserari staff member running the command."""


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
        return ("Your Tesserari pilot has ended: subscribe to keep using it",
                f"{tenant.name}'s Tesserari pilot ended on {when}. Your teams' tickets and "
                f"history are kept, but nobody can use Tesserari until a company admin "
                f"subscribes:\n\n    {billing}\n\n— Tesserari\n")
    left = _days_left(tenant, at)
    return (f"Your Tesserari pilot ends in {left} day{'s' if left != 1 else ''}",
            f"{tenant.name}'s Tesserari pilot ends on {when}. To keep using Tesserari after "
            f"that, a company admin can subscribe now (billing starts when you do):\n\n"
            f"    {billing}\n\n— Tesserari\n")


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


# ---------- the baseline, for the pilot write-up ----------


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:g}%"


def _num(value: float | None) -> str:
    return "—" if value is None else f"{value:g}"


def baseline_report(slug: str, start: date | None = None, end: date | None = None) -> str:
    """The pilot's numbers as Markdown: per team, SLA compliance and back-and-forth; the
    setup timeline; continuity. Any company, pilot or not (by default, sign-up to today)."""
    from app.reports.service import continuity, setup_timeline, team_report
    from app.sla.service import company_calendar
    from app.tenant.models import TeamSpace

    with PublicSession() as session:
        tenant = session.scalars(select(Tenant).where(Tenant.slug == slug.strip().lower())).first()
    if tenant is None:
        raise PilotError(f"There's no company at {slug}.")
    with tenant_session(tenant.schema_name) as db:
        tz = company_calendar(db).tz
        first = start or tenant.created_at.astimezone(tz).date()
        last = end or now().astimezone(tz).date()
        if last < first:
            raise PilotError("--to is before --from.")
        lo = datetime.combine(first, time(), tz)
        hi = datetime.combine(last + timedelta(days=1), time(), tz)
        reports = [team_report(db, space, lo, hi)
                   for space in db.scalars(select(TeamSpace).order_by(TeamSpace.name))]
        setup = setup_timeline(db, tenant.created_at)
        kept = continuity(db, lo, hi)

    def day(d: date) -> str:
        return f"{d:%B} {d.day}, {d.year}"

    lines = [f"# {tenant.name}: Tesserari baseline, {day(first)} – {day(last)}", "",
             "## By team", "",
             "| Team | Filed | Work started | Arrived complete | Median rounds | "
             "Completed | SLA met | Open now |",
             "|---|---|---|---|---|---|---|---|"]
    for r in reports:
        bf, sla = r["back_and_forth"], r["sla"]
        lines.append(
            f"| {r['team']['name']} ({r['team']['acronym']}) | {bf['filed']} | {bf['started']} | "
            f"{_pct(bf['percent_arrived_complete'])} | {_num(bf['median_rounds'])} | "
            f"{r['completion']['count']} | {_pct(sla['percent_met'])} "
            f"({sla['met']} of {sla['met'] + sla['missed']}) | {r['open']['count']} |")
    lines += ["", "*Arrived complete*: work started without first asking the requester for "
              "more information. *Rounds*: times a ticket went back to its requester before "
              "work started. *SLA met*: of tickets completed in the period with an SLA.", "",
              "## Weekly", ""]
    for r in reports:
        lines.append(f"**{r['team']['name']}**: " + "; ".join(
            f"{w['week']}: SLA {w['met']} met / {w['missed']} missed, "
            f"{a['arrived_complete']} of {a['started']} arrived complete"
            for w, a in zip(r["sla"]["weeks"], r["back_and_forth"]["weeks"], strict=True)))
    lines += ["", "## Setup", "", "| Step | Reached | Days after sign-up |", "|---|---|---|"]
    for step in setup:
        reached = (datetime.fromisoformat(step["at"]).astimezone(tz).strftime("%Y-%m-%d %H:%M")
                   if step["at"] else "not yet")
        lines.append(f"| {step['label']} | {reached} | {_num(step['days_after_sign_up'])} |")
    lines += ["", "## Continuity", "",
              f"- People removed from a team: {kept['removed_from_team']}; left the company: "
              f"{kept['left_company']}",
              f"- Open tickets returned to their team's basket: {kept['returned_to_basket']}",
              f"- Open tickets stranded with someone who can't work them now: "
              f"{kept['stranded_now']} (target 0)"
              + (f": {', '.join(kept['stranded_codes'])}" if kept["stranded_codes"] else ""),
              ""]
    return "\n".join(lines)


# --- deleting a company -------------------------------------------------------------------

# Stripe states in which the company is still being charged, or will be.
_BILLED = frozenset({"active", "trialing", "past_due", "unpaid", "incomplete"})


def delete_company(slug: str) -> str:
    """Delete a company and everything it holds: its schema (users, teams, tickets, files'
    records, audit log), its files, and its public rows, so its email domain and address
    can sign up again. Returns the company's name.

    What stays for a while is what the privacy policy says: earlier file versions in S3
    (30 days, lifecycle rule) and database backups (14 days). Refuses while Stripe still
    bills the company, so nobody keeps paying for a company that no longer exists.
    """
    with PublicSession() as session:
        tenant = session.scalars(select(Tenant).where(Tenant.slug == slug)).one_or_none()
        if tenant is None:
            raise PilotError(f"There's no company at {slug}.")
        if tenant.stripe_subscription_id and tenant.subscription_status in _BILLED:
            raise PilotError(
                f"{tenant.name} has a Stripe subscription that is {tenant.subscription_status}. "
                "Cancel it in Stripe first, so it stops being charged.")
        tenant_id, name = tenant.id, tenant.name
        schema = assert_valid_schema_name(tenant.schema_name)

    # Files first: their keys are listed in the schema that is about to go. Deleting a
    # missing file is a no-op, so running this again after a failure is safe.
    storage = get_storage()
    for key in _storage_keys(schema):
        storage.delete(key)

    with PublicSession.begin() as session:
        session.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        session.execute(delete(TenantDomain).where(TenantDomain.tenant_id == tenant_id))
        session.execute(delete(Tenant).where(Tenant.id == tenant_id))
    log.info("company_deleted slug=%s schema=%s", slug, schema)
    return name


def _storage_keys(schema: str) -> list[str]:
    with PublicSession() as session:
        exists = session.execute(
            text("select 1 from information_schema.schemata where schema_name = :n"),
            {"n": schema}).first()
    if not exists:  # a company whose set-up never finished
        return []
    with tenant_session(schema) as session:
        return list(session.scalars(select(Attachment.storage_key)))

