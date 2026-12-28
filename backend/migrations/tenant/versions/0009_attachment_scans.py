"""Attachments are virus-scanned before anyone can download them

Revision ID: t0009
Revises: t0008
"""

import sqlalchemy as sa
from alembic import op

revision = "t0009"
down_revision = "t0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pending -> clean, or infected / unscannable (bytes deleted). Files uploaded before
    # scanning existed count as clean; new rows get "pending" from the application.
    op.add_column("attachments", sa.Column("scan_status", sa.String(20), nullable=False,
                                           server_default="clean"))
    op.add_column("attachments", sa.Column("scanned_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("attachments", "scanned_at")
    op.drop_column("attachments", "scan_status")
