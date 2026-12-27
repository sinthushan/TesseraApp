"""The company's audit trail: every admin and team-admin change writes one row."""

import uuid

from sqlalchemy.orm import Session

from app.tenant.models import AuditLog


def audit(db: Session, actor: uuid.UUID | None, action: str, **details: object) -> None:
    db.add(AuditLog(actor_user_id=actor, action=action, details=details))
