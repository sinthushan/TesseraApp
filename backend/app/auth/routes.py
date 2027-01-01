"""Sign-in on a company subdomain.

- Email code: for the founding admin before SSO is set up, and for company admins at any
  time (the emergency path if SSO breaks).
- OIDC SSO: everyone else, once an admin has set it up and completed a test sign-in.
"""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import oidc, otp
from app.auth.sessions import (
    COOKIE_NAME,
    Principal,
    end_session,
    find_user_by_email,
    get_principal,
    require_csrf,
    start_session,
)
from app.core.config import get_settings
from app.core.crypto import decrypt
from app.core.email import send_email
from app.public.models import Tenant
from app.tenant.access import on_first_sso_login
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import (
    AuditLog,
    CompanySetting,
    LoginCode,
    SsoConfig,
    User,
    UserRole,
    UserStatus,
)

router = APIRouter(prefix="/api/auth")

OTP_PURPOSE = "login"
OIDC_COOKIE = "tessera_oidc"
OIDC_COOKIE_MAX_AGE = 600



def _now() -> datetime:
    return datetime.now(UTC)


def _oidc_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="tessera-oidc")


def sso_enforced(db: Session) -> bool:
    setting = db.get(CompanySetting, "sso")
    return bool(setting and setting.value.get("enforced"))


def may_use_code(user: User | None, *, sso_ready: bool) -> bool:
    """Is a code actually emailed to this person? (The response never says.)

    - Active company admins: always. It's the emergency way in if SSO breaks.
    - Other active users: only until SSO is ready; after that they sign in with SSO, which
      is also how new people get in (their first SSO sign-in creates an access request).
    - Anyone else: never.
    """
    if user is None or user.status != UserStatus.ACTIVE:
        return False
    return user.role == UserRole.COMPANY_ADMIN or not sso_ready


# ---------- email code ----------


class LoginStart(BaseModel):
    email: EmailStr
    # "SSO isn't working, email me a code": the admins' emergency path. Anyone may ask;
    # only active company admins are actually sent a code.
    emergency: bool = False


