"""The life of an API key.

1. A team admin requests access for their team, naming the key ("Nightly import").
2. A company admin approves: the key exists from then on and is billed monthly. Or rejects.
3. A team admin of that team creates the secret and sees it once; Tesserari keeps a hash.
   Rotating replaces the secret (the old one stops at once) without changing billing.
4. A team admin or a company admin revokes the key: it stops at once and billing ends.

Only an actual admin of the key's team handles its secret. A secret lets its holder act as
any member of the team, so a company admin holding one could read tickets they otherwise
can't open.
"""

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.sessions import hash_token
from app.tenant.audit import audit
from app.tenant.models import ApiAccessRequest, ApiKey, RequestStatus, TeamSpace, User

SECRET_PREFIX = "tsk_"  # noqa: S105 (a label every key starts with, not a secret)
SHOWN_CHARS = 8  # "tsk_AbCd": enough to tell a team's keys apart


class ApiAccessError(ValueError):
    pass


class ApiAccessNotFound(LookupError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 100:
        raise ApiAccessError("Give the key a name (up to 100 characters), such as Nightly import.")
    return name


def request_access(db: Session, space: TeamSpace, user: User, name: str,
                   reason: str = "") -> ApiAccessRequest:
    req = ApiAccessRequest(team_space_id=space.id, requested_by=user.id,
                           name=_clean_name(name), reason=reason.strip()[:1000])
    db.add(req)
    db.flush()
    audit(db, user.id, "api_access.requested", request_id=str(req.id), team=space.acronym,
          name=req.name)
    return req


def _pending(db: Session, request_id: uuid.UUID) -> ApiAccessRequest:
    req = db.get(ApiAccessRequest, request_id)
    if req is None:
        raise ApiAccessNotFound("There's no such API access request.")
    if req.status != RequestStatus.PENDING:
        raise ApiAccessError(f"This request was already {req.status.value}.")
    return req


def approve(db: Session, request_id: uuid.UUID, admin: User) -> ApiKey:
    req = _pending(db, request_id)
    req.status, req.decided_at, req.decided_by = RequestStatus.APPROVED, _now(), admin.id
    key = ApiKey(team_space_id=req.team_space_id, request_id=req.id, name=req.name)
    db.add(key)
    db.flush()
    audit(db, admin.id, "api_access.approved", request_id=str(req.id), key_id=str(key.id),
          name=key.name)
    return key


def reject(db: Session, request_id: uuid.UUID, admin: User) -> None:
    req = _pending(db, request_id)
    req.status, req.decided_at, req.decided_by = RequestStatus.REJECTED, _now(), admin.id
    audit(db, admin.id, "api_access.rejected", request_id=str(req.id), name=req.name)


def live_key(db: Session, key_id: uuid.UUID, space_id: uuid.UUID | None = None) -> ApiKey:
    key = db.get(ApiKey, key_id)
    if key is None or (space_id is not None and key.team_space_id != space_id):
        raise ApiAccessNotFound("There's no such API key.")
    if key.revoked_at is not None:
        raise ApiAccessError("This key was revoked.")
    return key


def create_secret(db: Session, key: ApiKey, user: User) -> str:
    """Make a new secret for the key and return it: the only time it's ever shown. Any
    earlier secret stops working."""
    secret = SECRET_PREFIX + secrets.token_urlsafe(32)
    rotated = key.secret_hash is not None
    key.secret_hash = hash_token(secret)
    key.prefix = secret[:SHOWN_CHARS]
    key.revealed_at, key.revealed_by = _now(), user.id
    audit(db, user.id, "api_key.rotated" if rotated else "api_key.secret_created",
          key_id=str(key.id), name=key.name, prefix=key.prefix)
    return secret


def revoke(db: Session, key: ApiKey, user: User) -> None:
    key.revoked_at, key.revoked_by = _now(), user.id
    audit(db, user.id, "api_key.revoked", key_id=str(key.id), name=key.name, prefix=key.prefix)


def key_for_secret(db: Session, secret: str) -> ApiKey | None:
    """The live key a secret belongs to, if any."""
    if not secret.startswith(SECRET_PREFIX):
        return None
    key = db.scalars(select(ApiKey).where(ApiKey.secret_hash == hash_token(secret))).first()
    return key if key is not None and key.revoked_at is None else None


def billable_key_count(db: Session) -> int:
    """Keys that aren't revoked: what the company pays for each month."""
    return db.scalar(select(func.count()).select_from(ApiKey)
                     .where(ApiKey.revoked_at.is_(None))) or 0
