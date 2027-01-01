"""Team space API: /api/teams/{space_id}/... (members, statuses, ticket types).

Reads need team membership (or company admin); changes need team admin of this space (or
company admin). See app/teams/permissions.py.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.billing.stripe_service import try_sync_seat_count
from app.public.models import Tenant
from app.teams import members, statuses, ticket_types
from app.teams.forms import MAX_FIELDS, FormDefinition, FormField, validate_answers
from app.teams.permissions import (
    TeamContext,
    require_team_manager,
    require_team_member,
    team_context,
)
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import SlaClockStart, TeamRole, TicketType, User, UserStatus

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
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    try:
        members.add_member(db, ctx.space, body.user_id, ctx.user, body.role)
    except members.MembershipError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    try_sync_seat_count(tenant)  # team members are the people billed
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
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    try:
        members.remove_from_team(db, ctx.space, user_id, ctx.user)
    except members.MemberNotFound as exc:
        raise _not_found(exc) from exc
    except members.MembershipError as exc:
        raise _bad_request(exc) from exc
    db.commit()
    try_sync_seat_count(tenant)  # leaving their last team makes them free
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


# ---------- ticket types and intake forms ----------


class TicketTypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    sla_business_hours: int | None = Field(default=None, ge=1, le=2000)
    sla_clock_start: SlaClockStart = SlaClockStart.REQUESTED
    fields: list[FormField] = Field(default_factory=list, max_length=MAX_FIELDS)

    @model_validator(mode="after")
    def _form(self) -> "TicketTypeIn":
        FormDefinition(fields=self.fields)  # unique keys
        return self


def _type_summary(t: TicketType) -> dict[str, object]:
    return {
        "id": str(t.id),
        "name": t.name,
        "description": t.description,
        "sla_business_hours": t.sla_business_hours,
        "sla_clock_start": t.sla_clock_start.value,
        "form_version": t.current_form_version,
        "archived": t.archived_at is not None,
    }


def _type_detail(db: Session, t: TicketType) -> dict[str, object]:
    return {**_type_summary(t), "fields": ticket_types.form(db, t).fields}


def _visible_type(db: Session, ctx: TeamContext, type_id: uuid.UUID) -> TicketType:
    """Anyone in the company can open an active type (to file against it); archived types
    only show to the team itself."""
    try:
        t = ticket_types.get(db, ctx.space, type_id)
    except ticket_types.TicketTypeNotFound as exc:
        raise _not_found(exc) from exc
    if t.archived_at is not None and not ctx.can_view:
        raise HTTPException(status_code=404, detail="Ticket type not found")
    return t


@router.get("/teams/{space_id}/ticket-types")
def list_ticket_types(
    include_archived: bool = False,
    ctx: TeamContext = Depends(team_context),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    rows = ticket_types.list_for_space(
        db, ctx.space, include_archived=include_archived and ctx.can_view
    )
    return [_type_summary(t) for t in rows]


@router.post("/teams/{space_id}/ticket-types", status_code=201)
def create_ticket_type(
    body: TicketTypeIn,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    try:
        t = ticket_types.create(db, ctx.space, ctx.user, **body.model_dump(exclude={"fields"}),
                                fields=body.fields)
        db.commit()
    except ticket_types.TicketTypeError as exc:
        raise _bad_request(exc) from exc
    except IntegrityError as exc:  # a concurrent save took the name first
        raise HTTPException(status_code=400, detail="That name was just taken.") from exc
    return _type_detail(db, t)


@router.get("/teams/{space_id}/ticket-types/{type_id}")
def get_ticket_type(
    type_id: uuid.UUID,
    ctx: TeamContext = Depends(team_context),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    return _type_detail(db, _visible_type(db, ctx, type_id))


@router.put("/teams/{space_id}/ticket-types/{type_id}")
def update_ticket_type(
    type_id: uuid.UUID,
    body: TicketTypeIn,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    t = _visible_type(db, ctx, type_id)
    try:
        ticket_types.update(db, ctx.space, t, ctx.user, **body.model_dump(exclude={"fields"}),
                            fields=body.fields)
        db.commit()
    except ticket_types.TicketTypeError as exc:
        raise _bad_request(exc) from exc
    except IntegrityError as exc:
        raise HTTPException(status_code=400, detail="That name was just taken.") from exc
    return _type_detail(db, t)


@router.post("/teams/{space_id}/ticket-types/{type_id}/archive")
def archive_ticket_type(
    type_id: uuid.UUID,
    ctx: TeamContext = Depends(require_team_manager),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    t = _visible_type(db, ctx, type_id)
    ticket_types.archive(db, ctx.space, t, ctx.user)
    db.commit()
    return _type_summary(t)


@router.get("/teams/{space_id}/ticket-types/{type_id}/versions")
def ticket_type_versions(
    type_id: uuid.UUID,
    ctx: TeamContext = Depends(require_team_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, object]]:
    t = _visible_type(db, ctx, type_id)
    return [
        {"version": f.version, "created_at": f.created_at.isoformat(), "fields": f.fields}
        for f in ticket_types.versions(db, t)
    ]


class FormCheckIn(BaseModel):
    fields: list[FormField] = Field(max_length=MAX_FIELDS)
    answers: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _form(self) -> "FormCheckIn":
        FormDefinition(fields=self.fields)  # unique keys
        return self


@router.post("/forms/validate")
def check_form(
    body: FormCheckIn,
    _user: User = Depends(require_active_user),  # noqa: B008
) -> dict[str, object]:
    """The form builder's preview: checks answers with exactly the rules tickets will use."""
    cleaned, errors = validate_answers(body.fields, body.answers)
    return {"valid": not errors, "errors": errors, "cleaned": cleaned}