class LoginVerify(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/login/start")
def login_start(
    body: LoginStart,
    request: Request,
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, object]:
    """Start signing in. The response depends only on the company's SSO setup and the
    request, never on whether the email exists or what role it has, so it can't be used
    to discover who works at the company or who its admins are."""
    email = body.email.lower()
    cfg = db.get(SsoConfig, 1)
    sso_ready = cfg is not None and cfg.verified_at is not None
    if sso_ready and not body.emergency:
        return {"method": "sso", "redirect": "/api/auth/oidc/login"}

    hour_ago = _now() - timedelta(hours=1)
    ip = request.client.host if request.client else None
    recent_for_email, recent_for_ip = (
        db.scalar(
            select(func.count())
            .select_from(LoginCode)
            .where(condition, LoginCode.created_at > hour_ago)
        )
        or 0
        for condition in (LoginCode.email == email, LoginCode.ip_address == ip)
    )
    if (
        recent_for_email >= otp.MAX_CODES_PER_EMAIL_PER_HOUR
        or recent_for_ip >= otp.MAX_CODES_PER_IP_PER_HOUR
    ):
        raise HTTPException(status_code=429, detail="Too many codes requested. Try again later.")

    # Every request is recorded, even when no email is sent, so the rate limit above
    # behaves the same for people who exist and people who don't. A request that sends
    # nothing stores the hash of a code nobody knows: it can never be verified.
    deliver = may_use_code(find_user_by_email(db, email), sso_ready=sso_ready)
    code = otp.generate_code()
    db.add(
        LoginCode(
            email=email,
            code_hash=otp.hash_code(
                f"{OTP_PURPOSE}:{tenant.id}", email, code if deliver else otp.generate_code()
            ),
            ip_address=ip,
            expires_at=_now() + otp.CODE_TTL,
        )
    )
    db.commit()
    if deliver:
        send_email(
            to=email,
            subject=f"Your {tenant.name} sign-in code",
            body=f"Your Tesserari sign-in code for {tenant.name} is {code}. "
            "It expires in 10 minutes.",
        )
    return {"method": "code", "sso_available": sso_ready}


@router.post("/login/verify")
def login_verify(
    body: LoginVerify,
    response: Response,
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, str]:
    email = body.email.lower()
    invalid = HTTPException(status_code=400, detail="That code is invalid or has expired.")

    row = db.scalars(
        select(LoginCode)
        .where(
            LoginCode.email == email,
            LoginCode.consumed_at.is_(None),
            LoginCode.expires_at > _now(),
        )
        .order_by(LoginCode.created_at.desc())
        .with_for_update()
    ).first()
    if row is None or row.attempts >= otp.MAX_ATTEMPTS_PER_CODE:
        raise invalid
    row.attempts += 1
    if not otp.code_matches(f"{OTP_PURPOSE}:{tenant.id}", email, body.code, row.code_hash):
        db.commit()
        raise invalid
    row.consumed_at = _now()

    user = find_user_by_email(db, email)
    if user is None or user.status != UserStatus.ACTIVE:
        db.commit()
        raise invalid
    start_session(db, response, user)
    db.add(AuditLog(actor_user_id=user.id, action="auth.login", details={"method": "code"}))
    db.commit()
    return {"status": "signed_in"}


# ---------- OIDC ----------


def _sso_config_or_404(db: Session) -> SsoConfig:
    cfg = db.get(SsoConfig, 1)
    if cfg is None:
        raise HTTPException(status_code=404, detail="SSO is not set up for this company.")
    return cfg


def _redirect_uri(tenant: Tenant) -> str:
    """The callback address the admin registers with their IdP, exactly as Admin → SSO shows
    it. Built from public_base_url, not from the request: behind the load balancer the app
    sees plain HTTP, and the IdP rejects any redirect URI that differs from the registered one."""
    return get_settings().company_url(tenant.slug, "/api/auth/oidc/callback")


def _optional_principal(request: Request, db: Session) -> Principal | None:
    if not request.cookies.get(COOKIE_NAME):
        return None
    try:
        return get_principal(request, db)
    except HTTPException:
        return None


@router.get("/oidc/login")
def oidc_login(
    request: Request,
    test: bool = False,
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> RedirectResponse:
    cfg = _sso_config_or_404(db)
    if test:
        principal = _optional_principal(request, db)
        if principal is None or principal.user.role != UserRole.COMPANY_ADMIN:
            raise HTTPException(status_code=403, detail="Only company admins can test SSO.")

    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    discovery = oidc.fetch_discovery(cfg.issuer)
    url = oidc.authorization_url(
        discovery,
        client_id=cfg.client_id,
        redirect_uri=_redirect_uri(tenant),
        state=state,
        nonce=nonce,
    )
    redirect = RedirectResponse(url, status_code=302)
    redirect.set_cookie(
        OIDC_COOKIE,
        _oidc_serializer().dumps({"state": state, "nonce": nonce, "test": test}),
        max_age=OIDC_COOKIE_MAX_AGE,
        httponly=True,
        secure=get_settings().secure_cookies,
        samesite="lax",
        path="/api/auth/oidc",
    )
    return redirect


@router.get("/oidc/callback", name="oidc_callback")
def oidc_callback(
    request: Request,
    code: str,
    state: str,
    db: Session = Depends(get_tenant_db),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> RedirectResponse:
    try:
        saved = _oidc_serializer().loads(
            request.cookies.get(OIDC_COOKIE, ""), max_age=OIDC_COOKIE_MAX_AGE
        )
    except BadSignature as exc:
        raise HTTPException(status_code=400, detail="Sign-in expired. Please try again.") from exc
    if not secrets.compare_digest(saved["state"], state):
        raise HTTPException(status_code=400, detail="Sign-in state mismatch. Please try again.")

    cfg = _sso_config_or_404(db)
    discovery = oidc.fetch_discovery(cfg.issuer)
    try:
        tokens = oidc.exchange_code(
            discovery["token_endpoint"],
            code=code,
            redirect_uri=_redirect_uri(tenant),
            client_id=cfg.client_id,
            client_secret=decrypt(cfg.client_secret_encrypted, context=str(tenant.id)),
        )
        claims = oidc.validate_id_token(
            tokens["id_token"],
            jwks=oidc.fetch_jwks(discovery["jwks_uri"]),
            issuer=discovery.get("issuer", cfg.issuer),
            client_id=cfg.client_id,
            nonce=saved["nonce"],
        )
    except (oidc.OidcError, KeyError) as exc:
        raise HTTPException(status_code=400, detail="SSO sign-in failed.") from exc

    email = str(claims.get("email", "")).lower()
    if not email or claims.get("email_verified") is False:
        raise HTTPException(
            status_code=400, detail="Your identity provider sent no verified email."
        )

    if saved.get("test"):
        return _finish_sso_test(request, db, cfg, email)

    user = find_user_by_email(db, email)
    if user is None:
        user = on_first_sso_login(db, email=email, display_name=str(claims.get("name") or email))
    elif user.status == UserStatus.DEACTIVATED:
        raise HTTPException(status_code=403, detail="Your Tesserari access has been removed.")

    redirect = RedirectResponse("/", status_code=302)
    start_session(db, redirect, user)
    db.add(AuditLog(actor_user_id=user.id, action="auth.login", details={"method": "sso"}))
    db.commit()
    redirect.delete_cookie(OIDC_COOKIE, path="/api/auth/oidc")
    return redirect


def _finish_sso_test(request: Request, db: Session, cfg: SsoConfig, email: str) -> RedirectResponse:
    principal = _optional_principal(request, db)
    if principal is None or principal.user.role != UserRole.COMPANY_ADMIN:
        raise HTTPException(status_code=403, detail="Only company admins can test SSO.")
    cfg.verified_at = _now()
    setting = db.get(CompanySetting, "sso")
    if setting is None:
        db.add(CompanySetting(key="sso", value={"enforced": True}))
    else:
        setting.value = {**setting.value, "enforced": True}
    db.add(
        AuditLog(
            actor_user_id=principal.user.id,
            action="sso.verified_and_enforced",
            details={"test_identity": email},
        )
    )
    db.commit()
    redirect = RedirectResponse("/admin/sso?tested=1", status_code=302)
    redirect.delete_cookie(OIDC_COOKIE, path="/api/auth/oidc")
    return redirect


# ---------- session ----------


def _pilot_info(tenant: Tenant) -> dict[str, object] | None:
    from app.pilot.service import PILOT, last_day, pilot_ended

    if tenant.subscription_status != PILOT:
        return None
    day = last_day(tenant)
    return {"last_day": day.isoformat() if day else None, "ended": pilot_ended(tenant)}


@router.get("/me")
def me(
    principal: Principal = Depends(get_principal),  # noqa: B008
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
) -> dict[str, object]:
    user = principal.user
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role.value,
        "status": user.status.value,
        "csrf_token": principal.session.csrf_token,
        "company": {
            "name": tenant.name,
            "slug": tenant.slug,
            "subscription_status": tenant.subscription_status,
            "pilot": _pilot_info(tenant),
        },
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    _principal: Principal = Depends(require_csrf),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, str]:
    end_session(db, request, response)
    db.commit()
    return {"status": "signed_out"}
