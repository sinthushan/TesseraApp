"""Milestone 6: requesting API access, approving it, and the key's secret (created once,
rotated, revoked). Operations' team admin is Tess; Max is a member; Rita runs Finance."""

from sqlalchemy import select

from app.api_access.service import key_for_secret
from app.tenant.models import ApiKey, AuditLog


def _request(org, name="Nightly import", who="tess"):
    return org.as_(who).post(f"/api/teams/{org.ops}/api-access-requests",
                             json={"name": name, "reason": "Import from the HR system"})


def _approved_key(org, name="Nightly import") -> dict:
    req = _request(org, name)
    assert req.status_code == 200, req.text
    resp = org.c.post(f"/api/admin/api-access-requests/{req.json()['id']}/approve")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _secret(org, key_id, who="tess"):
    return org.as_(who).post(f"/api/teams/{org.ops}/api-keys/{key_id}/secret")


def _lookup(org, secret):
    with org.c.db() as db:
        key = key_for_secret(db, secret)
        return str(key.id) if key else None


def test_a_team_admin_requests_and_the_company_admin_approves(org):
    assert _request(org, who="max").status_code == 403  # a member, not the team's admin
    assert _request(org, who="rita").status_code == 404  # another team's admin
    assert _request(org, who="nina").status_code == 404
    assert org.c.post(f"/api/teams/{org.ops}/api-access-requests",
                      json={"name": "Mine"}).status_code == 403  # company admin
    assert _request(org, name="   ").status_code == 400

    req = _request(org).json()
    assert (req["status"], req["requested_by"]["display_name"]) == ("pending", "Tess")
    [pending] = org.c.get("/api/admin/api-access-requests").json()
    assert (pending["name"], pending["team"]["acronym"]) == ("Nightly import", "OPS")
    assert org.as_("tess").post(f"/api/admin/api-access-requests/{req['id']}/approve"
                                ).status_code == 403

    key = org.c.post(f"/api/admin/api-access-requests/{req['id']}/approve").json()
    assert (key["state"], key["prefix"], key["name"]) == ("needs_secret", None, "Nightly import")
    assert org.c.post(f"/api/admin/api-access-requests/{req['id']}/approve").status_code == 400
    assert org.c.get("/api/admin/api-access-requests").json() == []

    # Every member sees the team's keys; other teams don't.
    listing = org.as_("max").get(f"/api/teams/{org.ops}/api-keys").json()
    assert ([k["id"] for k in listing["keys"]], listing["can_request"]) == ([key["id"]], False)
    assert org.as_("tess").get(f"/api/teams/{org.ops}/api-keys").json()["can_request"] is True
    assert org.as_("rita").get(f"/api/teams/{org.ops}/api-keys").status_code == 404


def test_a_rejected_request_creates_no_key(org):
    req = _request(org).json()
    assert org.c.post(f"/api/admin/api-access-requests/{req['id']}/reject").status_code == 200
    assert org.c.post(f"/api/admin/api-access-requests/{req['id']}/approve").status_code == 400
    listing = org.as_("tess").get(f"/api/teams/{org.ops}/api-keys").json()
    assert listing["keys"] == []
    assert [r["status"] for r in listing["requests"]] == ["rejected"]


def test_only_the_teams_admin_creates_the_secret_and_sees_it_once(org):
    key = _approved_key(org)
    assert _secret(org, key["id"], who="max").status_code == 403
    assert org.c.post(f"/api/teams/{org.ops}/api-keys/{key['id']}/secret").status_code == 403

    resp = _secret(org, key["id"]).json()
    secret = resp["secret"]
    assert secret.startswith("tsk_") and len(secret) > 40
    assert (resp["key"]["state"], resp["key"]["prefix"]) == ("active", secret[:8])
    assert _lookup(org, secret) == key["id"]

    # Never shown again, and never stored as is.
    for client in (org.as_("tess"), org.as_("max")):
        assert secret not in client.get(f"/api/teams/{org.ops}/api-keys").text
    assert secret not in org.c.get("/api/admin/api-keys").text
    with org.c.db() as db:
        stored = db.get(ApiKey, key["id"])
        assert stored.secret_hash != secret and len(stored.secret_hash) == 64
        assert secret[8:] not in str(db.scalars(select(AuditLog.details)).all())


def test_rotating_stops_the_old_secret(org):
    key = _approved_key(org)
    first = _secret(org, key["id"]).json()["secret"]
    second = _secret(org, key["id"]).json()["secret"]
    assert first != second
    assert (_lookup(org, first), _lookup(org, second)) == (None, key["id"])
    assert _lookup(org, "tsk_not-a-real-secret") is None
    assert _lookup(org, "a-session-token") is None


def test_revoking_stops_the_key_for_good(org):
    one, two = _approved_key(org, "One"), _approved_key(org, "Two")
    secret = _secret(org, one["id"]).json()["secret"]
    assert org.as_("max").post(f"/api/teams/{org.ops}/api-keys/{one['id']}/revoke"
                               ).status_code == 403
    revoked = org.as_("tess").post(f"/api/teams/{org.ops}/api-keys/{one['id']}/revoke").json()
    assert (revoked["state"], revoked["revoked_by"]["display_name"]) == ("revoked", "Tess")
    assert _lookup(org, secret) is None
    assert _secret(org, one["id"]).status_code == 400
    assert org.as_("tess").post(f"/api/teams/{org.ops}/api-keys/{one['id']}/revoke"
                                ).status_code == 400

    # The company admin can revoke any key, from the console.
    assert org.c.post(f"/api/admin/api-keys/{two['id']}/revoke").status_code == 200
    assert [k["state"] for k in org.c.get("/api/admin/api-keys").json()] == ["revoked", "revoked"]
    # A key from one team can't be handled through another team's space.
    assert org.as_("rita").post(f"/api/teams/{org.fin}/api-keys/{one['id']}/secret"
                                ).status_code == 404

    with org.c.db() as db:
        actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
    assert [a for a in actions if a.startswith("api_")] == [
        "api_access.requested", "api_access.approved", "api_access.requested",
        "api_access.approved", "api_key.secret_created", "api_key.revoked", "api_key.revoked",
    ]


def test_another_company_cannot_see_or_approve_these_requests(org, company_client):
    req = _request(org).json()
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    assert bravo.get("/api/admin/api-access-requests").json() == []
    assert bravo.post(f"/api/admin/api-access-requests/{req['id']}/approve").status_code == 404
