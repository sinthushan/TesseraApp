from sqlalchemy import select

from app.core.db import PublicSession, tenant_session
from app.public.models import Tenant, TenantStatus
from app.public.provisioning import NewCompany, provision_tenant
from app.tenant.models import CompanySetting, StatusDefinition, User, UserRole


def test_provisioning_creates_active_company_with_seed_data(make_company):
    tenant = make_company("Globex")

    assert tenant.status == TenantStatus.ACTIVE
    assert tenant.home_region == "ca-central-1"
    with tenant_session(tenant.schema_name) as db:
        statuses = db.scalars(select(StatusDefinition).order_by(StatusDefinition.position)).all()
        admins = db.scalars(select(User)).all()
        assert db.get(CompanySetting, "status_policy") is not None

    completed = [s for s in statuses if s.name == "Completed"]
    assert len(completed) == 1
    assert completed[0].is_done and completed[0].is_protected
    assert [s.name for s in statuses if s.is_done] == ["Completed"]  # the only done status
    assert len(admins) == 1 and admins[0].role == UserRole.COMPANY_ADMIN


def test_provisioning_twice_with_same_checkout_session_is_idempotent():
    company = NewCompany(
        name="Initech",
        slug="initech-idem",
        email_domain="initech-idem.example",
        admin_email="boss@initech-idem.example",
        admin_name="Bill",
        stripe_checkout_session_id="cs_test_idempotent",
    )
    first = provision_tenant(company)
    second = provision_tenant(company)  # e.g. Stripe re-delivered the webhook

    assert first.id == second.id
    with PublicSession() as session:
        rows = session.scalars(select(Tenant).where(Tenant.slug == "initech-idem")).all()
    assert len(rows) == 1
    with tenant_session(first.schema_name) as db:
        assert len(db.scalars(select(User)).all()) == 1
        assert len(db.scalars(select(StatusDefinition)).all()) == 3


def _new_company(slug: str) -> NewCompany:
    return NewCompany(
        name=slug.title(),
        slug=slug,
        email_domain=f"{slug}.example",
        admin_email=f"founder@{slug}.example",
        admin_name="Fay",
        stripe_checkout_session_id=f"cs_{slug}",
    )


def test_founder_gets_company_ready_email_once(outbox):
    import uuid

    from app.core.config import get_settings

    slug = f"ready-{uuid.uuid4().hex[:6]}"
    company = _new_company(slug)

    provision_tenant(company)
    provision_tenant(company)  # a resent webhook runs provisioning again

    sent = [m for m in outbox if m.to == company.admin_email]
    assert len(sent) == 1
    assert sent[0].subject == f"{company.name} is ready on Tesserari"
    assert get_settings().company_url(slug) in sent[0].body


def test_mail_failure_does_not_block_company_creation(monkeypatch):
    import uuid

    def broken_mail(*_args, **_kwargs):
        raise ConnectionRefusedError("SMTP is down (test)")

    monkeypatch.setattr("app.public.provisioning.send_email", broken_mail)
    slug = f"nomail-{uuid.uuid4().hex[:6]}"

    tenant = provision_tenant(_new_company(slug))

    assert tenant.status == TenantStatus.ACTIVE


def test_company_url_keeps_scheme_and_dev_port():
    from app.core.config import Settings

    dev = Settings(public_base_url="http://tessera.localhost:5173")
    prod = Settings(public_base_url="https://tessera.app")

    assert dev.company_url("acme") == "http://acme.tessera.localhost:5173/"
    assert dev.company_url("acme", "/admin/billing") == (
        "http://acme.tessera.localhost:5173/admin/billing"
    )
    assert prod.company_url("acme", "/admin/billing") == "https://acme.tessera.app/admin/billing"
