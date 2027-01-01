"""Admin console: access requests, team spaces, users, business hours, policies."""

import pytest

from tests.conftest import CompanyClient, FakeIdP


@pytest.fixture
def seat_syncs(monkeypatch):
    """Record seat syncs instead of calling Stripe."""
    calls: list[str] = []
    monkeypatch.setattr(
        "app.admin.routes.try_sync_seat_count", lambda tenant: calls.append(tenant.slug) or 7
    )
    return calls


@pytest.fixture
def sso_company(admin_client, fake_idp: FakeIdP):
    """Company with SSO verified and enforced."""
    admin_client.put(
        "/api/admin/sso",
        json={"issuer": fake_idp.ISSUER, "client_id": fake_idp.CLIENT_ID, "client_secret": "x"},
    )
    fake_idp.sign_in(admin_client, test=True)
    return admin_client


def _sso_newcomer(admin: CompanyClient, idp: FakeIdP, email: str) -> CompanyClient:
    idp.email = email
    person = CompanyClient(admin.tenant, admin.outbox)
    idp.sign_in(person)
    person.csrf = person.get("/api/auth/me").json()["csrf_token"]
    return person


def _pending_request_id(admin: CompanyClient, email: str) -> str:
    rows = admin.get("/api/admin/access-requests").json()
    return next(r["id"] for r in rows if r["user"]["email"] == email)


def _approve(admin: CompanyClient, email: str) -> None:
    resp = admin.post(f"/api/admin/access-requests/{_pending_request_id(admin, email)}/approve")
    assert resp.status_code == 200, resp.text


def test_admin_approves_access_and_seats_sync(sso_company, fake_idp, seat_syncs):
    person = _sso_newcomer(sso_company, fake_idp, "ana@acme.example")
    request_id = _pending_request_id(sso_company, "ana@acme.example")

    resp = sso_company.post(f"/api/admin/access-requests/{request_id}/approve")

    assert resp.status_code == 200 and resp.json()["billed_seats"] == 7
    assert seat_syncs == [sso_company.tenant.slug]
    assert person.get("/api/auth/me").json()["status"] == "active"
    assert person.get("/api/team-spaces/mine").status_code == 200
    # Deciding twice is refused.
    again = sso_company.post(f"/api/admin/access-requests/{request_id}/approve")
    assert again.status_code == 400


def test_admin_rejects_access_and_session_ends(sso_company, fake_idp):
    person = _sso_newcomer(sso_company, fake_idp, "bob@acme.example")
    request_id = _pending_request_id(sso_company, "bob@acme.example")

    assert sso_company.post(f"/api/admin/access-requests/{request_id}/reject").status_code == 200
    assert person.get("/api/auth/me").status_code == 401


def test_team_space_request_flow(sso_company, fake_idp, seat_syncs):
    person = _sso_newcomer(sso_company, fake_idp, "ops@acme.example")
    _approve(sso_company, "ops@acme.example")

    created = person.post(
        "/api/team-space-requests",
        json={"name": "Operations", "acronym": "ops", "reason": "Run the ops queue"},
    )
    assert created.status_code == 201 and created.json()["acronym"] == "OPS"

    pending = sso_company.get("/api/admin/team-space-requests").json()
    assert [r["name"] for r in pending] == ["Operations"]
    syncs_before = len(seat_syncs)
    approved = sso_company.post(
        f"/api/admin/team-space-requests/{created.json()['id']}/approve", json={"acronym": "OPX"}
    )
    assert approved.status_code == 200 and approved.json()["acronym"] == "OPX"
    # The requester is now a team member, so the company's billed seats are re-synced.
    assert len(seat_syncs) == syncs_before + 1

    spaces = person.get("/api/team-spaces/mine").json()
    assert spaces == [
        {"id": approved.json()["team_space_id"], "name": "Operations", "acronym": "OPX",
         "my_role": "team_admin"}
    ]  # fmt: skip


@pytest.mark.parametrize("acronym", ["O", "OPERATIONS", "OP5", "O-P"])
def test_invalid_acronyms_are_rejected(admin_client, acronym):
    resp = admin_client.post(
        "/api/team-space-requests", json={"name": "Ops Team", "acronym": acronym}
    )
    assert resp.status_code in (400, 422)


