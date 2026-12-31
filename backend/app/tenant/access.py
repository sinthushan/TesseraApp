"""Who's in the company and which team spaces exist: access requests, team space requests,
and deactivation. Functions change the session but don't commit; routes commit, then
sync Stripe seats, so a failed Stripe call never leaves the database half-updated.
"""

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.sessions import end_all_sessions_for
from app.teams.members import remove_from_all_teams
from app.tenant.audit import audit
from app.tenant.models import (
    AccessRequest,
    RequestStatus,
    StatusDefinition,
    TeamMembership,
    TeamRole,
    TeamSpace,
    TeamSpaceRequest,
    TeamStatus,
    User,
    UserRole,
    UserStatus,
)

ACRONYM_RE = re.compile(r"^[A-Z]{2,5}$")


class AccessError(ValueError):
    """A rule was broken. The message is safe to show to the user."""


class NotFound(LookupError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


# ---------- people ----------


def on_first_sso_login(db: Session, *, email: str, display_name: str) -> User:
    """A new person signed in through SSO: create them as pending, with an access request."""
    user = User(email=email.lower(), display_name=display_name[:200], status=UserStatus.PENDING)
    db.add(user)
    db.flush()
    db.add(AccessRequest(user_id=user.id))
    audit(db, user.id, "access.requested", email=user.email)
    return user


def invite_user(db: Session, *, email: str, display_name: str | None, admin: User) -> User:
    """A company admin adds someone by email. They're active straight away, so they sign in
    by the usual rules: an emailed code until SSO is ready, SSO after that. Inviting someone
    whose first SSO sign-in is waiting for approval approves that request instead."""
    email = email.strip().lower()
    name = (display_name or "").strip()[:200] or email.split("@")[0].replace(".", " ").title()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is not None and user.status == UserStatus.ACTIVE:
        raise AccessError(f"{email} already has access.")
    if user is not None and user.status == UserStatus.DEACTIVATED:
        raise AccessError(f"{email} was deactivated, and can't be invited again yet.")

    if user is None:
        user = User(email=email, display_name=name, status=UserStatus.ACTIVE)
        db.add(user)
        db.flush()
    else:  # pending: their SSO access request is waiting
        user.status = UserStatus.ACTIVE
        for req in db.scalars(
            select(AccessRequest).where(
                AccessRequest.user_id == user.id, AccessRequest.status == RequestStatus.PENDING
            )
        ):
            req.status, req.decided_at, req.decided_by = RequestStatus.APPROVED, _now(), admin.id
    audit(db, admin.id, "user.invited", user_id=str(user.id), email=email)
    return user


def _pending_access_request(db: Session, request_id: uuid.UUID) -> AccessRequest:
    req = db.get(AccessRequest, request_id)
    if req is None:
        raise NotFound("Access request not found")
    if req.status != RequestStatus.PENDING:
        raise AccessError("This request has already been decided.")
    return req


def approve_access(db: Session, request_id: uuid.UUID, admin: User) -> User:
    req = _pending_access_request(db, request_id)
    user = db.get(User, req.user_id)
    if user is None:
        raise NotFound("User not found")
    req.status, req.decided_at, req.decided_by = RequestStatus.APPROVED, _now(), admin.id
    user.status = UserStatus.ACTIVE
    audit(db, admin.id, "access.approved", user_id=str(user.id), email=user.email)
    return user


def reject_access(db: Session, request_id: uuid.UUID, admin: User) -> User:
    req = _pending_access_request(db, request_id)
    user = db.get(User, req.user_id)
    if user is None:
        raise NotFound("User not found")
    req.status, req.decided_at, req.decided_by = RequestStatus.REJECTED, _now(), admin.id
    user.status = UserStatus.DEACTIVATED
    end_all_sessions_for(db, user.id)
    audit(db, admin.id, "access.rejected", user_id=str(user.id), email=user.email)
    return user


def deactivate_user(db: Session, user_id: uuid.UUID, admin: User) -> User:
    """Remove someone from the company, and from every team they were in (each removal goes
    through remove_from_team, which returns their open tickets to that team's basket).
    Tickets assigned back to them as a requester go to the owning team's basket too; the
    tickets they requested stay open and visible to both teams."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    if user.id == admin.id:
        raise AccessError("You can't deactivate yourself.")
    if user.role == UserRole.COMPANY_ADMIN:
        active_admins = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.COMPANY_ADMIN, User.status == UserStatus.ACTIVE)
        )
        if (active_admins or 0) <= 1:
            raise AccessError("A company must keep at least one active admin.")
    user.status = UserStatus.DEACTIVATED
    end_all_sessions_for(db, user.id)
    remove_from_all_teams(db, user.id, admin)
    from app.tickets.service import return_to_basket

    return_to_basket(db, user.id, admin, reason="left_company")
    audit(db, admin.id, "user.deactivated", user_id=str(user.id), email=user.email)
    return user


# ---------- team spaces ----------


def normalize_acronym(acronym: str) -> str:
    value = acronym.strip().upper()
    if not ACRONYM_RE.fullmatch(value):
        raise AccessError("Team acronyms are 2–5 letters, for example OPS.")
    return value


def _check_space_available(db: Session, name: str, acronym: str) -> None:
    if db.scalars(select(TeamSpace.id).where(TeamSpace.acronym == acronym)).first():
        raise AccessError(f"The acronym {acronym} is already used by another team.")
    if db.scalars(select(TeamSpace.id).where(func.lower(TeamSpace.name) == name.lower())).first():
        raise AccessError(f"A team space called {name} already exists.")


def request_team_space(
    db: Session, requester: User, *, name: str, acronym: str, reason: str
) -> TeamSpaceRequest:
    name = name.strip()
    acronym = normalize_acronym(acronym)
    _check_space_available(db, name, acronym)
    req = TeamSpaceRequest(
        requested_by=requester.id, name=name, acronym=acronym, reason=reason.strip()
    )
    db.add(req)
    db.flush()
    audit(db, requester.id, "team_space.requested", name=name, acronym=acronym)
    return req


def _pending_space_request(db: Session, request_id: uuid.UUID) -> TeamSpaceRequest:
    req = db.get(TeamSpaceRequest, request_id)
    if req is None:
        raise NotFound("Team space request not found")
    if req.status != RequestStatus.PENDING:
        raise AccessError("This request has already been decided.")
    return req


def approve_team_space(
    db: Session, request_id: uuid.UUID, admin: User, *, acronym: str | None = None
) -> TeamSpace:
    """Create the space. The admin may change the acronym; after this it never changes,
    because ticket codes (OPS-0001) are built from it. The requester becomes team admin."""
    req = _pending_space_request(db, request_id)
    final_acronym = normalize_acronym(acronym) if acronym else req.acronym
    _check_space_available(db, req.name, final_acronym)

    space = TeamSpace(name=req.name, acronym=final_acronym)
    db.add(space)
    db.flush()
    db.add(
        TeamMembership(team_space_id=space.id, user_id=req.requested_by, role=TeamRole.TEAM_ADMIN)
    )
    # The team starts with a copy of the company status list (used while the company doesn't
    # enforce a status policy; the team admin can then make it their own).
    for status in db.scalars(select(StatusDefinition).order_by(StatusDefinition.position)):
        db.add(
            TeamStatus(
                team_space_id=space.id,
                name=status.name,
                position=status.position,
                is_done=status.is_done,
                is_protected=status.is_protected,
            )
        )
    req.status, req.decided_at, req.decided_by = RequestStatus.APPROVED, _now(), admin.id
    req.acronym, req.team_space_id = final_acronym, space.id
    audit(db, admin.id, "team_space.approved", name=space.name, acronym=space.acronym)
    return space


def reject_team_space(db: Session, request_id: uuid.UUID, admin: User) -> TeamSpaceRequest:
    req = _pending_space_request(db, request_id)
    req.status, req.decided_at, req.decided_by = RequestStatus.REJECTED, _now(), admin.id
    audit(db, admin.id, "team_space.rejected", name=req.name, acronym=req.acronym)
    return req
