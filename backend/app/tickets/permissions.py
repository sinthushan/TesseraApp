"""Who can see and change a ticket (PRD: "Who can see a ticket", "Who can change a ticket").

See:    the requester, members of the team they filed for, members of the owning team.
        Everyone else in the company sees only the code, title and status (they can find
        tickets by title when linking, and may click a link to one).
Change: only the current assignee, while the ticket is open. Assigning is wider: anyone in
        the owning team can pick up a ticket from the basket, and the owning team's admins
        can always reassign. A requester the ticket was assigned back to may comment, link
        and send it back, but not change its status.
Company admins follow the same rules: no blanket access to ticket content.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.tenant.models import TeamMembership, TeamRole, Ticket, User


def team_roles(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, TeamRole]:
    """{team_space_id: role} for every team the user is in."""
    rows = db.execute(
        select(TeamMembership.team_space_id, TeamMembership.role).where(
            TeamMembership.user_id == user_id
        )
    ).all()
    return {space_id: role for space_id, role in rows}


@dataclass(frozen=True)
class TicketAccess:
    ticket: Ticket
    user: User
    owning_role: TeamRole | None  # the user's role in the owning team, if a member
    in_requester_team: bool

    @property
    def is_requester(self) -> bool:
        return self.ticket.requester_id == self.user.id

    @property
    def in_owning_team(self) -> bool:
        return self.owning_role is not None

    @property
    def can_view(self) -> bool:
        return self.is_requester or self.in_owning_team or self.in_requester_team

    @property
    def is_open(self) -> bool:
        return self.ticket.completed_at is None

    @property
    def is_assignee(self) -> bool:
        return self.ticket.assignee_id == self.user.id

    @property
    def can_act(self) -> bool:
        """Comment and add or remove links."""
        return self.is_open and self.is_assignee

    @property
    def can_change_status(self) -> bool:
        return self.can_act and self.in_owning_team

    @property
    def can_send_back(self) -> bool:
        """The requester, holding a ticket assigned back to them, returns it to the team."""
        return self.can_act and not self.in_owning_team

    @property
    def can_assign(self) -> bool:
        if not self.is_open or not self.in_owning_team:
            return False
        return (
            self.ticket.assignee_id is None
            or self.is_assignee
            or self.owning_role == TeamRole.TEAM_ADMIN
        )


def access_for(db: Session, ticket: Ticket, user: User) -> TicketAccess:
    roles = team_roles(db, user.id)
    return TicketAccess(
        ticket=ticket,
        user=user,
        owning_role=roles.get(ticket.team_space_id),
        in_requester_team=ticket.requester_team_id is not None
        and ticket.requester_team_id in roles,
    )
