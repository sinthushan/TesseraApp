"""Milestone 7: pilot companies use Tesserari free until a date, then subscribe."""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.billing.stripe_service import try_sync_seat_count
from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.main import app
from app.pilot import service
from app.pilot.__main__ import main as pilot_command
from app.public.domains import check_email_can_sign_up
from app.public.models import Tenant, TenantDomain
from app.tenant.models import Attachment
from tests.conftest import CompanyClient
from tests.test_billing import _event, _post_event


def _tenant(slug: str) -> Tenant:
    with PublicSession() as s:
        return s.scalars(select(Tenant).where(Tenant.slug == slug)).one()


def _set(slug: str, **values) -> None:
    with PublicSession.begin() as s:
        tenant = s.scalars(select(Tenant).where(Tenant.slug == slug)).one()
        for k, v in values.items():
            setattr(tenant, k, v)


@pytest.fixture
def pilot(outbox):
    """A pilot company created with the staff command, its founder signed in."""
    slug = f"pilot-{uuid.uuid4().hex[:6]}"
    until = date.today() + timedelta(days=60)
    assert pilot_command(["create", "--name", "Northwind", "--slug", slug,
                          "--admin-email", f"Ada@{slug}.example", "--admin-name", "Ada",
                          "--until", until.isoformat()]) == 0
    tenant = _tenant(slug)
    client = CompanyClient(tenant, outbox)
    client.login_with_code(f"ada@{slug}.example")
    return client


def test_staff_create_a_pilot_company(pilot, outbox, capsys):
    tenant = _tenant(pilot.tenant.slug)
    assert (tenant.subscription_status, tenant.stripe_subscription_id) == ("pilot", None)
    assert service.last_day(tenant) == date.today() + timedelta(days=60)
    # Ends at midnight Toronto time after the last day.
    assert tenant.pilot_ends_at.astimezone(service.PILOT_TZ).hour == 0

    me = pilot.get("/api/auth/me").json()
    assert me["company"]["pilot"] == {"last_day": service.last_day(tenant).isoformat(),
                                      "ended": False}
    assert pilot.get("/api/admin/access-requests").status_code == 200

    # Pilots never reach Stripe: there's no subscription to sync.
    assert try_sync_seat_count(tenant) is None

    capsys.readouterr()
    assert pilot_command(["list"]) == 0
    assert f"{tenant.slug}\tNorthwind\tuntil" in capsys.readouterr().out


@pytest.mark.parametrize(("args", "error"), [
    (["--admin-email", "ada@gmail.com"], "work email"),
    (["--until", "2020-01-01"], "already passed"),
    (["--slug", "admin"], "reserved"),
])
def test_create_refuses_what_sign_up_refuses(args, error, capsys):
    base = {"--name": "Northwind", "--slug": f"nw-{uuid.uuid4().hex[:6]}",
            "--admin-email": f"ada@nw-{uuid.uuid4().hex[:6]}.example",
            "--admin-name": "Ada", "--until": (date.today() + timedelta(days=30)).isoformat()}
    base.update(dict(zip(args[::2], args[1::2], strict=True)))
    assert pilot_command(["create", *[x for kv in base.items() for x in kv]]) == 1
    assert error in capsys.readouterr().err


def test_an_ended_pilot_stops_until_extended(pilot):
    assert pilot_command(["end", pilot.tenant.slug]) == 0
    blocked = pilot.get("/api/admin/access-requests")
    assert blocked.status_code == 402
    assert "pilot ended on" in blocked.json()["detail"]
    assert "Admin → Billing" in blocked.json()["detail"]
    # The admin can still sign in, see why, and reach billing.
    assert pilot.get("/api/auth/me").json()["company"]["pilot"]["ended"] is True

    later = date.today() + timedelta(days=90)
    assert pilot_command(["extend", pilot.tenant.slug, "--until", later.isoformat()]) == 0
    assert pilot.get("/api/admin/access-requests").status_code == 200
    assert service.last_day(_tenant(pilot.tenant.slug)) == later


