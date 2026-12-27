"""Milestone 4: ticket emails. Queued with the change, batched per person and ticket, sent by
the worker; a mail failure never touches the ticket."""

import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.db import tenant_session
from app.notifications import deliver as deliver_module
from app.notifications.deliver import MAX_ATTEMPTS, deliver_due
from app.tenant.models import NotificationQueue, Ticket, TicketEvent, User, UserStatus
from app.tickets.service import record


def _assign(client, code, who, comment=""):
    resp = client.post(f"/api/tickets/{code}/assign", json={"assignee_id": who, "comment": comment})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _status(client, code, status, comment=""):
    resp = client.post(f"/api/tickets/{code}/status", json={"status": status, "comment": comment})
    assert resp.status_code == 200, resp.text


def _comment(client, code, body):
    resp = client.post(f"/api/tickets/{code}/comments", json={"body": body})
    assert resp.status_code == 200, resp.text


def _deliver(org, after_seconds: int = 200) -> int:
    """Run one delivery pass as if `after_seconds` had passed since the changes."""
    tenant = org.c.tenant
    with tenant_session(tenant.schema_name) as db:
        later = datetime.now(UTC) + timedelta(seconds=after_seconds)
        return deliver_due(db, tenant.slug, now=later)


def _queued(org) -> list[tuple[str, str]]:
    """(recipient key, event kind) for every queued row, in order."""
    emails = {f"{k}@acme.example": k for k in org.ids}
    with org.c.db() as db:
        rows = db.execute(
            select(User.email, TicketEvent.kind)
            .join(NotificationQueue, NotificationQueue.user_id == User.id)
            .join(TicketEvent, TicketEvent.id == NotificationQueue.ticket_event_id)
            .order_by(NotificationQueue.id)
        ).all()
    return [(emails[e], k) for e, k in rows]


def _ticket_emails(outbox, key=None):
    mails = [m for m in outbox if m.subject.startswith("[OPS-")]
    return [m for m in mails if key is None or m.to == f"{key}@acme.example"]


def test_a_comment_then_completion_reach_the_requester_in_one_email(org, outbox):
    code = org.file()["code"]
    assert _queued(org) == []  # filing sends no email
    max_ = org.as_("max")
    _assign(max_, code, org.ids["max"])
    _comment(max_, code, "Which VPN group?\nThe Finance one?")
    _status(max_, code, "Completed", "Access granted.")

    assert _deliver(org, after_seconds=0) == 0  # still inside the batch window
    assert _ticket_emails(outbox) == []
    assert _deliver(org) == 2  # Rita (requester) and Max (assignee): one email each
    assert _deliver(org) == 0  # nothing sent twice

    [rita] = _ticket_emails(outbox, "rita")
    assert rita.subject == (f"[{code}] VPN for new starter: Max took it, Max commented and "
                            "Max changed the status to Completed")
    assert "Hi Rita," in rita.body
    assert "    > Which VPN group?\n    > The Finance one?" in rita.body
    assert "    > Access granted." in rita.body
    assert "Max changed the status to Completed (was Open)." in rita.body
    assert "Status: Completed · Assignee: Max" in rita.body
    assert f"/tickets/{code}" in rita.body and "/settings/notifications" in rita.body

    [max_mail] = _ticket_emails(outbox, "max")  # the assignee hears about it too
    assert "You took it" in max_mail.subject
    assert "Assignee: you" in max_mail.body


def test_preferences_decide_who_is_queued(org):
    code = org.file()["code"]
    org.as_("rita").put("/api/me/notifications", json={"comment_added": False})
    max_ = org.as_("max")
    _assign(max_, code, org.ids["max"])
    _comment(max_, code, "On it.")

    assert _queued(org) == [("rita", "assigned"), ("max", "assigned"), ("max", "commented")]


def test_the_requester_and_current_assignee_only_and_once_each(org):
    code = org.file()["code"]
    tess = org.as_("tess")
    _assign(tess, code, org.ids["tess"])
    _assign(tess, code, org.ids["max"], comment="Max, can you take this?")
    # Tess handed it on, so she isn't the assignee any more: Max gets the note with it.
    queued = _queued(org)
    assert ("max", "commented") in queued and ("max", "assigned") in queued
    assert ("tess", "commented") not in queued
    # Asked for more information, Rita is requester and assignee: one row per change.
    _assign(org.as_("max"), code, org.ids["rita"])
    assert _queued(org)[-1:] == [("rita", "assigned")]

    # People who have left get nothing.
    with org.c.db() as db:
        db.get(User, org.ids["rita"]).status = UserStatus.DEACTIVATED
    before = len(_queued(org))
    with org.c.db() as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        record(db, ticket, None, "status_changed", previous="Open", to="In Progress")
    assert len(_queued(org)) == before


def test_links_queue_nothing(org):
    first = org.file()["code"]
    org.file(links=[first])
    assert _queued(org) == []


def test_a_rolled_back_change_queues_nothing(org):
    code = org.file()["code"]
    with tenant_session(org.c.tenant.schema_name) as db:
        ticket = db.scalars(select(Ticket).where(Ticket.code == code)).one()
        record(db, ticket, None, "status_changed", previous="Open", to="In Progress")
        db.rollback()
        db.get(User, org.ids["nina"]).display_name = "Nina N."  # an unrelated change
        db.commit()
    assert _queued(org) == []


def test_a_failing_mail_server_retries_then_gives_up_and_the_ticket_is_untouched(
    org, outbox, monkeypatch
):
    code = org.file()["code"]
    _assign(org.as_("max"), code, org.ids["max"])

    def down(*_a, **_k):
        raise ConnectionRefusedError("mail server is down")

    monkeypatch.setattr(deliver_module, "send_email", down)
    assert _deliver(org) == 0
    with org.c.db() as db:
        rows = db.scalars(select(NotificationQueue)).all()
        assert {r.attempts for r in rows} == {1}
        assert all(r.next_attempt_at is not None and r.failed_at is None for r in rows)
        assert rows[0].last_error == "ConnectionRefusedError: mail server is down"
    assert _deliver(org, after_seconds=230) == 0  # retry delay (1 minute) still running
    with org.c.db() as db:
        assert {r.attempts for r in db.scalars(select(NotificationQueue))} == {1}

    hours = 0
    for _ in range(MAX_ATTEMPTS - 1):
        hours += 5
        _deliver(org, after_seconds=hours * 3600)
    with org.c.db() as db:
        rows = db.scalars(select(NotificationQueue)).all()
        assert {r.attempts for r in rows} == {MAX_ATTEMPTS}
        assert all(r.failed_at is not None for r in rows)

    monkeypatch.undo()
    assert _deliver(org, after_seconds=hours * 3600 + 3600) == 0  # given up: never sent
    assert _ticket_emails(outbox) == []
    ticket = org.as_("max").get(f"/api/tickets/{code}").json()
    assert ticket["assignee"]["email"] == "max@acme.example"


def test_two_workers_never_send_the_same_email(org, outbox):
    for title in ("One", "Two", "Three"):
        code = org.file(title=title)["code"]
        _assign(org.as_("max"), code, org.ids["max"])
    expected = 6  # 3 tickets x (Rita, Max)

    barrier = threading.Barrier(2)
    results: list[int] = []

    def worker():
        barrier.wait()
        results.append(_deliver(org))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(results) == expected
    assert len(_ticket_emails(outbox)) == expected
