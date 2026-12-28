"""Milestone 7 launch gaps: virus scanning before download, oversized requests refused
before they're read, and worker health in the logs CloudWatch alarms watch."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import storage as storage_module
from app.core.body_limit import BodyLimitMiddleware
from app.tenant.models import Attachment, AuditLog
from app.worker import check_scans, heartbeat, run_job

EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def _upload(client, name: str, data: bytes) -> str:
    resp = client.post("/api/attachments", files=[("files", (name, data, "application/pdf"))])
    assert resp.status_code == 201, resp.text
    [row] = resp.json()
    assert row["scan_status"] == "pending"
    return row["id"]


def _status(org, file_id: str) -> str:
    with org.c.db() as db:
        return db.get_one(Attachment, file_id).scan_status


# ---------- virus scanning ----------


def test_nobody_downloads_a_file_until_it_is_scanned_clean(org):
    rita = org.as_("rita")
    file_id = _upload(rita, "approval.pdf", b"%PDF-1.7 fine")
    ticket = org.file("rita", answers={"system": "VPN", "approval": [file_id]})
    assert ticket["attachments"][0]["scan_status"] == "pending"

    waiting = rita.get(f"/api/attachments/{file_id}")
    assert waiting.status_code == 409 and "still being checked" in waiting.json()["detail"]

    first = datetime.now(UTC)
    check_scans(first)
    assert _status(org, file_id) == "clean"
    assert org.as_("max").get(f"/api/attachments/{file_id}").content == b"%PDF-1.7 fine"
    check_scans(first + timedelta(minutes=1))  # decided once: not looked at again
    with org.c.db() as db:
        assert db.get_one(Attachment, file_id).scanned_at == first


def test_an_infected_file_is_removed_and_its_uploader_told(org, outbox):
    rita = org.as_("rita")
    file_id = _upload(rita, "invoice.pdf", EICAR)
    ticket = org.file("rita", answers={"system": "VPN", "approval": [file_id]})
    with org.c.db() as db:
        key = db.get_one(Attachment, file_id).storage_key
    outbox.clear()

    check_scans(datetime.now(UTC))
    told = [m for m in outbox if m.to == "rita@acme.example"]  # before Max signs in below

    assert _status(org, file_id) == "infected"
    blocked = org.as_("max").get(f"/api/attachments/{file_id}")
    assert blocked.status_code == 410 and "failed a virus scan" in blocked.json()["detail"]
    page = org.as_("max").get(f"/api/tickets/{ticket['code']}").json()
    assert page["attachments"][0]["scan_status"] == "infected"
    with pytest.raises(FileNotFoundError):  # the bytes are gone
        list(storage_module.get_storage().open(key))
    [mail] = told
    assert mail.subject == "Your file invoice.pdf was removed"
    assert "failed a virus scan" in mail.body
    with org.c.db() as db:
        [entry] = db.scalars(select(AuditLog).where(AuditLog.action == "attachment.blocked"))
        assert entry.details["result"] == "infected"


def test_scans_never_cross_companies(org, company_client):
    file_id = _upload(org.as_("rita"), "a.pdf", b"fine")
    bravo = company_client("Bravo")
    bravo.login_with_code(bravo.admin_email)
    assert bravo.get(f"/api/attachments/{file_id}").status_code == 404
    check_scans(datetime.now(UTC))
    assert bravo.get(f"/api/attachments/{file_id}").status_code == 404


class FakeS3:
    def __init__(self, tags: dict[str, list]):
        self.tags = tags

    def get_object_tagging(self, Bucket: str, Key: str):  # noqa: N803 (boto3's names)
        return {"TagSet": self.tags.get(Key, [])}


@pytest.mark.parametrize(("tag", "result"), [
    (None, None),  # not scanned yet
    ("NO_THREATS_FOUND", "clean"),
    ("THREATS_FOUND", "infected"),
    ("UNSUPPORTED", "unscannable"),
    ("ACCESS_DENIED", "unscannable"),
    ("SOMETHING_NEW", "unscannable"),  # unknown answers are treated as not safe
])
def test_guardduty_results_on_s3(tag, result):
    tags = {"t_abc/1": [{"Key": "GuardDutyMalwareScanResult", "Value": tag}]} if tag else {}
    s3 = storage_module.S3Storage("bucket", "ca-central-1", "alias/k", client=FakeS3(tags))
    assert s3.scan_result("t_abc/1") == result


# ---------- request size ----------


def test_an_oversized_upload_is_refused_before_it_is_read(org):
    resp = org.as_("rita").post(
        "/api/attachments", files=[("files", ("huge.bin", b"0" * (27 * 1024 * 1024), "x/y"))])
    assert resp.status_code == 413
    assert resp.json()["detail"] == "This request is larger than 26 MB."
    with org.c.db() as db:
        assert db.scalars(select(Attachment)).first() is None


def test_other_requests_are_capped_at_2_mb(org):
    resp = org.as_("rita").post("/api/tickets", json={
        "ticket_type_id": org.access_type, "title": "x", "answers": {"note": "y" * 3_000_000}})
    assert resp.status_code == 413
    assert org.file()["code"]  # normal requests are unaffected


def _drive(chunks: list[bytes], headers: list[tuple[bytes, bytes]], path="/api/tickets"):
    """Run the middleware around an app that reads the whole body, then answers 200."""
    sent: list[dict] = []
    read: list[int] = []

    async def app(scope, receive, send):
        total = 0
        while True:
            message = await receive()
            total += len(message.get("body", b""))
            read.append(total)
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    queue = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1}
             for i, c in enumerate(chunks)]

    async def receive():
        return queue.pop(0)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "path": path, "headers": headers}
    asyncio.run(BodyLimitMiddleware(app)(scope, receive, send))
    return sent[0]["status"], read


def test_a_body_that_streams_past_the_limit_is_cut_off():
    mb = b"x" * (1024 * 1024)
    status, read = _drive([mb, mb, mb, mb], headers=[])  # no Content-Length at all
    assert status == 413
    assert read == [1024 * 1024, 2 * 1024 * 1024]  # stopped at the chunk that crossed it
    assert _drive([mb], headers=[(b"content-length", str(len(mb)).encode())])[0] == 200
    # A lying Content-Length doesn't help either.
    assert _drive([mb, mb, mb], headers=[(b"content-length", b"10")])[0] == 413
    # Uploads get the larger limit.
    assert _drive([mb] * 5, headers=[], path="/api/attachments")[0] == 200


# ---------- worker health ----------


def test_heartbeat_reports_failed_emails_and_overdue_scans(org, caplog):
    file_id = _upload(org.as_("rita"), "a.pdf", b"fine")
    with org.c.db() as db:
        db.get_one(Attachment, file_id).created_at = datetime.now(UTC) - timedelta(hours=1)
    with caplog.at_level(logging.INFO, logger="tessera.worker"):
        heartbeat(datetime.now(UTC))
    [line] = [r.getMessage() for r in caplog.records if "worker_heartbeat" in r.getMessage()]
    assert line == "worker_heartbeat failed_emails=0 overdue_scans=1"


def test_failures_are_logged_as_worker_error(caplog):
    def broken(_now):
        raise RuntimeError("boom")

    with caplog.at_level(logging.ERROR, logger="tessera.worker"):
        assert run_job(f"broken_{datetime.now(UTC).timestamp()}", timedelta(minutes=1),
                       broken) == 0
    assert any(r.getMessage().startswith("worker_error Job broken_") and r.exc_info
               for r in caplog.records)
