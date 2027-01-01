"""Tesserari's background worker: `python -m app.worker` (add `--once` for a single pass).

Every TESSERA_WORKER_POLL_SECONDS it sends due ticket emails and reads virus-scan results
(files can't be downloaded until then) for every active company. It also runs scheduled
jobs: SLA warnings (every minute), a heartbeat (every 5 minutes), deleting uploads
never attached to a ticket and pilot reminders (hourly), and re-syncing each company's
Stripe seat and API key counts (daily).

Every failure is logged with the word `worker_error`, and the heartbeat as
`worker_heartbeat failed_emails=N overdue_scans=N`: CloudWatch alarms watch both (see
infra/prod/monitoring.tf). A job's row in
public.scheduled_jobs is locked while it runs and records when it last ran, so running a
second worker is harmless:
the same email or job is never handled twice.
"""

import argparse
import logging
import signal
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.billing.stripe_service import sync_api_key_count, sync_seat_count
from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.core.email import send_email
from app.core.storage import CLEAN, INFECTED, get_storage
from app.notifications.deliver import deliver_due
from app.public.models import ScheduledJob, Tenant, TenantStatus
from app.sla.alerts import check_slas
from app.tenant.audit import audit
from app.tenant.models import Attachment, NotificationQueue, User, UserStatus

log = logging.getLogger("tessera.worker")

PENDING_UPLOAD_MAX_AGE = timedelta(hours=24)
SCAN_OVERDUE = timedelta(minutes=30)  # GuardDuty usually answers within seconds


def worker_error(message: str, *args: object) -> None:
    """Log a failure (with its traceback) in the form the CloudWatch alarm matches."""
    log.exception("worker_error " + message, *args)


def active_tenants() -> list[Tenant]:
    with PublicSession() as db:
        return list(db.scalars(
            select(Tenant).where(Tenant.status == TenantStatus.ACTIVE).order_by(Tenant.created_at)
        ).all())


def _each_tenant(what: str, action: Callable[[Tenant], int | None]) -> int:
    """Run `action` for every active company. One company's failure is logged and doesn't
    stop the others."""
    total = 0
    for tenant in active_tenants():
        try:
            total += action(tenant) or 0
        except Exception:
            worker_error("%s failed for %s", what, tenant.slug)
    return total


# ---------- the work ----------


def send_ticket_emails(now: datetime | None = None) -> int:
    def one(tenant: Tenant) -> int:
        with tenant_session(tenant.schema_name) as db:
            return deliver_due(db, tenant.slug, now=now)

    return _each_tenant("Sending ticket emails", one)


def cleanup_uploads(now: datetime) -> int:
    """Delete files uploaded more than a day ago that never became part of a ticket."""
    cutoff = now - PENDING_UPLOAD_MAX_AGE
    storage = get_storage()

    def one(tenant: Tenant) -> int:
        with tenant_session(tenant.schema_name) as db:
            stale = list(db.scalars(
                select(Attachment)
                .where(Attachment.ticket_id.is_(None), Attachment.created_at < cutoff)
                .with_for_update(skip_locked=True)  # a ticket being filed may be claiming one
            ).all())
            keys = [a.storage_key for a in stale]
            for attachment in stale:
                db.delete(attachment)
            db.commit()
        # Rows first, then bytes: a failure here leaves unreachable bytes, never a row
        # pointing at a missing file.
        for key in keys:
            storage.delete(key)
        return len(keys)

    return _each_tenant("Cleaning up uploads", one)


def check_scans(now: datetime) -> int:
    """Read the virus-scan result of every file still pending. Clean files become
    downloadable; infected or unscannable ones lose their bytes and their uploader is told.
    Returns the files decided."""
    storage = get_storage()

    def one(tenant: Tenant) -> int:
        decided, blocked = 0, []
        with tenant_session(tenant.schema_name) as db:
            pending = list(db.scalars(select(Attachment).where(
                Attachment.scan_status == "pending").with_for_update(skip_locked=True)))
            for attachment in pending:
                result = storage.scan_result(attachment.storage_key)
                if result is None:
                    continue
                attachment.scan_status, attachment.scanned_at = result, now
                decided += 1
                if result != CLEAN:
                    blocked.append((attachment.uploaded_by, attachment.filename, result,
                                    attachment.storage_key))
                    audit(db, None, "attachment.blocked", attachment=str(attachment.id),
                          filename=attachment.filename, result=result)
            db.commit()
            uploaders = {u.id: u for u in db.scalars(
                select(User).where(User.id.in_({b[0] for b in blocked})))} if blocked else {}
        # Rows first, then bytes (as in cleanup_uploads).
        for uploader_id, filename, result, key in blocked:
            storage.delete(key)
            user = uploaders.get(uploader_id)
            if user is not None and user.status == UserStatus.ACTIVE:
                why = ("it failed a virus scan" if result == INFECTED
                       else "it couldn't be checked for viruses (for example, it's a "
                            "password-protected archive)")
                try:
                    send_email(user.email, f"Your file {filename} was removed",
                               f"Hi {user.display_name or user.email},\n\n"
                               f"Tesserari removed {filename}, which you uploaded, because {why}. "
                               f"Nobody can download it. If you need to share it, upload a "
                               f"clean copy.\n\n— Tesserari\n")
                except Exception:
                    worker_error("Couldn't tell the uploader about a blocked file in %s",
                                 tenant.slug)
        return decided

    return _each_tenant("Checking virus scans", one)


