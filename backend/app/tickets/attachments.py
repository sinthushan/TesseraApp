"""Uploading and downloading ticket files.

Uploading happens before use: the browser sends files here, gets ids back, and puts the ids
in a form answer or a comment. Until a ticket claims it, a file is "pending" and only its
uploader can see or use it. (Pending files nobody claimed are cleaned up by a scheduled job,
which arrives with Milestone 4's scheduler.)

Downloads are always served as attachments with nosniff and a locked-down CSP, so an
uploaded HTML or SVG file can't run as part of the app.
"""

import unicodedata
import uuid
from urllib.parse import quote

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.storage import get_storage
from app.tenant.models import Attachment, Ticket, User
from app.tickets.permissions import access_for
from app.tickets.service import TicketError, TicketNotFound, now

MAX_UPLOAD_MB = 25  # the largest a form field allows (app.teams.forms.FileField)
MAX_UPLOAD = MAX_UPLOAD_MB * 1024 * 1024
MAX_FILES_PER_UPLOAD = 10


def clean_filename(name: str | None) -> str:
    """Keep the last path segment, drop control characters, cap the length."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if unicodedata.category(ch)[0] != "C").strip()
    if base in ("", ".", ".."):
        base = "file"
    if len(base) > 255:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: 250 - len(ext)] + dot + ext) if dot and len(ext) <= 10 else base[:255]
    return base


def _size(upload: UploadFile) -> int:
    upload.file.seek(0, 2)
    size = upload.file.tell()
    upload.file.seek(0)
    return size


def save_uploads(
    db: Session, user: User, schema: str, uploads: list[UploadFile]
) -> list[Attachment]:
    if not uploads:
        raise TicketError("Choose a file to upload.")
    if len(uploads) > MAX_FILES_PER_UPLOAD:
        raise TicketError(f"Upload at most {MAX_FILES_PER_UPLOAD} files at a time.")
    sizes = [_size(u) for u in uploads]
    for upload, size in zip(uploads, sizes, strict=True):
        if size > MAX_UPLOAD:
            raise TicketError(
                f"{clean_filename(upload.filename)} is larger than {MAX_UPLOAD_MB} MB."
            )
    storage = get_storage()
    saved = []
    for upload, size in zip(uploads, sizes, strict=True):
        attachment_id = uuid.uuid4()
        key = f"{schema}/{attachment_id}"
        content_type = (upload.content_type or "application/octet-stream")[:255]
        storage.put(key, upload.file, content_type)
        attachment = Attachment(
            id=attachment_id, uploaded_by=user.id, filename=clean_filename(upload.filename),
            content_type=content_type, size=size, storage_key=key, created_at=now(),
        )
        db.add(attachment)
        saved.append(attachment)
    return saved


def readable(db: Session, user: User, attachment_id: uuid.UUID) -> Attachment:
    """The attachment, if this user may download it: its uploader while pending; anyone who
    can see the ticket once it's attached."""
    attachment = db.get(Attachment, attachment_id)
    if attachment is not None:
        if attachment.ticket_id is None:
            if attachment.uploaded_by == user.id:
                return attachment
        else:
            ticket = db.get_one(Ticket, attachment.ticket_id)
            if access_for(db, ticket, user).can_view:
                return attachment
    raise TicketNotFound("This file doesn't exist, or you can't open it.")


class FileNotReady(TicketError):
    """The file exists but can't be downloaded (yet): status says why."""

    def __init__(self, status: str) -> None:
        self.status = status
        super().__init__(SCAN_MESSAGES[status])


SCAN_MESSAGES = {
    "pending": "This file is still being checked for viruses. Try again in a minute.",
    "infected": "This file failed a virus scan and was removed.",
    "unscannable": "This file couldn't be checked for viruses (for example, a "
                   "password-protected archive), so it was removed.",
}


def downloadable(attachment: Attachment) -> Attachment:
    if attachment.scan_status != "clean":
        raise FileNotReady(attachment.scan_status)
    return attachment


def download_headers(attachment: Attachment) -> dict[str, str]:
    return {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(attachment.filename)}",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "private, no-store",
        "Content-Length": str(attachment.size),
    }
