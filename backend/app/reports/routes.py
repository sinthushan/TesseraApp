"""Report endpoints.

- A team's report (numbers): its members, and company admins (who see every team's numbers).
- A team's CSV (one row per ticket, with titles and people): its members only, since company
  admins don't get blanket access to ticket content.
- The company report and its CSV (numbers per team): company admins.
Anyone else gets 404 for a team, as with team queues."""

import csv
import io
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user, require_company_admin
from app.public.models import Tenant
from app.reports.service import (
    company_report,
    continuity,
    rounds_before_work,
    setup_timeline,
    team_report,
    team_rows,
)
from app.sla import service as sla_service
from app.sla.service import company_calendar, measure_many
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import TeamSpace, TicketType, User, UserRole
from app.tickets.permissions import team_roles
from app.tickets.service import people, spaces

router = APIRouter(prefix="/api")

MAX_DAYS = 366


class Period:
    """?days=30 (the last N days), or ?start=2027-01-01&end=2027-01-31 (whole days in the
    company's time zone, end included)."""

    def __init__(
        self,
        days: int = Query(30, ge=1, le=MAX_DAYS),
        start: date | None = None,
        end: date | None = None,
    ) -> None:
        self.days, self.start_date, self.end_date = days, start, end

    def bounds(self, db: Session) -> tuple[datetime, datetime]:
        tz = company_calendar(db).tz
        if self.start_date is None and self.end_date is None:
            end = sla_service.now()
            return end - timedelta(days=self.days), end
        if self.start_date is None or self.end_date is None:
            raise HTTPException(400, "Give both a start and an end date.")
        if self.end_date < self.start_date:
            raise HTTPException(400, "The end date must be on or after the start date.")
        if (self.end_date - self.start_date).days >= MAX_DAYS:
            raise HTTPException(400, f"Choose a period of at most {MAX_DAYS} days.")
        start = datetime.combine(self.start_date, datetime.min.time(), tzinfo=tz)
        end = datetime.combine(self.end_date + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        return start, end


def _team(db: Session, user: User, space_id: uuid.UUID, *, members_only: bool) -> TeamSpace:
    space = db.get(TeamSpace, space_id)
    is_member = space is not None and space.id in team_roles(db, user.id)
    may_see_numbers = user.role == UserRole.COMPANY_ADMIN and not members_only
    if space is None or not (is_member or may_see_numbers):
        raise HTTPException(404, "There's no such team, or you're not in it.")
    return space


def _type(db: Session, space: TeamSpace, type_id: uuid.UUID | None) -> uuid.UUID | None:
    if type_id is not None:
        kind = db.get(TicketType, type_id)
        if kind is None or kind.team_space_id != space.id:
            raise HTTPException(404, "That ticket type isn't one of this team's.")
    return type_id


def _cell(value: object) -> str:
    """CSV cell, defused: spreadsheets run cells starting with = + - @ as formulas."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _csv(filename: str, header: list[str], rows: list[list[Any]]) -> StreamingResponse:
    buffer = io.StringIO()
    buffer.write("\ufeff")  # so Excel reads the file as UTF-8
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows([[_cell(v) for v in row] for row in rows])
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control": "private, no-store"},
    )


@router.get("/teams/{space_id}/report")
def get_team_report(
    space_id: uuid.UUID,
    type_id: uuid.UUID | None = None,
    period: Period = Depends(),  # noqa: B008
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    space = _team(db, user, space_id, members_only=False)
    start, end = period.bounds(db)
    return team_report(db, space, start, end, _type(db, space, type_id))


@router.get("/teams/{space_id}/report.csv")
def get_team_report_csv(
    space_id: uuid.UUID,
    type_id: uuid.UUID | None = None,
    period: Period = Depends(),  # noqa: B008
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> StreamingResponse:
    space = _team(db, user, space_id, members_only=True)
    start, end = period.bounds(db)
    tickets = team_rows(db, space, start, end, _type(db, space, type_id))
    calendar = company_calendar(db)
    sla = measure_many(db, tickets, calendar=calendar)
    before_work = rounds_before_work(db, tickets)
    who = people(db, [x for t in tickets for x in (t.requester_id, t.assignee_id)])
    teams = spaces(db, [t.requester_team_id for t in tickets])
    types = dict(db.execute(select(TicketType.id, TicketType.name)
                            .where(TicketType.team_space_id == space.id)).all())

    def name(user_id: uuid.UUID | None) -> str:
        person = who.get(user_id) if user_id else None
        return (person["display_name"] or person["email"]) if person else ""

    def when(moment: datetime | None) -> str:
        return moment.astimezone(calendar.tz).strftime("%Y-%m-%d %H:%M") if moment else ""

    rows = []
    for t in tickets:
        result = sla[t.id]
        to_complete = (round(calendar.business_seconds(t.created_at, t.completed_at) / 3600, 2)
                       if t.completed_at else "")
        rows.append([
            t.code, t.title, types.get(t.ticket_type_id, ""), t.status, name(t.requester_id),
            teams[t.requester_team_id]["name"] if t.requester_team_id else "",
            name(t.assignee_id), when(t.created_at), when(t.first_assigned_at),
            when(t.completed_at), t.sla_business_hours or "", result.state,
            round(result.elapsed_seconds / 3600, 2) if result.target_seconds else "",
            to_complete,
            when(before_work[t.id]["started_at"]), before_work[t.id]["rounds"],
            before_work[t.id]["comments"],
        ])
    header = ["Code", "Title", "Type", "Status", "Requested by", "Requester's team", "Assignee",
              "Filed", "First assigned", "Completed", "SLA (business hours)", "SLA state",
              "SLA business hours used", "Business hours to complete", "Work started",
              "Rounds with the requester before work started", "Comments before work started"]
    stamp = end.astimezone(calendar.tz).date().isoformat()
    return _csv(f"{space.acronym}-report-{stamp}.csv", header, rows)


@router.get("/admin/reports")
def get_company_report(
    period: Period = Depends(),  # noqa: B008
    _admin: User = Depends(require_company_admin),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    start, end = period.bounds(db)
    return {"period": {"start": start.isoformat(), "end": end.isoformat()},
            "teams": company_report(db, start, end),
            "setup": setup_timeline(db, tenant.created_at),
            "continuity": continuity(db, start, end)}


@router.get("/admin/reports.csv")
def get_company_report_csv(
    period: Period = Depends(),  # noqa: B008
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> StreamingResponse:
    start, end = period.bounds(db)
    header = ["Team", "Acronym", "Open", "In basket", "Open at risk", "Open breached",
              "Completed", "Median business hours to complete", "SLA met", "SLA missed",
              "% SLA met", "Filed and started", "% arrived complete",
              "Median rounds before work started"]
    rows = [[r["team"]["name"], r["team"]["acronym"], r["open"], r["basket"], r["open_at_risk"],
             r["open_breached"], r["completed"], r["median_hours"], r["sla_met"],
             r["sla_missed"], r["percent_met"], r["started"], r["percent_arrived_complete"],
             r["median_rounds"]] for r in company_report(db, start, end)]
    stamp = end.astimezone(company_calendar(db).tz).date().isoformat()
    return _csv(f"tessera-teams-report-{stamp}.csv", header, rows)
