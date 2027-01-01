"""Milestone 7: the pilot's baseline metrics. Back-and-forth before work starts (the PRD's
hypothesis), the company's setup timeline, and continuity when people leave."""

import csv
import io

import pytest
from sqlalchemy import select

from app.pilot.__main__ import main as pilot_command
from app.tenant.models import Ticket


@pytest.fixture
def worked(org):
    """Four of Rita's (Finance's) Access requests to Operations:
    OPS-0001 Max starts at once (arrived complete);
    OPS-0002 Max asks Rita twice for more information, then starts (2 rounds, 3 comments);
    OPS-0003 Max starts, then asks Rita (asking after work started doesn't count);
    OPS-0004 nobody has touched yet (not started)."""
    codes = [org.file(title=f"Request {n}")["code"] for n in range(1, 5)]
    max_, rita = org.as_("max"), org.as_("rita")

    def ok(resp):
        assert resp.status_code == 200, resp.text

    def take(code):
        ok(max_.post(f"/api/tickets/{code}/assign", json={"assignee_id": org.ids["max"]}))

    def start(code):
        ok(max_.post(f"/api/tickets/{code}/status", json={"status": "In Progress"}))

    def ask_rita(code, comment):
        ok(max_.post(f"/api/tickets/{code}/assign",
                     json={"assignee_id": org.ids["rita"], "comment": comment}))

    take(codes[0])
    start(codes[0])

    take(codes[1])
    ask_rita(codes[1], "Which VPN group?")
    ok(rita.post(f"/api/tickets/{codes[1]}/send-back", json={"comment": "Finance"}))
    ask_rita(codes[1], "Read-only or full?")
    ok(rita.post(f"/api/tickets/{codes[1]}/send-back", json={}))
    start(codes[1])

    take(codes[2])
    start(codes[2])
    ask_rita(codes[2], "One more thing")
    return codes


def test_back_and_forth_before_work_starts(org, worked):
    report = org.as_("tess").get(f"/api/teams/{org.ops}/report").json()
    bf = report["back_and_forth"]
    assert {k: bf[k] for k in ("filed", "started", "arrived_complete",
                               "percent_arrived_complete", "median_rounds",
                               "median_comments")} == {
        "filed": 4, "started": 3, "arrived_complete": 2, "percent_arrived_complete": 66.7,
        "median_rounds": 0, "median_comments": 0}
    [by_type] = bf["by_type"]
    assert (by_type["type"], by_type["started"], by_type["arrived_complete"]) == (
        "Access request", 3, 2)
    this_week = [w for w in bf["weeks"] if w["started"]]
    assert [(w["started"], w["arrived_complete"]) for w in this_week] == [(3, 2)]

    # Finance owns none of them.
    fin = org.as_("rita").get(f"/api/teams/{org.fin}/report").json()["back_and_forth"]
    assert (fin["filed"], fin["percent_arrived_complete"]) == (0, None)

    # The team's CSV has each ticket's rounds and comments before work started.
    text = org.as_("tess").get(f"/api/teams/{org.ops}/report.csv").text
    rows = {r["Code"]: r for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff")))}
    rounds = "Rounds with the requester before work started"
    assert [rows[c][rounds] for c in worked] == ["0", "2", "0", "0"]
    assert rows[worked[1]]["Comments before work started"] == "3"  # 2 from Max, 1 from Rita
    assert rows[worked[3]]["Work started"] == ""


def test_company_report_has_setup_and_continuity(org, worked):
    report = org.c.get("/api/admin/reports").json()
    ops = next(t for t in report["teams"] if t["team"]["acronym"] == "OPS")
    assert (ops["started"], ops["percent_arrived_complete"], ops["median_rounds"]) == (
        3, 66.7, 0)

    steps = {s["step"]: s for s in report["setup"]}
    assert list(steps) == ["signed_up", "sso", "team_space", "ticket", "cross_team"]
    assert steps["signed_up"]["days_after_sign_up"] == 0
    assert steps["sso"]["at"] is None  # this company signs in by email code
    for key in ("team_space", "ticket", "cross_team"):
        assert steps[key]["at"] is not None and steps[key]["days_after_sign_up"] >= 0

    assert report["continuity"] == {"removed_from_team": 0, "left_company": 0,
                                    "returned_to_basket": 0, "stranded_now": 0,
                                    "stranded_codes": []}

    csv_text = org.c.get("/api/admin/reports.csv").text
    assert "% arrived complete" in csv_text.splitlines()[0]


def test_continuity_when_someone_leaves(org, worked):
    # Max holds OPS-0001 and OPS-0002 (OPS-0003 is with Rita); Tess removes him.
    assert org.as_("tess").delete(
        f"/api/teams/{org.ops}/members/{org.ids['max']}").status_code == 200
    kept = org.c.get("/api/admin/reports").json()["continuity"]
    assert (kept["removed_from_team"], kept["returned_to_basket"], kept["stranded_now"]) == (
        1, 2, 0)

    # A ticket stuck with someone who can't work it shows up (set directly: the app's own
    # rules never leave one).
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == worked[3])).one()
        ticket.assignee_id = org.ids["nina"]
    kept = org.c.get("/api/admin/reports").json()["continuity"]
    assert (kept["stranded_now"], kept["stranded_codes"]) == (1, [worked[3]])


def test_the_pilot_report_for_the_write_up(org, worked, capsys):
    assert pilot_command(["report", org.c.tenant.slug]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Acme: Tesserari baseline, ")
    assert "| Operations (OPS) | 4 | 3 | 66.7% | 0 | 0 | — (0 of 0) | 4 |" in out
    assert "| Finance (FIN) | 0 | 0 | — | — | 0 | — (0 of 0) | 0 |" in out
    assert "| Single sign-on connected | not yet | — |" in out
    assert "| First ticket between two teams | 20" in out
    assert "stranded with someone who can't work them now: 0 (target 0)" in out

    assert pilot_command(["report", org.c.tenant.slug, "--from", "2026-02-01",
                          "--to", "2026-01-01"]) == 1
    assert pilot_command(["report", "no-such-company"]) == 1


def test_reports_never_mix_companies(org, worked, company_client):
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    report = bravo.get("/api/admin/reports").json()
    assert report["teams"] == []
    steps = {s["step"]: s["at"] for s in report["setup"]}
    assert (steps["ticket"], steps["cross_team"]) == (None, None)
    assert report["continuity"]["stranded_now"] == 0
