"""Team space API: /api/teams/{space_id}/... (members, statuses, ticket types).

Reads need team membership (or company admin); changes need team admin of this space (or
company admin). See app/teams/permissions.py.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.teams import members, statuses
from app.teams.permissions import TeamContext, require_team_manager, require_team_member
from app.tenant.context import get_tenant_db
from app.tenant.models import TeamRole, User, UserStatus

router = APIRouter(prefix="/api")


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


# ---------- people ----------


@router.get("/users/search")
def search_users(
    q: str = Query(default="", max_length=100),
    _user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, str]]:
    """Active people in the company, for the "add member" picker."""
    pattern = f"%{q.strip().lower()}%"
    rows = db.scalars(
        select(User)
        .where(
            User.status == UserStatus.ACTIVE,
            or_(func.lower(User.display_name).like(pattern), User.email.like(pattern)),
        )
        .order_by(func.lower(User.display_name))
        .limit(20)
    ).all()
    return [{"id": str(u.id), "display_name": u.display_name, "email": u.email} for u in rows]


@router.get("/teams/{space_id}")
def get_team(ctx: TeamContext = Depends(require_team_member)) -> dict[str, object]:  # noqa: B008
    return {
        "id": str(ctx.space.id),
        "name": ctx.space.name,
        "acronym": ctx.space.acronym,
        "my_role": ctx.team_role.value if ctx.team_role else None,
        "can_manage": ctx.can_manage,
    }


@router.get("/teams/{space_id}/members")
def list_members(
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, str]]:
    return [
        {"user_id": str(u.id), "display_name": u.display_name, "email": u.email,
         "role": m.role.value}
        for u, m in members.list_members(db, ctx.space)
    ]


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: TeamRole = TeamRole.MEMBER


@router.post("/teams/{space_id}/members", status_code=201)
def add_member(
    body: MemberIn,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        members.add_member(db, ctx.space, body.user_id, ctx.user, body.role)
    except members.MembershipError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    return {"status": "added"}


class RoleIn(BaseModel):
    role: TeamRole


@router.patch("/teams/{space_id}/members/{user_id}")
def set_member_role(
    user_id: uuid.UUID,
    body: RoleIn,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        members.set_role(db, ctx.space, user_id, body.role, ctx.user)
    except members.MemberNotFound as exc:
        raise _not_found(exc) from exc
    except members.MembershipError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    return {"status": "updated", "role": body.role.value}


@router.delete("/teams/{space_id}/members/{user_id}")
def remove_member(
    user_id: uuid.UUID,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        members.remove_from_team(db, ctx.space, user_id, ctx.user)
    except members.MemberNotFound as exc:
        raise _not_found(exc) from exc
    except members.MembershipError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    return {"status": "removed"}


# ---------- statuses ----------


@router.get("/teams/{space_id}/statuses")
def get_statuses(
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    source, items = statuses.effective_statuses(db, ctx.space)
    return {"source": source, "editable": source == "team" and ctx.can_manage, "statuses": items}


class StatusItemIn(BaseModel):
    id: int | None = None
    name: str = Field(max_length=50)


class StatusesIn(BaseModel):
    statuses: list[StatusItemIn] = Field(max_length=20)


@router.put("/teams/{space_id}/statuses")
def put_statuses(
    body: StatusesIn,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    try:
        statuses.replace_team_statuses(
            db, ctx.space, [statuses.StatusItem(i.id, i.name) for i in body.statuses], ctx.user
        )
    except statuses.StatusError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    source, items = statuses.effective_statuses(db, ctx.space)
    return {"source": source, "editable": True, "statuses": items}
