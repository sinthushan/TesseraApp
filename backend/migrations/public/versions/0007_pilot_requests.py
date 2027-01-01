"""Pilot requests from the public site

Revision ID: p0007
Revises: p0006
"""

import sqlalchemy as sa
from alembic import op

revision = "p0007"
down_revision = "p0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pilot_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=False, index=True),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("company_size", sa.String(16), nullable=False),
        sa.Column("message", sa.String(1000)),
        sa.Column("ip_address", sa.String(45), index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("pilot_requests", schema="public")
