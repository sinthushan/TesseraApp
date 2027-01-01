"""Stripe: checkout at sign-up, webhook handling, and per-active-user seat sync.

Stripe stores billing data (company name, admin email, card) outside Canada. It never
receives ticket content. This is the disclosed exception on Tesserari's data-location page.

Rules this module follows (from Stripe's integration plan):
- A webhook says *something happened*; the current state lives on the Stripe object. Every
  handler retrieves the subscription fresh and stores that, so duplicate, late or
  out-of-order events all converge on the same result.
- An event for a company that doesn't exist yet raises NotReady; the webhook route answers
  503 so Stripe redelivers it later instead of the event being lost.
- Tesserari's active-user count is the source of truth for seats. The portal can't change
  quantity, and every subscription event re-syncs it, which repairs any missed update.
- The same goes for API keys: one subscription item, quantity = keys not revoked.
"""

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import stripe
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.core.email import send_email
from app.public.models import Tenant
from app.public.provisioning import NewCompany, provision_tenant
from app.tenant.models import TeamMembership, User, UserRole, UserStatus

log = logging.getLogger(__name__)

# Statuses after which nothing should be synced: the subscription is over.
TERMINAL_STATUSES = {"canceled", "incomplete_expired"}


class NotReady(Exception):
    """The event refers to a company Tesserari hasn't finished creating. Stripe should retry."""


# ---------- sign-up ----------


def checkout_idempotency_key(
    *, email: str, slug: str, company_name: str, admin_name: str, expires_at: int
) -> str:
    """Same sign-up details -> same key -> Stripe returns the same Checkout Session, so a
    double-click or a second tab can't start a second paid subscription. Changed details
    (or a later expiry step) get a new key: Stripe rejects a reused key with different
    parameters."""
    material = "\x1f".join([email.lower(), slug, company_name, admin_name, str(expires_at)])
    return "checkout:" + hashlib.sha256(material.encode()).hexdigest()


def create_checkout_session(
    *,
    email: str,
    email_domain: str,
    company_name: str,
    slug: str,
    admin_name: str,
    expires_at: datetime,
) -> tuple[str, str]:
    """Returns (session id, payment page URL). The page stops accepting payment at
    expires_at, which is also when the address reservation lapses."""
    settings = get_settings()
    deadline = int(expires_at.timestamp())
    session = stripe.checkout.Session.create(
        api_key=settings.stripe_secret_key,
        idempotency_key=checkout_idempotency_key(
            email=email,
            slug=slug,
            company_name=company_name,
            admin_name=admin_name,
            expires_at=deadline,
        ),
        mode="subscription",
        expires_at=deadline,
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
        subscription_data={"metadata": {"slug": slug}, "billing_mode": {"type": "flexible"}},
        # Tesserari is the merchant of record (we handle GST/HST). Set explicitly: Stripe
        # accounts can default Managed Payments to on, which would make Stripe the seller.
        managed_payments={"enabled": False},
    )
    return session["id"], session["url"]


def create_subscribe_session(tenant: Tenant, admin_email: str,
                             now: datetime | None = None) -> str:
    """Checkout that starts billing for a company that already exists (a pilot). Seats and
    API keys are charged from what the company has now. Returns the payment page URL.

    Clicking Subscribe twice within the same hour returns the same page (the idempotency
    key includes the hour), so one company can't start two subscriptions by accident."""
    from app.api_access.service import billable_key_count

    settings = get_settings()
    seats = max(1, billable_user_count(tenant.schema_name))
    with tenant_session(tenant.schema_name) as db:
        keys = billable_key_count(db)
    hour = int((now or datetime.now(UTC)).timestamp()) // 3600
    expires_at = (hour + 2) * 3600  # 1–2 hours from now (Stripe needs 30 min to 24 h)
    line_items = [{"price": settings.stripe_price_id, "quantity": seats}]
    if keys and settings.stripe_api_key_price_id:
        line_items.append({"price": settings.stripe_api_key_price_id, "quantity": keys})
    session = stripe.checkout.Session.create(
        api_key=settings.stripe_secret_key,
        idempotency_key=f"subscribe:{tenant.id}:{seats}:{keys}:{admin_email.lower()}:{hour}",
        mode="subscription",
        expires_at=expires_at,
        line_items=line_items,
        customer_email=admin_email,
        success_url=settings.company_url(tenant.slug, "/admin/billing?subscribed=1"),
        cancel_url=settings.company_url(tenant.slug, "/admin/billing"),
        metadata={"tenant_id": str(tenant.id), "slug": tenant.slug},
        subscription_data={"metadata": {"slug": tenant.slug},
                           "billing_mode": {"type": "flexible"}},
        managed_payments={"enabled": False},
    )
    return session["url"]


