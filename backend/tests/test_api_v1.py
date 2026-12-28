"""Milestone 6: the automation API. Operations' key ("Nightly import") acts as one of
Operations' members, named in Tessera-Act-As, with exactly their permissions."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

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
