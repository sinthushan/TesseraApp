"""Queueing ticket emails in the same transaction as the change.

`note_event` (called by the ticket service for every history event) only remembers the
event. Just before the transaction commits, each remembered event is queued for the ticket's
requester and its assignee *as they are at the end of the change*: when an assignee hands a
ticket on with a note, the new assignee gets the note too. If the transaction rolls back,
nothing is queued."""

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.notifications.preferences import effective
from app.tenant.models import NotificationQueue, Ticket, TicketEvent, User, UserStatus

# History event kind -> the email preference that covers it. Other kinds (created, linked,
# unlinked) send no email.
EMAIL_FOR = {
    "status_changed": "status_changed",
    "assigned": "assignee_changed",
    "commented": "comment_added",
}

_PENDING = "tessera_notify_pending"


def note_event(db: Session, ticket: Ticket, ticket_event: TicketEvent) -> None:
    if ticket_event.kind in EMAIL_FOR:
        db.info.setdefault(_PENDING, []).append((ticket, ticket_event))


def recipients(db: Session, ticket: Ticket) -> list[User]:
    """The requester and the current assignee: active, once each."""
    ids = dict.fromkeys(i for i in (ticket.requester_id, ticket.assignee_id) if i is not None)
    users = [db.get(User, i) for i in ids]
    return [u for u in users if u is not None and u.status == UserStatus.ACTIVE]


def _queue_pending(db: Session) -> None:
    pending = db.info.pop(_PENDING, [])
    if not pending:
        return
    db.flush()  # gives the new history events their ids
    wanted: dict = {}  # (user id, email) -> bool, so preferences are read once per person
    for ticket, ticket_event in pending:
        email = EMAIL_FOR[ticket_event.kind]
        for user in recipients(db, ticket):
            if user.id not in wanted:
                wanted[user.id] = {e: v["enabled"] for e, v in effective(db, user.id).items()}
            if wanted[user.id][email]:
                db.add(NotificationQueue(user_id=user.id, ticket_id=ticket.id,
                                         ticket_event_id=ticket_event.id,
                                         created_at=ticket_event.created_at))


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    _queue_pending(session)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_PENDING, None)
