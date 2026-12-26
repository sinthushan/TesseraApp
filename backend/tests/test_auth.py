"""Sign-in: email codes, OIDC SSO (setup, test, enforcement), sessions and CSRF."""

from sqlalchemy import select

from app.core.db import PublicSession, tenant_session
from app.public.models import Tenant
from app.tenant.models import AccessRequest, SsoConfig, User, UserStatus
from tests.conftest import CompanyClient, FakeIdP


def _configure_sso(admin, idp: FakeIdP):
    resp = admin.put(
        "/api/admin/sso",
        json={"issuer": idp.ISSUER, "client_id": idp.CLIENT_ID, "client_secret": "s3cret-value"},
    )
    assert resp.status_code == 200, resp.text


def test_founding_admin_signs_in_with_email_code(company_client):
    client = company_client("Acme")
    me = client.login_with_code(client.admin_email)

    assert me["role"] == "company_admin" and me["status"] == "active"
    assert me["company"]["slug"] == client.tenant.slug
    assert me["csrf_token"]


def test_unknown_person_cannot_sign_in_before_sso(company_client):
    client = company_client("Acme")
    resp = client.http.post("/api/auth/login/start", json={"email": "stranger@acme.example"})
    assert resp.status_code == 400


def test_logout_requires_csrf_then_ends_session(admin_client):
    assert admin_client.http.post("/api/auth/logout").status_code == 403  # no CSRF header
    assert admin_client.post("/api/auth/logout").status_code == 200
    assert admin_client.get("/api/auth/me").status_code == 401


def test_session_cookie_does_not_work_on_another_company(admin_client, company_client):
    other = company_client("Other")
    token = admin_client.http.cookies.get("tessera_session")
    other.http.cookies.set("tessera_session", token)

    assert other.get("/api/auth/me").status_code == 401


def test_client_secret_is_encrypted_at_rest(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    with tenant_session(admin_client.tenant.schema_name) as db:
        cfg = db.get(SsoConfig, 1)
    assert cfg is not None and "s3cret-value" not in cfg.client_secret_encrypted


def test_sso_test_sign_in_verifies_and_enforces(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    assert admin_client.get("/api/admin/sso").json()["enforced"] is False

    resp = fake_idp.sign_in(admin_client, test=True)

    assert resp.status_code == 302 and resp.headers["location"].startswith("/admin/sso")
    sso = admin_client.get("/api/admin/sso").json()
    assert sso["enforced"] is True and sso["verified_at"]


def test_only_admins_can_run_the_sso_test(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    stranger = CompanyClient(admin_client.tenant, admin_client.outbox)  # not signed in
    resp = stranger.http.get("/api/auth/oidc/login", params={"test": "true"})
    assert resp.status_code == 403


def test_new_sso_user_is_pending_with_access_request(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    fake_idp.sign_in(admin_client, test=True)

    member = CompanyClient(admin_client.tenant, admin_client.outbox)
    resp = fake_idp.sign_in(member)

    assert resp.status_code == 302 and resp.headers["location"] == "/"
    me = member.get("/api/auth/me").json()
    assert me["status"] == "pending" and me["email"] == fake_idp.email
    with tenant_session(admin_client.tenant.schema_name) as db:
        user = db.scalars(select(User).where(User.email == fake_idp.email)).one()
        assert user.status == UserStatus.PENDING
        assert db.scalars(select(AccessRequest).where(AccessRequest.user_id == user.id)).one()
    # Pending users can't use member features yet.
    member.csrf = me["csrf_token"]
    assert member.get("/api/team-spaces/mine").status_code == 403


def test_after_enforcement_members_use_sso_but_admins_keep_email_code(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    fake_idp.sign_in(admin_client, test=True)

    member = admin_client.http.post(
        "/api/auth/login/start", json={"email": "someone@acme.example"}
    ).json()
    admin = admin_client.http.post(
        "/api/auth/login/start", json={"email": admin_client.admin_email}
    ).json()

    assert member["method"] == "sso"
    assert admin["method"] == "code" and admin["sso_available"] is True


def test_id_token_with_wrong_nonce_is_rejected(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    fake_idp.nonce_override = "attacker-replayed-nonce"
    resp = fake_idp.sign_in(admin_client, test=True)
    assert resp.status_code == 400
    assert admin_client.get("/api/admin/sso").json()["enforced"] is False


def test_saving_new_sso_settings_turns_enforcement_off(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    fake_idp.sign_in(admin_client, test=True)
    _configure_sso(admin_client, fake_idp)  # e.g. admin edits the client ID

    sso = admin_client.get("/api/admin/sso").json()
    assert sso["enforced"] is False and sso["verified_at"] is None


def test_canceled_subscription_blocks_app_but_not_billing(admin_client, monkeypatch):
    with PublicSession.begin() as s:
        tenant = s.get_one(Tenant, admin_client.tenant.id)
        tenant.subscription_status = "canceled"
        tenant.stripe_customer_id = "cus_test"
    monkeypatch.setattr(
        "stripe.billing_portal.Session.create", lambda **kw: {"url": "https://billing.test/p"}
    )

    assert admin_client.get("/api/admin/sso").status_code == 402
    portal = admin_client.post("/api/admin/billing/portal")
    assert portal.status_code == 200 and portal.json()["url"] == "https://billing.test/p"
