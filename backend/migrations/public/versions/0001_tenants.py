"""tenants and tenant domains

Revision ID: p0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "p0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    tenant_status = sa.Enum("provisioning", "active", "suspended", name="tenant_status")
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("slug", sa.String(63), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("schema_name", sa.String(63), nullable=False, unique=True),
        sa.Column("home_region", sa.String(32), nullable=False),
        sa.Column("status", tenant_status, nullable=False),
        sa.Column("stripe_checkout_session_id", sa.String(255), unique=True),
        sa.Column("stripe_customer_id", sa.String(255)),
        sa.Column("stripe_subscription_id", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema="public",
    )
    op.create_table(
        "tenant_domains",
        sa.Column("domain", sa.String(253), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("public.tenants.id"), nullable=False),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("tenant_domains", schema="public")
    op.drop_table("tenants", schema="public")
    sa.Enum(name="tenant_status").drop(op.get_bind())
