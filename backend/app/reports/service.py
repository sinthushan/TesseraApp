"""Report figures. Numbers only: ticket content appears only in a team's own CSV export.

- Completion: tickets completed in the period, and the business hours from filing to
  completion (pauses included, so it compares across types with and without an SLA).
- Open now: by status, SLA state and age (working days since filing), and the basket.
- SLA adherence: of tickets completed in the period that had an SLA, how many met it, with a
  weekly trend (weeks start on Monday in the company's time zone).
- Back-and-forth before work starts (the PRD's hypothesis): of tickets filed in the period
  whose work has started (their first status change), how many "arrived complete" (never
  assigned back to the requester for more information first), and the rounds and comments
  before work started. By type and by filing week.

For the company admin also: the setup timeline (sign-up to first ticket between two teams)
and continuity (tickets returned to the basket when people left; open tickets stranded
with someone who can't work them, which should always be 0)."""

import statistics
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.sla import service as sla_service
from app.sla.calendar import BusinessCalendar
from app.sla.service import company_calendar, measure_many
from app.tenant.models import (
    AuditLog,
    SsoConfig,
    TeamMembership,
    TeamSpace,
    Ticket,
    TicketEvent,
    TicketType,
    User,
    UserStatus,
)

# (label, from, up to) in working days since filing.
AGE_BANDS = (
    ("under 1 day", 0, 1), ("1–3 days", 1, 3), ("3–5 days", 3, 5), ("over 5 days", 5, None),
)
SLA_OPEN_STATES = ("on_track", "at_risk", "breached", "paused", "not_started", "none")


def _hours(seconds: float) -> float:
    return round(seconds / 3600, 1)


def _percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(share * (len(ordered) - 1))))
    return ordered[index]


def _tickets(db: Session, space_id: uuid.UUID, type_id: uuid.UUID | None, *, open_: bool,
             start: datetime | None = None, end: datetime | None = None) -> list[Ticket]:
    query = select(Ticket).where(Ticket.team_space_id == space_id)
    if type_id is not None:
        query = query.where(Ticket.ticket_type_id == type_id)
    if open_:
        query = query.where(Ticket.completed_at.is_(None))
    else:
        query = query.where(Ticket.completed_at >= start, Ticket.completed_at < end)
    return list(db.scalars(query.order_by(Ticket.number)).all())


def _weeks(calendar: BusinessCalendar, start: datetime, end: datetime) -> list[datetime]:
    """The Monday (00:00 company time) of every week that overlaps the period."""
    first = start.astimezone(calendar.tz)
    monday = (first - timedelta(days=first.weekday())).replace(hour=0, minute=0, second=0,
                                                                microsecond=0)
    weeks = []
    while monday < end:
        weeks.append(monday)
        monday = (monday + timedelta(days=7)).replace(tzinfo=calendar.tz)
    return weeks


# ---------- back-and-forth before work starts ----------


def rounds_before_work(db: Session, tickets: list[Ticket]) -> dict[uuid.UUID, dict[str, Any]]:
    """For each ticket: when work started (its first status change, or None), and the
    rounds (assigned back to the requester) and comments before then."""
    out: dict[uuid.UUID, dict[str, Any]] = {
        t.id: {"started_at": None, "rounds": 0, "comments": 0} for t in tickets}
    if not tickets:
        return out
    events = db.execute(
        select(TicketEvent.ticket_id, TicketEvent.kind, TicketEvent.data, TicketEvent.created_at)
        .where(TicketEvent.ticket_id.in_(list(out)),
               TicketEvent.kind.in_(("assigned", "commented", "status_changed")))
        .order_by(TicketEvent.id)
    ).all()
    for ticket_id, kind, data, at in events:
        row = out[ticket_id]
        if row["started_at"] is not None:
            continue
        if kind == "status_changed":
            row["started_at"] = at
        elif kind == "assigned" and (data or {}).get("to_requester"):
            row["rounds"] += 1
        elif kind == "commented":
            row["comments"] += 1
    return out


def _complete_share(rows: list[dict[str, Any]]) -> dict[str, Any]:
    started = [r for r in rows if r["started_at"] is not None]
    complete = sum(r["rounds"] == 0 for r in started)
    return {
        "filed": len(rows),
        "started": len(started),
        "arrived_complete": complete,
        "percent_arrived_complete": round(100 * complete / len(started), 1) if started else None,
        "median_rounds": statistics.median([r["rounds"] for r in started]) if started else None,
        "median_comments": (statistics.median([r["comments"] for r in started])
                            if started else None),
    }


