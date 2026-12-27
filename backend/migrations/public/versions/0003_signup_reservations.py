"""hold a company address and email domain while its sign-up pays

Revision ID: p0003
Revises: p0002
"""

import sqlalchemy as sa
from alembic import op

revision = "p0003"
down_revision = "p0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "signup_reservations",
        sa.Column("slug", sa.String(63), primary_key=True),
        sa.Column("email_domain", sa.String(253), nullable=False, unique=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("checkout_session_id", sa.String(255), unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("signup_reservations", schema="public")
