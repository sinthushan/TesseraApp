"""SLA warnings, checked by the worker every minute.

An open ticket that enters the last quarter of its SLA gets one "at risk" warning, and one
"breached" warning when time runs out (a ticket that jumps straight to breached gets only
that). Each is a history event (sla_at_risk / sla_breached) that queues an email to the
owning team. Nothing is sent while the ticket is with its requester: the clock is paused.

The same pass freezes the SLA result of tickets completed before results were frozen."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.sla import service as sla_service
from app.tenant.models import Ticket

LEVELS = {None: 0, "at_risk": 1, "breached": 2}


def check_slas(db: Session, at: datetime | None = None) -> int:
    """Record due SLA warnings and freeze old results. Returns how many warnings were
    recorded. The caller commits."""
    from app.tickets.service import record  # the ticket service imports app.sla

    at = at or sla_service.now()
    calendar = sla_service.company_calendar(db)

    unfrozen = db.scalars(select(Ticket).where(
        Ticket.completed_at.is_not(None), Ticket.sla_business_hours.is_not(None),
        Ticket.sla_met.is_(None)))
    for ticket in unfrozen:
        sla_service.freeze(db, ticket, calendar)

    open_tickets = list(db.scalars(select(Ticket).where(
        Ticket.completed_at.is_(None), Ticket.sla_business_hours.is_not(None),
        Ticket.sla_alerted.is_distinct_from("breached"))))
    results = sla_service.measure_many(db, open_tickets, at, calendar)
    recorded = 0
    for ticket in open_tickets:
        result = results[ticket.id]
        if result.paused or result.state not in ("at_risk", "breached"):
            continue
        if LEVELS[result.state] <= LEVELS[ticket.sla_alerted]:
            continue
        if result.state == "at_risk":
            record(db, ticket, None, "sla_at_risk", touch=False,
                   remaining_seconds=result.remaining_seconds,
                   due_at=result.due_at.isoformat() if result.due_at else None)
        else:
            record(db, ticket, None, "sla_breached", touch=False,
                   overdue_seconds=-(result.remaining_seconds or 0))
        ticket.sla_alerted = result.state
        recorded += 1
    return recorded
