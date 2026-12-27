"""A ticket's SLA, worked out from its history.

The clock starts when the ticket is requested or when it's first assigned to a member of
the owning team (the ticket type's choice, snapshotted at filing). It pauses only while the
ticket is assigned back to its requester, and stops at Completed. Elapsed time is measured
on the company's business hours. A completed ticket's result is frozen on the ticket
(sla_elapsed_seconds, sla_met) and returned as stored, so later calendar edits never change
past results."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.sla.calendar import BusinessCalendar

AT_RISK_SHARE = 0.25  # at risk in the last quarter of the SLA


@dataclass(frozen=True)
class SlaResult:
    # none | not_started | on_track | at_risk | breached | paused | met | missed
    state: str
    target_seconds: int | None = None
    elapsed_seconds: int = 0
    remaining_seconds: int | None = None
    due_at: datetime | None = None
    paused: bool = False
    started_at: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "target_seconds": self.target_seconds,
            "elapsed_seconds": self.elapsed_seconds,
            "remaining_seconds": self.remaining_seconds,
            "due_at": self.due_at.isoformat() if self.due_at else None,
            "paused": self.paused,
            "started_at": self.started_at.isoformat() if self.started_at else None,
        }


def pauses(assigned_events: Iterable[Any]) -> list[tuple[datetime, datetime | None]]:
    """Periods the ticket spent with its requester: from an assignment to the requester until
    the next assignment (None = still with them)."""
    result: list[tuple[datetime, datetime | None]] = []
    opened: datetime | None = None
    for event in sorted(assigned_events, key=lambda e: (e.created_at, getattr(e, "id", 0))):
        if opened is not None:
            result.append((opened, event.created_at))
            opened = None
        if (event.data or {}).get("to_requester"):
            opened = event.created_at
    if opened is not None:
        result.append((opened, None))
    return result


def clock_start(ticket: Any) -> datetime | None:
    start = getattr(ticket.sla_clock_start, "value", ticket.sla_clock_start)
    return ticket.created_at if start == "requested" else ticket.first_assigned_at


def elapsed(ticket: Any, assigned_events: Iterable[Any], calendar: BusinessCalendar,
            now: datetime) -> int:
    """Business seconds on the clock: from its start to completion (or now), minus pauses."""
    start = clock_start(ticket)
    if start is None:
        return 0
    end = ticket.completed_at or now
    total = calendar.business_seconds(start, end)
    for p_start, p_end in pauses(assigned_events):
        total -= calendar.business_seconds(max(p_start, start), min(p_end or end, end))
    return max(total, 0)


def measure(ticket: Any, assigned_events: Iterable[Any], calendar: BusinessCalendar,
            now: datetime) -> SlaResult:
    if ticket.sla_business_hours is None:
        return SlaResult("none")
    target = ticket.sla_business_hours * 3600
    start = clock_start(ticket)

    if ticket.completed_at is not None:
        if ticket.sla_met is not None:  # frozen at completion
            spent = ticket.sla_elapsed_seconds or 0
        else:  # completed before results were frozen: measured with today's calendar
            spent = elapsed(ticket, assigned_events, calendar, now)
        met = ticket.sla_met if ticket.sla_met is not None else spent <= target
        return SlaResult("met" if met else "missed", target, spent, target - spent,
                         started_at=start)

    if start is None:
        return SlaResult("not_started", target, 0, target)

    events = list(assigned_events)
    spent = elapsed(ticket, events, calendar, now)
    remaining = target - spent
    periods = pauses(events)
    paused = bool(periods) and periods[-1][1] is None
    if remaining < 0:
        state = "breached"
    elif paused:
        state = "paused"
    elif remaining <= target * AT_RISK_SHARE:
        state = "at_risk"
    else:
        state = "on_track"
    due = None
    if state in ("on_track", "at_risk"):
        due = calendar.add_business_seconds(now, remaining)
    return SlaResult(state, target, spent, remaining, due, paused, start)
