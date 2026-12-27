"""Filing and reading tickets. Changes to a ticket (assign, status, comments, links) follow
in the same module; every change writes a TicketEvent (the history SLA reporting reads) and
an audit entry."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.teams import ticket_types
from app.teams.forms import FileField, parse_fields, validate_answers
from app.teams.statuses import effective_statuses
from app.tenant.audit import audit
from app.tenant.models import (
    Attachment,
    TeamSpace,
    Ticket,
    TicketEvent,
    TicketLink,
    TicketType,
    User,
)
from app.tickets.permissions import team_roles

MAX_TITLE = 200
MB = 1024 * 1024


class TicketError(ValueError):
    """A request that breaks a ticket rule (400)."""


class FieldErrors(TicketError):
    """Form answers that don't pass the type's form: {field key: message} (400)."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__("Some answers need attention.")
        self.errors = errors


class TicketNotFound(LookupError):
    """No such ticket (or ticket type) in this company (404)."""


class TicketForbidden(PermissionError):
    """The user can see the ticket but may not do this (403)."""


def now() -> datetime:
    return datetime.now(UTC)


def record(db: Session, ticket: Ticket, actor_id: uuid.UUID | None, kind: str, **data: Any) -> None:
    """Add a history event, bump updated_at, and mirror it into the company audit log."""
    at = now()
    db.add(TicketEvent(ticket_id=ticket.id, actor_id=actor_id, kind=kind, data=data,
                       created_at=at))
    ticket.updated_at = at
    audit(db, actor_id, f"ticket.{kind}", code=ticket.code, **data)


# ---------- filing ----------


def _requester_team(db: Session, requester: User, requested: uuid.UUID | None) -> uuid.UUID | None:
    roles = team_roles(db, requester.id)
    if requested is not None:
        if requested not in roles:
            raise TicketError("You can only file for a team you're in.")
        return requested
    if len(roles) > 1:
        raise TicketError("Choose which of your teams you're filing for.")
    return next(iter(roles), None)


def _claim_files(
    db: Session, requester: User, fields: list, cleaned: dict[str, Any]
) -> list[tuple[str, Attachment]]:
    """Each file answer is a list of attachment ids the requester uploaded and hasn't used
    yet. Returns (field key, attachment) pairs; raises FieldErrors if any isn't usable."""
    claimed: list[tuple[str, Attachment]] = []
    errors: dict[str, str] = {}
    for field in fields:
        if not isinstance(field, FileField) or field.key not in cleaned:
            continue
        try:
            ids = [uuid.UUID(str(v)) for v in cleaned[field.key]]
        except ValueError:
            errors[field.key] = "One of these files isn't available. Upload it again."
            continue
        rows = db.scalars(
            select(Attachment).where(
                Attachment.id.in_(ids),
                Attachment.uploaded_by == requester.id,
                Attachment.ticket_id.is_(None),
            )
        ).all()
        if len(rows) != len(set(ids)):
            errors[field.key] = "One of these files isn't available. Upload it again."
            continue
        too_big = [a for a in rows if a.size > field.max_size_mb * MB]
        if too_big:
            errors[field.key] = f"{too_big[0].filename} is larger than {field.max_size_mb} MB."
            continue
        cleaned[field.key] = [str(i) for i in ids]
        claimed += [(field.key, a) for a in rows]
    if errors:
        raise FieldErrors(errors)
    return claimed


def _next_code(db: Session, space_id: uuid.UUID) -> tuple[int, str]:
    """Take the owning team's next number. One UPDATE ... RETURNING increments in the
    database (concurrent filings queue on the row), so no two tickets get the same number,
    whatever this session has cached. After 9999 it keeps counting: OPS-10000."""
    taken, acronym = db.execute(
        update(TeamSpace)
        .where(TeamSpace.id == space_id)
        .values(next_ticket_number=TeamSpace.next_ticket_number + 1)
        .returning(TeamSpace.next_ticket_number - 1, TeamSpace.acronym)
        .execution_options(synchronize_session=False)
    ).one()
    return taken, f"{acronym}-{taken:04d}"


