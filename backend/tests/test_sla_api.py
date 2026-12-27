"""Milestone 5: SLAs on tickets through the API, measured at a fixed moment on the company's
default calendar (Mon-Fri 09:00-17:00, America/Toronto).

The ticket's history is moved to Mon 4 January 2027: filed 09:00, taken by Max 10:00, sent
to Rita for more information 14:00, sent back by her Tue 11:00. 16 business hours, clock
from first assignment."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.sla import service as sla_service
from app.tenant.models import Ticket, TicketEvent
from app.tenant.settings import put_setting

TZ = ZoneInfo("America/Toronto")
H = 3600


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=TZ)


@pytest.fixture
def clock(monkeypatch):
    """Set the SLA clock: clock(at(5, 15))."""
    def set_to(moment: datetime) -> None:
        monkeypatch.setattr(sla_service, "now", lambda: moment)
    return set_to


def _assign(client, code, who, comment=""):
    resp = client.post(f"/api/tickets/{code}/assign", json={"assignee_id": who, "comment": comment})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _scenario(org) -> str:
    """Rita's Access request, worked as in the module docstring, history moved to 2027."""
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["max"])
    _assign(org.as_("max"), code, org.ids["rita"], "Which VPN group?")
    assert org.as_("rita").post(f"/api/tickets/{code}/send-back",
                                json={"comment": "Finance."}).status_code == 200
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        ticket.created_at, ticket.first_assigned_at = at(4, 9), at(4, 10)
        events = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket.id,
                                                      TicketEvent.kind == "assigned")
                            .order_by(TicketEvent.id)).all()
        for event, moment in zip(events, (at(4, 10), at(4, 14), at(5, 11)), strict=True):
            event.created_at = moment
    return code


def test_a_ticket_shows_its_sla_on_its_page_and_in_the_queue(org, clock):
    code = _scenario(org)
    clock(at(5, 15))

    sla = org.as_("max").get(f"/api/tickets/{code}").json()["sla"]
    assert sla == {
        "state": "on_track", "target_seconds": 16 * H, "elapsed_seconds": 8 * H,
        "remaining_seconds": 8 * H, "due_at": at(6, 15).astimezone(sla_service.UTC).isoformat(),
        "paused": False, "started_at": at(4, 10).astimezone(sla_service.UTC).isoformat(),
        "business_hours": 16, "clock_start": "first_assigned",
    }
    [row] = org.as_("tess").get(
        "/api/tickets", params={"view": "team", "team_id": org.ops}).json()
    assert row["sla"]["state"] == "on_track"
    # Rita (requester side) sees the same SLA; Nina (no team) gets the summary only.
    assert org.as_("rita").get(f"/api/tickets/{code}").json()["sla"]["state"] == "on_track"
    assert "sla" not in org.as_("nina").get(f"/api/tickets/{code}").json()


def test_queues_can_be_filtered_by_sla_state(org, clock):
    code = _scenario(org)
    other = org.file(title="Not started yet")["code"]  # in the basket: clock not started
    tess = org.as_("tess")

    def queue(sla: str) -> list[str]:
        resp = tess.get("/api/tickets", params={"view": "team", "team_id": org.ops, "sla": sla})
        assert resp.status_code == 200, resp.text
        return [r["code"] for r in resp.json()]

    clock(at(6, 11))  # 12 h used: 4 h (25%) left
    assert queue("at_risk") == [code]
    assert queue("not_started") == [other]
    assert queue("on_track") == []
    clock(at(7, 10))
    assert queue("breached") == [code]
    assert tess.get("/api/tickets", params={"view": "team", "team_id": org.ops,
                                            "sla": "late"}).status_code == 422


def test_paused_while_with_the_requester(org, clock):
    code = _scenario(org)
    _assign(org.as_("max"), code, org.ids["rita"], "One more thing?")
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        last = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket.id,
                                                    TicketEvent.kind == "assigned")
                          .order_by(TicketEvent.id.desc())).first()
        last.created_at = at(5, 15)
    clock(at(6, 12))
    sla = org.as_("rita").get(f"/api/tickets/{code}").json()["sla"]
    assert (sla["state"], sla["paused"], sla["elapsed_seconds"], sla["due_at"]) == (
        "paused", True, 8 * H, None)


def test_the_result_is_frozen_at_completion_and_survives_calendar_edits(org):
    code = org.file()["code"]
    max_ = org.as_("max")
    _assign(max_, code, org.ids["max"])
    done = max_.post(f"/api/tickets/{code}/status", json={"status": "Completed"})
    assert done.status_code == 200, done.text
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        assert ticket.sla_met is True  # completed minutes after it was taken
        assert ticket.sla_elapsed_seconds is not None
        # Pretend it took 20 business hours, then make every day a day off.
        ticket.sla_met, ticket.sla_elapsed_seconds = False, 20 * H
        put_setting(db, "business_hours", {"timezone": "America/Toronto", "weekly": {},
                                           "holidays": []})
    sla = max_.get(f"/api/tickets/{code}").json()["sla"]
    assert (sla["state"], sla["elapsed_seconds"], sla["remaining_seconds"]) == (
        "missed", 20 * H, -4 * H)


def test_freezing_measures_business_time_without_the_pauses(org):
    code = _scenario(org)
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        ticket.completed_at = at(6, 10)
        sla_service.freeze(db, ticket)
        assert (ticket.sla_met, ticket.sla_elapsed_seconds) == (True, 11 * H)


def test_tickets_without_an_sla(org):
    org.as_("tess").put(f"/api/teams/{org.ops}/ticket-types/{org.access_type}", json={
        "name": "Access request", "sla_business_hours": None, "sla_clock_start": "requested",
        "fields": [{"key": "system", "label": "System", "type": "dropdown", "required": True,
                    "options": ["VPN"]}],
    })
    code = org.file()["code"]
    assert org.as_("rita").get(f"/api/tickets/{code}").json()["sla"]["state"] == "none"