def test_extend_and_end_only_touch_pilots(make_company, capsys):
    paying = make_company("Paying")
    assert pilot_command(["end", paying.slug]) == 1
    assert "isn't on a pilot" in capsys.readouterr().err
    assert pilot_command(["end", "no-such-company"]) == 1


def test_admins_are_reminded_at_14_and_3_days_and_when_it_ends(pilot, outbox):
    slug = pilot.tenant.slug
    ends = datetime.now(UTC) + timedelta(days=20)
    _set(slug, pilot_ends_at=ends, pilot_reminder_days=None)
    outbox.clear()

    def run(days_before: float) -> list[str]:
        outbox.clear()
        service.send_reminders(ends - timedelta(days=days_before))
        return [m.subject for m in outbox if m.to == f"ada@{slug}.example"]

    assert run(16) == []
    assert run(13.5) == ["Your Tesserari pilot ends in 14 days"]
    assert run(13) == []  # once each
    assert run(2.5) == ["Your Tesserari pilot ends in 3 days"]
    assert run(1) == []
    assert run(-0.1) == ["Your Tesserari pilot has ended: subscribe to keep using it"]
    assert run(-5) == []  # nothing more after the end

    # Extending starts the reminders again.
    _set(slug, pilot_ends_at=ends + timedelta(days=30), pilot_reminder_days=None)
    outbox.clear()
    service.send_reminders(ends + timedelta(days=28))
    [mail] = [m for m in outbox if m.to == f"ada@{slug}.example"]
    assert "ends in 2 days" in mail.subject and "/admin/billing" in mail.body


@pytest.fixture
def checkout(monkeypatch):
    sessions: list[dict] = []

    def create(**kwargs):
        sessions.append(kwargs)
        return {"id": f"cs_test_{len(sessions)}", "url": f"https://checkout.test/{len(sessions)}"}

    monkeypatch.setattr("stripe.checkout.Session.create", create)
    return sessions


def test_subscribing_after_the_pilot(pilot, checkout, fake_stripe):
    slug = pilot.tenant.slug
    # Billed: Max and Tess work requests (each admins a team). Not billed: Ray only makes them.
    pilot.add_user(f"max@{slug}.example", "Max")
    pilot.add_user(f"tess@{slug}.example", "Tess")
    pilot.add_user(f"ray@{slug}.example", "Ray")
    pilot.make_team("Operations", "OPS", f"max@{slug}.example")
    pilot.make_team("Finance", "FIN", f"tess@{slug}.example")
    pilot_command(["end", slug])

    resp = pilot.post("/api/admin/billing/subscribe")
    assert resp.json() == {"url": "https://checkout.test/1"}
    [args] = checkout
    assert args["line_items"] == [{"price": "price_test_per_user", "quantity": 2}]
    assert args["metadata"] == {"tenant_id": str(pilot.tenant.id), "slug": slug}
    assert args["subscription_data"]["metadata"] == {"slug": slug}
    assert args["customer_email"] == f"ada@{slug}.example"
    assert args["managed_payments"] == {"enabled": False}
    assert args["success_url"].endswith("/admin/billing?subscribed=1")
    # A second click in the same hour asks Stripe for the same page.
    pilot.post("/api/admin/billing/subscribe")
    assert checkout[0]["idempotency_key"] == checkout[1]["idempotency_key"]

    # Paid: the company becomes an ordinary subscriber and can work again.
    fake_stripe.add_subscription("sub_pilot_paid", quantity=1)
    from fastapi.testclient import TestClient

    paid = _event("checkout.session.completed", {
        "id": "cs_test_1", "customer": "cus_pilot", "subscription": "sub_pilot_paid",
        "metadata": {"tenant_id": str(pilot.tenant.id), "slug": slug}})
    assert _post_event(TestClient(app), paid).status_code == 200
    tenant = _tenant(slug)
    assert (tenant.subscription_status, tenant.stripe_subscription_id,
            tenant.stripe_customer_id) == ("active", "sub_pilot_paid", "cus_pilot")
    assert pilot.get("/api/admin/access-requests").status_code == 200
    # Seats were set from the people it has now.
    assert fake_stripe.subscriptions["sub_pilot_paid"]["items"]["data"][0]["quantity"] == 2
    # Redelivered: nothing changes; and it can't subscribe twice.
    assert _post_event(TestClient(app), paid).status_code == 200
    assert pilot.post("/api/admin/billing/subscribe").status_code == 409


