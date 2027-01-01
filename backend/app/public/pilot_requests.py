"""Free pilot requests from the public site's /pilot page.

POST /api/pilot-requests {name, email, company, company_size, message?, website?}

Each request is saved (public.pilot_requests, in Canada) and emailed to TESSERA_SALES_EMAIL.
Tesserari staff then create the pilot with `python -m app.pilot.remote create`. Nothing is
emailed to the address typed in the form, so the form can't be used to email strangers.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import PublicSession
from app.core.email import send_email
from app.public.domains import FREE_EMAIL_DOMAINS, email_domain
from app.public.models import PilotRequest
from app.public.signup import require_public_host

MAX_PER_IP_PER_HOUR = 5
MAX_PER_EMAIL_PER_DAY = 3

router = APIRouter(prefix="/api/pilot-requests")


class PilotRequestIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    company: str = Field(min_length=2, max_length=200)
    company_size: Literal["1-49", "50-199", "200-999", "1000+"]
    message: str | None = Field(default=None, max_length=1000)
    # Hidden on the page. People leave it empty; form-filling bots don't.
    website: str | None = None


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def request_pilot(body: PilotRequestIn, request: Request) -> dict[str, str]:
    require_public_host(request)
    if body.website:
        return {"status": "received"}  # a bot: look successful, keep nothing

    email = body.email.lower()
    if email_domain(email) in FREE_EMAIL_DOMAINS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please use your work email address.")

    ip = request.client.host if request.client else None
    now = datetime.now(UTC)
    name, company = body.name.strip(), body.company.strip()
    message = (body.message or "").strip() or None
    with PublicSession.begin() as session:
        from_ip = session.scalar(
            select(func.count()).select_from(PilotRequest).where(
                PilotRequest.ip_address == ip, PilotRequest.created_at > now - timedelta(hours=1))
        ) or 0
        for_email = session.scalar(
            select(func.count()).select_from(PilotRequest).where(
                PilotRequest.email == email, PilotRequest.created_at > now - timedelta(days=1))
        ) or 0
        if from_ip >= MAX_PER_IP_PER_HOUR or for_email >= MAX_PER_EMAIL_PER_DAY:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "We already have your request. We'll be in touch within one business day.",
            )
        session.add(PilotRequest(
            name=name, email=email, company=company, company_size=body.company_size,
            message=message, ip_address=ip,
        ))

    sales = get_settings().sales_email
    if sales:
        send_email(
            to=sales,
            subject=f"Pilot request: {company}",
            body=(
                f"{name} <{email}> asked for a free Tesserari pilot.\n\n"
                f"Company: {company}\n"
                f"Size: {body.company_size} people\n"
                f"Message: {message or '(none)'}\n\n"
                "Reply to them directly. To start a 30-day pilot:\n"
                "  python -m app.pilot.remote create --name ... --slug ... "
                f"--admin-email {email} --admin-name ... --until YYYY-MM-DD\n"
            ),
        )
    return {"status": "received"}