# ---------- webhooks ----------


def handle_event(event: dict) -> None:
    """Apply one verified Stripe event. Every branch is safe to run more than once."""
    event_type = event["type"]
    obj = event["data"]["object"]

    if event_type == "checkout.session.completed":
        _on_checkout_completed(obj)
    elif event_type in ("customer.subscription.updated", "customer.subscription.deleted"):
        _on_subscription_changed(obj)
    elif event_type == "invoice.paid":
        _on_invoice(obj, failed=False)
    elif event_type == "invoice.payment_failed":
        _on_invoice(obj, failed=True)
    else:
        log.debug("Ignoring Stripe event %s", event_type)


def _retrieve_subscription(subscription_id: str) -> Any:
    return stripe.Subscription.retrieve(subscription_id, api_key=get_settings().stripe_secret_key)


def _on_checkout_completed(checkout: dict) -> None:
    md = checkout["metadata"]
    if md.get("tenant_id"):
        _on_existing_company_subscribed(checkout)
        return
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
    subscription_id = checkout.get("subscription")
    # Store the subscription's real status: a bank debit can complete Checkout before the
    # money arrives, and the subscription then reads "incomplete", not "active".
    status = _retrieve_subscription(subscription_id)["status"] if subscription_id else None
    with PublicSession.begin() as session:
        row = session.get_one(Tenant, tenant.id)
        row.stripe_customer_id = checkout.get("customer")
        row.stripe_subscription_id = subscription_id
        if status:
            row.subscription_status = status


def _on_existing_company_subscribed(checkout: dict) -> None:
    """A pilot company paid: it becomes an ordinary subscriber, and its seat and API key
    counts are set from what it has now (they may have changed since Checkout began)."""
    subscription_id = checkout.get("subscription")
    if not subscription_id:
        log.warning("Checkout %s for an existing company has no subscription", checkout["id"])
        return
    status = _retrieve_subscription(subscription_id)["status"]
    with PublicSession.begin() as session:
        tenant = session.get(Tenant, uuid.UUID(checkout["metadata"]["tenant_id"]))
        if tenant is None:
            log.error("Checkout %s names a company that doesn't exist", checkout["id"])
            return
        if tenant.stripe_subscription_id not in (None, subscription_id):
            log.error("%s already has subscription %s; not replacing it with %s",
                      tenant.slug, tenant.stripe_subscription_id, subscription_id)
            return
        tenant.stripe_customer_id = checkout.get("customer")
        tenant.stripe_subscription_id = subscription_id
        tenant.subscription_status = status
        session.flush()
        session.expunge(tenant)
    try_sync_seat_count(tenant)
    try_sync_api_key_count(tenant)


def _tenant_for_subscription(session, subscription_id: str) -> Tenant | None:
    return session.scalars(
        select(Tenant).where(Tenant.stripe_subscription_id == subscription_id)
    ).first()


def _refresh_subscription(subscription_id: str, *, tessera_owned: bool) -> Tenant | None:
    """Fetch the subscription from Stripe and store its current status on the company."""
    with PublicSession.begin() as session:
        tenant = _tenant_for_subscription(session, subscription_id)
        if tenant is None:
            if tessera_owned:
                raise NotReady(f"Subscription {subscription_id} has no company yet")
            log.info("Ignoring subscription %s: not created by Tesserari", subscription_id)
            return None
        tenant.subscription_status = _retrieve_subscription(subscription_id)["status"]
        session.flush()
        session.expunge(tenant)
        return tenant


def _on_subscription_changed(subscription: dict) -> None:
    # Only the ID and our own metadata are trusted from the payload; state is fetched fresh.
    tessera_owned = bool((subscription.get("metadata") or {}).get("slug"))
    tenant = _refresh_subscription(subscription["id"], tessera_owned=tessera_owned)
    if tenant is not None and tenant.subscription_status not in TERMINAL_STATUSES:
        sync_seat_count(tenant)  # repairs a seat update that failed earlier
        sync_api_key_count(tenant)


def _invoice_subscription(invoice: dict) -> tuple[str | None, bool]:
    """The invoice's subscription ID, and whether Tesserari created that subscription.
    Invoices carry a snapshot of the subscription's metadata, including our slug.
    Newer API versions moved both under parent.subscription_details."""
    parent = invoice.get("parent") or {}
    details = parent.get("subscription_details") or invoice.get("subscription_details") or {}
    subscription_id = details.get("subscription") or invoice.get("subscription")
    tessera_owned = bool((details.get("metadata") or {}).get("slug"))
    return subscription_id, tessera_owned