def back_and_forth(db: Session, space: TeamSpace, start: datetime, end: datetime,
                   type_id: uuid.UUID | None, calendar: BusinessCalendar,
                   type_names: dict) -> dict[str, Any]:
    query = select(Ticket).where(Ticket.team_space_id == space.id, Ticket.created_at >= start,
                                 Ticket.created_at < end)
    if type_id is not None:
        query = query.where(Ticket.ticket_type_id == type_id)
    filed = list(db.scalars(query))
    measured = rounds_before_work(db, filed)
    rows = [{**measured[t.id], "ticket": t} for t in filed]
    by_type: dict[str, list] = {}
    for r in rows:
        by_type.setdefault(type_names.get(r["ticket"].ticket_type_id, ""), []).append(r)
    weeks = []
    for monday in _weeks(calendar, start, end):
        week_end = (monday + timedelta(days=7)).replace(tzinfo=calendar.tz)
        share = _complete_share([r for r in rows if monday <= r["ticket"].created_at < week_end])
        weeks.append({"week": monday.date().isoformat(), "started": share["started"],
                      "arrived_complete": share["arrived_complete"]})
    return {
        **_complete_share(rows),
        "by_type": [{"type": name, **_complete_share(group)}
                    for name, group in sorted(by_type.items())],
        "weeks": weeks,
    }


def team_report(db: Session, space: TeamSpace, start: datetime, end: datetime,
                type_id: uuid.UUID | None = None, at: datetime | None = None) -> dict[str, Any]:
    at = at or sla_service.now()  # via the module, so tests can fix the clock
    calendar = company_calendar(db)
    done = _tickets(db, space.id, type_id, open_=False, start=start, end=end)
    still_open = _tickets(db, space.id, type_id, open_=True)
    sla = measure_many(db, done + still_open, at, calendar)
    type_names = dict(db.execute(select(TicketType.id, TicketType.name)
                                 .where(TicketType.team_space_id == space.id)).all())

    to_complete = [_hours(calendar.business_seconds(t.created_at, t.completed_at)) for t in done]
    by_type = Counter(type_names.get(t.ticket_type_id, "") for t in done)

    ages = [calendar.working_days_between(t.created_at, at) for t in still_open]
    open_states = Counter(sla[t.id].state for t in still_open)

    measured = [t for t in done if sla[t.id].state in ("met", "missed")]
    met = sum(sla[t.id].state == "met" for t in measured)
    weeks = []
    for monday in _weeks(calendar, start, end):
        week_end = (monday + timedelta(days=7)).replace(tzinfo=calendar.tz)
        in_week = [t for t in measured if monday <= t.completed_at < week_end]
        weeks.append({
            "week": monday.date().isoformat(),
            "met": sum(sla[t.id].state == "met" for t in in_week),
            "missed": sum(sla[t.id].state == "missed" for t in in_week),
        })

    return {
        "team": {"id": str(space.id), "name": space.name, "acronym": space.acronym},
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "completion": {
            "count": len(done),
            "median_hours": statistics.median(to_complete) if to_complete else None,
            "p90_hours": _percentile(to_complete, 0.9),
            "by_type": [{"type": name, "count": n} for name, n in by_type.most_common()],
        },
        "open": {
            "count": len(still_open),
            "basket": sum(t.assignee_id is None for t in still_open),
            "by_status": [{"status": s, "count": n}
                          for s, n in Counter(t.status for t in still_open).most_common()],
            "by_sla": {state: open_states.get(state, 0) for state in SLA_OPEN_STATES},
            "by_age": [{"band": label, "count": sum(lo <= a and (hi is None or a < hi)
                                                    for a in ages)}
                       for label, lo, hi in AGE_BANDS],
        },
        "sla": {
            "met": met,
            "missed": len(measured) - met,
            "percent_met": round(100 * met / len(measured), 1) if measured else None,
            "weeks": weeks,
        },
        "back_and_forth": back_and_forth(db, space, start, end, type_id, calendar, type_names),
    }


