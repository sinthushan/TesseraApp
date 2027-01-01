import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.billing import stripe_service
from app.billing.stripe_service import (
    checkout_idempotency_key,
    sync_seat_count,
    try_sync_seat_count,
)
from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.main import app
from app.public.models import StripeEvent, Tenant, TenantStatus
from app.tenant.models import TeamMembership, TeamSpace, User, UserStatus

WEBHOOK_SECRET = "whsec_test_fake"


@pytest.fixture
def client():
    return TestClient(app)


def _post_event(client: TestClient, event: dict, signature: str | None = None):
    """Send an event signed exactly the way Stripe signs webhooks."""
    body = json.dumps(event).encode()
    ts = int(time.time())
    digest = hmac.new(WEBHOOK_SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256)
    headers = {
        "stripe-signature": signature or f"t={ts},v1={digest.hexdigest()}",
        "content-type": "application/json",
    }
    return client.post("/api/billing/webhook", content=body, headers=headers)


def _event(event_type: str, obj: dict) -> dict:
    return {"id": f"evt_{uuid.uuid4().hex}", "type": event_type, "data": {"object": obj}}


def _checkout_completed_event(slug: str, sub_id: str | None = None) -> dict:
    return _event(
        "checkout.session.completed",
        {
            "id": f"cs_test_{uuid.uuid4().hex}",
            "customer": "cus_test_1",
            "subscription": sub_id or f"sub_test_{uuid.uuid4().hex[:8]}",
            "metadata": {
                "email": f"founder@{slug}.example",
                "email_domain": f"{slug}.example",
                "company_name": slug.title(),
                "slug": slug,
                "admin_name": "Founder",
            },
        },
    )


def _subscription_event(event_type: str, sub_id: str, slug: str, stale_status: str) -> dict:
    """The payload's status is deliberately allowed to be stale: code must not trust it."""
    return _event(event_type, {"id": sub_id, "status": stale_status, "metadata": {"slug": slug}})


def _tenant_by_slug(slug: str) -> Tenant | None:
    with PublicSession() as s:
        return s.scalars(select(Tenant).where(Tenant.slug == slug)).first()


def _event_recorded(event_id: str) -> bool:
    with PublicSession() as s:
        return s.get(StripeEvent, event_id) is not None


def _new_company(client, fake_stripe, *, status: str = "active") -> tuple[str, str]:
    slug = f"co-{uuid.uuid4().hex[:6]}"
    sub_id = f"sub_test_{uuid.uuid4().hex[:8]}"
    fake_stripe.add_subscription(sub_id, status=status)
    assert _post_event(client, _checkout_completed_event(slug, sub_id)).status_code == 200
    return slug, sub_id


# ---------- checkout ----------


def test_paid_checkout_creates_company(client, fake_stripe):
    slug, sub_id = _new_company(client, fake_stripe)

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.status == TenantStatus.ACTIVE
    assert tenant.stripe_customer_id == "cus_test_1"
    assert tenant.stripe_subscription_id == sub_id
    assert tenant.subscription_status == "active"


def test_checkout_stores_real_subscription_status(client, fake_stripe):
    # A bank debit can complete Checkout before the money arrives.
    slug, _ = _new_company(client, fake_stripe, status="incomplete")

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "incomplete"


def test_redelivered_event_creates_nothing_new(client, fake_stripe):
    slug = f"dupe-{uuid.uuid4().hex[:6]}"
    event = _checkout_completed_event(slug)

    first = _post_event(client, event)
    second = _post_event(client, event)

    assert first.json()["status"] == "ok"
    assert second.json()["status"] == "duplicate"
    with PublicSession() as s:
        assert len(s.scalars(select(Tenant).where(Tenant.slug == slug)).all()) == 1


def test_bad_signature_is_rejected(client):
    resp = _post_event(client, _checkout_completed_event("forged"), signature="t=1,v1=deadbeef")
    assert resp.status_code == 400
    assert _tenant_by_slug("forged") is None


def test_checkout_session_uses_stable_idempotency_key_and_flexible_billing(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        "stripe.checkout.Session.create",
        lambda **kw: calls.append(kw) or {"id": "cs_1", "url": "https://c"},
    )
    deadline = datetime(2026, 12, 27, 15, 10, tzinfo=UTC)
    details = dict(email="a@acme.example", email_domain="acme.example",
                   company_name="Acme", slug="acme", admin_name="Ada", expires_at=deadline)

    stripe_service.create_checkout_session(**details)
    stripe_service.create_checkout_session(**details)  # double-click / second tab

    assert calls[0]["idempotency_key"] == calls[1]["idempotency_key"]
    assert calls[0]["expires_at"] == int(deadline.timestamp())  # reservation lapses with it
    assert calls[0]["subscription_data"]["billing_mode"] == {"type": "flexible"}
    assert calls[0]["managed_payments"] == {"enabled": False}  # Tesserari is merchant of record
    changed = checkout_idempotency_key(
        email="a@acme.example", slug="acme", company_name="Acme Inc", admin_name="Ada",
        expires_at=int(deadline.timestamp()),
    )
    assert changed != calls[0]["idempotency_key"]  # new details -> new session


