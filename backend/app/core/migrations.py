"""Runs both migration trees programmatically."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.db import PublicSession, assert_valid_schema_name, engine

_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _config(name: str, **attributes: object) -> Config:
    cfg = Config(str(_ALEMBIC_INI), ini_section=name)
    cfg.attributes.update(attributes)
    return cfg


def migrate_public() -> None:
    with engine.begin() as conn:
        command.upgrade(_config("public", connection=conn), "head")


def migrate_tenant(schema_name: str) -> None:
    """Create the schema if needed, then bring it to the latest tenant revision.
    Safe to run repeatedly."""
    schema_name = assert_valid_schema_name(schema_name)
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"')
        command.upgrade(_config("tenant", connection=conn, schema=schema_name), "head")


def migrate_all() -> None:
    """Deploy-time entry point: public schema first, then every company schema."""
    from app.public.models import Tenant

    migrate_public()
    with PublicSession() as session:
        schemas = session.scalars(select(Tenant.schema_name)).all()
    for schema_name in schemas:
        migrate_tenant(schema_name)


if __name__ == "__main__":
    migrate_all()
