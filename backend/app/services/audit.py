"""Append-only audit trail of important decisions and actions."""
from __future__ import annotations

from app.database.session import SessionLocal
from app.models import AuditEvent


def audit(event: str, username: str | None = None, *, entity: str | None = None, entity_id: int | None = None, outcome: str = "success", detail: dict | None = None) -> None:
    with SessionLocal() as db:  # own session: a rejected request must still leave a record when its transaction is rolled back
        db.add(AuditEvent(username=username, event=event, entity=entity, entity_id=entity_id, outcome=outcome, detail=detail or {}))
        db.commit()
