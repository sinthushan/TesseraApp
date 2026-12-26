from alembic import context

from app.core.db import PublicBase, engine
from app.public import models  # noqa: F401  (registers tables on PublicBase.metadata)

target_metadata = PublicBase.metadata


def run() -> None:
    connection = context.config.attributes.get("connection")
    if connection is None:
        with engine.begin() as conn:
            _run_with(conn)
    else:
        _run_with(connection)


def _run_with(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema="public",
    )
    with context.begin_transaction():
        context.run_migrations()


run()