def _on_invoice(invoice: dict, *, failed: bool) -> None:
    subscription_id, tessera_owned = _invoice_subscription(invoice)
    if not subscription_id:
        return  # a one-off invoice, not a Tesserari subscription
    tenant = _refresh_subscription(subscription_id, tessera_owned=tessera_owned)
    if tenant is not None and failed:
        _email_admins_payment_failed(tenant)


def _email_admins_payment_failed(tenant: Tenant) -> None:
    settings = get_settings()
    billing_url = settings.company_url(tenant.slug, "/admin/billing")
    with tenant_session(tenant.schema_name) as db:
        admins = db.scalars(
            select(User.email).where(
                User.role == UserRole.COMPANY_ADMIN, User.status == UserStatus.ACTIVE
            )
        ).all()
    for email in admins:
        send_email(
            email,
            "Tesserari payment failed",
            f"We couldn't charge the card on file for {tenant.name}'s Tesserari subscription.\n"
            f"Stripe will retry automatically. To avoid losing access, update your payment\n"
            f"method here: {billing_url}\n",
        )


# ---------- seats ----------


def billable_user_count(schema_name: str) -> int:
    """The people a company pays for: active users who belong to at least one team space,
    i.e. who work requests. People who only make requests are free."""
    with tenant_session(schema_name) as db:
        return (
            db.scalar(
                select(func.count(func.distinct(TeamMembership.user_id)))
                .join(User, User.id == TeamMembership.user_id)
                .where(User.status == UserStatus.ACTIVE)
            )
            or 0
        )


def _seat_item(subscription: dict, price_id: str) -> dict:
    """The subscription item for seats. Found by price, because a subscription can also
    carry other items (API-key add-ons in Milestone 6)."""
    for item in subscription["items"]["data"]:
        if item["price"]["id"] == price_id:
            return item
    raise LookupError(f"Subscription {subscription['id']} has no seat item for {price_id}")


def sync_seat_count(tenant: Tenant) -> int | None:
    """Set the Stripe seat quantity to the number of billable users (active people in a
    team space, at least 1) and return it.

    Called when team membership changes, when a user is deactivated, and on every
    subscription event. Setting
    an absolute quantity is naturally idempotent, so repeating it is always safe."""
    settings = get_settings()
    if not tenant.stripe_subscription_id or not settings.stripe_secret_key:
        return None
    quantity = max(billable_user_count(tenant.schema_name), 1)
    subscription = _retrieve_subscription(tenant.stripe_subscription_id)
    item = _seat_item(subscription, settings.stripe_price_id)
    if item["quantity"] != quantity:
        stripe.SubscriptionItem.modify(
            item["id"],
            quantity=quantity,
            proration_behavior="create_prorations",
            api_key=settings.stripe_secret_key,
        )
    return quantity


def _item_for_price(subscription: dict, price_id: str) -> dict | None:
    for item in subscription["items"]["data"]:
        if item["price"]["id"] == price_id:
            return item
    return None


def sync_api_key_count(tenant: Tenant) -> int | None:
    """Set the API key item's quantity to the company's keys that aren't revoked, adding the
    item for the first key and removing it when none are left. Returns the count."""
    from app.api_access.service import billable_key_count

    settings = get_settings()
    if (not tenant.stripe_subscription_id or not settings.stripe_secret_key
            or not settings.stripe_api_key_price_id):
        return None
    with tenant_session(tenant.schema_name) as db:
        quantity = billable_key_count(db)
    subscription = _retrieve_subscription(tenant.stripe_subscription_id)
    item = _item_for_price(subscription, settings.stripe_api_key_price_id)
    common = {"proration_behavior": "create_prorations", "api_key": settings.stripe_secret_key}
    if item is None and quantity > 0:
        stripe.SubscriptionItem.create(
            subscription=tenant.stripe_subscription_id, price=settings.stripe_api_key_price_id,
            quantity=quantity, **common)
    elif item is not None and quantity == 0:
        stripe.SubscriptionItem.delete(item["id"], **common)
    elif item is not None and item["quantity"] != quantity:
        stripe.SubscriptionItem.modify(item["id"], quantity=quantity, **common)
    return quantity


def try_sync_api_key_count(tenant: Tenant) -> int | None:
    """After approving or revoking a key: the change is saved, so a Stripe outage only gets
    logged. The next subscription event or the daily reconcile repairs it."""
    try:
        return sync_api_key_count(tenant)
    except (stripe.StripeError, LookupError):
        log.exception("API key sync failed for %s; it will be retried", tenant.slug)
        return None


def try_sync_seat_count(tenant: Tenant) -> int | None:
    """For admin actions: the user change is already saved, so a Stripe outage must not
    turn it into an error. The next subscription event re-syncs the count."""
    try:
        return sync_seat_count(tenant)
    except (stripe.StripeError, LookupError):
        log.exception("Seat sync failed for %s; it will be retried on the next event", tenant.slug)
        return None
