"""Hold a company address (slug) and email domain while its sign-up pays.

Without this, two people could both pass the "is this address free?" check, both pay, and
the second webhook would find the address taken: a paid sign-up with no company. A
reservation is taken before the Checkout Session is created and dropped when the company is
created. An expired reservation is only reclaimed once Stripe confirms its session didn't
complete, because a payment can finish just before expiry while its webhook arrives later.
"""

from datetime import UTC, datetime, timedelta

import stripe
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.public.domains import SignupRejected
from app.public.models import SignupReservation

# Stripe accepts a Checkout expiry 30 minutes to 24 hours ahead. The deadline is rounded to a
# 10-minute step so a double-click sends identical parameters (and the same idempotency key).
_CHECKOUT_MIN_LIFETIME = timedelta(minutes=60)
_STEP_SECONDS = 600
# A reservation whose Checkout Session was never created (Stripe call failed) frees up fast.
_ORPHAN_GRACE = timedelta(minutes=10)

TAKEN = "That address is already taken."
DOMAIN_BUSY = "Someone at your company is already signing up. Ask them, or try again later."


def _now() -> datetime:
    return datetime.now(UTC)


def checkout_deadline(now: datetime) -> datetime:
    """60-70 minutes from now, on a 10-minute boundary."""
    target = now + _CHECKOUT_MIN_LIFETIME
    rounded = int(target.timestamp()) // _STEP_SECONDS * _STEP_SECONDS + _STEP_SECONDS
    return datetime.fromtimestamp(rounded, UTC)


def _checkout_completed(session_id: str) -> bool:
    session = stripe.checkout.Session.retrieve(session_id, api_key=get_settings().stripe_secret_key)
    return session["status"] == "complete"


def _still_held(row: SignupReservation, now: datetime) -> bool:
    if row.checkout_session_id is None:
        return now < row.created_at + _ORPHAN_GRACE
    if now < row.expires_at:
        return True  # the payment page is still open
    return _checkout_completed(row.checkout_session_id)  # paid; company on its way


def slug_is_held(session: Session, slug: str) -> bool:
    """Cheap check for the live "is this address free?" field: no Stripe call."""
    row = session.get(SignupReservation, slug)
    return row is not None and _now() < max(row.expires_at, row.created_at + _ORPHAN_GRACE)


def reserve(session: Session, *, slug: str, email_domain: str, email: str) -> datetime:
    """Reserve slug and domain for this email; returns the Checkout deadline.

    The same person starting over (back button, new tab) replaces their own reservation.
    Raises SignupRejected if someone else holds either one.
    """
    now = _now()
    conflicts = session.scalars(
        select(SignupReservation)
        .where(
            or_(SignupReservation.slug == slug, SignupReservation.email_domain == email_domain)
        )
        .with_for_update()
    ).all()
    for row in conflicts:
        if row.email != email and _still_held(row, now):
            raise SignupRejected(TAKEN if row.slug == slug else DOMAIN_BUSY)
        session.delete(row)
    session.flush()

    deadline = checkout_deadline(now)
    session.add(
        SignupReservation(slug=slug, email_domain=email_domain, email=email, expires_at=deadline)
    )
    try:
        session.flush()
    except IntegrityError as exc:  # someone reserved it a moment ago
        raise SignupRejected(TAKEN) from exc
    return deadline


def attach_checkout_session(session: Session, slug: str, checkout_session_id: str) -> None:
    row = session.get_one(SignupReservation, slug)
    row.checkout_session_id = checkout_session_id


def release(session: Session, slug: str) -> None:
    session.execute(delete(SignupReservation).where(SignupReservation.slug == slug))
