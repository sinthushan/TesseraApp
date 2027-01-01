"""Rules for who can sign up a company: work email only, one company per email domain,
and company slugs that are safe to use as subdomains."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.public.models import Tenant, TenantDomain

# Common free and disposable providers. Not exhaustive: extend as abuse shows up.
FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.ca", "ymail.com",
        "outlook.com", "hotmail.com", "hotmail.ca", "live.com", "live.ca", "msn.com",
        "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com",
        "gmx.com", "gmx.net", "mail.com", "zoho.com", "yandex.com", "tutanota.com",
        "fastmail.com", "hey.com", "shaw.ca", "rogers.com", "sympatico.ca", "bell.net",
        "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
        "yopmail.com", "trashmail.com", "sharklasers.com",
    }
)  # fmt: skip

RESERVED_SLUGS = frozenset(
    {
        "www", "api", "app", "admin", "mail", "email", "static", "assets", "cdn", "status",
        "help", "support", "billing", "docs", "blog", "signup", "login", "auth", "sso",
        "tessera", "internal", "test", "staging", "dev",
    }
)  # fmt: skip

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,30}[a-z0-9])$")


class SignupRejected(ValueError):
    """Raised with a message that is safe to show to the person signing up."""


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].strip().lower()


def check_email_can_sign_up(session: Session, email: str) -> str:
    """Returns the email's domain, or raises SignupRejected."""
    domain = email_domain(email)
    if domain in FREE_EMAIL_DOMAINS:
        raise SignupRejected("Please use your work email address.")
    if session.get(TenantDomain, domain) is not None:
        raise SignupRejected(
            "Your company already uses Tesserari. Ask your company admin for access."
        )
    return domain


def check_slug_available(session: Session, slug: str) -> str:
    slug = slug.strip().lower()
    if not _SLUG_RE.fullmatch(slug) or "--" in slug:
        raise SignupRejected(
            "Use 3–32 lowercase letters, numbers or single hyphens, "
            "starting and ending with a letter or number."
        )
    if slug in RESERVED_SLUGS:
        raise SignupRejected("That address is reserved. Please choose another.")
    if session.scalars(select(Tenant.id).where(Tenant.slug == slug)).first() is not None:
        raise SignupRejected("That address is already taken.")
    return slug
