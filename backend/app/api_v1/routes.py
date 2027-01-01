"""The automation API. Every call acts as one member of the key's team (see auth.py) and
goes through the same service code as the user interface.

Changing (one or many, each item on its own; see below):
- POST /api/v1/tickets, /api/v1/tickets/assign, /api/v1/tickets/update

Reading:
- GET /api/v1/tickets: every ticket the member can see in full, newest first, filtered,
  100 at a time with a cursor; or ?codes=OPS-0001,OPS-0002 for particular tickets.
- GET /api/v1/tickets/{code}: one ticket, as on its page.
"""

import base64
import binascii
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.api_v1.auth import ApiCaller, require_api_member
from app.notifications.queue import pending_snapshot, restore_pending
from app.sla.service import STATES as SLA_STATES
from app.sla.service import measure_many
from app.tenant.context import get_tenant_db
from app.tenant.models import Ticket, User
from app.tickets import routes as ticket_routes
from app.tickets import service
from app.tickets.permissions import TicketAccess, access_for, team_roles

router = APIRouter(prefix="/api/v1", tags=["automation"])

PAGE = 100
SCAN = 500  # tickets read per pass when an SLA filter has to be applied after measuring


def _when(value: date | datetime | None, *, end: bool = False) -> datetime | None:
    """A date means the whole day (UTC); a datetime is used as given."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    moment = datetime.combine(value, time.max if end else time.min, tzinfo=UTC)
    return moment


def _cursor(ticket: Ticket) -> str:
    raw = f"{ticket.created_at.isoformat()}|{ticket.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _after(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        at, _, ticket_id = raw.partition("|")
        return datetime.fromisoformat(at), uuid.UUID(ticket_id)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(status_code=400,
                            detail="That cursor isn't one Tesserari gave you.") from exc


def _person(db: Session, email: str) -> User:
    user = db.scalars(select(User).where(User.email == email.strip().lower())).first()
    if user is None:
        raise HTTPException(status_code=400, detail=f"There's no one called {email} here.")
    return user


def api_rows(db: Session, tickets: list[Ticket]) -> list[dict[str, Any]]:
    """List rows as in the UI, plus what scripts need: ids, answers and timestamps."""
    out = service.rows(db, tickets)
    for row, t in zip(out, tickets, strict=True):
        row.update({
            "ticket_type_id": str(t.ticket_type_id),
            "answers": t.answers,
            "first_assigned_at": t.first_assigned_at.isoformat() if t.first_assigned_at else None,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        })
    return out


@router.get("/tickets")
def list_tickets(
    codes: str = Query("", description="Comma-separated codes: get these tickets (up to 100)."),
    state: Literal["open", "completed", "all"] = "all",
    type_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = Query(None, description="Owning team space."),  # noqa: B008
    status: str | None = None,
    opened_by: str | None = Query(None, description="Requester's email."),
    assignee: str | None = Query(None, description="Assignee's email."),
    unassigned: bool = Query(False, description="Only tickets in the owning team's basket."),
    opened_from: date | datetime | None = None,
    opened_to: date | datetime | None = None,
    updated_from: date | datetime | None = None,
    updated_to: date | datetime | None = None,
    sla: str | None = Query(None, pattern="^(" + "|".join(SLA_STATES) + ")$"),
    limit: int = Query(PAGE, ge=1, le=PAGE),
    cursor: str | None = None,
    caller: ApiCaller = Depends(require_api_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    user = caller.user
    query = select(Ticket).where(service.visible_filter(user, team_roles(db, user.id)))

    if codes.strip():
        wanted = list(dict.fromkeys(c.strip().upper() for c in codes.split(",") if c.strip()))
        if len(wanted) > PAGE:
            raise HTTPException(status_code=422, detail=f"Ask for at most {PAGE} codes at a time.")
        found = {t.code: t for t in db.scalars(query.where(Ticket.code.in_(wanted)))}
        tickets = [found[c] for c in wanted if c in found]
        return {"tickets": api_rows(db, tickets), "missing": [c for c in wanted if c not in found],
                "next_cursor": None}

    if state == "open":
        query = query.where(Ticket.completed_at.is_(None))
    elif state == "completed":
        query = query.where(Ticket.completed_at.is_not(None))
    if type_id:
        query = query.where(Ticket.ticket_type_id == type_id)
    if team_id:
        query = query.where(Ticket.team_space_id == team_id)
    if status:
        query = query.where(func.lower(Ticket.status) == status.strip().lower())
    if opened_by:
        query = query.where(Ticket.requester_id == _person(db, opened_by).id)
    if assignee:
        query = query.where(Ticket.assignee_id == _person(db, assignee).id)
    if unassigned:
        query = query.where(Ticket.assignee_id.is_(None))
    for column, start, stop in ((Ticket.created_at, opened_from, opened_to),
                                (Ticket.updated_at, updated_from, updated_to)):
        if start is not None:
            query = query.where(column >= _when(start))
        if stop is not None:
            query = query.where(column <= _when(stop, end=True))
    if cursor:
        query = query.where(tuple_(Ticket.created_at, Ticket.id) < _after(cursor))
    query = query.order_by(Ticket.created_at.desc(), Ticket.id.desc())

    if sla is None:
        page = list(db.scalars(query.limit(limit + 1)))
        more = len(page) > limit
        page = page[:limit]
    else:
        # The SLA state depends on the clock, so it's measured, then filtered, a pass at a
        # time until the page is full or there are no tickets left.
        page, more, offset = [], False, 0
        while True:
            batch = list(db.scalars(query.offset(offset).limit(SCAN)))
            states = measure_many(db, batch)
            for t in batch:
                if states[t.id].state == sla:
                    if len(page) == limit:
                        more = True
                        break
                    page.append(t)
            if more or len(batch) < SCAN:
                break
            offset += SCAN
    return {"tickets": api_rows(db, page),
            "next_cursor": _cursor(page[-1]) if more and page else None}


@router.get("/tickets/{code}")
def get_ticket(
    code: str,
    caller: ApiCaller = Depends(require_api_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, Any]:
    """The ticket as its page shows it to the member: in full if they can see it, otherwise
    only its code, title, status and team (as for anyone in the company)."""
    try:
        ticket = service.find(db, code)
    except service.TicketNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ticket_routes.detail(db, access_for(db, ticket, caller.user))


# ---------- changing tickets, one or many ----------
#
# Each item is applied in its own savepoint: a failed item is undone (with the emails it
# would have sent) and reported, and the others are saved. 200 if any item worked, 422 if
# none did. At most 100 items per call.

MAX_ITEMS = 100


class NewTicket(BaseModel):
    ticket_type_id: uuid.UUID
    title: str = Field(max_length=500)
    answers: dict[str, Any] = {}
    requester_team_id: uuid.UUID | None = None
    links: list[str] = Field(default=[], max_length=20)


class NewTickets(BaseModel):
    tickets: list[NewTicket] = Field(min_length=1, max_length=MAX_ITEMS)


class AssignItem(BaseModel):
    code: str = Field(min_length=3, max_length=20)
    assignee: str | None = Field(default=None, max_length=320,
                                 description="Email of the new assignee; null for the basket.")
    comment: str = Field(default="", max_length=10_000)


class AssignMany(BaseModel):
    items: list[AssignItem] = Field(min_length=1, max_length=MAX_ITEMS)


class UpdateItem(BaseModel):
    code: str = Field(min_length=3, max_length=20)
    status: str | None = Field(default=None, max_length=50)
    comment: str = Field(default="", max_length=10_000)
    send_back: bool = False


class UpdateMany(BaseModel):
    items: list[UpdateItem] = Field(min_length=1, max_length=MAX_ITEMS)


def _error(exc: Exception) -> dict[str, Any]:
    out: dict[str, Any] = {"detail": str(exc)}
    if isinstance(exc, service.FieldErrors):
        out["fields"] = exc.errors
    return out


def _each(db: Session, items: list, action: Callable[[Any], Ticket]) -> JSONResponse:
    results: list[dict[str, Any]] = []
    done: dict[int, Ticket] = {}
    for index, item in enumerate(items):
        snapshot = pending_snapshot(db)
        savepoint = db.begin_nested()
        try:
            ticket = action(item)
            savepoint.commit()
        except (service.TicketError, service.TicketNotFound, service.TicketForbidden) as exc:
            savepoint.rollback()
            restore_pending(db, snapshot)
            results.append({"index": index, "ok": False,
                            "code": getattr(item, "code", None), "error": _error(exc)})
            continue
        done[index] = ticket
        results.append({"index": index, "ok": True, "code": ticket.code})
    db.commit()
    rows = dict(zip(done, api_rows(db, list(done.values())), strict=True)) if done else {}
    for result in results:
        if result["ok"]:
            result["ticket"] = rows[result["index"]]
    return JSONResponse(status_code=200 if done else 422, content={
        "saved": len(done), "failed": len(results) - len(done), "results": results})


def _locked(db: Session, caller: ApiCaller, code: str) -> TicketAccess:
    """The ticket, locked for this change (as in the UI), and what the member may do."""
    ticket = db.scalars(select(Ticket).where(Ticket.code == code.strip().upper())
                        .with_for_update()).first()
    if ticket is None:
        raise service.TicketNotFound(f"There's no ticket {code.strip().upper()}.")
    access = access_for(db, ticket, caller.user)
    if not access.can_view:
        raise service.TicketNotFound(f"There's no ticket {ticket.code} you can work on.")
    return access


@router.post("/tickets")
def create_tickets(
    body: NewTicket | NewTickets,
    caller: ApiCaller = Depends(require_api_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> JSONResponse:
    """File one ticket (`{ticket_type_id, title, answers}`, answered 201 or an error, as in
    the UI) or many (`{"tickets": [...]}`, answered item by item). The member files them
    as the requester, for their team (or `requester_team_id`)."""

    def create(item: NewTicket) -> Ticket:
        return service.create_ticket(
            db, caller.user, ticket_type_id=item.ticket_type_id, title=item.title,
            answers=item.answers, requester_team_id=item.requester_team_id,
            link_codes=item.links)

    if isinstance(body, NewTicket):
        try:
            ticket = create(body)
        except (service.TicketError, service.TicketNotFound, service.TicketForbidden) as exc:
            db.rollback()
            raise ticket_routes.http_error(exc) from exc
        db.commit()
        return JSONResponse(status_code=201, content=api_rows(db, [ticket])[0])
    return _each(db, body.tickets, create)


@router.post("/tickets/assign")
def assign_tickets(
    body: AssignMany,
    caller: ApiCaller = Depends(require_api_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> JSONResponse:
    """Give each ticket to someone (by email) in its owning team, back to its requester for
    more information, or to the basket (`"assignee": null`), as the member could in the UI."""

    def assign(item: AssignItem) -> Ticket:
        access = _locked(db, caller, item.code)
        target = None
        if item.assignee is not None:
            target = db.scalars(select(User).where(
                User.email == item.assignee.strip().lower())).first()
            if target is None:
                raise service.TicketError(f"There's no one called {item.assignee} here.")
        service.assign(db, access, target.id if target else None, item.comment)
        return access.ticket

    return _each(db, body.items, assign)


@router.post("/tickets/update")
def update_tickets(
    body: UpdateMany,
    caller: ApiCaller = Depends(require_api_member),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> JSONResponse:
    """For each ticket: change its status (`status`, with `comment` when your company asks
    for one), comment on it (`comment` alone), or send it back to the team (`send_back`,
    when it was assigned to the member as its requester)."""

    def update(item: UpdateItem) -> Ticket:
        access = _locked(db, caller, item.code)
        if item.send_back:
            service.send_back(db, access, item.comment)
        elif item.status:
            service.change_status(db, access, item.status, item.comment)
        elif item.comment.strip():
            service.add_comment(db, access, item.comment)
        else:
            raise service.TicketError("Say what to change: status, comment or send_back.")
        return access.ticket

    return _each(db, body.items, update)
