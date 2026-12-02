"""Project and per-user (daily) AI budgets. Cost is reserved before a call and settled afterwards."""
from __future__ import annotations

import threading
from datetime import datetime

from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import Budget, LlmCall

_lock = threading.Lock()  # single-process guard; multi-instance deployments need a database lock


def limits(db) -> dict:
    st = get_settings()
    row = db.get(Budget, 1)
    return {"project_usd": row.project_limit_usd if row else st.project_budget_usd, "user_daily_usd": row.user_daily_limit_usd if row else st.user_daily_budget_usd}


def status(db, user_id: int | None) -> dict:
    lim = limits(db)
    total = db.scalar(select(func.coalesce(func.sum(LlmCall.estimated_cost), 0.0))) or 0.0
    day = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    mine = db.scalar(select(func.coalesce(func.sum(LlmCall.estimated_cost), 0.0)).where(LlmCall.user_id == user_id, LlmCall.created_at >= day)) or 0.0
    rem_p, rem_u = lim["project_usd"] - total, lim["user_daily_usd"] - mine
    shares = [r / cap if cap > 0 else 0.0 for r, cap in ((rem_p, lim["project_usd"]), (rem_u, lim["user_daily_usd"]))]
    return {**lim, "project_spent_usd": total, "user_spent_today_usd": mine, "remaining_usd": max(0.0, min(rem_p, rem_u)), "remaining_share": max(0.0, min(shares))}


def reserve(row: dict) -> int | None:
    """Atomically check the budget and insert a pending call row holding the estimated cost. None = over budget."""
    with _lock, SessionLocal() as db:
        cost = row.get("estimated_cost", 0.0)
        if cost > 0 and cost > status(db, row.get("user_id"))["remaining_usd"]:
            return None
        call = LlmCall(**{**row, "status": "pending"})
        db.add(call)
        db.commit()
        return call.call_id


def settle(call_id: int, **kw) -> None:
    with SessionLocal() as db:
        db.query(LlmCall).filter(LlmCall.call_id == call_id).update(kw)
        db.commit()


def record(row: dict) -> None:
    with SessionLocal() as db:
        db.add(LlmCall(**row))
        db.commit()
