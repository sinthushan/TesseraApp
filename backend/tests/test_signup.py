import re
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import PublicSession
from app.main import app
from app.public.models import TenantDomain

PUBLIC = {"host": "tessera.localhost"}


@pytest.fixture
def client():
    return TestClient(app)


def _unique_email() -> str:
    return f"founder@co-{uuid.uuid4().hex[:8]}.example"


def _code_from(outbox) -> str:
    match = re.search(r"\b(\d{6})\b", outbox[-1].body)
    assert match, "no code in email"
    return match.group(1)


def test_full_signup_flow_returns_checkout_url(client, outbox, monkeypatch):
    captured = {}

    def fake_checkout(**kwargs):
        captured.update(kwargs)
        return "cs_test_signup", "https://checkout.stripe.test/session"

    monkeypatch.setattr("app.public.signup.create_checkout_session", fake_checkout)
    email = _unique_email()

    assert (
        client.post("/api/signup/start", json={"email": email}, headers=PUBLIC).status_code == 202
    )
    token = client.post(
        "/api/signup/verify", json={"email": email, "code": _code_from(outbox)}, headers=PUBLIC
    ).json()["signup_token"]
    resp = client.post(
        "/api/signup/checkout",
        json={
            "signup_token": token,
            "company_name": "Co",
            "slug": f"co-{uuid.uuid4().hex[:6]}",
            "admin_name": "Founder",
        },
        headers=PUBLIC,
    )

    assert resp.status_code == 200
    assert resp.json()["checkout_url"].startswith("https://checkout.stripe.test")
    assert captured["email"] == email
    assert captured["email_domain"] == email.split("@")[1]


def test_checkout_is_refused_before_reserving_when_stripe_is_not_set_up(
    client, outbox, monkeypatch
):
    from app.core.config import Settings, get_settings

    def no_checkout(**kwargs):
        raise AssertionError("Stripe must not be called")

    monkeypatch.setattr("app.public.signup.create_checkout_session", no_checkout)
    email, slug = _unique_email(), f"co-{uuid.uuid4().hex[:6]}"
    client.post("/api/signup/start", json={"email": email}, headers=PUBLIC)
    token = client.post(
        "/api/signup/verify", json={"email": email, "code": _code_from(outbox)}, headers=PUBLIC
    ).json()["signup_token"]
    # What production holds before Stripe is set up; "unset" reads as not configured.
    settings = Settings(**{**get_settings().model_dump(), "stripe_secret_key": "unset"})
    monkeypatch.setattr("app.public.signup.get_settings", lambda: settings)
    resp = client.post(
        "/api/signup/checkout",
        json={"signup_token": token, "company_name": "Co", "slug": slug, "admin_name": "F"},
        headers=PUBLIC,
    )

    assert resp.status_code == 503
    assert "isn't open yet" in resp.json()["detail"]
    available = client.get(f"/api/signup/slug-available?slug={slug}", headers=PUBLIC)
    assert available.json()["available"] is True  # nothing was reserved


def test_free_email_is_rejected(client, outbox):
    resp = client.post("/api/signup/start", json={"email": "someone@gmail.com"}, headers=PUBLIC)
    assert resp.status_code == 400
    assert "work email" in resp.json()["detail"]
    assert outbox == []


def test_domain_with_existing_company_is_rejected(client, outbox, make_company):
    tenant = make_company("Taken")
    with PublicSession() as s:
        domain = s.scalars(
            select(TenantDomain.domain).where(TenantDomain.tenant_id == tenant.id)
        ).one()

    resp = client.post("/api/signup/start", json={"email": f"new@{domain}"}, headers=PUBLIC)

    assert resp.status_code == 400
    assert "already uses Tesserari" in resp.json()["detail"]


def test_wrong_code_fails_and_attempts_are_capped(client, outbox):
    email = _unique_email()
    client.post("/api/signup/start", json={"email": email}, headers=PUBLIC)
    real = _code_from(outbox)
    wrong = "000000" if real != "000000" else "111111"

    for _ in range(5):
        resp = client.post(
            "/api/signup/verify", json={"email": email, "code": wrong}, headers=PUBLIC
        )
        assert resp.status_code == 400
    # After 5 failures even the right code is refused.
    resp = client.post("/api/signup/verify", json={"email": email, "code": real}, headers=PUBLIC)
    assert resp.status_code == 400


def test_code_is_single_use(client, outbox):
    email = _unique_email()
    client.post("/api/signup/start", json={"email": email}, headers=PUBLIC)
    body = {"email": email, "code": _code_from(outbox)}
    assert client.post("/api/signup/verify", json=body, headers=PUBLIC).status_code == 200
    assert client.post("/api/signup/verify", json=body, headers=PUBLIC).status_code == 400


def test_code_requests_are_rate_limited_per_email(client, outbox):
    email = _unique_email()
    statuses = [
        client.post("/api/signup/start", json={"email": email}, headers=PUBLIC).status_code
        for _ in range(6)
    ]
    assert statuses[:5] == [202] * 5
    assert statuses[5] == 429


def test_tampered_signup_token_is_rejected(client):
    resp = client.post(
        "/api/signup/checkout",
        json={"signup_token": "garbage", "company_name": "X Co", "slug": "xco", "admin_name": "X"},
        headers=PUBLIC,
    )
    assert resp.status_code == 400


@pytest.mark.parametrize(
    ("slug", "available"),
    [("good-slug", True), ("www", False), ("ab", False), ("-bad", False), ("a--b", False)],
)
def test_slug_rules(client, slug, available):
    resp = client.get("/api/signup/slug-available", params={"slug": slug}, headers=PUBLIC)
    assert resp.json()["available"] is available


def test_signup_is_not_served_on_company_subdomains(client):
    resp = client.post(
        "/api/signup/start",
        json={"email": _unique_email()},
        headers={"host": "acme.tessera.localhost"},
    )
    assert resp.status_code == 404
