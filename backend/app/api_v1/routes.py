"""The automation API. Every call acts as one member of the key's team (see auth.py) and
goes through the same service code as the user interface.

Reading:
- GET /api/v1/tickets: every ticket the member can see in full, newest first, filtered,
  100 at a time with a cursor; or ?codes=OPS-0001,OPS-0002 for particular tickets.
- GET /api/v1/tickets/{code}: one ticket, as on its page.
"""

import base64
import binascii
import uuid
from datetime import UTC, date, datetime, time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.api_v1.auth import ApiCaller, require_api_member
from app.sla.service import STATES as SLA_STATES
from app.sla.service import measure_many
from app.tenant.context import get_tenant_db
from app.tenant.models import Ticket, User
from app.tickets import routes as ticket_routes
from app.tickets import service
from app.tickets.permissions import access_for, team_roles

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
                            detail="That cursor isn't one Tessera gave you.") from exc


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
