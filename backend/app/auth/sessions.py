"""Sessions and the FastAPI dependencies that protect company routes.

The cookie carries a random token; the database stores only its SHA-256 hash, so a leaked
sessions table can't be replayed. The cookie has no Domain attribute, so the browser sends it
only to the exact company subdomain that set it.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.public.models import Tenant
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import User, UserRole, UserSession, UserStatus

COOKIE_NAME = "tessera_session"
CSRF_HEADER = "x-csrf-token"
SESSION_TTL = timedelta(hours=12)
INACTIVE_SUBSCRIPTION_STATUSES = frozenset({"canceled", "unpaid", "incomplete_expired"})


def hash_token(token: str) -> str:
    """SHA-256 of a secret token: what Tesserari stores for session cookies and API keys."""
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def start_session(db: Session, response: Response, user: User) -> UserSession:
    token = secrets.token_urlsafe(32)
    row = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        csrf_token=secrets.token_urlsafe(32),
        expires_at=_now() + SESSION_TTL,
    )
    db.add(row)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=get_settings().secure_cookies,
        samesite="lax",
        path="/",
    )
    return row


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    response.delete_cookie(COOKIE_NAME, path="/")


def end_all_sessions_for(db: Session, user_id) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))


class Principal:
    """The signed-in user plus their session (for CSRF checks)."""

    def __init__(self, user: User, session: UserSession) -> None:
        self.user = user
        self.session = session


def get_principal(request: Request, db: Session = Depends(get_tenant_db)) -> Principal:  # noqa: B008
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    row = db.get(UserSession, hash_token(token))
    if row is None or row.expires_at <= _now():
        raise HTTPException(status_code=401, detail="Not signed in")
    user = db.get(User, row.user_id)
    if user is None or user.status == UserStatus.DEACTIVATED:
        raise HTTPException(status_code=401, detail="Not signed in")
    return Principal(user, row)


def require_csrf(request: Request, principal: Principal = Depends(get_principal)) -> Principal:  # noqa: B008
    """State-changing requests must echo the session's CSRF token in a header. A cross-site
    form can send the cookie, but it can't read the token to put in the header."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get(CSRF_HEADER, "")
        if not secrets.compare_digest(sent, principal.session.csrf_token):
            raise HTTPException(status_code=403, detail="Missing or invalid CSRF token")
    return principal


def require_usable_subscription(tenant: Tenant = Depends(get_tenant)) -> Tenant:  # noqa: B008
    if tenant.subscription_status in INACTIVE_SUBSCRIPTION_STATUSES:
        raise HTTPException(
            status_code=402, detail="Your company's Tesserari subscription is inactive."
        )
    from app.pilot.service import last_day, pilot_ended

    if pilot_ended(tenant):
        day = last_day(tenant)
        raise HTTPException(status_code=402, detail=(
            f"Your company's Tesserari pilot ended on {day:%B} {day.day}, {day.year}. "
            "A company admin can subscribe under Admin → Billing."))
    return tenant


def require_active_user(
    principal: Principal = Depends(require_csrf),  # noqa: B008
    _tenant: Tenant = Depends(require_usable_subscription),  # noqa: B008
) -> User:
    if principal.user.status != UserStatus.ACTIVE:
        raise HTTPException(status_code=403, detail="Your access is waiting for approval.")
    return principal.user


def require_company_admin(user: User = Depends(require_active_user)) -> User:  # noqa: B008
    if user.role != UserRole.COMPANY_ADMIN:
        raise HTTPException(status_code=403, detail="Company admins only")
    return user


def require_company_admin_any_subscription(
    principal: Principal = Depends(require_csrf),  # noqa: B008
) -> User:
    """For billing pages: admins must reach them even when the subscription is inactive,
    otherwise they could never fix it."""
    user = principal.user
    if user.status != UserStatus.ACTIVE or user.role != UserRole.COMPANY_ADMIN:
        raise HTTPException(status_code=403, detail="Company admins only")
    return user


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(User.email == email.lower())).first()
