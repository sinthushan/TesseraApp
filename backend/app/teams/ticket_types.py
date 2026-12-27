"""Ticket types: what other teams can file against a team.

Each type has a name, a description, an optional SLA ("complete within N business hours",
with the clock starting when the ticket is requested or when it's first assigned to the
owning team) and a versioned intake form. Saving a changed form adds a new version; old
versions are never edited, so a ticket always shows the form it was filed with. Types are
archived, never deleted, because tickets point at them.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.teams.forms import FormField, dump_fields
from app.tenant.audit import audit
from app.tenant.models import SlaClockStart, TeamSpace, TicketType, TicketTypeForm, User


class TicketTypeError(ValueError):
    """A rule was broken. The message is safe to show to the user."""


class TicketTypeNotFound(LookupError):
    pass


def list_for_space(db: Session, space: TeamSpace, *, include_archived: bool) -> list[TicketType]:
    query = select(TicketType).where(TicketType.team_space_id == space.id)
    if not include_archived:
        query = query.where(TicketType.archived_at.is_(None))
    return list(db.scalars(query.order_by(TicketType.archived_at.isnot(None),
                                          func.lower(TicketType.name))))


def get(db: Session, space: TeamSpace, type_id: uuid.UUID) -> TicketType:
    ticket_type = db.get(TicketType, type_id)
    if ticket_type is None or ticket_type.team_space_id != space.id:
        raise TicketTypeNotFound("Ticket type not found")
    return ticket_type


def form(db: Session, ticket_type: TicketType, version: int | None = None) -> TicketTypeForm:
    return db.get_one(
        TicketTypeForm, (ticket_type.id, version or ticket_type.current_form_version)
    )


def versions(db: Session, ticket_type: TicketType) -> list[TicketTypeForm]:
    return list(
        db.scalars(
            select(TicketTypeForm)
            .where(TicketTypeForm.ticket_type_id == ticket_type.id)
            .order_by(TicketTypeForm.version.desc())
        )
    )


def _check_name_free(db: Session, space: TeamSpace, name: str, except_id=None) -> None:
    query = select(TicketType.id).where(
        TicketType.team_space_id == space.id,
        TicketType.archived_at.is_(None),
        func.lower(TicketType.name) == name.lower(),
    )
    if except_id is not None:
        query = query.where(TicketType.id != except_id)
    if db.scalars(query).first() is not None:
        raise TicketTypeError(f"{space.name} already has a ticket type called {name}.")


def create(
    db: Session,
    space: TeamSpace,
    actor: User,
    *,
    name: str,
    description: str,
    sla_business_hours: int | None,
    sla_clock_start: SlaClockStart,
    fields: list[FormField],
) -> TicketType:
    name = name.strip()
    _check_name_free(db, space, name)
    ticket_type = TicketType(
        team_space_id=space.id,
        name=name,
        description=description.strip(),
        sla_business_hours=sla_business_hours,
        sla_clock_start=sla_clock_start,
        current_form_version=1,
        created_by=actor.id,
    )
    db.add(ticket_type)
    db.flush()
    db.add(TicketTypeForm(ticket_type_id=ticket_type.id, version=1, fields=dump_fields(fields),
                          created_by=actor.id))
    audit(db, actor.id, "ticket_type.created", team=space.acronym, ticket_type=name)
    return ticket_type


def update(
    db: Session,
    space: TeamSpace,
    ticket_type: TicketType,
    actor: User,
    *,
    name: str,
    description: str,
    sla_business_hours: int | None,
    sla_clock_start: SlaClockStart,
    fields: list[FormField],
) -> TicketType:
    if ticket_type.archived_at is not None:
        raise TicketTypeError("This ticket type is archived and can't be changed.")
    name = name.strip()
    _check_name_free(db, space, name, except_id=ticket_type.id)
    ticket_type.name = name
    ticket_type.description = description.strip()
    ticket_type.sla_business_hours = sla_business_hours
    ticket_type.sla_clock_start = sla_clock_start

    new_fields = dump_fields(fields)
    if new_fields != form(db, ticket_type).fields:
        ticket_type.current_form_version += 1
        db.add(TicketTypeForm(ticket_type_id=ticket_type.id,
                              version=ticket_type.current_form_version, fields=new_fields,
                              created_by=actor.id))
    audit(db, actor.id, "ticket_type.updated", team=space.acronym, ticket_type=name,
          form_version=ticket_type.current_form_version)
    return ticket_type


def archive(db: Session, space: TeamSpace, ticket_type: TicketType, actor: User) -> None:
    if ticket_type.archived_at is None:
        ticket_type.archived_at = datetime.now(UTC)
        audit(db, actor.id, "ticket_type.archived", team=space.acronym,
              ticket_type=ticket_type.name)
