"""A company address can't be paid for twice (the Checkout -> webhook race)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.db import PublicSession
from app.main import app
from app.public import reservations
from app.public.domains import SignupRejected
from app.public.models import SignupReservation
from app.public.provisioning import NewCompany, provision_tenant

PUBLIC = {"host": "tessera.localhost"}


@pytest.fixture
def names():
    tag = uuid.uuid4().hex[:8]
    return {"slug": f"acme-{tag}", "domain": f"acme-{tag}.example"}


def _reserve(names, email, *, slug=None, domain=None):
    with PublicSession.begin() as session:
        return reservations.reserve(
            session,
            slug=slug or names["slug"],
            email_domain=domain or names["domain"],
            email=email,
        )


def _attach(slug, session_id):
    with PublicSession.begin() as session:
        reservations.attach_checkout_session(session, slug, session_id)


@pytest.fixture
def later(monkeypatch):
    """Move the reservation clock forward."""

    def jump(delta: timedelta):
        moved = datetime.now(UTC) + delta
        monkeypatch.setattr(reservations, "_now", lambda: moved)

    return jump


@pytest.fixture
def stripe_session_status(monkeypatch):
    statuses: dict[str, str] = {}
    monkeypatch.setattr(
        "stripe.checkout.Session.retrieve", lambda sid, **kw: {"status": statuses[sid]}
    )
    return statuses


def test_deadline_is_60_to_70_minutes_ahead_on_a_10_minute_step():
    now = datetime(2026, 12, 27, 14, 3, 27, tzinfo=UTC)
    deadline = reservations.checkout_deadline(now)
    assert timedelta(minutes=60) <= deadline - now <= timedelta(minutes=70)
    assert deadline.minute % 10 == 0 and deadline.second == 0
    # A double-click a few seconds later gets the same deadline (same idempotency key).
    assert reservations.checkout_deadline(now + timedelta(seconds=20)) == deadline


def test_second_person_cannot_reserve_address_while_first_is_paying(names):
    _reserve(names, f"ada@{names['domain']}")
    _attach(names["slug"], f"cs_{names['slug']}")

    with pytest.raises(SignupRejected, match="already taken"):
        _reserve(names, "bob@other.example", domain="other-" + names["domain"])


def test_colleague_cannot_start_a_second_company_for_the_same_domain(names):
    _reserve(names, f"ada@{names['domain']}")

    with pytest.raises(SignupRejected, match="already signing up"):
        _reserve(names, f"bob@{names['domain']}", slug=names["slug"] + "-2")


def test_same_person_starting_over_replaces_their_reservation(names):
    email = f"ada@{names['domain']}"
    _reserve(names, email)
    _attach(names["slug"], f"cs_{names['slug']}")

    _reserve(names, email)  # back button / second tab

    with PublicSession() as session:
        row = session.get_one(SignupReservation, names["slug"])
        assert row.checkout_session_id is None  # fresh reservation, new session to come


def test_expired_but_paid_reservation_still_holds_the_address(names, later, stripe_session_status):
    _reserve(names, f"ada@{names['domain']}")
    _attach(names["slug"], session_id := f"cs_{names['slug']}")
    stripe_session_status[session_id] = "complete"  # paid at the last minute; webhook late
    later(timedelta(hours=3))

    with pytest.raises(SignupRejected, match="already taken"):
        _reserve(names, "bob@other.example", domain="other-" + names["domain"])


def test_abandoned_checkout_frees_the_address_after_expiry(names, later, stripe_session_status):
    _reserve(names, f"ada@{names['domain']}")
    _attach(names["slug"], session_id := f"cs_{names['slug']}")
    stripe_session_status[session_id] = "expired"
    later(timedelta(hours=3))

    _reserve(names, "bob@other.example", domain="other-" + names["domain"])

    with PublicSession() as session:
        assert session.get_one(SignupReservation, names["slug"]).email == "bob@other.example"


def test_reservation_without_checkout_session_frees_up_quickly(names, later):
    _reserve(names, f"ada@{names['domain']}")  # Stripe call never happened
    later(timedelta(minutes=11))

    _reserve(names, "bob@other.example", domain="other-" + names["domain"])


def test_creating_the_company_releases_the_reservation(names):
    email = f"ada@{names['domain']}"
    _reserve(names, email)
    _attach(names["slug"], session_id := f"cs_{names['slug']}")

    provision_tenant(
        NewCompany(
            name="Acme",
            slug=names["slug"],
            email_domain=names["domain"],
            admin_email=email,
            admin_name="Ada",
            stripe_checkout_session_id=session_id,
        )
    )

    with PublicSession() as session:
        assert session.get(SignupReservation, names["slug"]) is None


def test_address_check_reports_a_held_address(names):
    _reserve(names, f"ada@{names['domain']}")

    resp = TestClient(app).get(
        "/api/signup/slug-available", params={"slug": names["slug"]}, headers=PUBLIC
    )

    assert resp.json() == {"available": False, "message": reservations.TAKEN}


def test_failed_stripe_call_releases_the_reservation(names, monkeypatch):
    from app.public import signup

    token = signup._serializer().dumps({"email": f"ada@{names['domain']}"})

    def stripe_down(**kwargs):
        raise RuntimeError("Stripe is down")

    monkeypatch.setattr(signup, "create_checkout_session", stripe_down)
    body = {"signup_token": token, "company_name": "Acme", "slug": names["slug"],
            "admin_name": "Ada"}

    with pytest.raises(RuntimeError):
        TestClient(app).post("/api/signup/checkout", json=body, headers=PUBLIC)

    with PublicSession() as session:
        assert session.get(SignupReservation, names["slug"]) is None
