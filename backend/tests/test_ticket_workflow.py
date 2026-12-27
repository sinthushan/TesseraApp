"""Working a ticket: assigning, asking the requester, statuses, comments, offboarding."""

from app.tenant.settings import put_setting


def _assign(client, code, who, comment=""):
    return client.post(f"/api/tickets/{code}/assign", json={"assignee_id": who, "comment": comment})


def _status(client, code, status, comment=""):
    return client.post(f"/api/tickets/{code}/status", json={"status": status, "comment": comment})


def _kinds(ticket):
    return [e["kind"] for e in ticket["timeline"]]


def test_anyone_in_the_owning_team_can_take_a_basket_ticket(org):
    code = org.file()["code"]

    taken = _assign(org.as_("max"), code, org.ids["max"])

    assert taken.status_code == 200, taken.text
    ticket = taken.json()
    assert ticket["assignee"]["email"] == "max@acme.example"
    assert ticket["first_assigned_at"] is not None  # the SLA clock starts
    assert ticket["permissions"]["can_change_status"] is True
    assert _kinds(ticket) == ["created", "assigned"]


def test_only_the_assignee_reassigns_except_team_admins(org):
    code = org.file()["code"]
    _assign(org.as_("tess"), code, org.ids["tess"])

    assert _assign(org.as_("max"), code, org.ids["max"]).status_code == 403  # not his
    assert _assign(org.as_("tess"), code, org.ids["max"]).status_code == 200  # hers to pass
    # Tess is a team admin: she can take it back even though Max holds it.
    assert _assign(org.as_("tess"), code, org.ids["tess"]).status_code == 200
    assert _assign(org.as_("tess"), code, None).json()["assignee"] is None  # to the basket


def test_the_requesting_side_cannot_assign(org):
    code = org.file()["code"]

    refused = _assign(org.as_("rita"), code, org.ids["max"])

    assert refused.status_code == 403
    assert refused.json()["detail"] == "Only the owning team assigns this ticket."


def test_assign_only_to_the_owning_team_or_the_requester(org):
    code = org.file()["code"]
    max_ = org.as_("max")

    assert _assign(max_, code, org.ids["fay"]).status_code == 400  # the requester's teammate
    assert _assign(max_, code, org.ids["nina"]).status_code == 400
    to_rita = _assign(max_, code, org.ids["rita"], "Which VPN group?")
    assert to_rita.status_code == 200
    ticket = to_rita.json()
    assert ticket["assignee"]["email"] == "rita@acme.example"
    assert ticket["first_assigned_at"] is None  # the requester doesn't start the clock
    assigned = [e for e in ticket["timeline"] if e["kind"] == "assigned"][-1]
    assert assigned["data"]["to_requester"] is True  # the SLA pauses while she has it


def test_the_requester_answers_and_sends_it_back(org):
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["max"])
    _assign(org.as_("max"), code, org.ids["rita"], "Which VPN group?")
    rita = org.as_("rita")

    ticket = rita.get(f"/api/tickets/{code}").json()
    assert ticket["permissions"] == {"can_act": True, "can_change_status": False,
                                     "can_send_back": True, "can_assign": False,
                                     "is_assignee": True}
    answer = rita.post(f"/api/tickets/{code}/comments", json={"body": "Finance VPN"})
    assert answer.status_code == 200
    assert _status(rita, code, "In Progress").status_code == 403
    waiting = rita.get("/api/tickets", params={"view": "waiting_on_me"}).json()
    assert [t["code"] for t in waiting] == [code]

    back = rita.post(f"/api/tickets/{code}/send-back", json={"comment": "That's all."})

    assert back.status_code == 200, back.text
    ticket = back.json()
    assert ticket["assignee"]["email"] == "max@acme.example"  # to whoever asked her
    bodies = [e["body"] for e in ticket["timeline"] if e["kind"] == "comment"]
    assert bodies == ["Which VPN group?", "Finance VPN", "That's all."]


def test_send_back_goes_to_the_basket_if_the_asker_has_left_the_team(org):
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["rita"])
    org.as_("tess").delete(f"/api/teams/{org.ops}/members/{org.ids['max']}")

    back = org.as_("rita").post(f"/api/tickets/{code}/send-back", json={})

    assert back.json()["assignee"] is None


