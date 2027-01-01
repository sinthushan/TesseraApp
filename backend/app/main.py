from fastapi import Depends, FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.routes import router as admin_router
from app.admin.settings_routes import router as admin_settings_router
from app.api_access.routes import router as api_access_router
from app.api_v1.routes import router as api_v1_router
from app.auth.routes import router as auth_router
from app.billing.routes import router as billing_router
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import get_settings
from app.core.proxy import TrustedProxyMiddleware
from app.notifications.routes import router as notifications_router
from app.public.models import Tenant
from app.public.pilot_requests import router as pilot_requests_router
from app.public.signup import router as signup_router
from app.reports.routes import router as reports_router
from app.teams.routes import router as teams_router
from app.tenant.context import get_tenant, get_tenant_db
from app.tenant.models import User
from app.tenant.routes import router as member_router
from app.tickets.routes import router as tickets_router

app = FastAPI(title="Tesserari")
app.add_middleware(TrustedProxyMiddleware)
app.add_middleware(BodyLimitMiddleware)  # outermost: refuses before anything reads
for router in (
    signup_router,
    pilot_requests_router,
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


API_V1_INTRO = """Automate your team's tickets. Every call sends your team's API key as
`Authorization: Bearer tsk_…` and names, in `Tessera-Act-As`, the member of your team it acts
as (their email). The call can do exactly what that person can in Tesserari, no more.

Batches (up to 100 items) are applied item by item: the reply lists each item's result, and
is 200 if any item was saved, 422 if none was. Up to {limit} calls a minute per company;
over that, 429 with `Retry-After`. Attachments are uploaded in Tesserari itself."""


@app.get("/api/v1/openapi.json", include_in_schema=False)
def api_v1_openapi() -> dict:
    """The automation API's reference, without the routes the Tesserari UI uses."""
    schema = get_openapi(
        title="Tesserari API", version="1",
        description=API_V1_INTRO.format(limit=get_settings().api_calls_per_minute),
        routes=api_v1_router.routes,  # its paths carry the /api/v1 prefix already
    )
    schema.setdefault("components", {})["securitySchemes"] = {
        "apiKey": {"type": "http", "scheme": "bearer", "description": "Your team's tsk_… secret"},
        "actAs": {"type": "apiKey", "in": "header", "name": "Tessera-Act-As",
                  "description": "Email of the member of the key's team the call acts as"},
    }
    schema["security"] = [{"apiKey": [], "actAs": []}]
    return schema


@app.get("/api/v1/docs", include_in_schema=False)
def api_v1_docs() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/api/v1/openapi.json", title="Tesserari API")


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
