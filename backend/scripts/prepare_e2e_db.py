"""Give the browser tests (frontend/e2e) a fresh database, then exit.

Drops and recreates the database named in TESSERA_DATABASE_URL and runs every migration.
Refuses any database whose name doesn't end in "_e2e", so it can't wipe the dev database.
"""

import os
import sys

import psycopg
from sqlalchemy.engine import make_url


def main() -> None:
    url = make_url(os.environ.get("TESSERA_DATABASE_URL", ""))
    name = url.database or ""
    if not name.endswith("_e2e"):
        sys.exit(f"Refusing to reset {name!r}: TESSERA_DATABASE_URL must name a *_e2e database")

    with psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')

    from app.core.migrations import migrate_all

    migrate_all()
    print(f"e2e database {name} ready")


if __name__ == "__main__":
    main()