def test_status_changes_follow_the_company_comment_rule(org):
    code = org.file()["code"]
    max_ = org.as_("max")
    _assign(max_, code, org.ids["max"])

    assert _status(max_, code, "In Progress").json()["status"] == "In Progress"
    assert _status(max_, code, "Waiting on vendor").status_code == 400  # not in the list

    with org.c.db() as db:
        put_setting(db, "require_comment_on_status_change", {"enabled": True})
    refused = _status(max_, code, "Open")
    assert refused.status_code == 400 and "comment" in refused.json()["detail"]
    ok = _status(max_, code, "Open", "Waiting for the licence.")
    assert ok.status_code == 200
    assert ok.json()["timeline"][-2]["body"] == "Waiting for the licence."


def test_completed_is_final(org):
    code = org.file()["code"]
    max_ = org.as_("max")
    _assign(max_, code, org.ids["max"])

    done = _status(max_, code, "Completed", "Access granted.")

    assert done.json()["completed_at"] is not None
    assert done.json()["permissions"]["can_act"] is False
    for attempt in (
        _status(max_, code, "Open"),
        _assign(max_, code, org.ids["tess"]),
        _assign(org.as_("tess"), code, org.ids["tess"]),
        max_.post(f"/api/tickets/{code}/comments", json={"body": "One more thing"}),
    ):
        assert attempt.status_code == 400
        assert "Completed" in attempt.json()["detail"]
    completed = max_.get("/api/tickets", params={"view": "team", "team_id": org.ops,
                                                 "state": "completed"}).json()
    assert [t["code"] for t in completed] == [code]


def test_only_the_assignee_comments(org):
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["max"])

    for key in ("tess", "fay", "rita"):
        resp = org.as_(key).post(f"/api/tickets/{code}/comments", json={"body": "Hi"})
        assert resp.status_code == 403, key
    # Someone who can't see the ticket can't touch it at all.
    assert org.as_("nina").post(f"/api/tickets/{code}/comments",
                                json={"body": "Hi"}).status_code == 404


def test_leaving_a_team_returns_their_tickets_to_that_teams_basket(org):
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["max"])

    org.as_("tess").delete(f"/api/teams/{org.ops}/members/{org.ids['max']}")

    ticket = org.as_("tess").get(f"/api/tickets/{code}").json()
    assert ticket["assignee"] is None
    assert ticket["timeline"][-1]["data"]["reason"] == "left_team"


def test_leaving_the_company_returns_each_ticket_to_its_own_teams_basket(org):
    """The PRD's example: John is in Operations and Finance with a ticket from each."""
    rita = org.as_("rita")
    rita.post(f"/api/teams/{org.fin}/members", json={"user_id": org.ids["max"]})
    expense = rita.post(f"/api/teams/{org.fin}/ticket-types",
                        json={"name": "Expense claim", "fields": []}).json()["id"]
    ops_code = org.file("nina")["code"]
    fin_code = org.as_("nina").post("/api/tickets", json={
        "ticket_type_id": expense, "title": "Taxi", "answers": {}}).json()["code"]
    _assign(org.as_("max"), ops_code, org.ids["max"])
    _assign(org.as_("max"), fin_code, org.ids["max"])

    assert org.c.post(f"/api/admin/users/{org.ids['max']}/deactivate").status_code == 200

    for client, code in ((org.as_("tess"), ops_code), (rita, fin_code)):
        ticket = client.get(f"/api/tickets/{code}").json()
        assert ticket["assignee"] is None, code
        assert ticket["timeline"][-1]["data"]["reason"] == "left_team"


def test_a_departed_requesters_tickets_stay_and_assigned_back_ones_return(org):
    code = org.file("rita")["code"]
    _assign(org.as_("max"), code, org.ids["rita"], "Which VPN group?")
    org.as_("rita").post(f"/api/teams/{org.fin}/members/{org.ids['fay']}",
                         json={"role": "team_admin"})

    org.c.post(f"/api/admin/users/{org.ids['rita']}/deactivate")

    ticket = org.as_("fay").get(f"/api/tickets/{code}").json()  # still visible to Finance
    assert ticket["access"] == "full"
    assert ticket["assignee"] is None
    assert ticket["timeline"][-1]["data"]["reason"] == "left_company"
    # She can't be asked again.
    assert _assign(org.as_("max"), code, org.ids["rita"]).status_code == 400
