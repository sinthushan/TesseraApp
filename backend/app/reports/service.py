"""Report figures. Numbers only: ticket content appears only in a team's own CSV export.

- Completion: tickets completed in the period, and the business hours from filing to
  completion (pauses included, so it compares across types with and without an SLA).
- Open now: by status, SLA state and age (working days since filing), and the basket.
- SLA adherence: of tickets completed in the period that had an SLA, how many met it, with a
  weekly trend (weeks start on Monday in the company's time zone)."""

import statistics
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.sla import service as sla_service
from app.sla.calendar import BusinessCalendar
from app.sla.service import company_calendar, measure_many
from app.tenant.models import TeamSpace, Ticket, TicketType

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
        })
    return rows
