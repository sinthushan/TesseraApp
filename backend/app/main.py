from fastapi import Depends, FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.routes import router as admin_router
from app.admin.settings_routes import router as admin_settings_router
from app.api_access.routes import router as api_access_router
from app.api_v1.routes import router as api_v1_router
from app.auth.routes import router as auth_router
from app.billing.routes import router as billing_router
from app.core.proxy import TrustedProxyMiddleware
from app.notifications.routes import router as notifications_router
from app.public.models import Tenant
from app.public.signup import router as signup_router
from app.reports.routes import router as reports_router
from app.teams.routes import router as teams_router
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import User
from app.tenant.routes import router as member_router
from app.tickets.routes import router as tickets_router

app = FastAPI(title="Tessera")
app.add_middleware(TrustedProxyMiddleware)
for router in (
    signup_router,
    billing_router,
    auth_router,
    admin_router,
    admin_settings_router,
    member_router,
    teams_router,
    tickets_router,
    notifications_router,
    reports_router,
    api_access_router,
    api_v1_router,
):
    app.include_router(router)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/company")
def current_company(
    tenant: Tenant = Depends(get_tenant),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict[str, object]:
    """Which company this subdomain belongs to. Also used by the isolation tests."""
    user_count = db.scalar(select(func.count()).select_from(User))
    return {"name": tenant.name, "slug": tenant.slug, "user_count": user_count}
