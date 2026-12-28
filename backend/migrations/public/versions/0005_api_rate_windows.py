"""API fair use: calls per company per minute

Revision ID: p0005
Revises: p0004
"""

import sqlalchemy as sa
from alembic import op

revision = "p0005"
down_revision = "p0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_rate_windows",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("public.tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("window_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("api_rate_windows", schema="public")
