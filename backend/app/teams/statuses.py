"""Which statuses a team's tickets use, and editing the team's own list.

Under a company status policy every team uses the company list. Without one, each team
uses its own list (seeded from the company list when the team was created). Team lists are
kept while a policy is on, so turning it off again restores each team's choices.

Edits keep each status's row id, so a rename is known to be a rename (not a removal plus
an addition). Tickets store their status by name: a rename is carried onto the team's
tickets in the same transaction, and a status that open tickets are in can't be removed.
"""

from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.tenant.audit import audit
from app.tenant.models import StatusDefinition, TeamSpace, TeamStatus, Ticket, User
from app.tenant.settings import COMPLETED, normalize_status_names, status_policy_enforced


class StatusError(ValueError):
    """A rule was broken. The message is safe to show to the user."""


@dataclass
class StatusItem:
    id: int | None  # an existing status of this team (keep or rename), or None for a new one
    name: str


def team_statuses(db: Session, space: TeamSpace) -> list[TeamStatus]:
    return list(
        db.scalars(
            select(TeamStatus)
            .where(TeamStatus.team_space_id == space.id)
            .order_by(TeamStatus.position)
        )
    )


def effective_statuses(db: Session, space: TeamSpace) -> tuple[str, list[dict]]:
    """("company" | "team", [{id, name, is_done, is_protected}]) in display order."""
    if status_policy_enforced(db):
        rows = db.scalars(select(StatusDefinition).order_by(StatusDefinition.position)).all()
        source = "company"
    else:
        rows = team_statuses(db, space)
        source = "team"
    return source, [
        {"id": r.id, "name": r.name, "is_done": r.is_done, "is_protected": r.is_protected}
        for r in rows
    ]


def replace_team_statuses(
    db: Session, space: TeamSpace, items: list[StatusItem], actor: User
) -> None:
    if status_policy_enforced(db):
        raise StatusError(
            "Your company uses one status list for every team. Ask a company admin to change it."
        )
    try:
        names = normalize_status_names([i.name for i in items])
    except ValueError as exc:
        raise StatusError(str(exc)) from exc

    existing = {s.id: s for s in team_statuses(db, space)}
    kept_ids = [i.id for i in items if i.id is not None]
    if len(set(kept_ids)) != len(kept_ids) or not set(kept_ids) <= existing.keys():
        raise StatusError("The status list changed while you were editing. Reload and try again.")
    for status in existing.values():
        if status.is_protected and status.id not in kept_ids:
            raise StatusError(f"The {COMPLETED} status is mandatory and can't be removed.")

    removed = existing.keys() - set(kept_ids)
    for status_id in removed:
        name = existing[status_id].name
        in_use = db.scalar(
            select(func.count()).where(
                Ticket.team_space_id == space.id,
                Ticket.completed_at.is_(None),
                Ticket.status == name,
            )
        )
        if in_use:
            tickets = "ticket is" if in_use == 1 else "tickets are"
            raise StatusError(
                f"{in_use} open {tickets} in {name}. Move them to another status first."
            )
    old_names = {status_id: existing[status_id].name for status_id in kept_ids}

    # Removed statuses go first, so a new status may reuse a removed one's name.
    for status_id in removed:
        db.delete(existing[status_id])
    db.flush()
    # Park kept rows on temporary names, so swapping two names can't trip the unique index.
    for status_id in kept_ids:
        existing[status_id].name = f"__renaming_{status_id}"
    db.flush()
    for position, (item, name) in enumerate(zip(items, names, strict=True)):
        if item.id is None:
            db.add(TeamStatus(team_space_id=space.id, name=name, position=position))
            continue
        status = existing[item.id]
        if status.is_protected and name != COMPLETED:
            raise StatusError(f"The {COMPLETED} status can't be renamed.")
        status.name, status.position = name, position
        if old_names[item.id] != name:
            db.execute(
                update(Ticket)
                .where(Ticket.team_space_id == space.id, Ticket.status == old_names[item.id])
                .values(status=name)
            )
    audit(db, actor.id, "team.statuses_changed", team=space.acronym, statuses=names)