def test_api_keys_are_in_the_subscription_when_it_starts(pilot, checkout):
    space = pilot.make_team("Operations", "OPS", pilot.admin_email)
    req = pilot.post(f"/api/teams/{space}/api-access-requests", json={"name": "Import"}).json()
    # Approving during the pilot costs nothing and calls no Stripe.
    assert pilot.post(f"/api/admin/api-access-requests/{req['id']}/approve").status_code == 200
    pilot.post("/api/admin/billing/subscribe")
    assert checkout[0]["line_items"] == [{"price": "price_test_per_user", "quantity": 1},
                                         {"price": "price_test_api_key", "quantity": 1}]


def test_only_company_admins_subscribe(pilot, checkout):
    slug = pilot.tenant.slug
    pilot.add_user(f"max@{slug}.example", "Max")
    assert pilot.as_user(f"max@{slug}.example").post(
        "/api/admin/billing/subscribe").status_code == 403
    assert checkout == []


def test_list_says_when_there_are_no_pilots(monkeypatch, capsys):
    monkeypatch.setattr("app.pilot.service.pilots", lambda: [])

    assert pilot_command(["list"]) == 0
    assert capsys.readouterr().out == "No pilot companies yet.\n"


# --- deleting a company -------------------------------------------------------------------

def _schema_exists(schema: str) -> bool:
    with PublicSession() as s:
        return s.execute(text("select 1 from information_schema.schemata where schema_name = :n"),
                         {"n": schema}).first() is not None


def test_staff_delete_a_company_removes_everything_and_frees_its_domain(pilot, capsys):
    tenant = _tenant(pilot.tenant.slug)
    domain = f"{tenant.slug}.example"
    pdf = ("notes.pdf", b"%PDF-1.4 notes", "application/pdf")
    upload = pilot.post("/api/attachments", files=[("files", pdf)])
    assert upload.status_code == 201, upload.text
    with tenant_session(tenant.schema_name) as s:
        keys = list(s.scalars(select(Attachment.storage_key)))
    assert len(keys) == 1
    file_path = Path(get_settings().local_storage_dir) / keys[0]
    assert file_path.exists()

    assert pilot_command(["delete", tenant.slug, "--confirm", tenant.slug]) == 0
    assert "Deleted Northwind" in capsys.readouterr().out

    with PublicSession() as s:
        assert s.get(Tenant, tenant.id) is None
        assert s.get(TenantDomain, domain) is None
        check_email_can_sign_up(s, f"someone@{domain}")  # the domain can sign up again
    assert not _schema_exists(tenant.schema_name)
    assert not file_path.exists()
    # The company's address answers 404, even with a session that was signed in.
    assert pilot.get("/api/auth/me").status_code == 404


def test_delete_needs_the_address_typed_again(pilot, capsys):
    slug = pilot.tenant.slug
    assert pilot_command(["delete", slug, "--confirm", "someone-else"]) == 1
    assert "--confirm must repeat the company's address" in capsys.readouterr().err
    assert _tenant(slug).status.value == "active"


def test_delete_refuses_a_company_stripe_still_bills(pilot, capsys):
    slug = pilot.tenant.slug
    _set(slug, subscription_status="active", stripe_subscription_id="sub_live_123")
    assert pilot_command(["delete", slug, "--confirm", slug]) == 1
    assert "Cancel it in Stripe first" in capsys.readouterr().err
    assert _schema_exists(_tenant(slug).schema_name)


def test_delete_after_stripe_canceled_is_allowed(pilot):
    slug = pilot.tenant.slug
    _set(slug, subscription_status="canceled", stripe_subscription_id="sub_live_123")
    assert pilot_command(["delete", slug, "--confirm", slug]) == 0


def test_delete_an_unknown_company(capsys):
    assert pilot_command(["delete", "no-such-co", "--confirm", "no-such-co"]) == 1
    assert "There's no company at no-such-co" in capsys.readouterr().err
