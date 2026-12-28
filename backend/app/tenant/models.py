"""Tables that exist once per company. Declared against the placeholder schema "tenant";
`app.core.db.tenant_session` maps it to the company's real schema at runtime.

Milestone 1 starts with users, statuses, settings and the audit log. SSO config, sessions,
business hours, requests and team spaces arrive in later migrations as their steps are built.
"""

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import TENANT_SCHEMA_PLACEHOLDER, TenantBase

_SCHEMA = {"schema": TENANT_SCHEMA_PLACEHOLDER}


def _now() -> datetime:
    return datetime.now(UTC)


class UserStatus(enum.StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    DEACTIVATED = "deactivated"


class UserRole(enum.StrEnum):
    MEMBER = "member"
    COMPANY_ADMIN = "company_admin"


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda e: [m.value for m in e], native_enum=False)


class User(TenantBase):
    __tablename__ = "users"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), default=UserRole.MEMBER)
    status: Mapped[UserStatus] = mapped_column(
        _enum(UserStatus, "user_status"), default=UserStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StatusDefinition(TenantBase):
    """The company's status list. `Completed` is mandatory, protected, and the only done state."""

    __tablename__ = "status_definitions"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    position: Mapped[int] = mapped_column(Integer)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    is_protected: Mapped[bool] = mapped_column(Boolean, default=False)


class CompanySetting(TenantBase):
    """Key/value company policies (status policy enforcement, comment-on-status-change, ...)."""

    __tablename__ = "company_settings"
    __table_args__ = _SCHEMA

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class SsoConfig(TenantBase):
    """The company's OIDC connection. A single row (id=1)."""

    __tablename__ = "sso_config"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    issuer: Mapped[str] = mapped_column(String(500))
    client_id: Mapped[str] = mapped_column(String(500))
    client_secret_encrypted: Mapped[str] = mapped_column(String(2000))
    # Set when an admin completes a successful test sign-in. Until then SSO isn't enforced.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserSession(TenantBase):
    """Server-side session. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "sessions"
    __table_args__ = _SCHEMA

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoginCode(TenantBase):
    """One-time email code for signing in before SSO is set up (and for the admin
    emergency path afterwards)."""

    __tablename__ = "login_codes"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RequestStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class TeamRole(enum.StrEnum):
    TEAM_ADMIN = "team_admin"
    MEMBER = "member"


class AccessRequest(TenantBase):
    """Created by a person's first SSO sign-in; a company admin approves or rejects it."""

    __tablename__ = "access_requests"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[RequestStatus] = mapped_column(
        _enum(RequestStatus, "request_status"), default=RequestStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()


class TeamSpace(TenantBase):
    __tablename__ = "team_spaces"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # Prefix for ticket codes (OPS-0001). Fixed once the space is approved.
    acronym: Mapped[str] = mapped_column(String(5), unique=True)
    next_ticket_number: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TeamSpaceRequest(TenantBase):
    __tablename__ = "team_space_requests"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    requested_by: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(100))
    acronym: Mapped[str] = mapped_column(String(5))
    reason: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[RequestStatus] = mapped_column(
        _enum(RequestStatus, "request_status"), default=RequestStatus.PENDING
    )
    team_space_id: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()


class ApiAccessRequest(TenantBase):
    """A team admin asks for an API key for their team; a company admin approves (which
    creates the key and adds it to the subscription) or rejects."""

    __tablename__ = "api_access_requests"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    team_space_id: Mapped[uuid.UUID] = mapped_column(index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column()
    name: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[RequestStatus] = mapped_column(
        _enum(RequestStatus, "request_status"), default=RequestStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()


class ApiKey(TenantBase):
    """One team's API key: billed monthly from approval until revoked. The secret is created
    (and rotated) by a team admin, shown once, and stored only as a hash."""

    __tablename__ = "api_keys"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    team_space_id: Mapped[uuid.UUID] = mapped_column(index=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column()
    name: Mapped[str] = mapped_column(String(100))
    prefix: Mapped[str | None] = mapped_column(String(16))
    secret_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    revealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revealed_by: Mapped[uuid.UUID | None] = mapped_column()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column()


class TeamMembership(TenantBase):
    __tablename__ = "team_memberships"
    __table_args__ = _SCHEMA

    team_space_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    role: Mapped[TeamRole] = mapped_column(_enum(TeamRole, "team_role"), default=TeamRole.MEMBER)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(TenantBase):
    __tablename__ = "audit_log"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column()
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# ---------- team self-service (Milestone 2) ----------
# Foreign keys live in the migrations, as for the tables above.


class TeamStatus(TenantBase):
    """A team's own status list, used while the company doesn't enforce a status policy.
    Seeded from the company list when the team is created; Completed is always present and
    protected. (Unique per team, case-insensitive: enforced by an index in the migration.)"""

    __tablename__ = "team_statuses"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_space_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(50))
    position: Mapped[int] = mapped_column(Integer)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    is_protected: Mapped[bool] = mapped_column(Boolean, default=False)


class SlaClockStart(enum.StrEnum):
    REQUESTED = "requested"  # when the ticket is created
    FIRST_ASSIGNED = "first_assigned"  # when first assigned to a member of the owning team


class TicketType(TenantBase):
    """What another team can file against this team: a name, an intake form (versioned in
    ticket_type_forms) and an optional SLA. Archived, never deleted: tickets point at it.
    (Active names are unique per team: partial index in the migration.)"""

    __tablename__ = "ticket_types"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    team_space_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(2000), default="")
    # "Complete within N business hours" (company business hours). None = no SLA.
    sla_business_hours: Mapped[int | None] = mapped_column(Integer)
    sla_clock_start: Mapped[SlaClockStart] = mapped_column(
        _enum(SlaClockStart, "sla_clock_start"), default=SlaClockStart.REQUESTED
    )
    current_form_version: Mapped[int] = mapped_column(Integer, default=1)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TicketTypeForm(TenantBase):
    """One immutable version of a ticket type's intake form. Tickets (Milestone 3) record
    the version they were filed with, so editing a form never changes old tickets."""

    __tablename__ = "ticket_type_forms"
    __table_args__ = _SCHEMA

    ticket_type_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    fields: Mapped[list] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# ---------- tickets (Milestone 3) ----------
# Foreign keys live in the migrations, as for the tables above.


class Ticket(TenantBase):
    """A request filed against another team's ticket type. Lives in the owning team's space;
    its code (OPS-0001) is the owning team's acronym plus that team's next number.

    The form version and SLA are copied from the type at filing, so later edits to the type
    never change an existing ticket. The status is stored by name (team lists can be renamed:
    the rename is carried onto tickets). completed_at is set exactly when the status becomes
    Completed, after which the ticket is final."""

    __tablename__ = "tickets"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    team_space_id: Mapped[uuid.UUID] = mapped_column()
    number: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    ticket_type_id: Mapped[uuid.UUID] = mapped_column()
    form_version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    requester_id: Mapped[uuid.UUID] = mapped_column()
    # The team the requester filed for (their team sees the ticket). None = filed by
    # someone in no team.
    requester_team_id: Mapped[uuid.UUID | None] = mapped_column()
    assignee_id: Mapped[uuid.UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(50))
    sla_business_hours: Mapped[int | None] = mapped_column(Integer)
    sla_clock_start: Mapped[SlaClockStart] = mapped_column(_enum(SlaClockStart, "sla_clock_start"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    first_assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The SLA result, frozen when the ticket completes (None = not frozen yet, or no SLA).
    sla_elapsed_seconds: Mapped[int | None] = mapped_column(Integer)
    sla_met: Mapped[bool | None] = mapped_column(Boolean)
    # The furthest SLA warning sent so far: None, "at_risk" or "breached".
    sla_alerted: Mapped[str | None] = mapped_column(String(20))


class TicketEvent(TenantBase):
    """Append-only history of a ticket: created, assigned, status_changed, commented,
    linked, unlinked. SLA reporting (Milestone 5) is calculated from these events, including
    the pauses while a ticket is assigned back to its requester."""

    __tablename__ = "ticket_events"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column()  # None = the system (offboarding)
    kind: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TicketComment(TenantBase):
    __tablename__ = "ticket_comments"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(index=True)
    author_id: Mapped[uuid.UUID] = mapped_column()
    body: Mapped[str] = mapped_column(String(10000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Attachment(TenantBase):
    """A file's metadata; the bytes are in app.core.storage under storage_key. Uploaded first
    (pending: no ticket yet, only its uploader can use it), then claimed by a ticket's form
    answer (field_key) or by a comment (comment_id)."""

    __tablename__ = "attachments"
    __table_args__ = _SCHEMA

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    uploaded_by: Mapped[uuid.UUID] = mapped_column()
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    comment_id: Mapped[int | None] = mapped_column(Integer)
    field_key: Mapped[str | None] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Virus scan: pending -> clean, or infected / unscannable (bytes deleted). Only clean
    # files can be downloaded. See app.worker.check_scans.
    scan_status: Mapped[str] = mapped_column(String(20), default="pending")
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TicketLink(TenantBase):
    """A "relates to" link between two tickets of the same owning team. Undirected: stored
    once with ticket_a < ticket_b, shown on both tickets."""

    __tablename__ = "ticket_links"
    __table_args__ = _SCHEMA

    ticket_a: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    ticket_b: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    created_by: Mapped[uuid.UUID] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NotificationPref(TenantBase):
    """A user's own choice for one kind of email. No row = follow the company default."""

    __tablename__ = "notification_prefs"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event: Mapped[str] = mapped_column(String(30), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class NotificationQueue(TenantBase):
    """One ticket change that one person should hear about. Added in the same transaction as
    the change; the worker batches a person's rows for one ticket into a single email."""

    __tablename__ = "notification_queue"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column()
    ticket_id: Mapped[uuid.UUID] = mapped_column()
    ticket_event_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(500))
