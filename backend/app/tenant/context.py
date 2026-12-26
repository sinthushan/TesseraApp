"""Works out which company a request belongs to, and hands out a session scoped to it."""

from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import PublicSession, tenant_session
from app.public.models import Tenant, TenantStatus


def resolve_slug_from_host(host: str, base_domain: str) -> str | None:
    """Return the company slug for a request's Host header, or None if the host isn't a
    company subdomain.

    Examples with base_domain="tessera.localhost":
        "acme.tessera.localhost"       -> "acme"
        "acme.tessera.localhost:8000"  -> "acme"
        "tessera.localhost"            -> None   (the public site: sign-up, marketing)
        "evil.example.com"             -> None
    """
    hostname = host.split(":", 1)[0].strip().lower()
    suffix = "." + base_domain.lower()
    if not hostname.endswith(suffix):
        return None
    slug = hostname[: -len(suffix)]
    if not slug or "." in slug:
        return None
    return slug


def get_tenant(request: Request) -> Tenant:
    slug = resolve_slug_from_host(request.headers.get("host", ""), get_settings().base_domain)
    if slug is None:
        raise HTTPException(status_code=404, detail="Not found")
    with PublicSession() as session:
        tenant = session.scalars(
            select(Tenant).where(Tenant.slug == slug, Tenant.status == TenantStatus.ACTIVE)
        ).first()
    if tenant is None:
        # Same response for "no such company" and "not active": don't reveal which exist.
        raise HTTPException(status_code=404, detail="Not found")
    return tenant


def get_tenant_db(tenant: Tenant = Depends(get_tenant)) -> Iterator[Session]:  # noqa: B008
    with tenant_session(tenant.schema_name) as session:
        yield session
