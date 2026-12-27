"""Milestone 4: the background worker. Ticket emails for every company (each kept to its own
people), pending-upload cleanup, seat reconciliation, and jobs that run once however many
workers are running."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.db import PublicSession
from app.core.storage import get_storage
from app.public.models import ScheduledJob, Tenant
from app.tenant.models import Attachment
from app.worker import cleanup_uploads, reconcile_seats, run_job, run_once

LATER = timedelta(seconds=200)  # past the 120 s batch window


def _take(client, code, user_id):
    resp = client.post(f"/api/tickets/{code}/assign", json={"assignee_id": user_id})
    assert resp.status_code == 200, resp.text


def _bravo_ticket(company_client) -> tuple:
    """A second company with one ticket of its own, taken by its assignee."""
    bravo = company_client("Bravo")
    domain = bravo.admin_email.split("@")[1]
    ids = {k: bravo.add_user(f"{k}@{domain}", k.title()) for k in ("bob", "bea")}
    space = bravo.make_team("Facilities", "FAC", f"bob@{domain}")
    bob = bravo.as_user(f"bob@{domain}")
    kind = bob.post(f"/api/teams/{space}/ticket-types", json={
        "name": "Repair", "sla_business_hours": 8, "sla_clock_start": "requested",
        "fields": [],
    })
    assert kind.status_code in (200, 201), kind.text
    filed = bravo.as_user(f"bea@{domain}").post("/api/tickets", json={
        "ticket_type_id": kind.json()["id"], "title": "Broken door", "answers": {},
    })
    assert filed.status_code == 201, filed.text
    _take(bob, filed.json()["code"], ids["bob"])
    return bravo, domain


def test_one_pass_sends_every_companys_emails_to_its_own_people(org, company_client, outbox):
    code = org.file()["code"]
    _take(org.as_("max"), code, org.ids["max"])
    bravo, bravo_domain = _bravo_ticket(company_client)

    results = run_once(datetime.now(UTC) + LATER)

    assert results["ticket_emails"] >= 4
    # Other tests' companies may have emails due too; pick each company's by its own link.
    acme = [m for m in outbox if f"//{org.c.tenant.slug}." in m.body]
    fac = [m for m in outbox if f"//{bravo.tenant.slug}." in m.body]
    assert sorted(m.to for m in acme) == ["max@acme.example", "rita@acme.example"]
    assert sorted(m.to for m in fac) == [f"bea@{bravo_domain}", f"bob@{bravo_domain}"]
    assert all(m.subject.startswith("[OPS-") and "Broken door" not in m.body for m in acme)
    assert all(m.subject.startswith("[FAC-") and "VPN" not in m.body for m in fac)


def test_cleanup_removes_only_day_old_uploads_that_never_joined_a_ticket(org):
    rita = org.as_("rita")

    def upload(name: str) -> str:
        resp = rita.post("/api/attachments",
                         files=[("files", (name, b"%PDF-1.7 " + name.encode(), "application/pdf"))])
        assert resp.status_code == 201, resp.text
        return resp.json()[0]["id"]

    old_pending, new_pending, old_used = upload("old.pdf"), upload("new.pdf"), upload("used.pdf")
    org.file(answers={"system": "VPN", "approval": [old_used]})
    day_ago = datetime.now(UTC) - timedelta(hours=25)
    with org.c.db() as db:
        for attachment_id in (old_pending, old_used):
            db.get(Attachment, uuid.UUID(attachment_id)).created_at = day_ago
        keys = {a.id: a.storage_key for a in db.scalars(select(Attachment))}

    assert cleanup_uploads(datetime.now(UTC)) >= 1

    storage = get_storage()
    with org.c.db() as db:
        left = {str(a.id) for a in db.scalars(select(Attachment))}
    assert left == {new_pending, old_used}
    assert b"".join(storage.open(keys[uuid.UUID(new_pending)])).endswith(b"new.pdf")
    assert b"".join(storage.open(keys[uuid.UUID(old_used)])).endswith(b"used.pdf")
    try:
        b"".join(storage.open(keys[uuid.UUID(old_pending)]))
        raise AssertionError("the stale upload's bytes should be gone")
    except FileNotFoundError:
        pass


def test_seat_reconciliation_repairs_drift_and_one_failure_does_not_stop_the_rest(
    org, company_client, fake_stripe
):
    bravo = company_client("Bravo")
    fake_stripe.add_subscription("sub_acme", quantity=1)  # drifted: Acme has 6 active users
    fake_stripe.subscriptions["sub_bravo"] = {  # no seat item: sync raises LookupError
        "id": "sub_bravo", "status": "active",
        "items": {"data": [{"id": "si_other", "quantity": 1, "price": {"id": "price_other"}}]},
    }
    with PublicSession() as db:
        db.get_one(Tenant, bravo.tenant.id).stripe_subscription_id = "sub_bravo"
        db.get_one(Tenant, org.c.tenant.id).stripe_subscription_id = "sub_acme"
        db.commit()

    assert reconcile_seats(datetime.now(UTC)) >= 1

    assert {"item": "si_sub_acme", "quantity": 6, "proration_behavior": "create_prorations",
            "api_key": "sk_test_fake"} in fake_stripe.modified
    assert not any(m["item"] == "si_other" for m in fake_stripe.modified)


def test_a_job_runs_only_when_due(org):
    name = f"test-{uuid.uuid4().hex[:8]}"
    runs: list[datetime] = []
    now = datetime.now(UTC)

    def job(at: datetime) -> int:
        runs.append(at)
        return 1

    assert run_job(name, timedelta(hours=1), job, now) == 1
    assert run_job(name, timedelta(hours=1), job, now + timedelta(minutes=30)) is None
    assert run_job(name, timedelta(hours=1), job, now + timedelta(minutes=61)) == 1
    assert len(runs) == 2
    with PublicSession() as db:
        assert db.get_one(ScheduledJob, name).last_result == "ok: 1"


def test_a_job_another_worker_is_running_is_skipped(org):
    name = f"test-{uuid.uuid4().hex[:8]}"
    started, release = threading.Event(), threading.Event()
    results: list[int | None] = []

    def slow(_at: datetime) -> int:
        started.set()
        release.wait(10)
        return 1

    first = threading.Thread(target=lambda: results.append(run_job(name, timedelta(hours=1), slow)))
    first.start()
    assert started.wait(10)
    assert run_job(name, timedelta(hours=1), lambda _at: 99) is None  # locked: skipped
    release.set()
    first.join()
    assert results == [1]


def test_a_failing_job_is_recorded_and_the_worker_carries_on(org):
    name = f"test-{uuid.uuid4().hex[:8]}"

    def broken(_at: datetime) -> int:
        raise RuntimeError("boom")

    assert run_job(name, timedelta(hours=1), broken) == 0
    with PublicSession() as db:
        row = db.get_one(ScheduledJob, name)
        assert row.last_result == "failed: RuntimeError: boom"
        assert row.last_run_at is not None
