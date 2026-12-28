"""Ticket API: filing, lists, a ticket's page, and the changes its assignee makes.

Everything needs an active user of this company. What each person may see or change is
decided per ticket in app/tickets/permissions.py.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.core.storage import get_storage
from app.public.models import Tenant
from app.sla.service import STATES as SLA_STATES
from app.teams import ticket_types
from app.teams.statuses import effective_statuses
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import (
    Attachment,
    TeamMembership,
    TeamSpace,
    Ticket,
    TicketComment,
    TicketEvent,
    TicketType,
    User,
    UserStatus,
)
from app.tickets import attachments, service
from app.tickets.permissions import TicketAccess, access_for
from app.tickets.service import FieldErrors, TicketError, TicketForbidden, TicketNotFound

router = APIRouter(prefix="/api")


def http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FieldErrors):
        return HTTPException(status_code=400, detail={"message": str(exc), "errors": exc.errors})
    if isinstance(exc, TicketNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, TicketForbidden):
        return HTTPException(status_code=403, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


# ---------- filing ----------


@router.get("/team-directory")
def team_directory(
    _user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    """Every team in the company, with how many ticket types it takes requests for."""
    counts = dict(
        db.execute(
            select(TicketType.team_space_id, func.count())
            .where(TicketType.archived_at.is_(None))
            .group_by(TicketType.team_space_id)
        ).all()
    )
    teams = db.scalars(select(TeamSpace).order_by(TeamSpace.name)).all()
    return [
        {"id": str(t.id), "name": t.name, "acronym": t.acronym,
         "ticket_types": counts.get(t.id, 0)}
        for t in teams
    ]


class TicketIn(BaseModel):
    ticket_type_id: uuid.UUID
    title: str = Field(max_length=500)
    answers: dict[str, Any] = Field(default_factory=dict)
    requester_team_id: uuid.UUID | None = None
    links: list[str] = Field(default_factory=list, max_length=20)


@router.post("/tickets", status_code=201)
def file_ticket(
    body: TicketIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    try:
        ticket = service.create_ticket(
            db, user, ticket_type_id=body.ticket_type_id, title=body.title,
            answers=body.answers, requester_team_id=body.requester_team_id,
            link_codes=body.links,
        )
    except (TicketError, TicketNotFound) as exc:
        raise http_error(exc) from exc
    db.commit()
    return detail(db, access_for(db, ticket, user))


# ---------- lists ----------


@router.get("/tickets")
def list_tickets(
    view: str = Query(pattern="^(" + "|".join(service.VIEWS) + ")$"),
    team_id: uuid.UUID | None = None,
    state: str = Query("open", pattern="^(open|completed|all)$"),
    basket: bool = False,
    q: str = Query("", max_length=200),
    sla: str = Query("", pattern="^(|" + "|".join(SLA_STATES) + ")$"),
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    try:
        tickets = service.list_tickets(
            db, user, view=view, team_id=team_id, state=state, basket=basket, q=q
        )
    except (TicketError, TicketNotFound) as exc:
        raise http_error(exc) from exc
    rows = service.rows(db, tickets)
    # Filtered after measuring: SLA state depends on the calendar and the clock, not on a
    # stored column. Fine for team queues (up to 100 rows); revisit if queues grow.
    return [r for r in rows if r["sla"]["state"] == sla] if sla else rows


@router.get("/teams/{space_id}/tickets/search")
def search_team_tickets(
    space_id: uuid.UUID,
    q: str = Query("", max_length=200),
    _user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    """The link picker: code, title and status of any ticket this team owns."""
    space = db.get(TeamSpace, space_id)
    if space is None:
        raise HTTPException(status_code=404, detail="This team space doesn't exist.")
    team = {"id": str(space.id), "name": space.name, "acronym": space.acronym}
    return [service.summary(t, team) for t in service.search_team_tickets(db, space.id, q)]


# ---------- one ticket ----------


def _attachment(a: Attachment) -> dict[str, Any]:
    return {"id": str(a.id), "filename": a.filename, "size": a.size,
            "content_type": a.content_type, "field_key": a.field_key,
            "comment_id": a.comment_id, "scan_status": a.scan_status}


def _assignees(db: Session, ticket: Ticket) -> list[dict[str, Any]]:
    """Who the ticket can be given to: active owning-team members, and its requester."""
    members = db.scalars(
        select(User)
        .join(TeamMembership, TeamMembership.user_id == User.id)
        .where(TeamMembership.team_space_id == ticket.team_space_id,
               User.status == UserStatus.ACTIVE)
        .order_by(User.display_name, User.email)
    ).all()
    out = [{"id": str(u.id), "display_name": u.display_name or u.email, "email": u.email,
            "is_requester": u.id == ticket.requester_id} for u in members]
    requester = db.get(User, ticket.requester_id)
    if requester and requester.status == UserStatus.ACTIVE and requester not in members:
        out.append({"id": str(requester.id), "display_name": requester.display_name
                    or requester.email, "email": requester.email, "is_requester": True})
    return out


def detail(db: Session, access: TicketAccess) -> dict[str, Any]:
    """A ticket's page: everything for those who can see it; code, title and status for
    anyone else in the company."""
    t = access.ticket
    row = service.rows(db, [t])[0]
    if not access.can_view:
        return {"access": "summary", **service.summary(t, row["team"])}

    ticket_type = db.get_one(TicketType, t.ticket_type_id)
    form = ticket_types.form(db, ticket_type, t.form_version)
    attachments = db.scalars(
        select(Attachment).where(Attachment.ticket_id == t.id).order_by(Attachment.created_at)
    ).all()
    comments = db.scalars(
        select(TicketComment).where(TicketComment.ticket_id == t.id)
    ).all()
    events = db.scalars(
        select(TicketEvent).where(TicketEvent.ticket_id == t.id, TicketEvent.kind != "commented")
    ).all()
    who = service.people(db, [c.author_id for c in comments] + [e.actor_id for e in events])
    by_comment: dict[int, list[dict[str, Any]]] = {}
    for a in attachments:
        if a.comment_id is not None:
            by_comment.setdefault(a.comment_id, []).append(_attachment(a))
    via_for_comment = {  # which API key, if any, wrote each comment
        (e.data or {}).get("comment_id"): e.data["via_api_key"]
        for e in db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == t.id,
                                                      TicketEvent.kind == "commented"))
        if (e.data or {}).get("via_api_key")
    }
    timeline = [
        {"kind": "comment", "id": c.id, "actor": who.get(c.author_id), "body": c.body,
         "attachments": by_comment.get(c.id, []), "at": c.created_at.isoformat(),
         "via_api_key": via_for_comment.get(c.id)}
        for c in comments
    ] + [
        {"kind": e.kind, "actor": who.get(e.actor_id) if e.actor_id else None, "data": e.data,
         "at": e.created_at.isoformat()}
        for e in events
    ]
    timeline.sort(key=lambda item: item["at"])

    linked = service.linked_tickets(db, t)
    teams = service.spaces(db, [x.team_space_id for x in linked])
    _, statuses = effective_statuses(db, db.get_one(TeamSpace, t.team_space_id))
    return {
        "access": "full",
        **row,
        "type": {"id": str(ticket_type.id), "name": ticket_type.name},
        "form": {"version": form.version, "fields": form.fields},
        "answers": t.answers,
        # The snapshot taken at filing, plus where the clock stands now.
        "sla": {**row["sla"], "business_hours": t.sla_business_hours,
                "clock_start": t.sla_clock_start.value},
        "first_assigned_at": t.first_assigned_at.isoformat() if t.first_assigned_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "attachments": [_attachment(a) for a in attachments if a.comment_id is None],
        "links": [service.summary(x, teams[x.team_space_id]) for x in linked],
        "timeline": timeline,
        "permissions": {
            "can_act": access.can_act,
            "can_change_status": access.can_change_status,
            "can_send_back": access.can_send_back,
            "can_assign": access.can_assign,
            "is_assignee": access.is_assignee,
        },
        "statuses": [s["name"] for s in statuses] if access.can_change_status else [],
        "assignees": _assignees(db, t) if access.can_assign else [],
    }


def _load(db: Session, code: str, user: User) -> TicketAccess:
    try:
        return access_for(db, service.find(db, code), user)
    except TicketNotFound as exc:
        raise http_error(exc) from exc


@router.get("/tickets/{code}")
def get_ticket(
    code: str,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return detail(db, _load(db, code, user))


# ---------- working a ticket ----------


class AssignIn(BaseModel):
    assignee_id: uuid.UUID | None  # None = back to the team's basket
    comment: str = Field(default="", max_length=service.MAX_COMMENT)


class CommentOnlyIn(BaseModel):
    comment: str = Field(default="", max_length=service.MAX_COMMENT)


class StatusIn(BaseModel):
    status: str = Field(min_length=1, max_length=50)
    comment: str = Field(default="", max_length=service.MAX_COMMENT)


class CommentIn(BaseModel):
    body: str = Field(default="", max_length=service.MAX_COMMENT)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list,
                                            max_length=service.MAX_COMMENT_FILES)


class LinkIn(BaseModel):
    code: str = Field(min_length=3, max_length=20)


def _change(db: Session, user: User, code: str, action) -> dict[str, Any]:
    """Load the ticket (locked, so two changes can't interleave), apply, commit, return it."""
    try:
        ticket = db.scalars(
            select(Ticket).where(Ticket.code == code.strip().upper()).with_for_update()
        ).first()
        if ticket is None:
            raise TicketNotFound(f"There's no ticket {code.strip().upper()}.")
        access = access_for(db, ticket, user)
        if not access.can_view:
            raise TicketNotFound(f"There's no ticket {ticket.code} you can work on.")
        action(access)
    except (TicketError, TicketNotFound, TicketForbidden) as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.commit()
    return detail(db, access_for(db, ticket, user))


@router.post("/tickets/{code}/assign")
def assign_ticket(
    code: str,
    body: AssignIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code,
                   lambda a: service.assign(db, a, body.assignee_id, body.comment))


@router.post("/tickets/{code}/send-back")
def send_back(
    code: str,
    body: CommentOnlyIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code, lambda a: service.send_back(db, a, body.comment))


@router.post("/tickets/{code}/status")
def change_status(
    code: str,
    body: StatusIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code,
                   lambda a: service.change_status(db, a, body.status, body.comment))


@router.post("/tickets/{code}/comments")
def comment(
    code: str,
    body: CommentIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code,
                   lambda a: service.add_comment(db, a, body.body, body.attachment_ids))


@router.post("/tickets/{code}/links")
def add_link(
    code: str,
    body: LinkIn,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code, lambda a: service.add_link(db, a, body.code))


@router.delete("/tickets/{code}/links/{other}")
def remove_link(
    code: str,
    other: str,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    return _change(db, user, code, lambda a: service.remove_link(db, a, other))


# ---------- files ----------


@router.post("/attachments", status_code=201)
def upload(
    files: list[UploadFile] = File(...),  # noqa: B008
    user: User = Depends(require_active_user),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> list[dict[str, Any]]:
    """Store files for a form answer or a comment; returns their ids (pending until used)."""
    try:
        saved = attachments.save_uploads(db, user, tenant.schema_name, files)
    except TicketError as exc:
        raise http_error(exc) from exc
    db.commit()
    return [_attachment(a) for a in saved]


@router.get("/attachments/{attachment_id}")
def download(
    attachment_id: uuid.UUID,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> StreamingResponse:
    try:
        attachment = attachments.downloadable(attachments.readable(db, user, attachment_id))
    except TicketNotFound as exc:
        raise http_error(exc) from exc
    except attachments.FileNotReady as exc:
        raise HTTPException(status_code=409 if exc.status == "pending" else 410,
                            detail=str(exc)) from exc
    return StreamingResponse(
        get_storage().open(attachment.storage_key),
        media_type=attachment.content_type,
        headers=attachments.download_headers(attachment),
    )
