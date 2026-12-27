"""Team admins define ticket types: intake form (versioned), SLA, archive."""

import pytest

FORM = [
    {"key": "system", "label": "System", "type": "dropdown", "required": True,
     "options": ["VPN", "Email"]},
    {"key": "start", "label": "Start date", "type": "date"},
]
ACCESS = {"name": "Access request", "description": "Ask for access to a system.",
          "sla_business_hours": 16, "sla_clock_start": "first_assigned", "fields": FORM}


@pytest.fixture
def team(admin_client):
    c = admin_client
    c.add_user("tess@acme.example", "Tess")
    c.add_user("max@acme.example", "Max")
    c.add_user("rita@acme.example", "Rita")  # a requester from elsewhere in the company
    space = c.make_team("Operations", "OPS", "tess@acme.example")
    tess = c.as_user("tess@acme.example")
    max_id = c.get("/api/users/search", params={"q": "max"}).json()[0]["id"]
    tess.post(f"/api/teams/{space}/members", json={"user_id": max_id})
    return c, tess, space


def _create(client, space, **overrides):
    return client.post(f"/api/teams/{space}/ticket-types", json={**ACCESS, **overrides})


def test_team_admin_creates_a_ticket_type(team):
    _, tess, space = team

    resp = _create(tess, space)

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "Access request" and body["form_version"] == 1
    assert body["sla_business_hours"] == 16 and body["sla_clock_start"] == "first_assigned"
    assert [f["key"] for f in body["fields"]] == ["system", "start"]


def test_sla_is_optional_but_must_be_positive(team):
    _, tess, space = team
    assert _create(tess, space, name="No SLA", sla_business_hours=None).status_code == 201
    assert _create(tess, space, name="Zero", sla_business_hours=0).status_code == 422


def test_member_cannot_create_or_edit(team):
    c, tess, space = team
    type_id = _create(tess, space).json()["id"]
    max_ = c.as_user("max@acme.example")

    assert _create(max_, space, name="Other").status_code == 403
    assert max_.put(f"/api/teams/{space}/ticket-types/{type_id}", json=ACCESS).status_code == 403
    assert max_.get(f"/api/teams/{space}/ticket-types/{type_id}").status_code == 200


def test_anyone_in_the_company_can_see_active_types_to_file_against(team):
    c, tess, space = team
    _create(tess, space)
    rita = c.as_user("rita@acme.example")  # not in Operations

    listed = rita.get(f"/api/teams/{space}/ticket-types").json()

    assert [t["name"] for t in listed] == ["Access request"]
    assert rita.get(f"/api/teams/{space}/members").status_code == 404  # but not the team itself


def test_editing_the_form_adds_a_version_and_keeps_the_old_one(team):
    _, tess, space = team
    type_id = _create(tess, space).json()["id"]
    new_form = [*FORM, {"key": "notes", "label": "Notes", "type": "long_text"}]

    edited = tess.put(f"/api/teams/{space}/ticket-types/{type_id}",
                      json={**ACCESS, "fields": new_form})
    versions = tess.get(f"/api/teams/{space}/ticket-types/{type_id}/versions").json()

    assert edited.json()["form_version"] == 2
    assert [v["version"] for v in versions] == [2, 1]
    assert [f["key"] for f in versions[1]["fields"]] == ["system", "start"]  # untouched


def test_changing_only_settings_keeps_the_form_version(team):
    _, tess, space = team
    type_id = _create(tess, space).json()["id"]

    edited = tess.put(f"/api/teams/{space}/ticket-types/{type_id}",
                      json={**ACCESS, "sla_business_hours": 8, "description": "Updated"})

    assert edited.json()["form_version"] == 1 and edited.json()["sla_business_hours"] == 8


def test_names_are_unique_among_active_types(team):
    _, tess, space = team
    first = _create(tess, space).json()["id"]

    assert _create(tess, space, name="access REQUEST").status_code == 400
    tess.post(f"/api/teams/{space}/ticket-types/{first}/archive")
    assert _create(tess, space).status_code == 201  # free again once archived


def test_archived_types_are_hidden_from_requesters_and_frozen(team):
    c, tess, space = team
    type_id = _create(tess, space).json()["id"]
    tess.post(f"/api/teams/{space}/ticket-types/{type_id}/archive")
    rita = c.as_user("rita@acme.example")

    assert rita.get(f"/api/teams/{space}/ticket-types").json() == []
    assert rita.get(f"/api/teams/{space}/ticket-types/{type_id}").status_code == 404
    team_view = tess.get(f"/api/teams/{space}/ticket-types",
                         params={"include_archived": "true"}).json()
    assert team_view[0]["archived"] is True
    edit = tess.put(f"/api/teams/{space}/ticket-types/{type_id}", json=ACCESS)
    assert edit.status_code == 400 and "archived" in edit.json()["detail"]


def test_a_type_from_another_team_is_not_found_here(team):
    c, tess, space = team
    type_id = _create(tess, space).json()["id"]
    finance = c.make_team("Finance", "FIN", "max@acme.example")

    assert c.get(f"/api/teams/{finance}/ticket-types/{type_id}").status_code == 404


def test_invalid_forms_are_refused(team):
    _, tess, space = team
    duplicate_keys = [FORM[0], {**FORM[1], "key": "system"}]

    assert _create(tess, space, fields=duplicate_keys).status_code == 422
    assert _create(tess, space, fields=[{"key": "x", "label": "X", "type": "nope"}]
                   ).status_code == 422


def test_preview_checks_answers_with_the_ticket_rules(team):
    _, tess, _ = team

    missing = tess.post("/api/forms/validate", json={"fields": FORM, "answers": {}}).json()
    good = tess.post("/api/forms/validate",
                     json={"fields": FORM, "answers": {"system": "VPN"}}).json()
    dup = tess.post("/api/forms/validate", json={"fields": [FORM[0], FORM[0]], "answers": {}})

    assert missing == {"valid": False, "errors": {"system": "This field is required."},
                       "cleaned": {}}
    assert good["valid"] is True
    assert dup.status_code == 422
