"""team self-service: team status lists, ticket types, versioned intake forms

Revision ID: t0004
Revises: t0003
"""

import sqlalchemy as sa
from alembic import op

revision = "t0004"
down_revision = "t0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "team_statuses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "team_space_id", sa.Uuid(), sa.ForeignKey("team_spaces.id"), nullable=False, index=True
        ),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_protected", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "uq_team_statuses_name",
        "team_statuses",
        ["team_space_id", sa.text("lower(name)")],
        unique=True,
    )
    # Existing teams start with a copy of the company list.
    op.execute(
        "INSERT INTO team_statuses (team_space_id, name, position, is_done, is_protected) "
        "SELECT ts.id, sd.name, sd.position, sd.is_done, sd.is_protected "
        "FROM team_spaces ts CROSS JOIN status_definitions sd"
    )

    op.create_table(
        "ticket_types",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "team_space_id", sa.Uuid(), sa.ForeignKey("team_spaces.id"), nullable=False, index=True
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False, server_default=""),
        sa.Column("sla_business_hours", sa.Integer()),
        sa.Column("sla_clock_start", sa.String(20), nullable=False),
        sa.Column("current_form_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "sla_business_hours IS NULL OR sla_business_hours > 0", name="ck_sla_positive"
        ),
    )
    op.create_index(
        "uq_ticket_types_active_name",
        "ticket_types",
        ["team_space_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )

    op.create_table(
        "ticket_type_forms",
        sa.Column("ticket_type_id", sa.Uuid(), sa.ForeignKey("ticket_types.id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in ("ticket_type_forms", "ticket_types", "team_statuses"):
        op.drop_table(table)
