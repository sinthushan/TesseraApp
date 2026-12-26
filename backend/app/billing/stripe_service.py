"""Stripe: checkout at sign-up, webhook handling, and per-active-user seat sync.

Stripe stores billing data (company name, admin email, card) outside Canada. It never
receives ticket content. This is the disclosed exception on Tessera's data-location page.
"""

import logging

import stripe
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.public.models import Tenant
from app.public.provisioning import NewCompany, provision_tenant
from app.tenant.models import User, UserStatus

log = logging.getLogger(__name__)


def create_checkout_session(
    *, email: str, email_domain: str, company_name: str, slug: str, admin_name: str
) -> str:
    settings = get_settings()
    session = stripe.checkout.Session.create(
        api_key=settings.stripe_secret_key,
        mode="subscription",
        line_items=[{"price": settings.stripe_price_id, "quantity": 1}],
        customer_email=email,
        success_url=f"{settings.public_base_url}/signup/success?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{settings.public_base_url}/signup?cancelled=1",
        metadata={
            "email": email,
            "email_domain": email_domain,
            "company_name": company_name,
            "slug": slug,
            "admin_name": admin_name,
        },
        subscription_data={"metadata": {"slug": slug}},
    )
    return session["url"]


def handle_event(event: dict) -> None:
    """Apply one verified Stripe event. Every branch is safe to run more than once."""
    event_type = event["type"]
    obj = event["data"]["object"]

    if event_type == "checkout.session.completed":
        _on_checkout_completed(obj)
    elif event_type in ("customer.subscription.updated", "customer.subscription.deleted"):
        _on_subscription_changed(obj)
    else:
        log.debug("Ignoring Stripe event %s", event_type)


def _on_checkout_completed(checkout: dict) -> None:
    md = checkout["metadata"]
    tenant = provision_tenant(
        NewCompany(
            name=md["company_name"],
            slug=md["slug"],
            email_domain=md["email_domain"],
            admin_email=md["email"],
            admin_name=md["admin_name"],
            stripe_checkout_session_id=checkout["id"],
        )
    )
    with PublicSession.begin() as session:
        row = session.get_one(Tenant, tenant.id)
        row.stripe_customer_id = checkout.get("customer")
        row.stripe_subscription_id = checkout.get("subscription")


def _on_subscription_changed(subscription: dict) -> None:
    with PublicSession.begin() as session:
        tenant = session.scalars(
            select(Tenant).where(Tenant.stripe_subscription_id == subscription["id"])
        ).first()
        if tenant is None:
            log.warning("Subscription %s has no matching company", subscription["id"])
            return
        tenant.subscription_status = subscription["status"]


def active_user_count(schema_name: str) -> int:
    with tenant_session(schema_name) as db:
        return (
            db.scalar(
                select(func.count()).select_from(User).where(User.status == UserStatus.ACTIVE)
            )
            or 0
        )


def sync_seat_count(tenant: Tenant) -> int | None:
    """Set the Stripe subscription quantity to the number of active users.
    Called whenever a user is approved or deactivated. Returns the new quantity."""
    settings = get_settings()
    if not tenant.stripe_subscription_id or not settings.stripe_secret_key:
        return None
    quantity = max(active_user_count(tenant.schema_name), 1)
    subscription = stripe.Subscription.retrieve(
        tenant.stripe_subscription_id, api_key=settings.stripe_secret_key
    )
    item_id = subscription["items"]["data"][0]["id"]
    stripe.SubscriptionItem.modify(
        item_id,
        quantity=quantity,
        proration_behavior="create_prorations",
        api_key=settings.stripe_secret_key,
    )
    return quantity