def test_acronym_must_be_unique(admin_client):
    first = admin_client.post("/api/team-space-requests", json={"name": "Tech", "acronym": "TEC"})
    admin_client.post(f"/api/admin/team-space-requests/{first.json()['id']}/approve")

    dup = admin_client.post("/api/team-space-requests", json={"name": "Tech 2", "acronym": "TEC"})
    assert dup.status_code == 400 and "already used" in dup.json()["detail"]


def test_deactivation_rules(sso_company, fake_idp, seat_syncs):
    me_id = sso_company.get("/api/auth/me").json()["id"]
    assert sso_company.post(f"/api/admin/users/{me_id}/deactivate").status_code == 400

    person = _sso_newcomer(sso_company, fake_idp, "leaver@acme.example")
    _approve(sso_company, "leaver@acme.example")
    person_id = person.get("/api/auth/me").json()["id"]

    resp = sso_company.post(f"/api/admin/users/{person_id}/deactivate")

    assert resp.status_code == 200
    assert person.get("/api/auth/me").status_code == 401  # sessions ended immediately
    assert len(seat_syncs) == 2  # once on approval, once on deactivation


def test_members_cannot_use_admin_routes(sso_company, fake_idp, seat_syncs):
    person = _sso_newcomer(sso_company, fake_idp, "plain@acme.example")
    _approve(sso_company, "plain@acme.example")
    assert person.get("/api/admin/users").status_code == 403


def test_writes_without_csrf_are_refused(admin_client):
    resp = admin_client.http.put(
        "/api/admin/policies",
        json={"status_policy_enforced": True, "statuses": ["Completed"],
              "require_comment_on_status_change": True, "notification_defaults": {}},
    )  # fmt: skip
    assert resp.status_code == 403


def test_business_hours_validation_and_save(admin_client):
    defaults = admin_client.get("/api/admin/business-hours").json()
    assert defaults["timezone"] == "America/Toronto"
    assert defaults["weekly"]["mon"] == [["09:00", "17:00"]] and defaults["weekly"]["sun"] == []

    bad_tz = admin_client.put(
        "/api/admin/business-hours", json={"timezone": "Mars/Base", "weekly": {}}
    )
    overlap = admin_client.put(
        "/api/admin/business-hours",
        json={"timezone": "America/Vancouver",
              "weekly": {"mon": [["09:00", "13:00"], ["12:00", "17:00"]]}},
    )  # fmt: skip
    assert bad_tz.status_code == 422 and overlap.status_code == 422

    saved = admin_client.put(
        "/api/admin/business-hours",
        json={
            "timezone": "America/Vancouver",
            "weekly": {"mon": [["08:00", "12:00"], ["13:00", "16:00"]]},
            "holidays": [{"date": "2027-07-01", "name": "Canada Day"}],
        },
    )
    assert saved.status_code == 200
    stored = admin_client.get("/api/admin/business-hours").json()
    assert stored["timezone"] == "America/Vancouver"
    assert stored["weekly"]["mon"] == [["08:00", "12:00"], ["13:00", "16:00"]]
    assert stored["weekly"]["tue"] == []
    assert stored["holidays"] == [{"date": "2027-07-01", "name": "Canada Day"}]


