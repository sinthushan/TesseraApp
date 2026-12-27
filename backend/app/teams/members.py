"""Team membership: add people, change their team role, remove them.

Functions change the session but don't commit. Every change is audited. A team always
keeps at least one team admin, so the space can't be left without someone to run it.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.tenant.audit import audit
from app.tenant.models import TeamMembership, TeamRole, TeamSpace, User, UserStatus


class MembershipError(ValueError):
    """A rule was broken. The message is safe to show to the user."""


class MemberNotFound(LookupError):
    pass


def list_members(db: Session, space: TeamSpace) -> list[tuple[User, TeamMembership]]:
    rows = db.execute(
        select(User, TeamMembership)
        .join(TeamMembership, TeamMembership.user_id == User.id)
        .where(TeamMembership.team_space_id == space.id)
        .order_by(TeamMembership.role.desc(), func.lower(User.display_name))
    ).all()
    return [(user, membership) for user, membership in rows]


def add_member(
    db: Session, space: TeamSpace, user_id: uuid.UUID, actor: User, role: TeamRole
) -> TeamMembership:
    user = db.get(User, user_id)
    # Only people the company admin has approved: seats stay under company control.
    if user is None or user.status != UserStatus.ACTIVE:
        raise MembershipError("Only active people in your company can be added.")
    if db.get(TeamMembership, (space.id, user.id)) is not None:
        raise MembershipError(f"{user.display_name} is already in {space.name}.")
    membership = TeamMembership(team_space_id=space.id, user_id=user.id, role=role)
    db.add(membership)
    audit(db, actor.id, "team.member_added", team=space.acronym, user_id=str(user.id),
          email=user.email, role=role.value)
    return membership


def _membership(db: Session, space: TeamSpace, user_id: uuid.UUID) -> TeamMembership:
    membership = db.get(TeamMembership, (space.id, user_id))
    if membership is None:
        raise MemberNotFound("That person isn't in this team.")
    return membership


def _other_team_admins(db: Session, space: TeamSpace, user_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(TeamMembership)
        .where(
            TeamMembership.team_space_id == space.id,
            TeamMembership.role == TeamRole.TEAM_ADMIN,
            TeamMembership.user_id != user_id,
        )
    ) or 0


def set_role(
    db: Session, space: TeamSpace, user_id: uuid.UUID, role: TeamRole, actor: User
) -> TeamMembership:
    membership = _membership(db, space, user_id)
    if membership.role == role:
        return membership
    if membership.role == TeamRole.TEAM_ADMIN and _other_team_admins(db, space, user_id) == 0:
        raise MembershipError("A team needs at least one team admin. Promote someone else first.")
    membership.role = role
    audit(db, actor.id, "team.member_role_changed", team=space.acronym, user_id=str(user_id),
          role=role.value)
    return membership


def remove_from_team(
    db: Session, space: TeamSpace, user_id: uuid.UUID, actor: User | None, *,
    leaving_company: bool = False,
) -> None:
    """Take someone out of a team. The one place membership ends, whether a team admin
    removes them or they leave the company. Their open tickets owned by this team go back
    to the team's basket.

    When the person is leaving the company, the last-admin rule doesn't apply: the company
    admin can promote someone afterwards, and blocking the departure would be worse."""
    membership = _membership(db, space, user_id)
    if (
        not leaving_company
        and membership.role == TeamRole.TEAM_ADMIN
        and _other_team_admins(db, space, user_id) == 0
    ):
        raise MembershipError("A team needs at least one team admin. Promote someone else first.")
    db.delete(membership)
    from app.tickets.service import return_to_basket  # tickets build on teams, not v.v.

    return_to_basket(db, user_id, actor, reason="left_team", team_space_id=space.id)
    audit(db, actor.id if actor else None, "team.member_removed", team=space.acronym,
          user_id=str(user_id), leaving_company=leaving_company)


def remove_from_all_teams(db: Session, user_id: uuid.UUID, actor: User) -> None:
    spaces = db.scalars(
        select(TeamSpace)
        .join(TeamMembership, TeamMembership.team_space_id == TeamSpace.id)
        .where(TeamMembership.user_id == user_id)
    ).all()
    for space in spaces:
        remove_from_team(db, space, user_id, actor, leaving_company=True)
