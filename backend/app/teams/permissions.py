"""Who may see and change a team space.

- Team members (and company admins) see the space: members, statuses, ticket type settings.
- Team admins of *this* space, and company admins, change it.
- Any active user in the company can list a space's active ticket types (to file tickets).
A space that doesn't exist and one the user may not see both answer 404, so the API never
confirms which spaces exist to people outside them.
"""

import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.tenant.context import get_tenant_db
from app.tenant.models import TeamMembership, TeamRole, TeamSpace, User, UserRole

NOT_FOUND = HTTPException(status_code=404, detail="Team space not found")


@dataclass
class TeamContext:
    space: TeamSpace
    user: User
    team_role: TeamRole | None  # None: not a member of this space

    @property
    def is_company_admin(self) -> bool:
        return self.user.role == UserRole.COMPANY_ADMIN

    @property
    def can_view(self) -> bool:
        return self.team_role is not None or self.is_company_admin

    @property
    def can_manage(self) -> bool:
        return self.team_role == TeamRole.TEAM_ADMIN or self.is_company_admin


def team_context(
    space_id: uuid.UUID,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> TeamContext:
    space = db.get(TeamSpace, space_id)
    if space is None:
        raise NOT_FOUND
    membership = db.get(TeamMembership, (space_id, user.id))
    return TeamContext(space, user, membership.role if membership else None)


def require_team_member(ctx: TeamContext = Depends(team_context)) -> TeamContext:  # noqa: B008
    if not ctx.can_view:
        raise NOT_FOUND
    return ctx


def require_team_manager(ctx: TeamContext = Depends(team_context)) -> TeamContext:  # noqa: B008
    if not ctx.can_view:
        raise NOT_FOUND
    if not ctx.can_manage:
        raise HTTPException(status_code=403, detail="Only this team's admins can do that.")
    return ctx