def team_rows(db: Session, space: TeamSpace, start: datetime, end: datetime,
              type_id: uuid.UUID | None = None) -> list[Ticket]:
    """The tickets a team's CSV lists: open now, and completed in the period."""
    return (_tickets(db, space.id, type_id, open_=True)
            + _tickets(db, space.id, type_id, open_=False, start=start, end=end))


def company_report(db: Session, start: datetime, end: datetime,
                   at: datetime | None = None) -> list[dict[str, Any]]:
    """One row of numbers per team, for the company admin."""
    rows = []
    for space in db.scalars(select(TeamSpace).order_by(TeamSpace.name)):
        report = team_report(db, space, start, end, at=at)
        rows.append({
            "team": report["team"],
            "open": report["open"]["count"],
            "basket": report["open"]["basket"],
            "open_at_risk": report["open"]["by_sla"]["at_risk"],
            "open_breached": report["open"]["by_sla"]["breached"],
            "completed": report["completion"]["count"],
            "median_hours": report["completion"]["median_hours"],
            "sla_met": report["sla"]["met"],
            "sla_missed": report["sla"]["missed"],
            "percent_met": report["sla"]["percent_met"],
            "started": report["back_and_forth"]["started"],
            "percent_arrived_complete": report["back_and_forth"]["percent_arrived_complete"],
            "median_rounds": report["back_and_forth"]["median_rounds"],
        })
    return rows


# ---------- setup and continuity (company admin) ----------


def setup_timeline(db: Session, signed_up: datetime) -> list[dict[str, Any]]:
    """When the company reached each step of getting set up, from its sign-up."""
    first_sso = db.scalar(select(func.min(AuditLog.created_at))
                          .where(AuditLog.action == "sso.verified_and_enforced"))
    if first_sso is None:  # verified before this was recorded
        first_sso = db.scalar(select(func.min(SsoConfig.verified_at)))
    cross_team = db.scalar(select(func.min(Ticket.created_at)).where(
        Ticket.requester_team_id.is_not(None), Ticket.requester_team_id != Ticket.team_space_id))
    steps = [
        ("signed_up", "Signed up", signed_up),
        ("sso", "Single sign-on connected", first_sso),
        ("team_space", "First team space approved",
         db.scalar(select(func.min(TeamSpace.created_at)))),
        ("ticket", "First ticket filed", db.scalar(select(func.min(Ticket.created_at)))),
        ("cross_team", "First ticket between two teams", cross_team),
    ]
    return [{"step": key, "label": label, "at": at.isoformat() if at else None,
             "days_after_sign_up": round((at - signed_up).total_seconds() / 86400, 1)
             if at else None}
            for key, label, at in steps]


def stranded_tickets(db: Session) -> list[Ticket]:
    """Open tickets assigned to someone who can't work them: no longer active, or neither
    in the owning team nor its requester. Offboarding returns these to the basket, so this
    should always be empty."""
    active_ids = set(db.scalars(select(User.id).where(User.status == UserStatus.ACTIVE)))
    members = set(db.execute(select(TeamMembership.team_space_id, TeamMembership.user_id)).all())
    open_assigned = db.scalars(select(Ticket).where(
        Ticket.completed_at.is_(None), Ticket.assignee_id.is_not(None)).order_by(Ticket.code))
    return [t for t in open_assigned
            if t.assignee_id not in active_ids
            or ((t.team_space_id, t.assignee_id) not in members
                and t.assignee_id != t.requester_id)]


def continuity(db: Session, start: datetime, end: datetime) -> dict[str, Any]:
    removals = db.scalars(select(AuditLog.action).where(
        AuditLog.action.in_(("team.member_removed", "user.deactivated")),
        AuditLog.created_at >= start, AuditLog.created_at < end)).all()
    returned = db.scalars(select(TicketEvent.data).where(
        TicketEvent.kind == "assigned", TicketEvent.created_at >= start,
        TicketEvent.created_at < end)).all()
    reasons = Counter((d or {}).get("reason") for d in returned)
    stranded = stranded_tickets(db)
    return {
        "removed_from_team": sum(a == "team.member_removed" for a in removals),
        "left_company": sum(a == "user.deactivated" for a in removals),
        "returned_to_basket": reasons["left_team"] + reasons["left_company"],
        "stranded_now": len(stranded),
        "stranded_codes": [t.code for t in stranded][:20],
    }
