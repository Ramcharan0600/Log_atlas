"""There is no sign-in: every request acts as one built-in local account, which budgets, actions and the audit trail refer to."""
from __future__ import annotations

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.models import Account

LOCAL_USERNAME = "local"


def _find(db: Session) -> Account | None:
    return db.scalar(select(Account).where(Account.username == LOCAL_USERNAME))


def ensure_local_user() -> None:
    """Run at startup. password_hash and role are unused columns kept so existing databases need no migration."""
    with SessionLocal() as db:
        if not _find(db):
            db.add(Account(username=LOCAL_USERNAME, password_hash="", role="admin"))
            db.commit()


def current_user(db: Session = Depends(get_db)) -> Account:
    return _find(db)
