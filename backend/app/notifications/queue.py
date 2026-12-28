"""Queueing ticket emails in the same transaction as the change.

`note_event` (called by the ticket service for every history event) only remembers the
event. Just before the transaction commits, each remembered event is queued for the ticket's
requester and its assignee *as they are at the end of the change*: when an assignee hands a
ticket on with a note, the new assignee gets the note too. If the transaction rolls back,
nothing is queued."""

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.notifications.preferences import effective
from app.tenant.models import (
    NotificationQueue,
    TeamMembership,
    TeamRole,
    Ticket,
    TicketEvent,
    User,
    UserStatus,
)

# History event kind -> the email preference that covers it. Other kinds (created, linked,
# unlinked) send no email.
EMAIL_FOR = {
    "status_changed": "status_changed",
    "assigned": "assignee_changed",
    "commented": "comment_added",
    "sla_at_risk": "sla_warnings",
    "sla_breached": "sla_warnings",
}
SLA_KINDS = ("sla_at_risk", "sla_breached")

_PENDING = "tessera_notify_pending"


def note_event(db: Session, ticket: Ticket, ticket_event: TicketEvent) -> None:
    if ticket_event.kind in EMAIL_FOR:
        db.info.setdefault(_PENDING, []).append((ticket, ticket_event))


def pending_snapshot(db: Session) -> list:
    """The emails noted so far in this transaction, before a step that may be undone."""
    return list(db.info.get(_PENDING, []))


def restore_pending(db: Session, snapshot: list) -> None:
    """After undoing a step (a savepoint rolled back), forget the emails it noted and keep
    everyone else's."""
    db.info[_PENDING] = list(snapshot)


def recipients(db: Session, ticket: Ticket, kind: str = "") -> list[User]:
    """The requester and the current assignee: active, once each. SLA warnings go to the
    owning team instead: the assignee if they're in it, otherwise the team's admins."""
    if kind in SLA_KINDS:
        in_team = ticket.assignee_id is not None and db.get(
            TeamMembership, (ticket.team_space_id, ticket.assignee_id)) is not None
        if in_team:
            ids = [ticket.assignee_id]
        else:
            ids = list(db.scalars(select(TeamMembership.user_id).where(
                TeamMembership.team_space_id == ticket.team_space_id,
                TeamMembership.role == TeamRole.TEAM_ADMIN)))
    else:
        ids = [i for i in (ticket.requester_id, ticket.assignee_id) if i is not None]
    users = [db.get(User, i) for i in dict.fromkeys(ids)]
    return [u for u in users if u is not None and u.status == UserStatus.ACTIVE]


def _queue_pending(db: Session) -> None:
    pending = db.info.pop(_PENDING, [])
    if not pending:
        return
    db.flush()  # gives the new history events their ids
    wanted: dict = {}  # (user id, email) -> bool, so preferences are read once per person
    for ticket, ticket_event in pending:
        email = EMAIL_FOR[ticket_event.kind]
        for user in recipients(db, ticket, ticket_event.kind):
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
