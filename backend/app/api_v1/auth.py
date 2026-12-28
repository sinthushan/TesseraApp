"""Who is calling the automation API, and whether they may.

Every call sends the key (`Authorization: Bearer tsk_…`) and names the team member it acts
as (`Tessera-Act-As: max@acme.example`). From then on the call has exactly that member's
permissions, so every rule of the user interface applies unchanged.

Checked in this order: the company (from the subdomain, as for the UI) and its
subscription, the key, the fair-use limit, then the member. Cookies are never read here,
and the UI's routes never read bearer tokens, so neither can stand in for the other (and
the API needs no CSRF token: a browser never sends the bearer header on its own).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api_access.service import key_for_secret
from app.auth.sessions import require_usable_subscription
from app.core.config import get_settings
from app.core.db import PublicSession
from app.public.models import ApiRateWindow, Tenant
from app.tenant.context import get_tenant_db
from app.tenant.models import ApiKey, TeamMembership, TeamSpace, User, UserStatus

ACT_AS_HEADER = "tessera-act-as"
LAST_USED_EVERY = timedelta(minutes=1)


@dataclass
class ApiCaller:
    key: ApiKey
    team: TeamSpace
    user: User  # the member the call acts as
    tenant: Tenant


def _now() -> datetime:
    return datetime.now(UTC)


def check_rate(tenant: Tenant, now: datetime | None = None) -> None:
    """Count this call against the company's calls this minute (shared by every app
    server, so it's kept in the database). Over the limit: 429 with Retry-After."""
    now = now or _now()
    window = now.replace(second=0, microsecond=0)
    limit = get_settings().api_calls_per_minute
    with PublicSession.begin() as db:
        count = db.execute(
            insert(ApiRateWindow)
            .values(tenant_id=tenant.id, window_start=window, count=1)
            .on_conflict_do_update(index_elements=["tenant_id", "window_start"],
                                   set_={"count": ApiRateWindow.count + 1})
            .returning(ApiRateWindow.count)
        ).scalar_one()
        db.execute(delete(ApiRateWindow).where(
            ApiRateWindow.tenant_id == tenant.id,
            ApiRateWindow.window_start < window - timedelta(minutes=5)))
    if count > limit:
        retry = max(1, int((window + timedelta(minutes=1) - now).total_seconds()))
        raise HTTPException(
            status_code=429, headers={"Retry-After": str(retry)},
            detail=f"Your company is over its limit of {limit} API calls a minute. "
                   f"Try again in {retry} seconds.")


def require_api_member(
    request: Request,
    tenant: Tenant = Depends(require_usable_subscription),  # noqa: B008  (company + subscription)
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> ApiCaller:
    scheme, _, secret = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secret.strip():
        raise HTTPException(status_code=401, headers={"WWW-Authenticate": "Bearer"},
                            detail="Send your team's API key as Authorization: Bearer tsk_…")
    key = key_for_secret(db, secret.strip())
    if key is None:
        raise HTTPException(status_code=401, headers={"WWW-Authenticate": "Bearer"},
                            detail="This API key isn't valid. It may have been rotated or revoked.")
    check_rate(tenant)

    team = db.get_one(TeamSpace, key.team_space_id)
    email = request.headers.get(ACT_AS_HEADER, "").strip().lower()
    if not email:
        raise HTTPException(status_code=403, detail=(
            "Name the team member this call acts as in a Tessera-Act-As header "
            f"(the email of someone in {team.name})."))
    user = db.scalars(select(User).where(User.email == email)).first()
    member = user is not None and db.get(TeamMembership, (team.id, user.id)) is not None
    if not member or user is None or user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=403, detail=(
            f"{email} isn't an active member of {team.name}. This key can only act as "
            f"{team.name}'s members."))

    now = _now()
    if key.last_used_at is None or now - key.last_used_at >= LAST_USED_EVERY:
        key.last_used_at = now
        db.commit()
    # Recorded on every history event and audit entry made during this call.
    db.info["api_key"] = {"id": str(key.id), "name": key.name}
    return ApiCaller(key=key, team=team, user=user, tenant=tenant)
