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


def test_unknown_person_gets_same_answer_but_no_code(company_client, outbox):
    client = company_client("Acme")
    known = client.http.post("/api/auth/login/start", json={"email": client.admin_email})
    stranger = client.http.post("/api/auth/login/start", json={"email": "stranger@acme.example"})

    # Identical responses: the endpoint can't be used to test who works at the company.
    assert (stranger.status_code, stranger.json()) == (known.status_code, known.json())
    codes_sent_to = [m.to for m in outbox if "sign-in code" in m.subject]
    assert codes_sent_to == [client.admin_email]  # only the real person got a code
    guess = client.http.post(
        "/api/auth/login/verify", json={"email": "stranger@acme.example", "code": "000000"}
    )
    assert guess.status_code == 400


def test_rate_limit_treats_unknown_emails_like_known_ones(company_client):
    client = company_client("Acme")
    for email in (client.admin_email, "stranger@acme.example"):
        codes = [
            client.http.post("/api/auth/login/start", json={"email": email}).status_code
            for _ in range(6)
        ]
        assert codes == [200] * 5 + [429], email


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


def test_after_enforcement_everyone_is_sent_to_sso(admin_client, fake_idp):
    _configure_sso(admin_client, fake_idp)
    fake_idp.sign_in(admin_client, test=True)

    answers = [
        admin_client.http.post("/api/auth/login/start", json={"email": email}).json()
        for email in ("someone@acme.example", admin_client.admin_email)
    ]

    # Admins aren't singled out, so the response doesn't reveal who the admins are.
    assert answers[0] == answers[1] == {"method": "sso", "redirect": "/api/auth/oidc/login"}


def test_emergency_code_reaches_admins_only(admin_client, fake_idp, outbox):
    _configure_sso(admin_client, fake_idp)
    fake_idp.sign_in(admin_client, test=True)
    outbox.clear()

    answers = [
        admin_client.http.post(
            "/api/auth/login/start", json={"email": email, "emergency": True}
        ).json()
        for email in ("someone@acme.example", admin_client.admin_email)
    ]

    assert answers[0] == answers[1] == {"method": "code", "sso_available": True}
    assert [m.to for m in outbox] == [admin_client.admin_email]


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


def test_sso_redirect_uri_is_the_companys_public_address(admin_client, fake_idp, monkeypatch):
    """Production terminates HTTPS at the load balancer, so the app sees plain-HTTP requests.
    The redirect URI must still be the https address the admin registered with the IdP, the
    same on the way out and on the code exchange, or Google answers redirect_uri_mismatch."""
    from urllib.parse import parse_qs, urlparse

    import app.auth.oidc as oidc
    from app.core.config import get_settings

    prod = get_settings().model_copy(update={"public_base_url": "https://tessera.app"})
    monkeypatch.setattr("app.auth.routes.get_settings", lambda: prod)
    exchanged: list[str] = []
    real_exchange = oidc.exchange_code

    def recording_exchange(token_endpoint, **kw):
        exchanged.append(kw["redirect_uri"])
        return real_exchange(token_endpoint, **kw)

    monkeypatch.setattr(oidc, "exchange_code", recording_exchange)
    _configure_sso(admin_client, fake_idp)

    start = admin_client.http.get("/api/auth/oidc/login")
    assert start.status_code == 302, start.text
    sent = parse_qs(urlparse(start.headers["location"]).query)["redirect_uri"][0]
    fake_idp._nonce = parse_qs(urlparse(start.headers["location"]).query)["nonce"][0]
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    admin_client.http.get("/api/auth/oidc/callback", params={"code": "abc", "state": state})

    expected = f"https://{admin_client.tenant.slug}.tessera.app/api/auth/oidc/callback"
    assert sent == expected
    assert exchanged == [expected]
