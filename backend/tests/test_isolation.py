"""Cross-tenant isolation: launch-blocking. One company must never see another's data."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.core.db import tenant_session
from app.main import app
from app.tenant.models import User, UserStatus


@pytest.fixture
def two_companies(make_company):
    a = make_company("Alpha")
    b = make_company("Bravo")
    with tenant_session(b.schema_name) as db, db.begin():
        db.add(User(email="extra@bravo.example", display_name="Extra", status=UserStatus.ACTIVE))
    return a, b


def test_orm_queries_only_see_own_company(two_companies):
    a, b = two_companies
    with tenant_session(a.schema_name) as db:
        emails_a = set(db.scalars(select(User.email)).all())
    with tenant_session(b.schema_name) as db:
        emails_b = set(db.scalars(select(User.email)).all())

    assert len(emails_a) == 1 and len(emails_b) == 2
    assert emails_a.isdisjoint(emails_b)


def test_raw_sql_is_pinned_to_own_schema(two_companies):
    """Even unqualified raw SQL resolves to the session's own schema via search_path."""
    a, _ = two_companies
    with tenant_session(a.schema_name) as db, db.begin():
        count = db.execute(text("SELECT count(*) FROM users")).scalar_one()
        path = db.execute(text("SHOW search_path")).scalar_one()
    assert count == 1
    assert path.strip('"') == a.schema_name


def test_invalid_schema_name_is_rejected():
    with pytest.raises(ValueError), tenant_session('public"; DROP SCHEMA x; --'):
        pass


def test_http_requests_are_scoped_by_subdomain(two_companies):
    a, b = two_companies
    client = TestClient(app)

    resp_a = client.get("/api/company", headers={"host": f"{a.slug}.tessera.localhost"})
    resp_b = client.get("/api/company", headers={"host": f"{b.slug}.tessera.localhost"})

    assert resp_a.status_code == 200 and resp_a.json()["slug"] == a.slug
    assert resp_a.json()["user_count"] == 1
    assert resp_b.status_code == 200 and resp_b.json()["user_count"] == 2


def test_unknown_or_public_host_gets_404():
    client = TestClient(app)
    assert client.get("/api/company", headers={"host": "nope.tessera.localhost"}).status_code == 404
    assert client.get("/api/company", headers={"host": "tessera.localhost"}).status_code == 404


def test_team_space_ids_from_another_company_are_not_found(admin_client, company_client):
    """Bravo's own admin, on Bravo's subdomain, asking for Alpha's team space and ticket
    type by id: every team route answers 404 (the ids don't exist in Bravo's schema)."""
    alpha = admin_client
    alpha.add_user("tess@alpha.example", "Tess")
    space = alpha.make_team("Operations", "OPS", "tess@alpha.example")
    type_id = alpha.post(f"/api/teams/{space}/ticket-types",
                         json={"name": "Access", "fields": []}).json()["id"]
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)

    for url in (f"/api/teams/{space}", f"/api/teams/{space}/members",
                f"/api/teams/{space}/statuses", f"/api/teams/{space}/ticket-types",
                f"/api/teams/{space}/ticket-types/{type_id}"):
        assert bravo.get(url).status_code == 404, url
    assert bravo.post(f"/api/teams/{space}/ticket-types",
                      json={"name": "x", "fields": []}).status_code == 404
    assert "tess@alpha.example" not in {u["email"] for u in bravo.get("/api/users/search").json()}


def test_tickets_and_files_from_another_company_are_not_found(org, company_client):
    """Alpha has OPS-0001 with a file. Bravo has its own OPS team and OPS-0001. On Bravo's
    subdomain, Alpha's ids are never found and the same code means Bravo's own ticket."""
    [file_id] = [a["id"] for a in org.as_("rita").post(
        "/api/attachments", files=[("files", ("a.pdf", b"alpha secret", "application/pdf"))]
    ).json()]
    alpha = org.file("rita", answers={"system": "VPN", "approval": [file_id]})

    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    bravo_ops = bravo.make_team("Operations", "OPS", bravo.admin_email)
    bravo_type = bravo.post(f"/api/teams/{bravo_ops}/ticket-types",
                            json={"name": "Help", "fields": []}).json()["id"]
    mine = bravo.post("/api/tickets", json={"ticket_type_id": bravo_type, "title": "Bravo's own",
                                            "answers": {}}).json()

    assert mine["code"] == "OPS-0001"  # numbering is per company
    same_code = bravo.get("/api/tickets/OPS-0001").json()
    assert same_code["title"] == "Bravo's own" and same_code["code"] == alpha["code"]
    for url in (f"/api/attachments/{file_id}", f"/api/teams/{org.ops}/tickets/search",
                "/api/tickets/OPS-0002"):
        assert bravo.get(url).status_code == 404, url
    assert bravo.get("/api/tickets", params={"view": "team", "team_id": org.ops}).status_code == 404
    assert bravo.post("/api/tickets", json={"ticket_type_id": org.access_type, "title": "x",
                                            "answers": {"system": "VPN"}}).status_code == 404
    claimed = bravo.post("/api/tickets", json={"ticket_type_id": bravo_type, "title": "x",
                                               "answers": {}, "links": ["OPS-0002"]})
    assert claimed.status_code == 404
    assert [t["name"] for t in bravo.get("/api/team-directory").json()] == ["Operations"]
    assert [t["title"] for t in bravo.get("/api/tickets", params={"view": "requested"}).json()
            ] == ["Bravo's own"]
