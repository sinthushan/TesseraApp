"""Who gets which ticket emails.

The company sets a default for each kind of email and can lock it on or off for everyone.
Where it isn't locked, each person can choose for themselves; anyone who hasn't chosen
follows the company default, including when the default later changes."""

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.tenant.models import NotificationPref
from app.tenant.settings import get_setting, put_setting

EVENTS = ("status_changed", "assignee_changed", "comment_added", "sla_warnings")
SETTING = "notification_defaults"

# What each email is, in the words the settings pages use.
LABELS = {
    "status_changed": "Status changes",
    "assignee_changed": "Assignment changes",
    "comment_added": "New comments",
    "sla_warnings": "SLA warnings",
}


def _policy_entry(value: object) -> dict:
    # Milestone 1 stored plain booleans ({"status_changed": true}); read those as unlocked.
    if isinstance(value, bool):
        return {"enabled": value, "locked": False}
    if isinstance(value, dict):
        return {"enabled": bool(value.get("enabled", True)), "locked": bool(value.get("locked"))}
    return {"enabled": True, "locked": False}


def company_policy(db: Session) -> dict[str, dict]:
    """{event: {enabled, locked}} for every event, whatever shape is stored."""
    stored = get_setting(db, SETTING, {})
    return {event: _policy_entry(stored.get(event, True)) for event in EVENTS}


def put_company_policy(db: Session, policy: dict[str, dict]) -> None:
    put_setting(db, SETTING, {e: _policy_entry(policy.get(e, True)) for e in EVENTS})


def effective(db: Session, user_id: uuid.UUID) -> dict[str, dict]:
    """{event: {label, enabled, locked, company_default, source}}. source is "company" (its
    default or its lock applies) or "you" (the user's own choice applies)."""
    policy = company_policy(db)
    mine = {
        p.event: p.enabled
        for p in db.scalars(select(NotificationPref).where(NotificationPref.user_id == user_id))
    }
    result: dict[str, dict] = {}
    for event in EVENTS:
        rule = policy[event]
        source: Literal["company", "you"] = "company"
        enabled = rule["enabled"]
        if not rule["locked"] and event in mine:
            enabled, source = mine[event], "you"
        result[event] = {
            "label": LABELS[event],
            "enabled": enabled,
            "locked": rule["locked"],
            "company_default": rule["enabled"],
            "source": source,
        }
    return result


def set_mine(db: Session, user_id: uuid.UUID, changes: dict[str, bool | None]) -> None:
    """Record the user's own choices. None = go back to following the company default.
    Raises ValueError (safe to show) for an unknown or locked event."""
    policy = company_policy(db)
    for event, enabled in changes.items():
        if event not in EVENTS:
            raise ValueError(f"There's no {event} email.")
        if policy[event]["locked"]:
            state = "on" if policy[event]["enabled"] else "off"
            raise ValueError(f"Your company has set {LABELS[event].lower()} emails {state}.")
        row = db.get(NotificationPref, (user_id, event))
        if enabled is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(NotificationPref(user_id=user_id, event=event, enabled=enabled))
        else:
            row.enabled = enabled
