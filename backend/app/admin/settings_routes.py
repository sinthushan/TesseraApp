"""Company-wide settings: business hours (used for SLAs in Milestone 5) and policies
(status list, comment-on-status-change rule, notification defaults)."""

import re
from datetime import date
from typing import Annotated
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.sessions import require_company_admin
from app.tenant.context import get_tenant_db
from app.tenant.models import AuditLog, CompanySetting, StatusDefinition, User

router = APIRouter(prefix="/api/admin")

COMPLETED = "Completed"
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

DEFAULT_BUSINESS_HOURS: dict = {
    "timezone": "America/Toronto",
    "weekly": {d: [["09:00", "17:00"]] if d not in ("sat", "sun") else [] for d in DAYS},
    "holidays": [],
}


def _get_setting(db: Session, key: str, default: dict) -> dict:
    row = db.get(CompanySetting, key)
    return dict(row.value) if row else dict(default)


def _put_setting(db: Session, key: str, value: dict) -> None:
    row = db.get(CompanySetting, key)
    if row is None:
        db.add(CompanySetting(key=key, value=value))
    else:
        row.value = value


# ---------- business hours ----------


class Holiday(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=100)


TimeRange = Annotated[list[str], Field(min_length=2, max_length=2)]  # ["09:00", "17:00"]


class BusinessHours(BaseModel):
    timezone: str
    weekly: dict[str, list[TimeRange]]
    holidays: list[Holiday] = []

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError("Unknown time zone. Use a name like America/Toronto.")
        return value

    @field_validator("weekly")
    @classmethod
    def _valid_week(cls, value: dict[str, list[list[str]]]) -> dict:
        unknown = set(value) - set(DAYS)
        if unknown:
            raise ValueError(f"Unknown days: {sorted(unknown)}")
        for day, ranges in value.items():
            previous_end = "00:00"
            for start, end in sorted(ranges):
                if not (_HHMM.fullmatch(start) and _HHMM.fullmatch(end)):
                    raise ValueError(f"{day}: times must be HH:MM")
                if start >= end:
                    raise ValueError(f"{day}: {start}–{end} must end after it starts")
                if start < previous_end:
                    raise ValueError(f"{day}: time ranges overlap")
                previous_end = end
        return {d: [list(r) for r in sorted(value.get(d, []))] for d in DAYS}


@router.get("/business-hours")
def get_business_hours(
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    return _get_setting(db, "business_hours", DEFAULT_BUSINESS_HOURS)


@router.put("/business-hours")
def put_business_hours(
    body: BusinessHours,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    value = body.model_dump(mode="json")
    _put_setting(db, "business_hours", value)
    db.add(AuditLog(actor_user_id=admin.id, action="settings.business_hours", details=value))
    db.commit()
    return value


# ---------- policies ----------


class NotificationDefaults(BaseModel):
    status_changed: bool = True
    assignee_changed: bool = True
    comment_added: bool = True


class Policies(BaseModel):
    status_policy_enforced: bool
    statuses: list[str] = Field(min_length=1, max_length=20)
    require_comment_on_status_change: bool
    notification_defaults: NotificationDefaults

    @model_validator(mode="after")
    def _completed_is_mandatory(self) -> "Policies":
        names = [s.strip() for s in self.statuses]
        if any(not n or len(n) > 50 for n in names):
            raise ValueError("Status names must be 1–50 characters.")
        if len({n.lower() for n in names}) != len(names):
            raise ValueError("Status names must be unique.")
        if COMPLETED not in names:
            raise ValueError(f"The {COMPLETED} status is mandatory and can't be removed.")
        self.statuses = names
        return self


def _policies(db: Session) -> dict:
    statuses = db.scalars(select(StatusDefinition).order_by(StatusDefinition.position)).all()
    return {
        "status_policy_enforced": _get_setting(db, "status_policy", {"enforced": False})[
            "enforced"
        ],
        "statuses": [
            {"name": s.name, "is_done": s.is_done, "is_protected": s.is_protected} for s in statuses
        ],
        "require_comment_on_status_change": _get_setting(
            db, "require_comment_on_status_change", {"enabled": False}
        )["enabled"],
        "notification_defaults": _get_setting(
            db, "notification_defaults", NotificationDefaults().model_dump()
        ),
    }


@router.get("/policies")
def get_policies(
    _admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    return _policies(db)


@router.put("/policies")
def put_policies(
    body: Policies,
    admin: User = Depends(require_company_admin),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    # Rebuild the status list. Completed is kept as the same protected row (only its
    # position changes), so it stays the one and only "done" status.
    completed = db.scalars(select(StatusDefinition).where(StatusDefinition.name == COMPLETED)).one()
    db.execute(delete(StatusDefinition).where(StatusDefinition.is_protected.is_(False)))
    db.flush()
    for position, name in enumerate(body.statuses):
        if name == COMPLETED:
            completed.position = position
        else:
            db.add(StatusDefinition(name=name, position=position, is_done=False))

    _put_setting(db, "status_policy", {"enforced": body.status_policy_enforced})
    _put_setting(
        db, "require_comment_on_status_change", {"enabled": body.require_comment_on_status_change}
    )
    _put_setting(db, "notification_defaults", body.notification_defaults.model_dump())
    db.add(AuditLog(actor_user_id=admin.id, action="settings.policies", details=body.model_dump()))
    db.commit()
    return _policies(db)
