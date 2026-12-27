"""A person's own ticket-email settings."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.sessions import require_active_user
from app.notifications.preferences import effective, set_mine
from app.tenant.audit import audit
from app.tenant.context import get_tenant_db
from app.tenant.models import User

router = APIRouter(prefix="/api/me")


class MyNotifications(BaseModel):
    # True/False = my own choice; None = follow the company default again.
    status_changed: bool | None = None
    assignee_changed: bool | None = None
    comment_added: bool | None = None
    sla_warnings: bool | None = None


@router.get("/notifications")
def get_mine(
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    return effective(db, user.id)


@router.put("/notifications")
def put_mine(
    body: MyNotifications,
    user: User = Depends(require_active_user),  # noqa: B008
    db: Session = Depends(get_tenant_db),  # noqa: B008
) -> dict:
    # Only the fields sent are changed: an explicit null resets one to the company default.
    changes = body.model_dump(exclude_unset=True)
    try:
        set_mine(db, user.id, changes)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    audit(db, user.id, "notifications.preferences", **changes)
    db.commit()
    return effective(db, user.id)
