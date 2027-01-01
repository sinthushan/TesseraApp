"""Shared tables in the `public` schema. These hold only what's needed to find a company
(routing, sign-up, billing references). Ticket content never lives here."""

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import PublicBase


def _now() -> datetime:
    return datetime.now(UTC)


class TenantStatus(enum.StrEnum):
    PROVISIONING = "provisioning"
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Tenant(PublicBase):
    __tablename__ = "tenants"
    __table_args__ = {"schema": "public"}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    schema_name: Mapped[str] = mapped_column(String(63), unique=True)
    home_region: Mapped[str] = mapped_column(String(32))
    status: Mapped[TenantStatus] = mapped_column(
        Enum(TenantStatus, name="tenant_status", values_callable=lambda e: [m.value for m in e]),
        default=TenantStatus.PROVISIONING,
    )
    # Stripe Checkout session that paid for this tenant: makes provisioning idempotent.
    stripe_checkout_session_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255))
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255))
    # Mirrors Stripe's subscription status (active, past_due, canceled, ...).
    subscription_status: Mapped[str] = mapped_column(String(32), default="active")
    # Pilot companies (subscription_status "pilot") use Tesserari free until this moment.
    pilot_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pilot_reminder_days: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TenantDomain(PublicBase):
    """One company per email domain."""

    __tablename__ = "tenant_domains"
    __table_args__ = {"schema": "public"}

    domain: Mapped[str] = mapped_column(String(253), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("public.tenants.id"))


class PilotRequest(PublicBase):
    """Someone asking for a free pilot from the public site. Tesserari staff follow up and
    create the pilot with `python -m app.pilot.remote create`."""

    __tablename__ = "pilot_requests"
    __table_args__ = {"schema": "public"}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), index=True)
    company: Mapped[str] = mapped_column(String(200))
    company_size: Mapped[str] = mapped_column(String(16))
    message: Mapped[str | None] = mapped_column(String(1000))
    ip_address: Mapped[str | None] = mapped_column(String(45), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SignupVerification(PublicBase):
    """A one-time code emailed to someone signing up. Only the code's hash is stored."""

    __tablename__ = "signup_verifications"
    __table_args__ = {"schema": "public"}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(45), index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StripeEvent(PublicBase):
    """Stripe webhook events already handled, so a re-delivered event is ignored."""

    __tablename__ = "stripe_events"
    __table_args__ = {"schema": "public"}

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SignupReservation(PublicBase):
    """Holds a company address and email domain for one sign-up while it pays, so nobody
    else can pay for the same address before the webhook creates the company."""

    __tablename__ = "signup_reservations"
    __table_args__ = {"schema": "public"}

    slug: Mapped[str] = mapped_column(String(63), primary_key=True)
    email_domain: Mapped[str] = mapped_column(String(253), unique=True)
    email: Mapped[str] = mapped_column(String(320))
    checkout_session_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    # When the Checkout Session stops accepting payment (Stripe enforces it).
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ScheduledJob(PublicBase):
    """When each background job last ran. The worker locks a job's row while running it, so
    a second worker instance never runs the same job at the same time."""

    __tablename__ = "scheduled_jobs"
    __table_args__ = {"schema": "public"}

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[str | None] = mapped_column(String(500))


class ApiRateWindow(PublicBase):
    """API calls a company made in one minute, for the fair-use limit. Counted in the
    database so the limit holds across every app server."""

    __tablename__ = "api_rate_windows"
    __table_args__ = {"schema": "public"}

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public.tenants.id", ondelete="CASCADE"), primary_key=True
    )
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