# ---------- subscription events ----------


def test_subscription_status_comes_from_stripe_not_the_payload(client, fake_stripe):
    slug, sub_id = _new_company(client, fake_stripe)
    fake_stripe.subscriptions[sub_id]["status"] = "past_due"

    _post_event(client, _subscription_event("customer.subscription.updated", sub_id, slug,
                                            stale_status="active"))

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "past_due"


def test_older_event_after_cancellation_does_not_revive_company(client, fake_stripe):
    slug, sub_id = _new_company(client, fake_stripe)
    fake_stripe.subscriptions[sub_id]["status"] = "canceled"

    _post_event(client, _subscription_event("customer.subscription.deleted", sub_id, slug,
                                            stale_status="canceled"))
    # An earlier "updated" (still saying active) is delivered late.
    _post_event(client, _subscription_event("customer.subscription.updated", sub_id, slug,
                                            stale_status="active"))

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "canceled"
    assert fake_stripe.modified == []  # no seat changes on a finished subscription


def test_event_before_company_exists_is_retried_not_lost(client, fake_stripe):
    slug = f"early-{uuid.uuid4().hex[:6]}"
    sub_id = f"sub_test_{uuid.uuid4().hex[:8]}"
    fake_stripe.add_subscription(sub_id, status="past_due")
    early = _subscription_event("customer.subscription.updated", sub_id, slug, "past_due")

    first = _post_event(client, early)
    assert first.status_code == 503  # Stripe will redeliver it
    assert not _event_recorded(early["id"])

    _post_event(client, _checkout_completed_event(slug, sub_id))
    retry = _post_event(client, early)

    assert retry.status_code == 200 and _event_recorded(early["id"])
    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "past_due"


def test_subscription_not_created_by_tessera_is_ignored(client, fake_stripe):
    event = _event("customer.subscription.updated", {"id": "sub_other", "status": "active"})
    assert _post_event(client, event).status_code == 200


def test_invoice_for_subscription_not_created_by_tessera_is_ignored(client, fake_stripe):
    # Found by a real `stripe trigger`: this used to answer 503, so Stripe retried for days.
    invoice = {"id": "in_x", "parent": {"subscription_details": {
        "subscription": "sub_foreign", "metadata": {}}}}
    assert _post_event(client, _event("invoice.paid", invoice)).status_code == 200


def test_early_invoice_for_tessera_subscription_is_retried(client, fake_stripe):
    invoice = {"id": "in_y", "parent": {"subscription_details": {
        "subscription": "sub_not_yet", "metadata": {"slug": "not-yet"}}}}
    assert _post_event(client, _event("invoice.paid", invoice)).status_code == 503


def test_subscription_event_repairs_seat_count(client, fake_stripe):
    slug, sub_id = _new_company(client, fake_stripe)
    tenant = _tenant_by_slug(slug)
    assert tenant is not None
    _add_team_members(tenant.schema_name, f"b1@{slug}.example", f"b2@{slug}.example")
    # Stripe still says 1 seat: the sync after the team change failed earlier.

    _post_event(client, _subscription_event("customer.subscription.updated", sub_id, slug,
                                            stale_status="active"))

    assert fake_stripe.subscriptions[sub_id]["items"]["data"][0]["quantity"] == 2


# ---------- invoices ----------


def test_failed_payment_emails_admins_and_refreshes_status(client, fake_stripe, outbox):
    slug, sub_id = _new_company(client, fake_stripe)
    fake_stripe.subscriptions[sub_id]["status"] = "past_due"
    invoice = {"id": "in_1", "parent": {"subscription_details": {
        "subscription": sub_id, "metadata": {"slug": slug}}}}

    resp = _post_event(client, _event("invoice.payment_failed", invoice))

    assert resp.status_code == 200
    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "past_due"
    sent = [m for m in outbox
            if m.to == f"founder@{slug}.example" and "payment failed" in m.subject.lower()]
    assert len(sent) == 1
    assert get_settings().company_url(slug, "/admin/billing") in sent[0].body  # keeps :5173


def test_paid_invoice_restores_active_status(client, fake_stripe):
    slug, sub_id = _new_company(client, fake_stripe, status="past_due")
    before = _tenant_by_slug(slug)
    assert before is not None and before.subscription_status == "past_due"
    fake_stripe.subscriptions[sub_id]["status"] = "active"

    _post_event(client, _event("invoice.paid", {
        "id": "in_2", "subscription": sub_id,
        "subscription_details": {"metadata": {"slug": slug}}}))

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "active"


# ---------- seat sync ----------


def _add_team_members(schema_name: str, *emails: str, status=UserStatus.ACTIVE) -> None:
    """Active people in a team space: the people a company pays for."""
    with tenant_session(schema_name) as db, db.begin():
        space = db.query(TeamSpace).filter_by(acronym="SEAT").one_or_none()
        if space is None:
            space = TeamSpace(name="Seat team", acronym="SEAT")
            db.add(space)
            db.flush()
        for email in emails:
            user = User(email=email, display_name=email.split("@")[0], status=status)
            db.add(user)
            db.flush()
            db.add(TeamMembership(team_space_id=space.id, user_id=user.id))


