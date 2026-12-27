"""Milestone 5: reports. Figures on a fixed scenario (company default calendar, Mon-Fri
09:00-17:00 Toronto, 16-hour SLA from first assignment), measured on Thu 14 January 2027 at
10:00, for 4-14 January:

- T1 filed Mon 4 Jan 09:00, completed Tue 5 Jan 11:00: 10 h to complete, SLA met.
- T2 filed Mon 4 Jan 09:00, completed Wed 13 Jan 09:00: 56 h to complete, SLA missed.
- T3 filed Wed 13 Jan 09:00, still in the basket: clock not started, 1 working day old.
- T4 filed and taken Mon 11 Jan 09:00, still open: 25 h used, breached, 3 working days old.
"""

import csv
import io
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.sla import service as sla_service
from app.tenant.models import Ticket

TZ = ZoneInfo("America/Toronto")
PERIOD = {"start": "2027-01-04", "end": "2027-01-14"}


def at(day: int, hour: int) -> datetime:
    return datetime(2027, 1, day, hour, tzinfo=TZ)


def _assign(client, code, who):
    resp = client.post(f"/api/tickets/{code}/assign", json={"assignee_id": who})
    assert resp.status_code == 200, resp.text


@pytest.fixture
def scenario(org, monkeypatch):
    max_ = org.as_("max")
    codes = [org.file(title=title)["code"] for title in ("T1", "T2", "T3", "T4")]
    for code in (codes[0], codes[1], codes[3]):
        _assign(max_, code, org.ids["max"])
    for code in codes[:2]:
        resp = max_.post(f"/api/tickets/{code}/status", json={"status": "Completed"})
        assert resp.status_code == 200, resp.text

    times = {  # code: (filed, first assigned, completed)
        codes[0]: (at(4, 9), at(4, 10), at(5, 11)),
        codes[1]: (at(4, 9), at(4, 9), at(13, 9)),
        codes[2]: (at(13, 9), None, None),
        codes[3]: (at(11, 9), at(11, 9), None),
    }
    with org.c.db() as db:
        for ticket in db.scalars(select(Ticket).where(Ticket.code.in_(codes))):
            ticket.created_at, ticket.first_assigned_at, ticket.completed_at = times[ticket.code]
            ticket.sla_met = ticket.sla_elapsed_seconds = None
            sla_service.freeze(db, ticket)
    monkeypatch.setattr(sla_service, "now", lambda: at(14, 10))
    return codes


def test_the_team_report_on_a_fixed_scenario(org, scenario):
    resp = org.as_("max").get(f"/api/teams/{org.ops}/report", params=PERIOD)
    assert resp.status_code == 200, resp.text
    report = resp.json()

    assert report["completion"] == {
        "count": 2, "median_hours": 33.0, "p90_hours": 56.0,
        "by_type": [{"type": "Access request", "count": 2}],
    }
    assert report["open"] == {
        "count": 2, "basket": 1,
        "by_status": [{"status": "Open", "count": 2}],
        "by_sla": {"on_track": 0, "at_risk": 0, "breached": 1, "paused": 0, "not_started": 1,
                   "none": 0},
        "by_age": [{"band": "under 1 day", "count": 0}, {"band": "1–3 days", "count": 1},
                   {"band": "3–5 days", "count": 1}, {"band": "over 5 days", "count": 0}],
    }
    assert report["sla"] == {
        "met": 1, "missed": 1, "percent_met": 50.0,
        "weeks": [{"week": "2027-01-04", "met": 1, "missed": 0},
                  {"week": "2027-01-11", "met": 0, "missed": 1}],
    }


def test_periods_and_ticket_types_narrow_the_report(org, scenario):
    max_ = org.as_("max")
    first_week = max_.get(f"/api/teams/{org.ops}/report",
                          params={"start": "2027-01-04", "end": "2027-01-08"}).json()
    assert (first_week["completion"]["count"], first_week["sla"]["percent_met"]) == (1, 100.0)
    assert first_week["open"]["count"] == 2  # open tickets are always "now"

    last_3_days = max_.get(f"/api/teams/{org.ops}/report", params={"days": 3}).json()
    assert last_3_days["completion"]["count"] == 1  # T2, completed Wed 13 Jan

    by_type = max_.get(f"/api/teams/{org.ops}/report",
                       params={**PERIOD, "type_id": org.access_type}).json()
    assert by_type["completion"]["count"] == 2

    bad = [({"start": "2027-01-04"}, 400), ({"start": "2027-01-10", "end": "2027-01-04"}, 400),
           ({"start": "2026-01-01", "end": "2027-01-14"}, 400), ({"days": 0}, 422)]
    for params, status in bad:
        assert max_.get(f"/api/teams/{org.ops}/report", params=params).status_code == status


