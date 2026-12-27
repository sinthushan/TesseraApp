"""Sending queued ticket emails, one company at a time.

A person's queued changes to one ticket are sent together once the oldest has waited the
batch window (TESSERA_NOTIFY_BATCH_SECONDS), so a comment, a status change and a reassignment
made within a couple of minutes arrive as one email. Rows are locked with SKIP LOCKED while
they're sent, so two workers never send the same email. A failed send is retried with
growing delays and given up after MAX_ATTEMPTS; the ticket itself is never affected.

Delivery is at least once: if the mail server accepts an email but the database commit that
marks it sent fails, it's sent again on the next pass."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import send_email
from app.notifications.render import render
from app.tenant.models import NotificationQueue as Q
from app.tenant.models import Ticket, TicketEvent, User, UserStatus

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 6
RETRY_MINUTES = (1, 5, 15, 60, 240)  # wait after the 1st, 2nd, ... failed attempt

_PENDING = and_(Q.sent_at.is_(None), Q.failed_at.is_(None))


def due_groups(db: Session, now: datetime) -> list[tuple]:
    """(user_id, ticket_id) pairs ready to send: the oldest change has waited the batch
    window, and no retry delay is still running for the group."""
    cutoff = now - timedelta(seconds=get_settings().notify_batch_seconds)
    return list(db.execute(
        select(Q.user_id, Q.ticket_id)
        .where(_PENDING)
        .group_by(Q.user_id, Q.ticket_id)
        .having(func.min(Q.created_at) <= cutoff,
                or_(func.max(Q.next_attempt_at).is_(None), func.max(Q.next_attempt_at) <= now))
        .order_by(func.min(Q.created_at))
    ).all())


def _give_up_or_retry(rows: list[Q], now: datetime, error: str) -> None:
    for row in rows:
        row.attempts += 1
        row.last_error = error[:500]
        if row.attempts >= MAX_ATTEMPTS:
            row.failed_at = now
        else:
            row.next_attempt_at = now + timedelta(minutes=RETRY_MINUTES[row.attempts - 1])


def deliver_due(db: Session, company_slug: str, now: datetime | None = None) -> int:
    """Send every due email for this company. Returns how many were sent."""
    now = now or datetime.now(UTC)
    groups = due_groups(db, now)
    db.rollback()  # end the read; each group below runs in its own transaction
    sent = 0
    for user_id, ticket_id in groups:
        rows = list(db.scalars(
            select(Q)
            .where(Q.user_id == user_id, Q.ticket_id == ticket_id, _PENDING, Q.created_at <= now)
            .order_by(Q.id)
            .with_for_update(skip_locked=True)
        ).all())
        if not rows:  # another worker has it, or already sent it
            db.rollback()
            continue
        user = db.get(User, user_id)
        ticket = db.get(Ticket, ticket_id)
        if user is None or ticket is None or user.status != UserStatus.ACTIVE:
            for row in rows:
                row.failed_at, row.last_error = now, "The recipient is no longer active."
            db.commit()
            continue
        events = list(db.scalars(
            select(TicketEvent)
            .where(TicketEvent.id.in_([r.ticket_event_id for r in rows]))
            .order_by(TicketEvent.id)
        ).all())
        try:
            subject, body = render(db, user, ticket, events, company_slug)
            send_email(user.email, subject, body)
        except Exception as exc:  # noqa: BLE001 - any failure is retried, never raised
            log.warning("Ticket email to user %s about %s failed: %s", user.id, ticket.code, exc)
            _give_up_or_retry(rows, now, f"{type(exc).__name__}: {exc}")
            db.commit()
            continue
        for row in rows:
            row.sent_at = now
            row.attempts += 1
        db.commit()
        sent += 1
    return sent