def create_ticket(
    db: Session,
    requester: User,
    *,
    ticket_type_id: uuid.UUID,
    title: str,
    answers: dict[str, Any],
    requester_team_id: uuid.UUID | None = None,
    link_codes: Iterable[str] = (),
) -> Ticket:
    ticket_type = db.get(TicketType, ticket_type_id)
    if ticket_type is None or ticket_type.archived_at is not None:
        raise TicketNotFound("That ticket type doesn't exist or is no longer in use.")
    title = title.strip()
    if not 1 <= len(title) <= MAX_TITLE:
        raise FieldErrors({"title": f"Give the ticket a title (up to {MAX_TITLE} characters)."})
    team_id = _requester_team(db, requester, requester_team_id)

    form = ticket_types.form(db, ticket_type)
    fields = parse_fields(form.fields)
    cleaned, errors = validate_answers(fields, answers)
    if errors:
        raise FieldErrors(errors)
    claimed = _claim_files(db, requester, fields, cleaned)
    links = [find(db, c) for c in dict.fromkeys(c.strip().upper() for c in link_codes)]
    for linked in links:
        if linked.team_space_id != ticket_type.team_space_id:
            raise TicketError(f"{linked.code} belongs to another team, so it can't be linked.")

    space = db.get(TeamSpace, ticket_type.team_space_id)
    assert space is not None  # foreign key
    _, statuses = effective_statuses(db, space)
    number, code = _next_code(db, space.id)
    at = now()
    ticket = Ticket(
        team_space_id=space.id, number=number, code=code, ticket_type_id=ticket_type.id,
        form_version=form.version, title=title, answers=cleaned, requester_id=requester.id,
        requester_team_id=team_id, status=statuses[0]["name"],
        sla_business_hours=ticket_type.sla_business_hours,
        sla_clock_start=ticket_type.sla_clock_start, created_at=at, updated_at=at,
    )
    db.add(ticket)
    db.flush()
    for key, attachment in claimed:
        attachment.ticket_id, attachment.field_key = ticket.id, key
    record(db, ticket, requester.id, "created", type=ticket_type.name,
           form_version=form.version)
    for linked in links:
        add_link_unchecked(db, ticket, linked, requester)
    return ticket


# ---------- reading ----------


def find(db: Session, code: str) -> Ticket:
    ticket = db.scalars(select(Ticket).where(Ticket.code == code.strip().upper())).first()
    if ticket is None:
        raise TicketNotFound(f"There's no ticket {code.strip().upper()}.")
    return ticket


def visible_filter(user: User, team_ids: Iterable[uuid.UUID]):
    """SQL condition: tickets this user can see in full."""
    teams = list(team_ids)
    return or_(
        Ticket.requester_id == user.id,
        Ticket.team_space_id.in_(teams),
        Ticket.requester_team_id.in_(teams),
    )


VIEWS = ("assigned", "waiting_on_me", "requested", "team", "filed_by_team")


def list_tickets(
    db: Session,
    user: User,
    *,
    view: str,
    team_id: uuid.UUID | None = None,
    state: str = "open",
    basket: bool = False,
    q: str = "",
    limit: int = 100,
) -> list[Ticket]:
    """The lists people work from. "team" is a team's own queue (tickets it owns);
    "filed_by_team" is what a team has asked other teams for. Both need team membership."""
    roles = team_roles(db, user.id)
    query = select(Ticket).where(visible_filter(user, roles))
    if view == "assigned":
        query = query.where(Ticket.assignee_id == user.id, Ticket.requester_id != user.id)
    elif view == "waiting_on_me":
        query = query.where(Ticket.assignee_id == user.id, Ticket.requester_id == user.id)
    elif view == "requested":
        query = query.where(Ticket.requester_id == user.id)
    elif view in ("team", "filed_by_team"):
        if team_id is None or team_id not in roles:
            raise TicketNotFound("This team space doesn't exist, or you're not in it.")
        column = Ticket.team_space_id if view == "team" else Ticket.requester_team_id
        query = query.where(column == team_id)
    else:
        raise TicketError(f"Unknown list: {view}.")

    if state == "open":
        query = query.where(Ticket.completed_at.is_(None))
    elif state == "completed":
        query = query.where(Ticket.completed_at.is_not(None))
    if basket:
        query = query.where(Ticket.assignee_id.is_(None))
    if q.strip():
        term = q.strip().lower()
        query = query.where(
            or_(func.lower(Ticket.title).contains(term, autoescape=True),
                func.lower(Ticket.code) == term)
        )
    order = Ticket.completed_at.desc() if state == "completed" else Ticket.created_at.desc()
    return list(db.scalars(query.order_by(order).limit(limit)))


