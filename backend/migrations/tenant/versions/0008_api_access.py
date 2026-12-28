"""API access: teams' requests for a key, and the keys themselves

Revision ID: t0008
Revises: t0007
"""

import sqlalchemy as sa
from alembic import op

revision = "t0008"
down_revision = "t0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_access_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("team_space_id", sa.Uuid(), sa.ForeignKey("team_spaces.id"), nullable=False,
                  index=True),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id")),
    )
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("team_space_id", sa.Uuid(), sa.ForeignKey("team_spaces.id"), nullable=False,
                  index=True),
        sa.Column("request_id", sa.Uuid(), sa.ForeignKey("api_access_requests.id")),
        sa.Column("name", sa.String(100), nullable=False),
        # Set when a team admin creates (or rotates) the secret; only its hash is kept.
        sa.Column("prefix", sa.String(16)),
        sa.Column("secret_hash", sa.String(64), unique=True),
        sa.Column("revealed_at", sa.DateTime(timezone=True)),
        sa.Column("revealed_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_by", sa.Uuid(), sa.ForeignKey("users.id")),
    )


def downgrade() -> None:
    op.drop_table("api_keys")
    op.drop_table("api_access_requests")
