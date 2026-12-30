"""The deploy's database setup: the app's role, created and kept in step with its URL."""

import os
import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import URL, make_url

from app.core.dbsetup import SetupError, ensure_app_role, main

MASTER = make_url(os.environ["TESSERA_DATABASE_URL"])  # the test container's superuser
MASTER_USER, MASTER_PASSWORD = str(MASTER.username), str(MASTER.password)
MASTER_DATABASE = str(MASTER.database)


def _connect(user: str, password: str, database: str) -> psycopg.Connection:
    return psycopg.connect(
        host=MASTER.host,
        port=MASTER.port,
        dbname=database,
        user=user,
        password=password,
        autocommit=True,
    )


def _app_url(role: str, password: str, database: str) -> str:
    return URL.create(
        "postgresql+psycopg",
        username=role,
        password=password,
        host=MASTER.host,
        port=MASTER.port,
        database=database,
    ).render_as_string(hide_password=False)


@dataclass(frozen=True)
class Fresh:
    database: str
    role: str  # the app's, not yet created
    master: str  # like RDS's master: CREATEROLE and owns the database, but not a superuser
    master_password: str

    def env(self, app_url: str) -> dict[str, str]:
        return {
            "TESSERA_DATABASE_URL": app_url,
            "TESSERA_DB_MASTER_USER": self.master,
            "TESSERA_DB_MASTER_PASSWORD": self.master_password,
        }


@pytest.fixture
def fresh() -> Iterator[Fresh]:
    """A new database owned by an RDS-like master, and an unused role name; all removed
    afterwards."""
    suffix = uuid.uuid4().hex[:10]
    f = Fresh(f"dbsetup_{suffix}", f"app_{suffix}", f"master_{suffix}", secrets.token_urlsafe(32))
    with _connect(MASTER_USER, MASTER_PASSWORD, MASTER_DATABASE) as c:
        c.execute(
            sql.SQL("CREATE ROLE {} LOGIN CREATEROLE PASSWORD {}").format(
                sql.Identifier(f.master), sql.Literal(f.master_password)
            )
        )
        c.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(f.database), sql.Identifier(f.master)
            )
        )
    yield f
    with _connect(MASTER_USER, MASTER_PASSWORD, MASTER_DATABASE) as c:
        c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(f.database)))
        for role in (f.role, f.master):
            c.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))


def test_creates_the_role_that_owns_public_and_can_make_company_schemas(fresh):
    password = secrets.token_urlsafe(32)
    url = _app_url(fresh.role, password, fresh.database)

    assert ensure_app_role(fresh.env(url), sslmode="prefer") == "created"

    with _connect(fresh.role, password, fresh.database) as app:
        owner = app.execute(
            "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public'"
        ).fetchone()
        assert owner == (fresh.role,)
        app.execute('CREATE SCHEMA "t_check"')  # what provisioning a company does
        app.execute("CREATE TABLE public.alembic_check (id int)")  # what migrate_public does


def test_running_again_resets_the_password_to_the_one_in_the_url(fresh):
    old, new = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    ensure_app_role(fresh.env(_app_url(fresh.role, old, fresh.database)), sslmode="prefer")

    url = _app_url(fresh.role, new, fresh.database)
    assert ensure_app_role(fresh.env(url), sslmode="prefer") == "updated"

    _connect(fresh.role, new, fresh.database).close()
    with pytest.raises(psycopg.OperationalError):
        _connect(fresh.role, old, fresh.database)


@pytest.mark.parametrize(
    ("url", "why"),
    [
        ("postgresql+psycopg://{master}:" + "x" * 32 + "@db/tessera", "must not be the master"),
        ("postgresql+psycopg://tessera_app:short@db/tessera", "at least 24"),
        ("postgresql+psycopg://Bad-Role:" + "x" * 32 + "@db/tessera", "plain lower-case"),
        ("postgresql+psycopg://db/tessera", "needs a user, password"),
    ],
)
def test_refuses_unsafe_settings_before_connecting(url, why):
    env = {
        "TESSERA_DATABASE_URL": url.format(master="tessera_admin"),
        "TESSERA_DB_MASTER_USER": "tessera_admin",
        "TESSERA_DB_MASTER_PASSWORD": "unused: nothing connects",
    }
    with pytest.raises(SetupError, match=why):
        ensure_app_role(env)


def test_main_reports_missing_settings_without_a_traceback(monkeypatch, capsys):
    monkeypatch.delenv("TESSERA_DB_MASTER_USER", raising=False)

    assert main() == 2
    assert "dbsetup_error missing setting 'TESSERA_DB_MASTER_USER'" in capsys.readouterr().err