def search_team_tickets(db: Session, space_id: uuid.UUID, q: str, limit: int = 20) -> list[Ticket]:
    """For the link picker: every ticket the team owns, by code or title. Open to anyone in
    the company (codes and titles aren't confidential: PRD, sensitive cases out of scope)."""
    query = select(Ticket).where(Ticket.team_space_id == space_id)
    if q.strip():
        term = q.strip().lower()
        query = query.where(
            or_(func.lower(Ticket.title).contains(term, autoescape=True),
                func.lower(Ticket.code).startswith(term, autoescape=True))
        )
    return list(db.scalars(query.order_by(Ticket.number.desc()).limit(limit)))


def people(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, dict[str, Any]]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    users = db.scalars(select(User).where(User.id.in_(wanted)))
    return {
        u.id: {"id": str(u.id), "display_name": u.display_name or u.email, "email": u.email,
               "active": u.status.value == "active"}
        for u in users
    }


def spaces(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, dict[str, Any]]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(select(TeamSpace).where(TeamSpace.id.in_(wanted)))
    return {s.id: {"id": str(s.id), "name": s.name, "acronym": s.acronym} for s in rows}


def summary(ticket: Ticket, team: dict[str, Any]) -> dict[str, Any]:
    """What anyone in the company may see: code, title, status, team."""
    return {"code": ticket.code, "title": ticket.title, "status": ticket.status,
            "completed": ticket.completed_at is not None, "team": team}


def rows(db: Session, tickets: list[Ticket]) -> list[dict[str, Any]]:
    """List rows, with people and teams looked up in one query each."""
    who = people(db, [x for t in tickets for x in (t.requester_id, t.assignee_id)])
    teams = spaces(db, [x for t in tickets for x in (t.team_space_id, t.requester_team_id)])
    types = dict(db.execute(
        select(TicketType.id, TicketType.name).where(
            TicketType.id.in_({t.ticket_type_id for t in tickets}))
    ).all()) if tickets else {}
    return [
        {
            **summary(t, teams[t.team_space_id]),
            "type": types.get(t.ticket_type_id, ""),
            "requester": who.get(t.requester_id),
            "requester_team": teams.get(t.requester_team_id) if t.requester_team_id else None,
            "assignee": who.get(t.assignee_id) if t.assignee_id else None,
            "created_at": t.created_at.isoformat(),
            "updated_at": t.updated_at.isoformat(),
        }
        for t in tickets
    ]


# ---------- links ----------


def _pair(a: Ticket, b: Ticket) -> tuple[uuid.UUID, uuid.UUID]:
    return (a.id, b.id) if a.id < b.id else (b.id, a.id)


def add_link_unchecked(db: Session, ticket: Ticket, other: Ticket, actor: User) -> bool:
    """Link two tickets of the same team (the caller has checked permission). Returns False
    if they were already linked. Recorded on both tickets: a link shows at both ends."""
    if other.id == ticket.id:
        raise TicketError("A ticket can't be linked to itself.")
    if other.team_space_id != ticket.team_space_id:
        raise TicketError(f"{other.code} belongs to another team, so it can't be linked.")
    a, b = _pair(ticket, other)
    if db.get(TicketLink, (a, b)) is not None:
        return False
    db.add(TicketLink(ticket_a=a, ticket_b=b, created_by=actor.id, created_at=now()))
    record(db, ticket, actor.id, "linked", other=other.code)
    record(db, other, actor.id, "linked", other=ticket.code)
    return True


def linked_tickets(db: Session, ticket: Ticket) -> list[Ticket]:
    ids = [
        b if a == ticket.id else a
        for a, b in db.execute(
            select(TicketLink.ticket_a, TicketLink.ticket_b).where(
                or_(TicketLink.ticket_a == ticket.id, TicketLink.ticket_b == ticket.id)
            )
        ).all()
    ]
    if not ids:
        return []
    return list(db.scalars(select(Ticket).where(Ticket.id.in_(ids)).order_by(Ticket.number)))