def test_policies_keep_completed_mandatory(admin_client):
    without_completed = admin_client.put(
        "/api/admin/policies",
        json={"status_policy_enforced": True, "statuses": ["New", "Doing"],
              "require_comment_on_status_change": True, "notification_defaults": {}},
    )  # fmt: skip
    assert without_completed.status_code == 422

    resp = admin_client.put(
        "/api/admin/policies",
        json={
            "status_policy_enforced": True,
            "statuses": ["New", "Doing", "Waiting", "Completed"],
            "require_comment_on_status_change": True,
            "notification_defaults": {"comment_added": {"enabled": False, "locked": True}},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [s["name"] for s in body["statuses"]] == ["New", "Doing", "Waiting", "Completed"]
    assert [s["name"] for s in body["statuses"] if s["is_done"]] == ["Completed"]
    assert body["statuses"][-1]["is_protected"] is True
    assert body["status_policy_enforced"] is True
    assert body["require_comment_on_status_change"] is True
    assert body["notification_defaults"]["comment_added"] == {"enabled": False, "locked": True}
    assert body["notification_defaults"]["status_changed"] == {"enabled": True, "locked": False}


# ---------- invite by email ----------


def _invite(admin: CompanyClient, email: str, name: str | None = None):
    body = {"email": email} if name is None else {"email": email, "display_name": name}
    return admin.post("/api/admin/users/invite", json=body)


def test_invited_person_signs_in_with_a_code(admin_client, seat_syncs):
    admin_client.outbox.clear()

    resp = _invite(admin_client, "Ana.Silva@Acme.example")

    assert resp.status_code == 201, resp.text
    assert resp.json()["emailed"] is True and resp.json()["billed_seats"] == 7
    assert seat_syncs == [admin_client.tenant.slug]
    (mail,) = admin_client.outbox
    assert mail.to == "ana.silva@acme.example"
    assert "invited you to Acme" in mail.subject
    assert "Hi Ana Silva," in mail.body  # name from the address when none is given
    assert f"{admin_client.tenant.slug}." in mail.body and "/login" in mail.body
    assert "one-time sign-in code" in mail.body

    person = admin_client.as_user("ana.silva@acme.example")
    me = person.get("/api/auth/me").json()
    assert me["status"] == "active" and me["role"] == "member"
    with admin_client.db() as db:
        from sqlalchemy import select

        from app.tenant.models import AuditLog

        actions = db.scalars(select(AuditLog.action)).all()
    assert "user.invited" in actions


def test_inviting_someone_already_in_is_refused(admin_client, seat_syncs):
    assert _invite(admin_client, "ana@acme.example", "Ana").status_code == 201
    again = _invite(admin_client, "ANA@acme.example")
    assert again.status_code == 400 and "already has access" in again.json()["detail"]
    assert _invite(admin_client, admin_client.admin_email).status_code == 400


def test_inviting_a_pending_sso_newcomer_approves_their_request(sso_company, fake_idp, seat_syncs):
    person = _sso_newcomer(sso_company, fake_idp, "ben@acme.example")
    assert person.get("/api/auth/me").json()["status"] == "pending"
    sso_company.outbox.clear()

    resp = _invite(sso_company, "ben@acme.example")

    assert resp.status_code == 201, resp.text
    assert person.get("/api/auth/me").json()["status"] == "active"
    assert sso_company.get("/api/admin/access-requests").json() == []
    # SSO is ready, so the email points them there, not to a code.
    assert "Sign in with SSO" in sso_company.outbox[-1].body
    assert "one-time" not in sso_company.outbox[-1].body


def test_deactivated_people_cant_be_invited_back(admin_client, seat_syncs):
    user_id = admin_client.add_user("cy@acme.example", "Cy")
    assert admin_client.post(f"/api/admin/users/{user_id}/deactivate").status_code == 200
    resp = _invite(admin_client, "cy@acme.example")
    assert resp.status_code == 400 and "deactivated" in resp.json()["detail"]


def test_invite_needs_a_company_admin_and_a_valid_email(admin_client, seat_syncs):
    admin_client.add_user("dee@acme.example", "Dee")
    member = admin_client.as_user("dee@acme.example")
    assert _invite(member, "eve@acme.example").status_code == 403
    assert _invite(admin_client, "not-an-email").status_code == 422


def test_failed_invitation_email_still_adds_the_person(admin_client, seat_syncs, monkeypatch):
    def broken(*_args, **_kw):
        raise OSError("SMTP down")

    monkeypatch.setattr("app.admin.routes.send_email", broken)

    resp = _invite(admin_client, "fay@acme.example", "Fay")

    assert resp.status_code == 201 and resp.json()["emailed"] is False
    users = {u["email"]: u for u in admin_client.get("/api/admin/users").json()}
    assert users["fay@acme.example"]["status"] == "active"
