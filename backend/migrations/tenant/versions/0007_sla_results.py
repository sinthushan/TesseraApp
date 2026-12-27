"""SLA results frozen at completion, and which SLA warnings were sent

Revision ID: t0007
Revises: t0006
"""

import sqlalchemy as sa
from alembic import op

revision = "t0007"
down_revision = "t0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("sla_elapsed_seconds", sa.Integer()))
    op.add_column("tickets", sa.Column("sla_met", sa.Boolean()))
    op.add_column("tickets", sa.Column("sla_alerted", sa.String(20)))
    op.create_index("ix_tickets_completed_at", "tickets", ["team_space_id", "completed_at"])


def downgrade() -> None:
    op.drop_index("ix_tickets_completed_at", table_name="tickets")
    op.drop_column("tickets", "sla_alerted")
    op.drop_column("tickets", "sla_met")
    op.drop_column("tickets", "sla_elapsed_seconds")
