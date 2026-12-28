"""Pilot companies: free until a date, without a Stripe subscription

Revision ID: p0006
Revises: p0005
"""

import sqlalchemy as sa
from alembic import op

revision = "p0006"
down_revision = "p0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A pilot company has subscription_status "pilot" and no Stripe subscription.
    op.add_column("tenants", sa.Column("pilot_ends_at", sa.DateTime(timezone=True)),
                  schema="public")
    # The last "your pilot ends in N days" reminder sent (14, 3, then 0 when it ended).
    op.add_column("tenants", sa.Column("pilot_reminder_days", sa.Integer()), schema="public")


def downgrade() -> None:
    op.drop_column("tenants", "pilot_reminder_days", schema="public")
    op.drop_column("tenants", "pilot_ends_at", schema="public")
