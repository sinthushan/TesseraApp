"""Team admins manage their own team's members, within company rules."""

import pytest


@pytest.fixture
def team(admin_client):
    """Acme with: Tess (team admin of Operations), Max (company user, not in the team),
    and Pam (pending: not approved by the company admin)."""
    c = admin_client
    ids = {
        "tess": c.add_user("tess@acme.example", "Tess"),
        "max": c.add_user("max@acme.example", "Max"),
        "pam": c.add_user("pam@acme.example", "Pam", active=False),
    }
    space = c.make_team("Operations", "OPS", "tess@acme.example")
    return c, space, ids


def _members(client, space):
    return {m["email"]: m["role"] for m in client.get(f"/api/teams/{space}/members").json()}


def test_team_admin_adds_an_active_colleague(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")

    resp = tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    assert resp.status_code == 201, resp.text
    assert _members(tess, space) == {"tess@acme.example": "team_admin",
                                     "max@acme.example": "member"}


def test_only_active_people_can_be_added(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")

    resp = tess.post(f"/api/teams/{space}/members", json={"user_id": ids["pam"]})

    assert resp.status_code == 400 and "active" in resp.json()["detail"]


def test_adding_someone_twice_is_refused(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")
    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    assert tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]}).status_code == 400


def test_member_can_see_but_not_manage(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")
    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})
    max_ = c.as_user("max@acme.example")

    assert max_.get(f"/api/teams/{space}").json()["can_manage"] is False
    assert len(_members(max_, space)) == 2
    assert max_.delete(f"/api/teams/{space}/members/{ids['tess']}").status_code == 403


def test_outsider_gets_404_for_the_space(team):
    c, space, _ = team
    max_ = c.as_user("max@acme.example")  # in the company, not in the team

    assert max_.get(f"/api/teams/{space}").status_code == 404
    assert max_.get(f"/api/teams/{space}/members").status_code == 404


def test_team_admin_of_another_team_cannot_manage_this_one(team):
    c, space, ids = team
    c.make_team("Finance", "FIN", "max@acme.example")  # Max runs Finance
    max_ = c.as_user("max@acme.example")

    resp = max_.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    assert resp.status_code == 404


def test_company_admin_can_manage_any_team(team):
    c, space, ids = team  # c is signed in as the company admin, who isn't in Operations

    assert c.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]}).status_code == 201
    assert "max@acme.example" in _members(c, space)


def test_last_team_admin_cannot_be_demoted_or_removed(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")

    demote = tess.patch(f"/api/teams/{space}/members/{ids['tess']}", json={"role": "member"})
    remove = tess.delete(f"/api/teams/{space}/members/{ids['tess']}")

    assert demote.status_code == 400 and "at least one team admin" in demote.json()["detail"]
    assert remove.status_code == 400


def test_promote_then_step_down(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")
    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    promote = tess.patch(f"/api/teams/{space}/members/{ids['max']}", json={"role": "team_admin"})
    step_down = tess.patch(f"/api/teams/{space}/members/{ids['tess']}", json={"role": "member"})

    assert promote.status_code == 200 and step_down.status_code == 200
    assert _members(c, space) == {"tess@acme.example": "member", "max@acme.example": "team_admin"}


def test_removing_a_member(team):
    c, space, ids = team
    tess = c.as_user("tess@acme.example")
    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    assert tess.delete(f"/api/teams/{space}/members/{ids['max']}").status_code == 200
    assert "max@acme.example" not in _members(tess, space)
    assert tess.delete(f"/api/teams/{space}/members/{ids['max']}").status_code == 404


def test_leaving_the_company_removes_all_memberships(team, monkeypatch):
    c, space, ids = team
    monkeypatch.setattr("app.admin.routes.try_sync_seat_count", lambda tenant: None)
    finance = c.make_team("Finance", "FIN", "max@acme.example")
    c.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})

    assert c.post(f"/api/admin/users/{ids['max']}/deactivate").status_code == 200

    assert "max@acme.example" not in _members(c, space)
    assert _members(c, finance) == {}  # even as Finance's only team admin


def test_member_actions_are_audited(team):
    from sqlalchemy import select

    from app.core.db import tenant_session
    from app.tenant.models import AuditLog

    c, space, ids = team
    tess = c.as_user("tess@acme.example")
    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})
    tess.delete(f"/api/teams/{space}/members/{ids['max']}")

    with tenant_session(c.tenant.schema_name) as db:
        actions = db.scalars(select(AuditLog.action).where(AuditLog.action.like("team.%"))).all()
    assert actions == ["team.member_added", "team.member_removed"]


def test_people_search_lists_active_users_only(team):
    c, _, _ = team
    found = {u["email"] for u in c.get("/api/users/search", params={"q": "a"}).json()}
    assert "max@acme.example" in found and "pam@acme.example" not in found


def test_team_routes_reject_another_companys_session(team, company_client):
    c, space, ids = team
    other = company_client("Bravo")
    other.http.cookies.set("tessera_session", c.http.cookies.get("tessera_session"))
    other.csrf = c.csrf

    assert other.get(f"/api/teams/{space}").status_code == 401
    added = other.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})
    assert added.status_code == 401


def test_joining_or_leaving_a_team_resyncs_billed_seats(team, monkeypatch):
    """Team members are the people a company pays for, so both changes update Stripe."""
    c, space, ids = team
    synced = []
    monkeypatch.setattr("app.teams.routes.try_sync_seat_count",
                        lambda tenant: synced.append(tenant.slug))
    tess = c.as_user("tess@acme.example")

    tess.post(f"/api/teams/{space}/members", json={"user_id": ids["max"]})
    tess.delete(f"/api/teams/{space}/members/{ids['max']}")

    assert synced == [c.tenant.slug, c.tenant.slug]


def test_a_refused_change_does_not_touch_billing(team, monkeypatch):
    c, space, ids = team
    synced = []
    monkeypatch.setattr("app.teams.routes.try_sync_seat_count",
                        lambda tenant: synced.append(tenant.slug))
    tess = c.as_user("tess@acme.example")

    assert tess.post(f"/api/teams/{space}/members", json={"user_id": ids["pam"]}).status_code == 400
    assert synced == []
