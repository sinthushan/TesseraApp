"""Self-serve sign-up on the public site (tessera.app, not a company subdomain).

1. POST /api/signup/start     {email}            -> emails a one-time code
2. POST /api/signup/verify    {email, code}      -> returns a short-lived signup_token
3. POST /api/signup/checkout  {signup_token,...} -> returns a Stripe Checkout URL
The company itself is created later, by the Stripe webhook, once payment succeeds.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from app.auth import otp
from app.billing.stripe_service import create_checkout_session
from app.core.config import get_settings
from app.core.db import PublicSession
from app.core.email import send_email
from app.public import reservations
from app.public.domains import (
    SignupRejected,
    check_email_can_sign_up,
    check_slug_available,
)
from app.public.models import SignupVerification
from app.public.reservations import slug_is_held

OTP_PURPOSE = "signup"
SIGNUP_TOKEN_MAX_AGE_SECONDS = 3600


def require_public_host(request: Request) -> None:
    hostname = request.headers.get("host", "").split(":", 1)[0].lower()
    if hostname != get_settings().base_domain.lower():
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(prefix="/api/signup", dependencies=[Depends(require_public_host)])


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="tessera-signup")


def _now() -> datetime:
    return datetime.now(UTC)


def _reject(exc: SignupRejected) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


class StartRequest(BaseModel):
    email: EmailStr


class VerifyRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class CheckoutRequest(BaseModel):
    signup_token: str
    company_name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=3, max_length=32)
    admin_name: str = Field(min_length=1, max_length=200)


@router.post("/start", status_code=status.HTTP_202_ACCEPTED)
def start(body: StartRequest, request: Request) -> dict[str, str]:
    email = body.email.lower()
    ip = request.client.host if request.client else None
    hour_ago = _now() - timedelta(hours=1)

    with PublicSession.begin() as session:
        try:
            check_email_can_sign_up(session, email)
        except SignupRejected as exc:
            raise _reject(exc) from exc

        recent_for_email = session.scalar(
            select(func.count())
            .select_from(SignupVerification)
            .where(SignupVerification.email == email, SignupVerification.created_at > hour_ago)
        )
        recent_for_ip = session.scalar(
            select(func.count())
            .select_from(SignupVerification)
            .where(SignupVerification.ip_address == ip, SignupVerification.created_at > hour_ago)
        )
        if (recent_for_email or 0) >= otp.MAX_CODES_PER_EMAIL_PER_HOUR or (
            recent_for_ip or 0
        ) >= otp.MAX_CODES_PER_IP_PER_HOUR:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many codes requested. Please wait and try again.",
            )

        code = otp.generate_code()
        session.add(
            SignupVerification(
                email=email,
                code_hash=otp.hash_code(OTP_PURPOSE, email, code),
                ip_address=ip,
                expires_at=_now() + otp.CODE_TTL,
            )
        )

    send_email(
        to=email,
        subject="Your Tesserari sign-up code",
        body=f"Your Tesserari code is {code}. It expires in 10 minutes.\n\n"
        "If you didn't try to sign up for Tesserari, you can ignore this email.",
    )
    return {"status": "code_sent"}


@router.post("/verify")
def verify(body: VerifyRequest) -> dict[str, str]:
    email = body.email.lower()
    invalid = HTTPException(status_code=400, detail="That code is invalid or has expired.")

    with PublicSession.begin() as session:
        verification = session.scalars(
            select(SignupVerification)
            .where(
                SignupVerification.email == email,
                SignupVerification.consumed_at.is_(None),
                SignupVerification.expires_at > _now(),
            )
            .order_by(SignupVerification.created_at.desc())
            .with_for_update()
        ).first()
        if verification is None or verification.attempts >= otp.MAX_ATTEMPTS_PER_CODE:
            raise invalid

        verification.attempts += 1
        if not otp.code_matches(OTP_PURPOSE, email, body.code, verification.code_hash):
            session.commit()  # keep the failed attempt counted
            raise invalid
        verification.consumed_at = _now()

    return {"signup_token": _serializer().dumps({"email": email})}


@router.get("/slug-available")
def slug_available(slug: str) -> dict[str, object]:
    with PublicSession() as session:
        try:
            if slug_is_held(session, check_slug_available(session, slug)):
                raise SignupRejected(reservations.TAKEN)
        except SignupRejected as exc:
            return {"available": False, "message": str(exc)}
    return {"available": True, "message": ""}


@router.post("/checkout")
def checkout(body: CheckoutRequest) -> dict[str, str]:
    try:
        payload = _serializer().loads(body.signup_token, max_age=SIGNUP_TOKEN_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired) as exc:
        raise HTTPException(
            status_code=400, detail="Your sign-up session expired. Please start again."
        ) from exc
    email: str = payload["email"]
    if not get_settings().stripe_secret_key:  # e.g. during the pilot: nothing is reserved
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Self-serve sign-up isn't open yet. Please contact us to get started.",
        )

    try:
        with PublicSession.begin() as session:
            domain = check_email_can_sign_up(session, email)
            slug = check_slug_available(session, body.slug)
            deadline = reservations.reserve(
                session, slug=slug, email_domain=domain, email=email
            )
    except SignupRejected as exc:
        raise _reject(exc) from exc

    try:
        session_id, url = create_checkout_session(
            email=email,
            email_domain=domain,
            company_name=body.company_name.strip(),
            slug=slug,
            admin_name=body.admin_name.strip(),
            expires_at=deadline,
        )
    except Exception:
        with PublicSession.begin() as session:
            reservations.release(session, slug)  # no payment page exists for it
        raise
    with PublicSession.begin() as session:
        reservations.attach_checkout_session(session, slug, session_id)
    return {"checkout_url": url}