def test_who_can_see_which_report(org, scenario):
    path = f"/api/teams/{org.ops}/report"
    assert org.as_("tess").get(path, params=PERIOD).status_code == 200
    assert org.as_("fay").get(path, params=PERIOD).status_code == 404  # another team
    assert org.as_("nina").get(path, params=PERIOD).status_code == 404  # no team
    # The company admin sees every team's numbers...
    assert org.c.get(path, params=PERIOD).status_code == 200
    company = org.c.get("/api/admin/reports", params=PERIOD).json()["teams"]
    ops = next(r for r in company if r["team"]["acronym"] == "OPS")
    assert {k: ops[k] for k in ("open", "basket", "open_breached", "completed", "sla_met",
                                "sla_missed", "percent_met", "median_hours")} == {
        "open": 2, "basket": 1, "open_breached": 1, "completed": 2, "sla_met": 1,
        "sla_missed": 1, "percent_met": 50.0, "median_hours": 33.0}
    assert {r["team"]["acronym"] for r in company} == {"OPS", "FIN"}
    # ...but not ticket content: no team CSV, and still only a summary of the ticket.
    assert org.c.get(f"{path}.csv", params=PERIOD).status_code == 404
    assert org.c.get(f"/api/tickets/{scenario[0]}").json()["access"] == "summary"
    assert org.as_("max").get("/api/admin/reports").status_code == 403
    # A type from another team isn't accepted.
    fin_type = org.as_("rita").post(f"/api/teams/{org.fin}/ticket-types", json={
        "name": "Invoice", "sla_business_hours": 8, "sla_clock_start": "requested",
        "fields": []}).json()["id"]
    assert org.as_("max").get(path, params={"type_id": fin_type}).status_code == 404


def _read_csv(resp) -> list[list[str]]:
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert resp.headers["content-disposition"].startswith("attachment;")
    return list(csv.reader(io.StringIO(resp.text.lstrip("\ufeff"))))


def test_the_team_csv_lists_its_tickets(org, scenario):
    rows = _read_csv(org.as_("max").get(f"/api/teams/{org.ops}/report.csv", params=PERIOD))
    header, body = rows[0], rows[1:]
    assert header[:4] == ["Code", "Title", "Type", "Status"]
    by_title = {r[1]: dict(zip(header, r, strict=True)) for r in body}
    assert set(by_title) == {"T1", "T2", "T3", "T4"}
    assert by_title["T1"]["SLA state"] == "met"
    assert by_title["T1"]["Business hours to complete"] == "10.0"
    assert by_title["T1"]["Completed"] == "2027-01-05 11:00"
    assert by_title["T4"]["SLA state"] == "breached"
    assert by_title["T4"]["Requested by"] == "Rita"
    assert by_title["T4"]["Requester's team"] == "Finance"


def test_csv_cells_cannot_become_spreadsheet_formulas(org, scenario):
    org.file(title='=HYPERLINK("http://evil.example","Click")')
    org.file(title="-2+3")
    rows = _read_csv(org.as_("max").get(f"/api/teams/{org.ops}/report.csv", params=PERIOD))
    titles = [r[1] for r in rows[1:]]
    assert "'=HYPERLINK(\"http://evil.example\",\"Click\")" in titles
    assert "'-2+3" in titles

    rows = _read_csv(org.c.get("/api/admin/reports.csv", params=PERIOD))
    assert rows[0][:3] == ["Team", "Acronym", "Open"]
    assert {r[1] for r in rows[1:]} == {"OPS", "FIN"}


def test_another_companys_team_reports_are_not_found(org, scenario, company_client):
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    assert bravo.get(f"/api/teams/{org.ops}/report").status_code == 404
    assert bravo.get(f"/api/teams/{org.ops}/report.csv").status_code == 404
    assert bravo.get("/api/admin/reports").json()["teams"] == []
