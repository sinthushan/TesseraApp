"""Milestone 5: SLA warnings, checked by the worker. Company default calendar (Mon-Fri
09:00-17:00 Toronto) and a 16-hour SLA: at risk with 4 business hours left, breached at 0."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.db import tenant_session
from app.notifications.deliver import deliver_due
from app.sla.alerts import check_slas
from app.tenant.models import NotificationQueue, Ticket, TicketEvent, User
from tests.test_notification_prefs import _policies

TZ = ZoneInfo("America/Toronto")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=TZ)


AT_RISK = at(5, 13, 30)  # 12.5 h used of 16
BREACHED = at(6, 10)  # 17 h used


def _assign(client, code, who):
    resp = client.post(f"/api/tickets/{code}/assign", json={"assignee_id": who})
    assert resp.status_code == 200, resp.text


def _taken_monday(org, assignee="max", **body) -> str:
    """A ticket taken by `assignee` at 09:00 on Mon 4 January 2027."""
    code = org.file(**body)["code"]
    _assign(org.as_(assignee), code, org.ids[assignee])
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        ticket.created_at = ticket.first_assigned_at = at(4, 9)
        for event in db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket.id)):
            event.created_at = at(4, 9)
        db.execute(NotificationQueue.__table__.delete())  # only the SLA emails matter here
    return code


def _check(org, moment: datetime) -> int:
    with org.c.db() as db:
        return check_slas(db, moment)


def _sla_queue(org) -> list[tuple[str, str, str]]:
    """(ticket code, recipient key, event kind) for queued SLA warnings."""
    keys = {f"{k}@acme.example": k for k in org.ids}
    with org.c.db() as db:
        rows = db.execute(
            select(Ticket.code, User.email, TicketEvent.kind)
            .join(NotificationQueue, NotificationQueue.ticket_event_id == TicketEvent.id)
            .join(User, User.id == NotificationQueue.user_id)
            .join(Ticket, Ticket.id == TicketEvent.ticket_id)
            .where(TicketEvent.kind.in_(("sla_at_risk", "sla_breached")))
            .order_by(NotificationQueue.id)
        ).all()
    return [(c, keys[e], k) for c, e, k in rows]


def test_one_at_risk_then_one_breach_warning_to_the_assignee(org, outbox):
    code = _taken_monday(org)
    with org.c.db() as db:
        before = db.scalars(select(Ticket.updated_at).where(Ticket.code == code)).one()

    assert _check(org, at(5, 11)) == 0  # 10 h used: on track
    assert _check(org, AT_RISK) == 1
    assert _check(org, AT_RISK + timedelta(minutes=5)) == 0  # once per level
    assert _check(org, BREACHED) == 1
    assert _check(org, BREACHED + timedelta(hours=1)) == 0
    assert _sla_queue(org) == [(code, "max", "sla_at_risk"), (code, "max", "sla_breached")]

    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        assert ticket.sla_alerted == "breached"
        assert ticket.updated_at == before  # a warning isn't an update
    timeline = org.as_("max").get(f"/api/tickets/{code}").json()["timeline"]
    at_risk = next(e for e in timeline if e["kind"] == "sla_at_risk")
    assert at_risk["actor"] is None
    assert at_risk["data"]["remaining_seconds"] == int(3.5 * 3600)

    tenant = org.c.tenant
    with tenant_session(tenant.schema_name) as db:
        deliver_due(db, tenant.slug, now=datetime.now(UTC) + timedelta(minutes=5))
    [mail] = [m for m in outbox if m.to == "max@acme.example" and code in m.subject]
    assert "SLA at risk: 3h 30m left (due Jan 5, 17:00)" in mail.body
    assert "SLA breached" in mail.body


def test_a_ticket_found_already_breached_gets_only_the_breach_warning(org):
    code = _taken_monday(org)
    assert _check(org, BREACHED) == 1
    assert _sla_queue(org) == [(code, "max", "sla_breached")]


def test_basket_tickets_and_outside_assignees_warn_the_team_admins(org):
    org.as_("tess").put(f"/api/teams/{org.ops}/ticket-types/{org.access_type}", json={
        "name": "Access request", "sla_business_hours": 16, "sla_clock_start": "requested",
        "fields": [{"key": "system", "label": "System", "type": "dropdown", "required": True,
                    "options": ["VPN"]}],
    })
    basket = org.file()["code"]
    with org.c.db() as db:
        db.scalars(select(Ticket).where(Ticket.code == basket)).one().created_at = at(4, 9)
    assert _check(org, AT_RISK) == 1
    assert _sla_queue(org) == [(basket, "tess", "sla_at_risk")]


def test_nothing_while_with_the_requester_and_never_to_the_requester(org):
    code = _taken_monday(org)
    assert _check(org, AT_RISK) == 1
    _assign(org.as_("max"), code, org.ids["rita"])  # asked Rita for more information
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        last = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket.id,
                                                    TicketEvent.kind == "assigned")
                          .order_by(TicketEvent.id.desc())).first()
        last.created_at = at(5, 14)
    assert _check(org, at(7, 16)) == 0  # paused: the clock stopped at 13 h
    assert [k for _, k, _ in _sla_queue(org)] == ["max"]


def test_the_preference_and_company_lock_are_honoured(org):
    first = _taken_monday(org)
    assert org.as_("max").put("/api/me/notifications",
                              json={"sla_warnings": False}).status_code == 200
    assert _check(org, AT_RISK) == 1  # still recorded in the history...
    assert _sla_queue(org) == []  # ...but no email

    _policies(org, sla_warnings={"enabled": True, "locked": True})
    assert _check(org, BREACHED) == 1
    assert _sla_queue(org) == [(first, "max", "sla_breached")]


def test_completed_tickets_are_left_alone_and_old_results_are_frozen(org):
    code = _taken_monday(org)
    assert org.as_("max").post(f"/api/tickets/{code}/status",
                               json={"status": "Completed"}).status_code == 200
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        ticket.completed_at = at(5, 10)  # 9 business hours after it was taken
        ticket.sla_met = ticket.sla_elapsed_seconds = None  # as if completed before M5
    assert _check(org, BREACHED) == 0
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        assert (ticket.sla_met, ticket.sla_elapsed_seconds) == (True, 9 * 3600)