def _company_with_subscription(make_company, sub_id: str) -> Tenant:
    tenant = make_company("Seats")
    with PublicSession.begin() as s:
        s.get_one(Tenant, tenant.id).stripe_subscription_id = sub_id
    _add_team_members(tenant.schema_name, f"a-{sub_id}@seats.example", f"b-{sub_id}@seats.example")
    # Not billed: someone who only makes requests, and a pending team member.
    with tenant_session(tenant.schema_name) as db, db.begin():
        db.add(User(email=f"r-{sub_id}@seats.example", display_name="R",
                    status=UserStatus.ACTIVE))
    _add_team_members(tenant.schema_name, f"p-{sub_id}@seats.example", status=UserStatus.PENDING)
    with PublicSession() as s:
        return s.get_one(Tenant, tenant.id)


def test_seat_sync_bills_only_people_in_a_team(make_company, fake_stripe):
    tenant = _company_with_subscription(make_company, "sub_seats")
    fake_stripe.add_subscription("sub_seats", quantity=1)

    quantity = sync_seat_count(tenant)

    # The two active team members. Not the founding admin or the requester (in no team),
    # and not the pending member.
    assert quantity == 2
    assert fake_stripe.modified == [
        {"item": "si_sub_seats", "quantity": 2, "proration_behavior": "create_prorations",
         "api_key": get_settings().stripe_secret_key}
    ]


def test_seat_sync_finds_seat_item_among_add_ons(make_company, fake_stripe):
    tenant = _company_with_subscription(make_company, "sub_addons")
    api_key_item = {"id": "si_api_key", "quantity": 3, "price": {"id": "price_api_key"}}
    fake_stripe.add_subscription("sub_addons", quantity=1, extra_items=[api_key_item])
    # Put the add-on first, where the old code would have picked it.
    items = fake_stripe.subscriptions["sub_addons"]["items"]["data"]
    items.reverse()

    sync_seat_count(tenant)

    assert [m["item"] for m in fake_stripe.modified] == ["si_sub_addons"]
    assert api_key_item["quantity"] == 3


def test_seat_sync_skips_stripe_when_count_unchanged(make_company, fake_stripe):
    tenant = _company_with_subscription(make_company, "sub_same")
    fake_stripe.add_subscription("sub_same", quantity=2)

    assert sync_seat_count(tenant) == 2
    assert fake_stripe.modified == []


def test_company_with_no_team_members_pays_for_one(make_company, fake_stripe):
    tenant = make_company("Nobody works yet")
    with PublicSession.begin() as s:
        s.get_one(Tenant, tenant.id).stripe_subscription_id = "sub_min"
    fake_stripe.add_subscription("sub_min", quantity=3)
    with PublicSession() as s:
        tenant = s.get_one(Tenant, tenant.id)

    assert sync_seat_count(tenant) == 1


def test_person_in_two_teams_is_billed_once(make_company, fake_stripe):
    tenant = _company_with_subscription(make_company, "sub_twice")
    fake_stripe.add_subscription("sub_twice", quantity=2)
    with tenant_session(tenant.schema_name) as db, db.begin():
        other = TeamSpace(name="Second team", acronym="TWO")
        db.add(other)
        db.flush()
        seat_team = db.query(TeamSpace).filter_by(acronym="SEAT").one()
        for m in db.query(TeamMembership).filter_by(team_space_id=seat_team.id).all():
            db.add(TeamMembership(team_space_id=other.id, user_id=m.user_id))

    assert sync_seat_count(tenant) == 2  # A and B are in both teams and count once each


def test_stripe_outage_does_not_fail_admin_action(make_company, fake_stripe):
    tenant = _company_with_subscription(make_company, "sub_down")
    fake_stripe.add_subscription("sub_down", quantity=1)
    fake_stripe.fail_modify = True

    assert try_sync_seat_count(tenant) is None  # logged; the next event re-syncs


# ---------- portal ----------


def test_portal_uses_configured_portal(admin_client, monkeypatch):
    with PublicSession.begin() as s:
        s.get_one(Tenant, admin_client.tenant.id).stripe_customer_id = "cus_portal"
    calls: list[dict] = []
    monkeypatch.setattr(
        "stripe.billing_portal.Session.create", lambda **kw: calls.append(kw) or {"url": "u"}
    )
    monkeypatch.setenv("TESSERA_STRIPE_PORTAL_CONFIGURATION_ID", "bpc_test")
    get_settings.cache_clear()
    try:
        assert admin_client.post("/api/admin/billing/portal").status_code == 200
    finally:
        monkeypatch.delenv("TESSERA_STRIPE_PORTAL_CONFIGURATION_ID")
        get_settings.cache_clear()

    assert calls[0]["configuration"] == "bpc_test"
    assert calls[0]["customer"] == "cus_portal"

