"""Each team owns its status list unless the company enforces one list for everyone."""

import pytest


@pytest.fixture
def team(admin_client):
    c = admin_client
    c.add_user("tess@acme.example", "Tess")
    c.add_user("max@acme.example", "Max")
    space = c.make_team("Operations", "OPS", "tess@acme.example")
    tess = c.as_user("tess@acme.example")
    return c, tess, space


def _statuses(client, space):
    return client.get(f"/api/teams/{space}/statuses").json()


def _names(client, space):
    return [s["name"] for s in _statuses(client, space)["statuses"]]


def _set_policy(admin, *, enforced: bool):
    policies = admin.get("/api/admin/policies").json()
    body = {**policies, "status_policy_enforced": enforced,
            "statuses": [s["name"] for s in policies["statuses"]]}
    assert admin.put("/api/admin/policies", json=body).status_code == 200


def test_new_team_starts_with_a_copy_of_the_company_list(team):
    c, tess, space = team
    company = [s["name"] for s in c.get("/api/admin/policies").json()["statuses"]]

    result = _statuses(tess, space)

    assert result["source"] == "team" and result["editable"] is True
    assert [s["name"] for s in result["statuses"]] == company
    assert [s["name"] for s in result["statuses"] if s["is_done"]] == ["Completed"]


def test_team_admin_renames_reorders_adds_and_removes(team):
    _, tess, space = team
    current = _statuses(tess, space)["statuses"]
    by_name = {s["name"]: s["id"] for s in current}
    completed = by_name["Completed"]
    first_open = current[0]  # e.g. "Open"

    resp = tess.put(f"/api/teams/{space}/statuses", json={"statuses": [
        {"id": first_open["id"], "name": "Triage"},  # renamed, same row
        {"name": "Waiting on vendor"},               # new
        {"id": completed, "name": "Completed"},
    ]})

    assert resp.status_code == 200, resp.text
    after = resp.json()["statuses"]
    assert [s["name"] for s in after] == ["Triage", "Waiting on vendor", "Completed"]
    assert after[0]["id"] == first_open["id"]  # tickets pointing at it follow the rename
    assert after[2]["id"] == completed


def test_swapping_two_names_works(team):
    _, tess, space = team
    current = _statuses(tess, space)["statuses"]
    a, b, *rest = current
    swapped = [{"id": a["id"], "name": b["name"]}, {"id": b["id"], "name": a["name"]}] + [
        {"id": s["id"], "name": s["name"]} for s in rest
    ]

    assert tess.put(f"/api/teams/{space}/statuses", json={"statuses": swapped}).status_code == 200
    assert _names(tess, space)[:2] == [b["name"], a["name"]]


def test_completed_cannot_be_removed_or_renamed(team):
    _, tess, space = team
    current = _statuses(tess, space)["statuses"]
    completed = next(s for s in current if s["name"] == "Completed")
    others = [{"id": s["id"], "name": s["name"]} for s in current if s is not completed]

    removed = tess.put(f"/api/teams/{space}/statuses", json={"statuses": others})
    renamed = tess.put(f"/api/teams/{space}/statuses", json={"statuses": others + [
        {"id": completed["id"], "name": "Done"}, {"name": "Completed"},
    ]})

    assert removed.status_code == 400 and "mandatory" in removed.json()["detail"]
    assert renamed.status_code == 400 and "renamed" in renamed.json()["detail"]
    assert _names(tess, space) == [s["name"] for s in current]  # nothing changed


def test_duplicate_names_and_stale_ids_are_refused(team):
    _, tess, space = team
    current = _statuses(tess, space)["statuses"]
    keep = [{"id": s["id"], "name": s["name"]} for s in current]

    dup = tess.put(f"/api/teams/{space}/statuses",
                   json={"statuses": keep + [{"name": current[0]["name"].upper()}]})
    stale = tess.put(f"/api/teams/{space}/statuses",
                     json={"statuses": keep + [{"id": 999999, "name": "Ghost"}]})

    assert dup.status_code == 400 and "unique" in dup.json()["detail"]
    assert stale.status_code == 400 and "Reload" in stale.json()["detail"]


def test_members_see_the_list_but_cannot_edit(team):
    c, tess, space = team
    max_id = c.get("/api/users/search", params={"q": "max"}).json()[0]["id"]
    tess.post(f"/api/teams/{space}/members", json={"user_id": max_id})
    max_ = c.as_user("max@acme.example")

    result = _statuses(max_, space)
    keep = [{"id": s["id"], "name": s["name"]} for s in result["statuses"]]

    assert result["editable"] is False
    assert max_.put(f"/api/teams/{space}/statuses", json={"statuses": keep}).status_code == 403


def test_company_policy_overrides_team_lists_and_turning_it_off_restores_them(team):
    c, tess, space = team
    current = _statuses(tess, space)["statuses"]
    completed = next(s["id"] for s in current if s["name"] == "Completed")
    tess.put(f"/api/teams/{space}/statuses", json={"statuses": [
        {"name": "Ops queue"}, {"id": completed, "name": "Completed"},
    ]})

    _set_policy(c, enforced=True)
    under_policy = _statuses(tess, space)
    edit = tess.put(f"/api/teams/{space}/statuses", json={"statuses": [
        {"name": "Sneaky"}, {"id": completed, "name": "Completed"},
    ]})

    assert under_policy["source"] == "company" and under_policy["editable"] is False
    assert "Ops queue" not in [s["name"] for s in under_policy["statuses"]]
    assert edit.status_code == 400 and "company" in edit.json()["detail"]

    _set_policy(c, enforced=False)
    assert _names(tess, space) == ["Ops queue", "Completed"]  # the team's choices are back
