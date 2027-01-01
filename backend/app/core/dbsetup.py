"""Creates or updates the app's own database role from its URL. Run before migrations.

The app never connects as the RDS master. This one-off task (``tessera-dbsetup``, run by
each deploy before migrations) is the only thing that does: it reads the master password
and the app's URL from Secrets Manager, makes sure the role in that URL exists with that
password, and hands it the database. It's safe to run again: an existing role just gets
its password reset to the one in the URL, so changing the app's password means changing
the ``tessera/database-url`` secret and deploying.

It reads only its own environment, not Tesserari's settings, so it needs no other secret:

- ``TESSERA_DATABASE_URL``: the app's URL, e.g.
  ``postgresql+psycopg://tessera_app:<password>@<host>/tessera?sslmode=require``
- ``TESSERA_DB_MASTER_USER`` and ``TESSERA_DB_MASTER_PASSWORD``: the RDS master login
"""

import os
import re
import sys
from collections.abc import Mapping

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

_ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class SetupError(Exception):
    """The settings can't produce a safe role; the message says why."""


def _app_login(database_url: str, master_user: str) -> tuple[str, str, str, str, int]:
    url = make_url(database_url)
    role, password, host, database = url.username, url.password, url.host, url.database
    if not (role and password and host and database):
        raise SetupError("TESSERA_DATABASE_URL needs a user, password, host and database")
    if not _ROLE_NAME.match(role):
        raise SetupError(f"{role!r} isn't a plain lower-case role name")
    if role == master_user:
        raise SetupError("The app's role must not be the master: the app would get its powers")
    if len(password) < 24:
        raise SetupError("The app's database password must be at least 24 characters")
    return role, password, host, database, url.port or 5432


def ensure_app_role(env: Mapping[str, str], *, sslmode: str = "require") -> str:
    """Make the role in ``TESSERA_DATABASE_URL`` exist, log in with its password and own
    the ``public`` schema. Returns what it did: "created" or "updated"."""
    master_user = env["TESSERA_DB_MASTER_USER"]
    role, password, host, database, port = _app_login(env["TESSERA_DATABASE_URL"], master_user)

    with psycopg.connect(
        host=host,
        port=port,
        dbname=database,
        user=master_user,
        password=env["TESSERA_DB_MASTER_PASSWORD"],
        sslmode=sslmode,
        autocommit=True,
    ) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        # CREATE/ALTER ROLE can't take bind parameters; the password goes in as a quoted
        # literal, and statements are never logged here.
        verb = "ALTER" if exists else "CREATE"
        conn.execute(
            sql.SQL(verb + " ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
        # RDS's master isn't a superuser: to hand the schema over it must be able to act as
        # the role (PostgreSQL 16 doesn't grant that to a role's creator by default).
        conn.execute(sql.SQL("GRANT {} TO CURRENT_USER WITH SET TRUE").format(sql.Identifier(role)))
        conn.execute(
            sql.SQL("GRANT ALL ON DATABASE {} TO {}").format(
                sql.Identifier(database), sql.Identifier(role)
            )
        )
        # The app creates one schema per company, and migrates public, so it owns public.
        conn.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(role)))
    return "updated" if exists else "created"


def main() -> int:
    try:
        done = ensure_app_role(os.environ)
    except KeyError as missing:
        print(f"dbsetup_error missing setting {missing}", file=sys.stderr)
        return 2
    except SetupError as error:
        print(f"dbsetup_error {error}", file=sys.stderr)
        return 2
    print(f"dbsetup_ok role {done}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
