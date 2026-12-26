"""Applies the tenant migration tree to ONE company schema.

Migrations in this tree never name a schema: search_path is pinned to the target schema,
so every CREATE TABLE lands inside it. The version table also lives in that schema, so
each company tracks its own migration state.
"""

from alembic import context
from sqlalchemy import text

from app.core.db import TenantBase, assert_valid_schema_name, engine
from app.tenant import models  # noqa: F401  (registers tables on TenantBase.metadata)

target_metadata = TenantBase.metadata


def _target_schema() -> str:
    schema = context.config.attributes.get("schema") or context.get_x_argument(
        as_dictionary=True
    ).get("schema")
    if not schema:
        raise RuntimeError("Tenant migrations need a schema: -x schema=t_<12 hex>")
    return assert_valid_schema_name(schema)


def run() -> None:
    schema = _target_schema()
    connection = context.config.attributes.get("connection")
    if connection is None:
        with engine.begin() as conn:
            _run_with(conn, schema)
    else:
        _run_with(connection, schema)


def _run_with(connection, schema: str) -> None:
    connection.execute(text(f'SET search_path TO "{schema}"'))
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=schema,
    )
    with context.begin_transaction():
        context.run_migrations()


run()
