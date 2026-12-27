"""Company settings shared by the admin console and team spaces, and the rules every
status list follows (the company list, and each team's own list)."""

from sqlalchemy.orm import Session

from app.tenant.models import CompanySetting

COMPLETED = "Completed"
MAX_STATUSES = 20

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_BUSINESS_HOURS: dict = {
    "timezone": "America/Toronto",
    "weekly": {d: [["09:00", "17:00"]] if d not in ("sat", "sun") else [] for d in DAYS},
    "holidays": [],
}


def get_setting(db: Session, key: str, default: dict) -> dict:
    row = db.get(CompanySetting, key)
    return dict(row.value) if row else dict(default)


def put_setting(db: Session, key: str, value: dict) -> None:
    row = db.get(CompanySetting, key)
    if row is None:
        db.add(CompanySetting(key=key, value=value))
    else:
        row.value = value


def status_policy_enforced(db: Session) -> bool:
    """When on, every team uses the company status list and can't edit its own."""
    return bool(get_setting(db, "status_policy", {"enforced": False})["enforced"])


def normalize_status_names(names: list[str]) -> list[str]:
    """Trimmed names, or ValueError (message safe to show). Completed is mandatory, keeps
    its exact name (it can't be renamed), and is the only status that counts as done."""
    cleaned = [n.strip() for n in names]
    if not 1 <= len(cleaned) <= MAX_STATUSES:
        raise ValueError(f"Use 1–{MAX_STATUSES} statuses.")
    if any(not n or len(n) > 50 for n in cleaned):
        raise ValueError("Status names must be 1–50 characters.")
    if len({n.lower() for n in cleaned}) != len(cleaned):
        raise ValueError("Status names must be unique.")
    if COMPLETED not in cleaned:
        raise ValueError(f"The {COMPLETED} status is mandatory and can't be removed or renamed.")
    return cleaned
