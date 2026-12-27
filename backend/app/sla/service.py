"""SLAs for tickets in the database: the company's calendar, measuring many tickets with one
query for their history, and freezing a result when a ticket completes."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.sla.calendar import BusinessCalendar
from app.sla.clock import SlaResult, elapsed, measure
from app.tenant.models import Ticket, TicketEvent
from app.tenant.settings import DEFAULT_BUSINESS_HOURS, get_setting

STATES = ("none", "not_started", "on_track", "at_risk", "breached", "paused", "met", "missed")


def now() -> datetime:
    """The SLA clock's "now" (tests replace it to measure at a fixed moment)."""
    return datetime.now(UTC)


def company_calendar(db: Session) -> BusinessCalendar:
    return BusinessCalendar.from_setting(get_setting(db, "business_hours", DEFAULT_BUSINESS_HOURS))


def assigned_events(db: Session, ticket_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list]:
    by_ticket: dict[uuid.UUID, list] = defaultdict(list)
    if ticket_ids:
        for event in db.scalars(
            select(TicketEvent)
            .where(TicketEvent.ticket_id.in_(ticket_ids), TicketEvent.kind == "assigned")
            .order_by(TicketEvent.id)
        ):
            by_ticket[event.ticket_id].append(event)
    return by_ticket


def measure_many(db: Session, tickets: Sequence[Ticket], at: datetime | None = None,
                 calendar: BusinessCalendar | None = None) -> dict[uuid.UUID, SlaResult]:
    at = at or now()
    calendar = calendar or company_calendar(db)
    events = assigned_events(db, [t.id for t in tickets if t.sla_business_hours is not None])
    return {t.id: measure(t, events.get(t.id, []), calendar, at) for t in tickets}


def freeze(db: Session, ticket: Ticket, calendar: BusinessCalendar | None = None) -> None:
    """Save a completed ticket's SLA result, so later calendar edits never change it."""
    if ticket.completed_at is None or ticket.sla_business_hours is None:
        return
    calendar = calendar or company_calendar(db)
    events = assigned_events(db, [ticket.id]).get(ticket.id, [])
    spent = elapsed(ticket, events, calendar, ticket.completed_at)
    ticket.sla_elapsed_seconds = spent
    ticket.sla_met = spent <= ticket.sla_business_hours * 3600
