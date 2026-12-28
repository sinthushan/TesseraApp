"""Ticket attachments (upload, claim, download) and "relates to" links."""

from app.tickets import attachments


def _upload(client, *files):
    """Upload (name, bytes, content type) tuples; returns the response."""
    return client.post("/api/attachments",
                       files=[("files", (name, data, kind)) for name, data, kind in files])


def _upload_ids(client, *files) -> list[str]:
    """Upload, then let the worker read the (local, fake) virus scan, as it would within a
    minute in production: until then nobody can download the files."""
    from datetime import UTC, datetime

    from app.worker import check_scans

    resp = _upload(client, *files)
    assert resp.status_code == 201, resp.text
    check_scans(datetime.now(UTC))
    return [a["id"] for a in resp.json()]


PDF = ("approval.pdf", b"%PDF-1.7 approved", "application/pdf")


# ---------- files ----------


def test_a_file_answer_is_attached_and_readable_by_both_teams(org):
    [file_id] = _upload_ids(org.as_("rita"), PDF)

    ticket = org.file("rita", answers={"system": "VPN", "approval": [file_id]})

    assert ticket["answers"]["approval"] == [file_id]
    assert [(a["filename"], a["field_key"]) for a in ticket["attachments"]] == [
        ("approval.pdf", "approval")]
    for key in ("rita", "fay", "max"):
        resp = org.as_(key).get(f"/api/attachments/{file_id}")
        assert resp.status_code == 200, key
        assert resp.content == b"%PDF-1.7 approved"
    assert org.as_("nina").get(f"/api/attachments/{file_id}").status_code == 404


def test_downloads_cannot_run_in_the_app(org):
    [file_id] = _upload_ids(org.as_("rita"), ("../../évil.html", b"<script>x</script>",
                                              "text/html"))

    resp = org.as_("rita").get(f"/api/attachments/{file_id}")

    assert resp.headers["content-disposition"] == "attachment; filename*=UTF-8''%C3%A9vil.html"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["content-security-policy"] == "default-src 'none'; sandbox"


def test_a_pending_upload_belongs_to_its_uploader(org):
    [fays] = _upload_ids(org.as_("fay"), PDF)

    assert org.as_("rita").get(f"/api/attachments/{fays}").status_code == 404
    stolen = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x",
        "answers": {"system": "VPN", "approval": [fays]}})
    assert stolen.status_code == 400
    assert stolen.json()["detail"]["errors"] == {
        "approval": "One of these files isn't available. Upload it again."}


def test_a_file_is_used_once(org):
    [file_id] = _upload_ids(org.as_("rita"), PDF)
    org.file("rita", answers={"system": "VPN", "approval": [file_id]})

    again = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x",
        "answers": {"system": "VPN", "approval": [file_id]}})

    assert again.status_code == 400


def test_the_fields_file_limits_apply(org):
    rita = org.as_("rita")
    big = _upload_ids(rita, ("scan.pdf", b"x" * (1024 * 1024 + 1), "application/pdf"))
    three = _upload_ids(rita, PDF, PDF, PDF)
    body = {"ticket_type_id": org.access_type, "title": "x"}

    too_big = rita.post("/api/tickets", json={**body, "answers": {"system": "VPN",
                                                                   "approval": big}})
    too_many = rita.post("/api/tickets", json={**body, "answers": {"system": "VPN",
                                                                    "approval": three}})

    assert too_big.json()["detail"]["errors"] == {"approval": "scan.pdf is larger than 1 MB."}
    assert too_many.json()["detail"]["errors"] == {"approval": "Attach at most 2 files."}


def test_uploads_have_a_size_and_count_limit(org, monkeypatch):
    monkeypatch.setattr(attachments, "MAX_UPLOAD", 10)
    rita = org.as_("rita")

    assert _upload(rita, ("a.txt", b"x" * 11, "text/plain")).status_code == 400
    assert _upload(rita, *[("a.txt", b"x", "text/plain")] * 11).status_code == 400


def test_the_assignee_attaches_files_to_comments(org):
    code = org.file()["code"]
    max_ = org.as_("max")
    max_.post(f"/api/tickets/{code}/assign", json={"assignee_id": org.ids["max"]})
    [file_id] = _upload_ids(max_, ("vpn-guide.pdf", b"guide", "application/pdf"))

    ticket = max_.post(f"/api/tickets/{code}/comments",
                       json={"body": "Setup guide attached.", "attachment_ids": [file_id]}).json()

    comment = next(e for e in ticket["timeline"] if e["kind"] == "comment")
    assert [a["filename"] for a in comment["attachments"]] == ["vpn-guide.pdf"]
    assert ticket["attachments"] == []  # comment files aren't form answers
    assert org.as_("rita").get(f"/api/attachments/{file_id}").content == b"guide"


# ---------- links ----------


def _links(client, code):
    return [link["code"] for link in client.get(f"/api/tickets/{code}").json()["links"]]


def test_the_requester_links_tickets_when_filing_and_both_show_it(org):
    first = org.file()["code"]

    second = org.file(links=[first.lower()])["code"]

    assert _links(org.as_("rita"), second) == [first]
    assert _links(org.as_("max"), first) == [second]


def test_only_tickets_of_the_same_team_can_be_linked(org):
    expense = org.as_("rita").post(f"/api/teams/{org.fin}/ticket-types",
                                   json={"name": "Expense", "fields": []}).json()["id"]
    fin_code = org.as_("nina").post("/api/tickets", json={
        "ticket_type_id": expense, "title": "Taxi", "answers": {}}).json()["code"]

    resp = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x", "answers": {"system": "VPN"},
        "links": [fin_code]})

    assert resp.status_code == 400 and "another team" in resp.json()["detail"]


def test_the_assignee_links_a_completed_ticket_and_removes_it_from_both(org):
    max_ = org.as_("max")
    done = org.file()["code"]
    max_.post(f"/api/tickets/{done}/assign", json={"assignee_id": org.ids["max"]})
    max_.post(f"/api/tickets/{done}/status", json={"status": "Completed"})
    follow_up = org.file(title="VPN still failing")["code"]

    # Only the assignee changes links; Rita filed it but no longer holds it.
    assert org.as_("rita").post(f"/api/tickets/{follow_up}/links",
                                json={"code": done}).status_code == 403
    max_.post(f"/api/tickets/{follow_up}/assign", json={"assignee_id": org.ids["max"]})
    assert max_.post(f"/api/tickets/{follow_up}/links", json={"code": done}).status_code == 200
    assert _links(max_, done) == [follow_up]  # the completed ticket shows it too
    assert max_.post(f"/api/tickets/{follow_up}/links", json={"code": done}).status_code == 400

    # Nobody can change links from the completed side.
    assert max_.delete(f"/api/tickets/{done}/links/{follow_up}").status_code == 400
    assert org.as_("tess").delete(f"/api/tickets/{follow_up}/links/{done}").status_code == 403
    assert max_.delete(f"/api/tickets/{follow_up}/links/{done}").status_code == 200
    assert _links(max_, done) == [] and _links(max_, follow_up) == []
