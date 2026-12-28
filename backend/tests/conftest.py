"""Test setup: a throwaway Postgres 16 container for the whole test session.

The database URL must be set BEFORE anything imports app.core.db (the engine is created at
import time), so the container starts in pytest_configure, before test modules are collected.
Nothing in this file imports `app` at module level for the same reason.
"""

import os
import tempfile
import uuid
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from testcontainers.community.postgres import PostgresContainer

_container: PostgresContainer | None = None


def pytest_configure(config: pytest.Config) -> None:
    global _container
    container = PostgresContainer("postgres:16-alpine", driver="psycopg")
    container.start()
    _container = container
    os.environ["TESSERA_DATABASE_URL"] = container.get_connection_url()
    os.environ["TESSERA_BASE_DOMAIN"] = "tessera.localhost"
    os.environ["TESSERA_EMAIL_BACKEND"] = "memory"
    os.environ["TESSERA_SECRET_KEY"] = "test-secret-key"
    os.environ["TESSERA_STRIPE_SECRET_KEY"] = "sk_test_fake"
    os.environ["TESSERA_STRIPE_WEBHOOK_SECRET"] = "whsec_test_fake"
    os.environ["TESSERA_STRIPE_PRICE_ID"] = "price_test_per_user"
    os.environ["TESSERA_STRIPE_API_KEY_PRICE_ID"] = "price_test_api_key"
    os.environ["TESSERA_STORAGE_BACKEND"] = "local"
    os.environ["TESSERA_LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="tessera-uploads-")

    from app.core.migrations import migrate_public

    migrate_public()


def pytest_unconfigure(config: pytest.Config) -> None:
    if _container is not None:
        _container.stop()


@pytest.fixture
def outbox():
    from app.core.email import outbox as _outbox

    _outbox.clear()
    return _outbox


def _code_in(outbox) -> str:
    import re

    match = re.search(r"\b(\d{6})\b", outbox[-1].body)
    assert match, "no code in email"
    return match.group(1)


class CompanyClient:
    """A TestClient pointed at one company's subdomain, plus sign-in helpers."""

    def __init__(self, tenant, outbox):
        from fastapi.testclient import TestClient

        from app.main import app

        self.tenant = tenant
        self.outbox = outbox
        self.http = TestClient(
            app, base_url=f"http://{tenant.slug}.tessera.localhost", follow_redirects=False
        )
        self.csrf: str | None = None

    @property
    def admin_email(self) -> str:
        from sqlalchemy import select

        from app.core.db import tenant_session
        from app.tenant.models import User, UserRole

        with tenant_session(self.tenant.schema_name) as db:
            return db.scalars(select(User.email).where(User.role == UserRole.COMPANY_ADMIN)).first()

    def login_with_code(self, email: str, *, emergency: bool = False) -> dict:
        self.outbox.clear()
        start = self.http.post(
            "/api/auth/login/start", json={"email": email, "emergency": emergency}
        )
        assert start.status_code == 200, start.text
        assert start.json()["method"] == "code"
        verify = self.http.post(
            "/api/auth/login/verify", json={"email": email, "code": _code_in(self.outbox)}
        )
        assert verify.status_code == 200, verify.text
        me = self.http.get("/api/auth/me").json()
        self.csrf = me["csrf_token"]
        return me

    def headers(self) -> dict[str, str]:
        return {"x-csrf-token": self.csrf or ""}

    def get(self, url: str, **kw):
        return self.http.get(url, **kw)

    def post(self, url: str, **kw):
        return self.http.post(url, headers=self.headers(), **kw)

    def put(self, url: str, **kw):
        return self.http.put(url, headers=self.headers(), **kw)

    def patch(self, url: str, **kw):
        return self.http.patch(url, headers=self.headers(), **kw)

    def delete(self, url: str, **kw):
        return self.http.delete(url, headers=self.headers(), **kw)

    # ---- people and teams, created directly (the admin flows have their own tests) ----

    def add_user(self, email: str, name: str = "", *, active: bool = True) -> str:
        """Create a person in this company; returns their id."""
        from app.core.db import tenant_session
        from app.tenant.models import User, UserStatus

        with tenant_session(self.tenant.schema_name) as db, db.begin():
            user = User(
                email=email.lower(),
                display_name=name or email.split("@")[0].title(),
                status=UserStatus.ACTIVE if active else UserStatus.PENDING,
            )
            db.add(user)
            db.flush()
            return str(user.id)

    def as_user(self, email: str) -> "CompanyClient":
        """Another browser, signed in as an active person in this company (email code)."""
        other = CompanyClient(self.tenant, self.outbox)
        other.login_with_code(email)
        return other

    @contextmanager
    def db(self):
        """A transaction in this company's schema, for arranging state directly."""
        from app.core.db import tenant_session

        with tenant_session(self.tenant.schema_name) as db, db.begin():
            yield db

    def make_team(self, name: str, acronym: str, team_admin_email: str) -> str:
        """An approved team space whose team admin is the given person; returns its id."""
        from sqlalchemy import select

        from app.core.db import tenant_session
        from app.tenant import access
        from app.tenant.models import User, UserRole

        with tenant_session(self.tenant.schema_name) as db, db.begin():
            requester = db.scalars(select(User).where(User.email == team_admin_email)).one()
            admin = db.scalars(select(User).where(User.role == UserRole.COMPANY_ADMIN)).first()
            req = access.request_team_space(db, requester, name=name, acronym=acronym, reason="")
            return str(access.approve_team_space(db, req.id, admin).id)


@pytest.fixture
def company_client(make_company, outbox):
    """Factory: a fresh company and a client on its subdomain (not signed in)."""

    def _make(name: str = "Acme") -> CompanyClient:
        return CompanyClient(make_company(name), outbox)

    return _make


@pytest.fixture
def admin_client(company_client):
    """A fresh company with its founding admin signed in by email code."""
    client = company_client("Acme")
    client.login_with_code(client.admin_email)
    return client


ACCESS_FORM = [
    {"key": "system", "label": "System", "type": "dropdown", "required": True,
     "options": ["VPN", "Email", "Payroll"]},
    {"key": "start", "label": "Start date", "type": "date"},
    {"key": "approval", "label": "Manager approval", "type": "file", "max_files": 2,
     "max_size_mb": 1},
]


@pytest.fixture
def org(admin_client):
    """A company for ticket tests. Operations (OPS): Tess (team admin) and Max. Finance
    (FIN): Rita (team admin) and Fay. Nina is in no team. Operations takes "Access request"
    tickets (16 business hours from first assignment). `org.as_("rita")` is Rita's browser."""
    c = admin_client
    names = {"tess": "Tess", "max": "Max", "rita": "Rita", "fay": "Fay", "nina": "Nina"}
    ids = {key: c.add_user(f"{key}@acme.example", name) for key, name in names.items()}
    ops = c.make_team("Operations", "OPS", "tess@acme.example")
    fin = c.make_team("Finance", "FIN", "rita@acme.example")
    browsers: dict[str, CompanyClient] = {}

    def as_(key: str) -> CompanyClient:
        if key not in browsers:
            browsers[key] = c.as_user(f"{key}@acme.example")
        return browsers[key]

    as_("tess").post(f"/api/teams/{ops}/members", json={"user_id": ids["max"]})
    as_("rita").post(f"/api/teams/{fin}/members", json={"user_id": ids["fay"]})
    access_type = as_("tess").post(f"/api/teams/{ops}/ticket-types", json={
        "name": "Access request", "sla_business_hours": 16,
        "sla_clock_start": "first_assigned", "fields": ACCESS_FORM,
    }).json()["id"]

    def file(key: str = "rita", **body) -> dict:
        """File an Access request as `key`; returns the ticket (asserts it was created)."""
        payload = {"ticket_type_id": access_type, "title": "VPN for new starter",
                   "answers": {"system": "VPN"}, **body}
        resp = as_(key).post("/api/tickets", json=payload)
        assert resp.status_code == 201, resp.text
        return resp.json()

    return SimpleNamespace(c=c, ids=ids, ops=ops, fin=fin, access_type=access_type,
                           as_=as_, file=file)


class FakeIdP:
    """Stands in for a company's identity provider. Signs real RS256 ID tokens, so the
    app's token validation (signature, issuer, audience, nonce, expiry) runs for real."""

    ISSUER = "https://idp.example.test"
    CLIENT_ID = "tessera-client"

    def __init__(self, monkeypatch):
        from joserfc.jwk import RSAKey

        self.key = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
        self.email = "member@acme.example"
        self.name = "Member Person"
        self.nonce_override: str | None = None
        self._nonce = ""
        import app.auth.oidc as oidc

        monkeypatch.setattr(oidc, "fetch_discovery", self._discovery)
        monkeypatch.setattr(oidc, "fetch_jwks", lambda uri: self._jwks())
        monkeypatch.setattr(oidc, "exchange_code", self._exchange)

    def _discovery(self, issuer):
        return {
            "issuer": self.ISSUER,
            "authorization_endpoint": f"{self.ISSUER}/authorize",
            "token_endpoint": f"{self.ISSUER}/token",
            "jwks_uri": f"{self.ISSUER}/jwks",
        }

    def _jwks(self):
        from joserfc.jwk import KeySet

        return KeySet([self.key]).as_dict(private=False)

    def _exchange(self, token_endpoint, **kw):
        import time

        from joserfc import jwt

        now = int(time.time())
        claims = {
            "iss": self.ISSUER,
            "aud": self.CLIENT_ID,
            "sub": self.email,
            "email": self.email,
            "email_verified": True,
            "name": self.name,
            "nonce": self.nonce_override or self._nonce,
            "iat": now,
            "exp": now + 300,
        }
        return {"id_token": jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, self.key)}

    def sign_in(self, client: CompanyClient, *, test: bool = False):
        from urllib.parse import parse_qs, urlparse

        start = client.http.get("/api/auth/oidc/login", params={"test": "true"} if test else {})
        assert start.status_code == 302, start.text
        query = parse_qs(urlparse(start.headers["location"]).query)
        self._nonce = query["nonce"][0]
        return client.http.get(
            "/api/auth/oidc/callback", params={"code": "abc", "state": query["state"][0]}
        )


