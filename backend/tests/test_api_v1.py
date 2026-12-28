"""Milestone 6: the automation API. Operations' key ("Nightly import") acts as one of
Operations' members, named in Tessera-Act-As, with exactly their permissions."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import PublicSession
from app.public.models import Tenant
from app.tenant.models import ApiKey, Ticket
from tests.conftest import CompanyClient


def _key_for(org, space, admin_key) -> str:
    """Request, approve and create the secret of a key for a team; returns the secret."""
    req = org.as_(admin_key).post(f"/api/teams/{space}/api-access-requests",
                                  json={"name": "Nightly import"}).json()
    key = org.c.post(f"/api/admin/api-access-requests/{req['id']}/approve").json()
    made = org.as_(admin_key).post(f"/api/teams/{space}/api-keys/{key['id']}/secret")
    return made.json()["secret"]


@pytest.fixture
def api(org, outbox):
    """Operations' key, on a client with no session cookie: api.get(path, as_="max")."""
    secret = _key_for(org, org.ops, "tess")
    client = CompanyClient(org.c.tenant, outbox).http

    def call(method, path, *, as_="max", key=None, **kw):
        headers = {"authorization": f"Bearer {key or secret}", **kw.pop("headers", {})}
        if as_:
            headers["tessera-act-as"] = f"{as_}@acme.example"
        return client.request(method, path, headers=headers, **kw)

    return SimpleNamespace(secret=secret, client=client, call=call,
                           get=lambda path, **kw: call("GET", path, **kw),
                           post=lambda path, **kw: call("POST", path, **kw))


