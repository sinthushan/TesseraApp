"""tickets between teams: tickets, their history, comments, attachments and links

Revision ID: t0005
Revises: t0004
"""

import sqlalchemy as sa
from alembic import op

revision = "t0005"
down_revision = "t0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tickets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("team_space_id", sa.Uuid(), sa.ForeignKey("team_spaces.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("ticket_type_id", sa.Uuid(), sa.ForeignKey("ticket_types.id"), nullable=False),
        sa.Column("form_version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requester_team_id", sa.Uuid(), sa.ForeignKey("team_spaces.id")),
        sa.Column("assignee_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("sla_business_hours", sa.Integer()),
        sa.Column("sla_clock_start", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_assigned_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("team_space_id", "number", name="uq_tickets_team_number"),
        sa.ForeignKeyConstraint(
            ["ticket_type_id", "form_version"],
            ["ticket_type_forms.ticket_type_id", "ticket_type_forms.version"],
            name="fk_tickets_form_version",
        ),
    )
    # The team queue (open / basket / assignee) and "my tickets" lists.
    op.create_index(
        "ix_tickets_team_queue", "tickets", ["team_space_id", "completed_at", "assignee_id"]
    )
    op.create_index("ix_tickets_requester", "tickets", ["requester_id"])
    op.create_index("ix_tickets_requester_team", "tickets", ["requester_team_id"])
    op.create_index("ix_tickets_assignee", "tickets", ["assignee_id"])
    op.create_index("ix_tickets_title", "tickets", [sa.text("lower(title)")])

    op.create_table(
        "ticket_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("tickets.id"), nullable=False, index=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ticket_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("tickets.id"), nullable=False, index=True),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("body", sa.String(10000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "attachments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("uploaded_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), sa.ForeignKey("tickets.id"), index=True),
        sa.Column("comment_id", sa.Integer(), sa.ForeignKey("ticket_comments.id")),
        sa.Column("field_key", sa.String(40)),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("size >= 0", name="ck_attachment_size"),
    )

    op.create_table(
        "ticket_links",
        sa.Column("ticket_a", sa.Uuid(), sa.ForeignKey("tickets.id"), primary_key=True),
        sa.Column("ticket_b", sa.Uuid(), sa.ForeignKey("tickets.id"), primary_key=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ticket_a < ticket_b", name="ck_link_order"),
    )
    op.create_index("ix_ticket_links_b", "ticket_links", ["ticket_b"])


def downgrade() -> None:
    for table in ("ticket_links", "attachments", "ticket_comments", "ticket_events", "tickets"):
        op.drop_table(table)