def heartbeat(now: datetime) -> int:
    """Log the worker's vital signs; an alarm fires if this line stops appearing, if emails
    have failed for good, or if scans are overdue."""
    failed = overdue = 0
    for tenant in active_tenants():
        with tenant_session(tenant.schema_name) as db:
            failed += db.scalar(select(func.count()).select_from(NotificationQueue).where(
                NotificationQueue.failed_at >= now - timedelta(days=1))) or 0
            overdue += db.scalar(select(func.count()).select_from(Attachment).where(
                Attachment.scan_status == "pending",
                Attachment.created_at < now - SCAN_OVERDUE)) or 0
    log.info("worker_heartbeat failed_emails=%d overdue_scans=%d", failed, overdue)
    return failed + overdue


def reconcile_seats(now: datetime) -> int:
    """Set every company's Stripe seat count from its active users, and its API key count
    from its keys that aren't revoked. Both are also
    synced on each user change; this repairs any drift from a missed sync."""

    def one(tenant: Tenant) -> int:
        synced = sync_seat_count(tenant) is not None
        sync_api_key_count(tenant)
        return 1 if synced else 0

    return _each_tenant("Seat reconciliation", one)


def sla_alerts(now: datetime) -> int:
    """Warn owning teams about tickets that are at risk of breaching or have breached."""

    def one(tenant: Tenant) -> int:
        with tenant_session(tenant.schema_name) as db:
            recorded = check_slas(db)
            db.commit()
            return recorded

    return _each_tenant("SLA warnings", one)


def pilot_reminders(now: datetime) -> int:
    """Tell pilot companies' admins their pilot ends in 14 days, in 3 days, and that it
    has ended."""
    from app.pilot.service import send_reminders

    return send_reminders(now)


JOBS: tuple[tuple[str, timedelta, Callable[[datetime], int]], ...] = (
    ("sla_alerts", timedelta(minutes=1), sla_alerts),
    ("heartbeat", timedelta(minutes=5), heartbeat),
    ("cleanup_uploads", timedelta(hours=1), cleanup_uploads),
    ("reconcile_seats", timedelta(days=1), reconcile_seats),
    ("pilot_reminders", timedelta(hours=1), pilot_reminders),
)


def run_job(name: str, every: timedelta, job: Callable[[datetime], int],
            now: datetime | None = None) -> int | None:
    """Run `job` if it's due and no other worker is running it. Returns its result, or None
    when it was skipped."""
    now = now or datetime.now(UTC)
    with PublicSession() as db:
        db.execute(insert(ScheduledJob).values(name=name).on_conflict_do_nothing())
        db.commit()
        row = db.scalars(
            select(ScheduledJob).where(ScheduledJob.name == name).with_for_update(skip_locked=True)
        ).first()
        if row is None or (row.last_run_at is not None and row.last_run_at > now - every):
            db.rollback()
            return None
        try:
            result = job(now)
            row.last_result = f"ok: {result}"
        except Exception as exc:
            worker_error("Job %s failed", name)
            result, row.last_result = 0, f"failed: {type(exc).__name__}: {exc}"[:500]
        row.last_run_at = now
        db.commit()  # releases the lock
        return result


def run_once(now: datetime | None = None) -> dict[str, int | None]:
    results: dict[str, int | None] = {"ticket_emails": send_ticket_emails(now),
                                      "scans": check_scans(now or datetime.now(UTC))}
    for name, every, job in JOBS:
        results[name] = run_job(name, every, job, now)
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.worker", description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one pass and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if args.once:
        log.info("Pass: %s", run_once())
        return

    stopping = False

    def stop(*_: object) -> None:
        nonlocal stopping
        stopping = True
        log.info("Stopping after this pass")

    signal.signal(signal.SIGTERM, stop)  # ECS stops tasks with SIGTERM
    signal.signal(signal.SIGINT, stop)
    poll = get_settings().worker_poll_seconds
    log.info("Worker started; checking every %s s", poll)
    while not stopping:
        try:
            results = run_once()
            if any(results.values()):
                log.info("Pass: %s", results)
        except Exception:
            worker_error("Worker pass failed; trying again next pass")
        for _ in range(poll * 10):  # wake up promptly on SIGTERM
            if stopping:
                break
            time.sleep(0.1)


if __name__ == "__main__":
    main()