@pytest.fixture
def fake_idp(monkeypatch):
    return FakeIdP(monkeypatch)


@pytest.fixture
def make_company():
    """Provision a fresh company with a unique slug and domain."""
    from app.public.provisioning import NewCompany, provision_tenant

    def _make(name: str = "Acme", **overrides):
        suffix = uuid.uuid4().hex[:8]
        fields = {
            "name": name,
            "slug": f"{name.lower()}-{suffix}",
            "email_domain": f"{name.lower()}-{suffix}.example",
            "admin_email": f"admin@{name.lower()}-{suffix}.example",
            "admin_name": f"{name} Admin",
        }
        fields.update(overrides)
        return provision_tenant(NewCompany(**fields))

    return _make


class FakeStripe:
    """In-memory stand-in for the Stripe objects billing code reads and writes.

    Tests set a subscription's *current* state here; webhook payloads can then be stale or
    out of order, exactly as real deliveries can be, and the code must still converge."""

    PRICE = "price_test_per_user"

    def __init__(self) -> None:
        self.subscriptions: dict[str, dict] = {}
        self.modified: list[dict] = []
        self.created: list[dict] = []
        self.deleted: list[dict] = []
        self.fail_modify = False

    def add_subscription(self, sub_id: str, status: str = "active", quantity: int = 1,
                         extra_items: list[dict] | None = None) -> dict:
        items = [{"id": f"si_{sub_id}", "quantity": quantity, "price": {"id": self.PRICE}}]
        sub = {"id": sub_id, "status": status, "items": {"data": items + (extra_items or [])}}
        self.subscriptions[sub_id] = sub
        return sub

    def retrieve(self, sub_id: str, **_: object) -> dict:
        if sub_id not in self.subscriptions:
            self.add_subscription(sub_id)
        return self.subscriptions[sub_id]

    def create_item(self, **kwargs: object) -> dict:
        import stripe

        if self.fail_modify:
            raise stripe.APIConnectionError("Stripe is unreachable (test)")
        item = {"id": f"si_new_{len(self.created)}", "quantity": kwargs["quantity"],
                "price": {"id": kwargs["price"]}}
        self.created.append(kwargs)
        self.subscriptions[str(kwargs["subscription"])]["items"]["data"].append(item)
        return item

    def delete_item(self, item_id: str, **kwargs: object) -> dict:
        self.deleted.append({"item": item_id, **kwargs})
        for sub in self.subscriptions.values():
            sub["items"]["data"] = [i for i in sub["items"]["data"] if i["id"] != item_id]
        return {"id": item_id, "deleted": True}

    def modify_item(self, item_id: str, **kwargs: object) -> dict:
        import stripe

        if self.fail_modify:
            raise stripe.APIConnectionError("Stripe is unreachable (test)")
        self.modified.append({"item": item_id, **kwargs})
        for sub in self.subscriptions.values():
            for item in sub["items"]["data"]:
                if item["id"] == item_id:
                    item["quantity"] = kwargs["quantity"]
        return {"id": item_id}


@pytest.fixture
def fake_stripe(monkeypatch):
    fake = FakeStripe()
    monkeypatch.setattr("stripe.Subscription.retrieve", fake.retrieve)
    monkeypatch.setattr("stripe.SubscriptionItem.modify", fake.modify_item)
    monkeypatch.setattr("stripe.SubscriptionItem.create", fake.create_item)
    monkeypatch.setattr("stripe.SubscriptionItem.delete", fake.delete_item)
    return fake