def _codes(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [t["code"] for t in resp.json()["tickets"]]


# ---------- who may call ----------


def test_a_call_needs_the_key_and_a_member_of_its_team(org, api):
    assert api.get("/api/v1/tickets").status_code == 200
    assert api.get("/api/v1/tickets", as_="tess").status_code == 200

    bare = api.client.get("/api/v1/tickets", headers={"tessera-act-as": "max@acme.example"})
    assert (bare.status_code, bare.headers["www-authenticate"]) == (401, "Bearer")
    assert api.get("/api/v1/tickets", key="tsk_wrong").status_code == 401
    assert api.client.get("/api/v1/tickets", headers={
        "authorization": f"Basic {api.secret}", "tessera-act-as": "max@acme.example"}
    ).status_code == 401

    no_member = api.get("/api/v1/tickets", as_=None)
    assert no_member.status_code == 403 and "Tessera-Act-As" in no_member.json()["detail"]
    for outsider in ("rita", "nina", "nobody"):  # another team, no team, no such person
        resp = api.get("/api/v1/tickets", as_=outsider)
        assert resp.status_code == 403
        assert "isn't an active member of Operations" in resp.json()["detail"]


def test_sessions_and_keys_never_stand_in_for_each_other(org, api):
    # A signed-in browser's cookie doesn't open the API...
    assert org.as_("max").get("/api/v1/tickets").status_code == 401
    # ...and the key doesn't open the UI's routes.
    assert api.get("/api/auth/me").status_code == 401
    assert api.get("/api/tickets?view=requested").status_code == 401


def test_rotated_revoked_and_foreign_keys_stop_working(org, api, company_client):
    with org.c.db() as db:
        key = db.scalars(select(ApiKey)).one()
        assert key.last_used_at is None
    api.get("/api/v1/tickets")
    with org.c.db() as db:
        assert db.get(ApiKey, key.id).last_used_at is not None

    new = org.as_("tess").post(f"/api/teams/{org.ops}/api-keys/{key.id}/secret").json()["secret"]
    assert api.get("/api/v1/tickets").status_code == 401  # the old secret
    assert api.get("/api/v1/tickets", key=new).status_code == 200
    org.as_("tess").post(f"/api/teams/{org.ops}/api-keys/{key.id}/revoke")
    assert api.get("/api/v1/tickets", key=new).status_code == 401

    # Another company's valid key, sent to this company's subdomain.
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    bravo.add_user("max@bravo.example", "Max B")
    space = bravo.make_team("Support", "SUP", "max@bravo.example")
    other = bravo.as_user("max@bravo.example")
    req = other.post(f"/api/teams/{space}/api-access-requests", json={"name": "B"}).json()
    key_b = bravo.post(f"/api/admin/api-access-requests/{req['id']}/approve").json()
    secret_b = other.post(f"/api/teams/{space}/api-keys/{key_b['id']}/secret").json()["secret"]
    assert api.client.get("/api/v1/tickets", headers={
        "authorization": f"Bearer {secret_b}", "tessera-act-as": "max@bravo.example"}
    ).status_code == 401
    assert bravo.http.get("/api/v1/tickets", headers={
        "authorization": f"Bearer {secret_b}", "tessera-act-as": "max@bravo.example"}
    ).status_code == 200


def test_an_inactive_subscription_stops_the_api(org, api):
    with PublicSession.begin() as s:
        s.get_one(Tenant, org.c.tenant.id).subscription_status = "unpaid"
    assert api.get("/api/v1/tickets").status_code == 402


def test_fair_use_limit_per_company_per_minute(org, api, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_calls_per_minute", 3)
    assert [api.get("/api/v1/tickets").status_code for _ in range(3)] == [200, 200, 200]
    over = api.get("/api/v1/tickets")
    assert over.status_code == 429
    assert 1 <= int(over.headers["retry-after"]) <= 60
    assert "limit of 3 API calls a minute" in over.json()["detail"]
    # Bad keys aren't counted against the company (they're rejected before the limit).
    assert api.get("/api/v1/tickets", key="tsk_wrong").status_code == 401


# ---------- reading ----------


@pytest.fixture
def tickets(org):
    """OPS-0001 open in the basket, OPS-0002 taken by Max, OPS-0003 completed; FIN-0001 is
    Finance's own (Operations can't see it). Filed a day apart, oldest first."""
    codes = [org.file(title=t)["code"] for t in ("Basket one", "Max has it", "All done")]
    max_ = org.as_("max")
    for code in codes[1:]:
        assert max_.post(f"/api/tickets/{code}/assign",
                         json={"assignee_id": org.ids["max"]}).status_code == 200
    assert max_.post(f"/api/tickets/{codes[2]}/status",
                     json={"status": "Completed"}).status_code == 200
    fin_type = org.as_("rita").post(f"/api/teams/{org.fin}/ticket-types", json={
        "name": "Invoice", "sla_business_hours": None, "sla_clock_start": "requested",
        "fields": []}).json()["id"]
    fin = org.as_("fay").post("/api/tickets", json={
        "ticket_type_id": fin_type, "title": "Pay the vendor", "answers": {}}).json()["code"]
    with org.c.db() as db:
        for days_ago, code in zip((3, 2, 1), codes, strict=True):
            t = db.scalars(select(Ticket).where(Ticket.code == code)).one()
            t.created_at = t.updated_at = datetime.now(UTC) - timedelta(days=days_ago)
    return [*codes, fin]


def test_list_shows_what_the_member_can_see_newest_first(org, api, tickets):
    assert _codes(api.get("/api/v1/tickets")) == ["OPS-0003", "OPS-0002", "OPS-0001"]
    row = api.get("/api/v1/tickets").json()["tickets"][-1]
    assert (row["title"], row["requester"]["email"], row["answers"]) == (
        "Basket one", "rita@acme.example", {"system": "VPN"})
    assert row["sla"]["state"] == "not_started" and row["assignee"] is None
    # Rita's team filed them, so Rita-the-requester sees them; Fay's FIN ticket isn't
    # Operations' business.
    assert "FIN-0001" not in _codes(api.get("/api/v1/tickets", as_="tess"))


def test_every_filter(org, api, tickets):
    q = lambda **params: _codes(api.get("/api/v1/tickets", params=params))  # noqa: E731
    today, yesterday = date.today(), date.today() - timedelta(days=1)
    assert q(state="open") == ["OPS-0002", "OPS-0001"]
    assert q(state="completed") == ["OPS-0003"]
    assert q(unassigned="true") == ["OPS-0001"]
    assert q(assignee="max@acme.example", state="open") == ["OPS-0002"]
    assert q(status="completed") == ["OPS-0003"]  # case doesn't matter
    assert q(type_id=org.access_type) == ["OPS-0003", "OPS-0002", "OPS-0001"]
    assert q(team_id=org.fin) == []
    assert q(opened_by="rita@acme.example") == ["OPS-0003", "OPS-0002", "OPS-0001"]
    assert q(opened_by="fay@acme.example") == []
    assert q(opened_from=str(yesterday)) == ["OPS-0003"]
    assert q(opened_to=str(today - timedelta(days=2))) == ["OPS-0002", "OPS-0001"]
    assert q(updated_from=str(today)) == []
    assert q(sla="not_started") == ["OPS-0001"]
    assert q(sla="met") == ["OPS-0003"]
    assert api.get("/api/v1/tickets", params={"sla": "late"}).status_code == 422
    assert api.get("/api/v1/tickets", params={"opened_by": "who@x.example"}).status_code == 400


def test_paging_with_a_cursor(org, api, tickets):
    first = api.get("/api/v1/tickets", params={"limit": 2}).json()
    assert [t["code"] for t in first["tickets"]] == ["OPS-0003", "OPS-0002"]
    second = api.get("/api/v1/tickets", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert ([t["code"] for t in second["tickets"]], second["next_cursor"]) == (["OPS-0001"], None)
    # With an SLA filter too.
    page = api.get("/api/v1/tickets", params={"limit": 1, "sla": "on_track"}).json()
    assert ([t["code"] for t in page["tickets"]], page["next_cursor"]) == (["OPS-0002"], None)
    assert api.get("/api/v1/tickets", params={"cursor": "nonsense"}).status_code == 400
    assert api.get("/api/v1/tickets", params={"limit": 101}).status_code == 422


def test_getting_particular_tickets(org, api, tickets):
    many = api.get("/api/v1/tickets", params={"codes": "ops-0002, OPS-0001,FIN-0001,OPS-9999"})
    assert _codes(many) == ["OPS-0002", "OPS-0001"]
    assert many.json()["missing"] == ["FIN-0001", "OPS-9999"]
    too_many = ",".join(f"OPS-{n:04}" for n in range(101))
    assert api.get("/api/v1/tickets", params={"codes": too_many}).status_code == 422

    one = api.get("/api/v1/tickets/ops-0002").json()
    assert (one["access"], one["code"], one["permissions"]["can_change_status"]) == (
        "full", "OPS-0002", True)
    # As on the ticket's page, anyone in the company sees another team's ticket's summary.
    assert api.get("/api/v1/tickets/FIN-0001").json() == {
        "access": "summary", "code": "FIN-0001", "title": "Pay the vendor", "status": "Open",
        "completed": False, "team": {"id": org.fin, "name": "Finance", "acronym": "FIN"}}
    assert api.get("/api/v1/tickets/OPS-9999").status_code == 404


def test_another_companys_tickets_never_appear(org, api, tickets, company_client):
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    assert _codes(api.get("/api/v1/tickets")) == ["OPS-0003", "OPS-0002", "OPS-0001"]
    with org.c.db() as db:
        assert db.scalar(select(Ticket.code).where(Ticket.code == "OPS-0001")) == "OPS-0001"
    assert bravo.http.get("/api/v1/tickets/OPS-0001", headers={
        "authorization": f"Bearer {api.secret}", "tessera-act-as": "max@acme.example"}
    ).status_code == 401


# ---------- changing tickets ----------


def _new(org, title, **answers):
    return {"ticket_type_id": org.access_type, "title": title, "answers": answers}


def _queued(org) -> list[tuple[str, str, str]]:
    """(ticket code, recipient key, event kind) for queued emails."""
    from app.tenant.models import NotificationQueue, TicketEvent, User

    keys = {f"{k}@acme.example": k for k in org.ids}
    with org.c.db() as db:
        rows = db.execute(
            select(Ticket.code, User.email, TicketEvent.kind)
            .join(NotificationQueue, NotificationQueue.ticket_event_id == TicketEvent.id)
            .join(User, User.id == NotificationQueue.user_id)
            .join(Ticket, Ticket.id == TicketEvent.ticket_id)
            .order_by(NotificationQueue.id)).all()
    return [(c, keys[e], k) for c, e, k in rows]


def test_filing_many_saves_the_good_ones_and_reports_the_rest(org, api):
    resp = api.post("/api/v1/tickets", json={"tickets": [
        _new(org, "Laptop for Sam", system="VPN"),
        _new(org, "No system chosen"),
        _new(org, "Email for Ana", system="Email"),
    ]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["saved"], body["failed"]) == (2, 1)
    ok_one, bad, ok_two = body["results"]
    assert (ok_one["code"], ok_two["code"]) == ("OPS-0001", "OPS-0002")  # no gap
    assert ok_one["ticket"]["requester"]["email"] == "max@acme.example"
    assert (bad["index"], bad["ok"], bad["code"]) == (1, False, None)
    assert "system" in bad["error"]["fields"]

    # One at a time, as in the UI.
    one = api.post("/api/v1/tickets", json=_new(org, "Payroll access", system="Payroll"))
    assert (one.status_code, one.json()["code"]) == (201, "OPS-0003")
    invalid = api.post("/api/v1/tickets", json=_new(org, "Nothing"))
    assert invalid.status_code == 400 and "system" in invalid.json()["detail"]["errors"]

    every_one_bad = api.post("/api/v1/tickets", json={"tickets": [_new(org, "x")]})
    assert (every_one_bad.status_code, every_one_bad.json()["saved"]) == (422, 0)
    too_many = api.post("/api/v1/tickets", json={"tickets": [_new(org, "x", system="VPN")] * 101})
    assert too_many.status_code == 422
    with org.c.db() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 3


def test_assigning_many_follows_the_ui_rules(org, api):
    codes = [org.file(title=f"T{n}")["code"] for n in range(4)]
    resp = api.post("/api/v1/tickets/assign", json={"items": [
        {"code": codes[0], "assignee": "max@acme.example"},
        {"code": codes[1], "assignee": "fay@acme.example"},  # not in Operations
        {"code": codes[2], "assignee": "tess@acme.example", "comment": "Yours"},
        {"code": codes[3], "assignee": "nobody@acme.example"},
        {"code": "OPS-9999", "assignee": "max@acme.example"},
    ]})
    assert resp.status_code == 200, resp.text
    results = resp.json()["results"]
    assert [r["ok"] for r in results] == [True, False, True, False, False]
    assert "owning team" in results[1]["error"]["detail"]
    assert results[0]["ticket"]["assignee"]["email"] == "max@acme.example"
    # The failed items queued nothing; the others queued their usual emails.
    assert sorted(_queued(org)) == sorted([
        (codes[0], "rita", "assigned"), (codes[0], "max", "assigned"),
        (codes[2], "rita", "commented"), (codes[2], "rita", "assigned"),
        (codes[2], "tess", "commented"), (codes[2], "tess", "assigned"),
    ])
    # Tess's ticket: Max isn't its assignee or a team admin, so he can't move it.
    again = api.post("/api/v1/tickets/assign", json={"items": [
        {"code": codes[2], "assignee": None}]})
    assert again.status_code == 422
    # Tess, a team admin, can send it to the basket.
    basket = api.post("/api/v1/tickets/assign", as_="tess",
                      json={"items": [{"code": codes[2], "assignee": None}]})
    assert basket.json()["results"][0]["ticket"]["assignee"] is None


def test_updating_many_follows_the_ui_rules(org, api):
    from app.tenant.settings import put_setting

    codes = [org.file(title=f"T{n}")["code"] for n in range(3)]
    api.post("/api/v1/tickets/assign", json={"items": [
        {"code": c, "assignee": "max@acme.example"} for c in codes[:2]]})

    as_tess = api.post("/api/v1/tickets/update", as_="tess",
                       json={"items": [{"code": codes[0], "status": "Completed"}]})
    assert "assignee" in as_tess.json()["results"][0]["error"]["detail"]

    with org.c.db() as db:
        put_setting(db, "require_comment_on_status_change", {"enabled": True})
    resp = api.post("/api/v1/tickets/update", json={"items": [
        {"code": codes[0], "status": "Completed"},  # no comment, but the company asks for one
        {"code": codes[1], "status": "Completed", "comment": "Done from the script."},
        {"code": codes[2], "comment": "Looking"},  # in the basket: Max isn't its assignee
        {"code": codes[0], "status": "Nonsense", "comment": "x"},
        {"code": codes[0]},
        {"code": codes[0], "comment": "Still on it"},
    ]})
    results = resp.json()["results"]
    assert [r["ok"] for r in results] == [False, True, False, False, False, True]
    assert "comment" in results[0]["error"]["detail"]
    assert results[1]["ticket"]["status"] == "Completed"
    assert "Say what to change" in results[4]["error"]["detail"]
    final = api.post("/api/v1/tickets/update", json={"items": [
        {"code": codes[1], "status": "Open", "comment": "Reopen"}]})
    assert final.status_code == 422  # Completed is final


def test_filing_with_another_team_and_sending_it_back(org, api):
    fin_type = org.as_("rita").post(f"/api/teams/{org.fin}/ticket-types", json={
        "name": "Invoice", "sla_business_hours": None, "sla_clock_start": "requested",
        "fields": []}).json()["id"]
    filed = api.post("/api/v1/tickets", json={"ticket_type_id": fin_type,
                                              "title": "Pay the vendor", "answers": {}})
    code = filed.json()["code"]
    assert (code, filed.json()["requester_team"]["acronym"]) == ("FIN-0001", "OPS")
    # Rita asks Max (the requester) for more information; the script answers as Max.
    assert org.as_("rita").post(f"/api/tickets/{code}/assign", json={
        "assignee_id": org.ids["rita"]}).status_code == 200
    assert org.as_("rita").post(f"/api/tickets/{code}/assign", json={
        "assignee_id": org.ids["max"], "comment": "Which vendor?"}).status_code == 200
    back = api.post("/api/v1/tickets/update", json={"items": [
        {"code": code, "send_back": True, "comment": "Acme Paper"}]})
    assert back.json()["results"][0]["ticket"]["assignee"]["email"] == "rita@acme.example"
    # Max can't assign Finance's ticket: only the owning team assigns.
    nope = api.post("/api/v1/tickets/assign", json={"items": [
        {"code": code, "assignee": "max@acme.example"}]})
    assert "owning team" in nope.json()["results"][0]["error"]["detail"]


def test_history_audit_and_emails_show_the_key(org, api, outbox):
    from datetime import timedelta as td

    from app.core.db import tenant_session
    from app.notifications.deliver import deliver_due
    from app.tenant.models import AuditLog

    code = org.file(title="Badge for Sam")["code"]
    api.post("/api/v1/tickets/assign", json={"items": [
        {"code": code, "assignee": "max@acme.example", "comment": "On it"}]})
    page = org.as_("rita").get(f"/api/tickets/{code}").json()
    [assigned] = [e for e in page["timeline"] if e["kind"] == "assigned"]
    [comment] = [e for e in page["timeline"] if e["kind"] == "comment"]
    via = {"id": assigned["data"]["via_api_key"]["id"], "name": "Nightly import"}
    assert assigned["data"]["via_api_key"] == via and comment["via_api_key"] == via
    created = next(e for e in page["timeline"] if e["kind"] == "created")
    assert "via_api_key" not in created["data"]  # Rita filed it in the browser

    with org.c.db() as db:
        details = [d for a, d in db.execute(select(AuditLog.action, AuditLog.details))
                   if a == "ticket.assigned"]
    assert details[0]["via_api_key"]["name"] == "Nightly import"

    tenant = org.c.tenant
    with tenant_session(tenant.schema_name) as db:
        deliver_due(db, tenant.slug, now=datetime.now(UTC) + td(minutes=5))
    [mail] = [m for m in outbox if m.to == "rita@acme.example" and code in m.subject]
    assert "Max took it (via API key Nightly import)." in mail.body
    assert "Max commented (via API key Nightly import)." in mail.body


def test_the_reference_shows_only_the_automation_api(org):
    http = org.c.http
    schema = http.get("/api/v1/openapi.json").json()
    assert sorted(schema["paths"]) == ["/api/v1/tickets", "/api/v1/tickets/assign",
                                       "/api/v1/tickets/update", "/api/v1/tickets/{code}"]
    assert set(schema["paths"]["/api/v1/tickets"]) == {"get", "post"}
    assert schema["components"]["securitySchemes"]["actAs"]["name"] == "Tessera-Act-As"
    page = http.get("/api/v1/docs")
    assert page.status_code == 200 and "/api/v1/openapi.json" in page.text
