"""Filing tickets against another team, and who can see them."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import update

from app.tenant.models import TeamSpace


def test_filing_gives_a_team_coded_ticket_in_the_owning_team(org):
    ticket = org.file("rita", answers={"system": "VPN", "start": "2027-01-04"})

    assert ticket["code"] == "OPS-0001"
    assert ticket["team"]["acronym"] == "OPS"
    assert ticket["status"] == "Open"  # the first status in the list
    assert ticket["assignee"] is None  # in the Operations basket
    assert ticket["requester"]["email"] == "rita@acme.example"
    assert ticket["requester_team"]["acronym"] == "FIN"  # her only team, chosen for her
    assert ticket["answers"] == {"system": "VPN", "start": "2027-01-04"}
    assert ticket["form"]["version"] == 1
    assert (ticket["sla"]["business_hours"], ticket["sla"]["clock_start"]) == (16, "first_assigned")
    assert ticket["sla"]["state"] == "not_started"  # waits for the first assignment
    assert [e["kind"] for e in ticket["timeline"]] == ["created"]
    assert org.file("rita")["code"] == "OPS-0002"


def test_numbers_are_unique_when_filed_at_the_same_time(org):
    rita = org.as_("rita")
    body = {"ticket_type_id": org.access_type, "title": "Same time", "answers": {"system": "VPN"}}

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: rita.post("/api/tickets", json=body), range(8)))

    assert all(r.status_code == 201 for r in responses), [r.text for r in responses]
    assert sorted(r.json()["code"] for r in responses) == [f"OPS-{n:04d}" for n in range(1, 9)]


def test_numbers_keep_counting_after_9999(org):
    with org.c.db() as db:
        db.execute(update(TeamSpace).where(TeamSpace.acronym == "OPS").values(
            next_ticket_number=9999))

    assert org.file()["code"] == "OPS-9999"
    assert org.file()["code"] == "OPS-10000"


def test_answers_and_title_are_checked_against_the_form(org):
    rita = org.as_("rita")
    base = {"ticket_type_id": org.access_type, "title": "Access"}

    missing = rita.post("/api/tickets", json={**base, "answers": {}})
    no_title = rita.post("/api/tickets", json={**base, "title": "  ", "answers": {"system": "VPN"}})

    assert missing.status_code == 400
    assert missing.json()["detail"]["errors"] == {"system": "This field is required."}
    assert no_title.json()["detail"]["errors"]["title"].startswith("Give the ticket a title")


def test_archived_types_cannot_be_filed_against(org):
    org.as_("tess").post(f"/api/teams/{org.ops}/ticket-types/{org.access_type}/archive")

    resp = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x", "answers": {"system": "VPN"}})

    assert resp.status_code == 404


def test_the_requester_files_for_one_of_their_own_teams(org):
    # Rita can't claim to be filing for Operations.
    wrong = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x", "answers": {"system": "VPN"},
        "requester_team_id": org.ops})
    assert wrong.status_code == 400 and "team you're in" in wrong.json()["detail"]

    # Someone in two teams must say which one.
    org.as_("tess").post(f"/api/teams/{org.ops}/members", json={"user_id": org.ids["fay"]})
    ambiguous = org.as_("fay").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x", "answers": {"system": "VPN"}})
    assert ambiguous.status_code == 400 and "Choose which" in ambiguous.json()["detail"]
    assert org.file("fay", requester_team_id=org.fin)["requester_team"]["acronym"] == "FIN"

    # Someone in no team files for no team.
    assert org.file("nina")["requester_team"] is None


def test_the_ticket_keeps_the_form_and_sla_it_was_filed_with(org):
    code = org.file()["code"]
    org.as_("tess").put(f"/api/teams/{org.ops}/ticket-types/{org.access_type}", json={
        "name": "Access request", "sla_business_hours": 4, "sla_clock_start": "requested",
        "fields": [{"key": "system", "label": "System", "type": "short_text"}]})

    ticket = org.as_("rita").get(f"/api/tickets/{code}").json()

    assert ticket["form"]["version"] == 1
    assert [f["key"] for f in ticket["form"]["fields"]] == ["system", "start", "approval"]
    assert (ticket["sla"]["business_hours"], ticket["sla"]["clock_start"]) == (16, "first_assigned")
    assert ticket["sla"]["state"] == "not_started"  # waits for the first assignment
    assert org.file()["form"]["version"] == 2  # new tickets use the new form


def test_requester_their_team_and_the_owning_team_see_everything(org):
    code = org.file("rita")["code"]

    for key in ("rita", "fay", "tess", "max"):
        ticket = org.as_(key).get(f"/api/tickets/{code}").json()
        assert ticket["access"] == "full", key
        assert ticket["answers"] == {"system": "VPN"}


def test_everyone_else_sees_only_code_title_and_status(org):
    org.file("rita")

    for client in (org.as_("nina"), org.c):  # company admins too: no blanket access
        ticket = client.get("/api/tickets/ops-0001").json()
        assert ticket == {
            "access": "summary", "code": "OPS-0001", "title": "VPN for new starter",
            "status": "Open", "completed": False,
            "team": {"id": org.ops, "name": "Operations", "acronym": "OPS"},
        }


def test_unknown_codes_are_not_found(org):
    assert org.as_("rita").get("/api/tickets/OPS-0404").status_code == 404


def test_lists(org):
    first = org.file("rita", title="VPN for Sam")["code"]
    org.file("fay", title="Payroll access")
    org.file("nina", title="Email for Lee")

    def codes(key: str, **params) -> list[str]:
        resp = org.as_(key).get("/api/tickets", params=params)
        assert resp.status_code == 200, resp.text
        return [t["code"] for t in resp.json()]

    assert codes("rita", view="requested") == [first]
    assert codes("max", view="team", team_id=org.ops) == ["OPS-0003", "OPS-0002", "OPS-0001"]
    assert codes("max", view="team", team_id=org.ops, basket="true", q="payroll") == ["OPS-0002"]
    assert codes("max", view="team", team_id=org.ops, q="ops-0003") == ["OPS-0003"]
    assert codes("fay", view="filed_by_team", team_id=org.fin) == ["OPS-0002", "OPS-0001"]
    assert codes("max", view="team", team_id=org.ops, state="completed") == []
    # A team's queue is only for its members.
    assert org.as_("nina").get("/api/tickets", params={
        "view": "team", "team_id": org.ops}).status_code == 404


def test_anyone_can_search_a_teams_tickets_to_link_them(org):
    org.file("rita", title="VPN for Sam")
    org.file("rita", title="Email for Lee")

    found = org.as_("nina").get(f"/api/teams/{org.ops}/tickets/search", params={"q": "vpn"}).json()

    assert [(t["code"], t["title"]) for t in found] == [("OPS-0001", "VPN for Sam")]
    assert "answers" not in found[0]


def test_the_directory_lists_every_team_with_its_ticket_types(org):
    teams = org.as_("nina").get("/api/team-directory").json()

    assert [(t["acronym"], t["ticket_types"]) for t in teams] == [("FIN", 0), ("OPS", 1)]


def test_renaming_a_status_carries_onto_tickets_and_used_statuses_stay(org):
    code = org.file()["code"]
    tess = org.as_("tess")
    statuses = tess.get(f"/api/teams/{org.ops}/statuses").json()["statuses"]
    open_ = next(s for s in statuses if s["name"] == "Open")

    renamed = [{"id": s["id"], "name": "Queued" if s["id"] == open_["id"] else s["name"]}
               for s in statuses]
    assert tess.put(f"/api/teams/{org.ops}/statuses", json={"statuses": renamed}).status_code == 200
    assert tess.get(f"/api/tickets/{code}").json()["status"] == "Queued"

    without = [s for s in renamed if s["id"] != open_["id"]]
    refused = tess.put(f"/api/teams/{org.ops}/statuses", json={"statuses": without})
    assert refused.status_code == 400
    assert refused.json()["detail"] == (
        "1 open ticket is in Queued. Move them to another status first."
    )
