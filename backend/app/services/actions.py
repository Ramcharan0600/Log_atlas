"""Deterministic business logic for remediation actions. Actions are recorded and tracked; nothing is executed on any server."""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import RANK
from app.models import Account, RemediationAction, SolutionRecord
from app.services.audit import audit


def _reject(user: Account, event: str, code: int, message: str, entity: str, entity_id: int):
    audit(event, user.username, entity=entity, entity_id=entity_id, outcome="rejected", detail={"reason": message, "http_status": code})
    raise HTTPException(code, message)


def create_action(db: Session, user: Account, solution_id: int, idempotency_key: str) -> tuple[RemediationAction, bool]:
    """Returns (action, replayed). Replaying the same idempotency key never creates a second action."""
    existing = db.scalar(select(RemediationAction).where(RemediationAction.idempotency_key == idempotency_key))
    if existing:
        if existing.solution_id != solution_id or existing.requested_by != user.username:
            _reject(user, "action_create", 409, "This idempotency key was already used for a different request", "solution", solution_id)
        audit("action_create_replayed", user.username, entity="action", entity_id=existing.action_id)
        return existing, True
    sol = db.get(SolutionRecord, solution_id)
    if not sol:
        raise HTTPException(404, "Solution not found")
    if sol.outcome == "blocked":
        failed = "; ".join(f"{r['rule']}: {r['detail']}" for r in sol.rules if not r["passed"] and r["on_failure"] == "blocked")
        _reject(user, "action_create", 422, f"Business rules reject this recommendation. {failed}", "solution", solution_id)
    open_key = f"{sol.job_id}:{sol.anomaly_id}"
    if db.scalar(select(RemediationAction).where(RemediationAction.open_key == open_key)):
        _reject(user, "action_create", 409, "An open action already exists for this anomaly; close or reject it first", "solution", solution_id)
    needs_admin = sol.effective_risk in ("high", "critical") or sol.outcome == "needs_review"
    action = RemediationAction(
        solution_id=solution_id, job_id=sol.job_id, anomaly_id=sol.anomaly_id, title=sol.content["probable_cause"][:300],
        steps=sol.content["remediation_steps"], rollback_plan=sol.content["rollback_plan"], risk_level=sol.effective_risk,
        requires_role="admin" if needs_admin else "engineer", requested_by=user.username, idempotency_key=idempotency_key, open_key=open_key)
    db.add(action)
    try:
        db.commit()
    except IntegrityError:  # lost a race on one of the unique keys
        db.rollback()
        _reject(user, "action_create", 409, "A matching action was created at the same time", "solution", solution_id)
    audit("action_created", user.username, entity="action", entity_id=action.action_id,
          detail={"solution_id": solution_id, "risk": action.risk_level, "requires_role": action.requires_role})
    return action, False


def _get(db: Session, action_id: int) -> RemediationAction:
    a = db.get(RemediationAction, action_id)
    if not a:
        raise HTTPException(404, "Action not found")
    return a


def _transition(db: Session, user: Account, action: RemediationAction, expected: str, values: dict) -> RemediationAction:
    """Compare-and-set so two simultaneous requests cannot both succeed."""
    done = db.execute(update(RemediationAction).where(RemediationAction.action_id == action.action_id, RemediationAction.status == expected).values(**values))
    if done.rowcount != 1:
        db.rollback()
        _reject(user, "action_transition", 409, "The action changed in the meantime", "action", action.action_id)
    db.commit()
    db.refresh(action)
    return action


def decide(db: Session, user: Account, action_id: int, approve: bool, confirm: bool, note: str) -> RemediationAction:
    a = _get(db, action_id)
    if a.status != "pending_approval":
        _reject(user, "action_decision", 409, f"The action is already {a.status}", "action", action_id)
    if RANK[user.role] < RANK[a.requires_role]:
        _reject(user, "action_decision", 403, f"This {a.risk_level}-risk action needs the '{a.requires_role}' role", "action", action_id)
    if approve and a.risk_level in ("high", "critical") and a.requested_by == user.username:
        _reject(user, "action_decision", 403, "High and critical risk actions must be approved by someone other than the requester", "action", action_id)
    if not confirm:
        _reject(user, "action_decision", 400, "Explicit confirmation is required", "action", action_id)
    values = {"status": "approved" if approve else "rejected", "decided_by": user.username, "decision_note": note, "decided_at": datetime.utcnow()}
    if not approve:
        values["open_key"] = None
    a = _transition(db, user, a, "pending_approval", values)
    audit(f"action_{a.status}", user.username, entity="action", entity_id=action_id, detail={"note": note})
    return a


def close(db: Session, user: Account, action_id: int, result: str, note: str) -> RemediationAction:
    a = _get(db, action_id)
    if a.status != "approved":
        _reject(user, "action_close", 409, f"Only approved actions can be closed; this one is {a.status}", "action", action_id)
    a = _transition(db, user, a, "approved", {"status": result, "closed_at": datetime.utcnow(), "open_key": None, "decision_note": note or a.decision_note})
    audit(f"action_{result}", user.username, entity="action", entity_id=action_id, detail={"note": note})
    return a
