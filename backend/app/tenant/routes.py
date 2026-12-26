"""Routes for any active member: request a team space, see my requests and my spaces."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.tenant import access
from app.tenant.context import get_tenant_db
from app.tenant.models import TeamMembership, TeamSpace, TeamSpaceRequest, User

router = APIRouter(prefix="/api")


class TeamSpaceRequestIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    acronym: str = Field(min_length=2, max_length=5)
    reason: str = Field(default="", max_length=1000)


@router.post("/team-space-requests", status_code=201)
def create_team_space_request(
    body: TeamSpaceRequestIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    try:
        req = access.request_team_space(
            db, user, name=body.name, acronym=body.acronym, reason=body.reason
        )
    except access.AccessError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return {"id": str(req.id), "status": req.status.value, "acronym": req.acronym}


@router.get("/team-space-requests/mine")
def my_team_space_requests(
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    rows = db.scalars(
        select(TeamSpaceRequest)
        .where(TeamSpaceRequest.requested_by == user.id)
        .order_by(TeamSpaceRequest.created_at.desc())
    ).all()
    return [
        {"id": str(r.id), "name": r.name, "acronym": r.acronym, "status": r.status.value}
        for r in rows
    ]


@router.get("/team-spaces/mine")
def my_team_spaces(
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    rows = db.execute(
        select(TeamSpace, TeamMembership.role)
        .join(TeamMembership, TeamMembership.team_space_id == TeamSpace.id)
        .where(TeamMembership.user_id == user.id)
        .order_by(TeamSpace.name)
    ).all()
    return [
        {"id": str(s.id), "name": s.name, "acronym": s.acronym, "my_role": role.value}
        for s, role in rows
    ]
