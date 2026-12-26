import hashlib
import hmac
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.billing.stripe_service import sync_seat_count
from app.core.db import PublicSession, tenant_session
from app.main import app
from app.public.models import Tenant, TenantStatus
from app.tenant.models import User, UserStatus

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


def _checkout_completed_event(slug: str) -> dict:
    return {
        "id": f"evt_{uuid.uuid4().hex}",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": f"cs_test_{uuid.uuid4().hex}",
                "customer": "cus_test_1",
                "subscription": f"sub_test_{uuid.uuid4().hex[:8]}",
                "metadata": {
                    "email": f"founder@{slug}.example",
                    "email_domain": f"{slug}.example",
                    "company_name": slug.title(),
                    "slug": slug,
                    "admin_name": "Founder",
                },
            }
        },
    }


def _tenant_by_slug(slug: str) -> Tenant | None:
    with PublicSession() as s:
        return s.scalars(select(Tenant).where(Tenant.slug == slug)).first()


def test_paid_checkout_creates_company(client):
    slug = f"paid-{uuid.uuid4().hex[:6]}"

    resp = _post_event(client, _checkout_completed_event(slug))

    assert resp.status_code == 200
    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.status == TenantStatus.ACTIVE
    assert tenant.stripe_customer_id == "cus_test_1"
    assert tenant.stripe_subscription_id and tenant.stripe_subscription_id.startswith("sub_test_")


def test_redelivered_event_creates_nothing_new(client):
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


def test_subscription_status_is_mirrored(client):
    slug = f"subs-{uuid.uuid4().hex[:6]}"
    created = _checkout_completed_event(slug)
    _post_event(client, created)
    sub_id = created["data"]["object"]["subscription"]

    _post_event(
        client,
        {
            "id": f"evt_{uuid.uuid4().hex}",
            "type": "customer.subscription.updated",
            "data": {"object": {"id": sub_id, "status": "past_due"}},
        },
    )

    tenant = _tenant_by_slug(slug)
    assert tenant is not None and tenant.subscription_status == "past_due"


def test_seat_sync_sets_quantity_to_active_users(make_company, monkeypatch):
    tenant = make_company("Seats")
    with PublicSession.begin() as s:
        s.get_one(Tenant, tenant.id).stripe_subscription_id = "sub_seats"
    with tenant_session(tenant.schema_name) as db, db.begin():
        db.add(User(email="a@seats.example", display_name="A", status=UserStatus.ACTIVE))
        db.add(User(email="p@seats.example", display_name="P", status=UserStatus.PENDING))

    calls: dict = {}
    monkeypatch.setattr(
        "stripe.Subscription.retrieve",
        lambda sub_id, **_: {"items": {"data": [{"id": "si_1"}]}},
    )
    monkeypatch.setattr(
        "stripe.SubscriptionItem.modify", lambda item_id, **kw: calls.update(item=item_id, **kw)
    )

    with PublicSession() as s:
        quantity = sync_seat_count(s.get_one(Tenant, tenant.id))

    assert quantity == 2  # founding admin + one active user; pending users aren't billed
    assert calls["item"] == "si_1" and calls["quantity"] == 2
    assert calls["proration_behavior"] == "create_prorations"
