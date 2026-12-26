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
