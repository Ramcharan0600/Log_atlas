"""Authentication, model gateway, AI workflows, remediation actions, budget and audit endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import budget, workflows
from app.ai.playbook import playbook_for
from app.ai.prompts import GUARD, PROMPTS
from app.ai.registry import all_models, availability, get_model
from app.ai.schemas import SCHEMAS
from app.ai.selector import ECONOMY_THRESHOLD, TASKS, select as select_models
from app.core.auth import LOCAL_USERNAME, check_role, current_user, hash_password, issue_token, require, verify_password
from app.core.config import get_settings
from app.database.session import get_db
from app.models import Account, AiRun, AnalysisJob, Anomaly, AuditEvent, Budget, Cluster, LlmCall, RemediationAction, SolutionRecord
from app.pipelines.preprocessing.normalizer import MASK_RULES, mask_sensitive
from app.schemas import ActionCreate, BudgetUpdate, Closure, CompareRequest, Credentials, Decision, IncidentRequest, ModelChoice, RoleChange
from app.services import actions as act
from app.services.audit import audit

router = APIRouter(prefix="/api")


def iso(d):
    return d.isoformat() if d else None


# ---------- authentication ------------------------------------------------------------------------
def user_out(u: Account) -> dict:
    return {"id": u.account_id, "username": u.username, "role": u.role}


@router.post("/auth/register", status_code=201)
def register(body: Credentials, db: Session = Depends(get_db)):
    st = get_settings()
    if db.scalar(select(Account).where(func.lower(Account.username) == body.username.lower())) or (st.admin_password and body.username.lower() == st.admin_username.lower()):
        raise HTTPException(409, "That username is taken")
    # without a configured admin password the very first account becomes the admin; everyone else starts read-only
    first = not st.admin_password and not db.scalar(select(func.count()).select_from(Account).where(Account.username != LOCAL_USERNAME))
    u = Account(username=body.username, password_hash=hash_password(body.password), role="admin" if first else "viewer")
    db.add(u)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, "That username is taken") from e
    audit("user_registered", u.username, entity="account", entity_id=u.account_id, detail={"role": u.role})
    return {"token": issue_token(u.account_id), "user": user_out(u)}


@router.post("/auth/login")
def login(body: Credentials, db: Session = Depends(get_db)):
    u = db.scalar(select(Account).where(Account.username == body.username))
    if not u or not verify_password(body.password, u.password_hash):
        audit("login", body.username, outcome="rejected")
        raise HTTPException(401, "Wrong username or password")
    return {"token": issue_token(u.account_id), "user": user_out(u)}


@router.get("/auth/me")
def me(user: Account = Depends(current_user)):
    return {**user_out(user), "auth_enabled": get_settings().auth_enabled}


@router.get("/auth/users")
def users(_: Account = Depends(require("admin")), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(Account).order_by(Account.account_id))]


@router.put("/auth/users/{account_id}/role")
def set_role(account_id: int, body: RoleChange, admin: Account = Depends(require("admin")), db: Session = Depends(get_db)):
    u = db.get(Account, account_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.account_id == admin.account_id:
        raise HTTPException(409, "You cannot change your own role")
    old, u.role = u.role, body.role
    db.commit()
    audit("role_changed", admin.username, entity="account", entity_id=account_id, detail={"from": old, "to": body.role})
    return user_out(u)


# ---------- models, budget, usage, audit ----------------------------------------------------------
@router.get("/models")
def models(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    st = get_settings()
    b = budget.status(db, user.account_id)
    items = []
    for m in all_models():
        ok, why = availability(m)
        items.append({"key": m.key, "label": m.label, "provider": m.provider, "model": m.model, "open_weight": m.open_weight, "quality": m.quality, "speed": m.speed,
                      "context_tokens": m.context_tokens, "price_in_per_m": m.price_in, "price_out_per_m": m.price_out, "available": ok, "unavailable_reason": why or None})
    auto = {}
    for task in TASKS:
        c, _ = select_models(task, 2000, remaining_usd=b["remaining_usd"], remaining_share=b["remaining_share"])
        auto[task] = {"model": c[0]["spec"].key, "reason": c[0]["reason"]} if c else None
    return {"models": items, "auto_choice": auto, "tasks": {k: v.__dict__ for k, v in TASKS.items()}, "economy_threshold": ECONOMY_THRESHOLD,
            "fault_injection": st.allow_fault_injection and user.role == "admin", "max_evidence_tokens": st.max_evidence_tokens}


@router.get("/ai/prompts")
def prompts(_: Account = Depends(current_user)):
    return {"guard": GUARD, "prompts": {k: {**v, "json_schema": SCHEMAS[v["schema"]].model_json_schema()} for k, v in PROMPTS.items()}}


@router.get("/budget")
def get_budget(user: Account = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(LlmCall.model, func.count(), func.sum(LlmCall.input_tokens), func.sum(LlmCall.output_tokens), func.sum(LlmCall.estimated_cost),
                             func.sum(case((LlmCall.status == "cached", 1), else_=0)), func.sum(case((LlmCall.status.in_(["error", "invalid_output"]), 1), else_=0)),
                             func.avg(case((LlmCall.latency_ms > 0, LlmCall.latency_ms)))).group_by(LlmCall.model)).all()
    usage = [{"model": r[0], "calls": r[1], "input_tokens": r[2] or 0, "output_tokens": r[3] or 0, "estimated_cost_usd": r[4] or 0.0, "cache_hits": r[5] or 0,
              "failed": r[6] or 0, "avg_latency_ms": round(r[7]) if r[7] else None} for r in rows]
    return {**budget.status(db, user.account_id), "usage": usage}


@router.put("/budget")
def set_budget(body: BudgetUpdate, admin: Account = Depends(require("admin")), db: Session = Depends(get_db)):
    row = db.get(Budget, 1) or Budget(budget_id=1)
    row.project_limit_usd, row.user_daily_limit_usd, row.updated_by = body.project_limit_usd, body.user_daily_limit_usd, admin.username
    db.add(row)
    db.commit()
    audit("budget_changed", admin.username, entity="budget", entity_id=1, detail=body.model_dump())
    return budget.status(db, admin.account_id)


def call_out(c: LlmCall) -> dict:
    return {k: getattr(c, k) for k in ("call_id", "run_id", "task", "provider", "model", "selection_reason", "prompt_version", "attempt", "status", "error_type",
                                       "error_detail", "input_tokens", "output_tokens", "estimated_cost", "latency_ms", "cached")} | {"created_at": iso(c.created_at)}


@router.get("/ai/calls")
def calls(run_id: int | None = None, limit: int = Query(100, ge=1, le=500), _: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    q = select(LlmCall)
    if run_id is not None:
        q = q.where(LlmCall.run_id == run_id)
    return [call_out(c) for c in db.scalars(q.order_by(LlmCall.call_id.desc()).limit(limit))]


@router.get("/ai/audit")
def audit_log(limit: int = Query(100, ge=1, le=500), _: Account = Depends(require("admin")), db: Session = Depends(get_db)):
    return [{"id": e.event_id, "user": e.username, "event": e.event, "entity": e.entity, "entity_id": e.entity_id, "outcome": e.outcome, "detail": e.detail,
             "created_at": iso(e.created_at)} for e in db.scalars(select(AuditEvent).order_by(AuditEvent.event_id.desc()).limit(limit))]


# ---------- runs ----------------------------------------------------------------------------------
def run_out(r: AiRun, brief: bool = False) -> dict:
    d = {"id": r.run_id, "kind": r.kind, "status": r.status, "job_id": r.job_id, "anomaly_id": r.anomaly_id, "error": r.error, "created_at": iso(r.created_at)}
    return d if brief else {**d, "stages": r.stages, "result": r.result, "request": r.request}


@router.get("/ai/runs")
def runs(job_id: int | None = None, kind: str | None = None, limit: int = Query(30, ge=1, le=200), _: Account = Depends(current_user), db: Session = Depends(get_db)):
    q = select(AiRun)
    if job_id is not None:
        q = q.where(AiRun.job_id == job_id)
    if kind:
        q = q.where(AiRun.kind == kind)
    return [run_out(r, brief=True) for r in db.scalars(q.order_by(AiRun.run_id.desc()).limit(limit))]


@router.get("/ai/runs/{run_id}")
def run_detail(run_id: int, _: Account = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(AiRun, run_id)
    if not r:
        raise HTTPException(404, "Run not found")
    return run_out(r)


def _check_choice(body: ModelChoice, user: Account) -> dict:
    if body.model_mode == "manual":
        if not body.generator and not body.verifier:
            raise HTTPException(422, "Manual selection needs at least one chosen model")
        for key in (body.generator, body.verifier):
            if key and not get_model(key):
                raise HTTPException(422, f"Unknown model '{key}'")
        if body.generator and body.generator == body.verifier:
            raise HTTPException(422, "The verifier must be a different model from the generator")
    if body.default_model and not get_model(body.default_model):
        raise HTTPException(422, f"Unknown default model '{body.default_model}'")
    if body.simulate:
        if not get_settings().allow_fault_injection:
            raise HTTPException(403, "Fault injection is disabled on this server")
        check_role(user, "admin", "fault injection")
    return {k: getattr(body, k) for k in ModelChoice.model_fields}


def _anomaly(db: Session, job_id: int, anomaly_id: int) -> Anomaly:
    job = db.get(AnalysisJob, job_id)
    a = db.get(Anomaly, anomaly_id)
    if not job or not a or a.job_id != job_id:
        raise HTTPException(404, "Anomaly not found")
    if job.status != "completed":
        raise HTTPException(409, f"Analysis is {job.status}")
    return a


def _no_duplicate(db: Session, user: Account, kind: str, job_id: int, anomaly_id: int | None) -> None:
    busy = db.scalar(select(AiRun).where(AiRun.kind == kind, AiRun.job_id == job_id, AiRun.anomaly_id == anomaly_id, AiRun.user_id == user.account_id,
                                         AiRun.status.in_(["queued", "running"])))
    if busy:
        raise HTTPException(409, f"Run #{busy.run_id} for this request is still in progress")


# ---------- solutions -----------------------------------------------------------------------------
def solution_out(s: SolutionRecord) -> dict:
    return {"id": s.solution_id, "run_id": s.run_id, "job_id": s.job_id, "anomaly_id": s.anomaly_id, "content": s.content, "review": s.review,
            "comparison": s.comparison, "rules": s.rules, "outcome": s.outcome, "effective_risk": s.effective_risk, "generator_model": s.generator_model,
            "verifier_model": s.verifier_model, "created_at": iso(s.created_at)}


@router.get("/analysis/{job_id}/anomalies/{anomaly_id}/solutions")
def anomaly_solutions(job_id: int, anomaly_id: int, _: Account = Depends(current_user), db: Session = Depends(get_db)):
    """Rule-based guidance (always available) plus every verified AI proposal for this anomaly."""
    a = _anomaly(db, job_id, anomaly_id)
    c = db.scalar(select(Cluster).where(Cluster.job_id == job_id, Cluster.local_id == a.cluster_id)) if a.cluster_id is not None else None
    text = f"{(c.details or {}).get('template', '')} {' '.join((c.details or {}).get('representatives', [])[:2])}" if c else a.detection_reason
    sols = db.scalars(select(SolutionRecord).where(SolutionRecord.job_id == job_id, SolutionRecord.anomaly_id == anomaly_id).order_by(SolutionRecord.solution_id.desc()).limit(5))
    active = db.scalar(select(AiRun).where(AiRun.kind == "solution", AiRun.job_id == job_id, AiRun.anomaly_id == anomaly_id).order_by(AiRun.run_id.desc()))
    acts = db.scalars(select(RemediationAction).where(RemediationAction.job_id == job_id, RemediationAction.anomaly_id == anomaly_id).order_by(RemediationAction.action_id.desc()))
    return {"playbook": playbook_for(text), "solutions": [solution_out(s) for s in sols], "latest_run": run_out(active) if active else None,
            "actions": [action_out(x) for x in acts]}


@router.post("/analysis/{job_id}/anomalies/{anomaly_id}/solutions", status_code=202)
def propose_solution(job_id: int, anomaly_id: int, body: ModelChoice, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    _anomaly(db, job_id, anomaly_id)
    request = _check_choice(body, user)
    _no_duplicate(db, user, "solution", job_id, anomaly_id)
    rid = workflows.create_run("solution", user.account_id, job_id, request, anomaly_id)
    audit("solution_requested", user.username, entity="run", entity_id=rid, detail={k: v for k, v in request.items() if v})
    workflows.submit(rid)
    return {"run_id": rid}


@router.get("/solutions/{solution_id}")
def solution_detail(solution_id: int, _: Account = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(SolutionRecord, solution_id)
    if not s:
        raise HTTPException(404, "Solution not found")
    return solution_out(s)


@router.post("/analysis/{job_id}/compare", status_code=202)
def compare_models(job_id: int, body: CompareRequest, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    _anomaly(db, job_id, body.anomaly_id)
    unknown = [m for m in body.models if not get_model(m)]
    if unknown or len(set(body.models)) != len(body.models):
        raise HTTPException(422, f"Choose distinct known models; unknown: {unknown}")
    _no_duplicate(db, user, "compare", job_id, body.anomaly_id)
    rid = workflows.create_run("compare", user.account_id, job_id, {"models": body.models}, body.anomaly_id)
    audit("comparison_requested", user.username, entity="run", entity_id=rid, detail={"models": body.models})
    workflows.submit(rid)
    return {"run_id": rid}


# ---------- AI log analysis -----------------------------------------------------------------------
@router.post("/analysis/{job_id}/ai-analysis", status_code=202)
def ai_analysis(job_id: int, body: ModelChoice, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    job = db.get(AnalysisJob, job_id)
    if not job:
        raise HTTPException(404, "Analysis job not found")
    if job.status != "completed":
        raise HTTPException(409, f"Analysis is {job.status}")
    request = _check_choice(body, user)
    _no_duplicate(db, user, "analysis", job_id, None)
    rid = workflows.create_run("analysis", user.account_id, job_id, request)
    audit("ai_analysis_requested", user.username, entity="run", entity_id=rid, detail={k: v for k, v in request.items() if v})
    workflows.submit(rid)
    return {"run_id": rid}


# ---------- incidents -----------------------------------------------------------------------------
@router.post("/incidents", status_code=202)
def report_incident(body: IncidentRequest, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    job = db.get(AnalysisJob, body.job_id)
    if not job or job.status != "completed":
        raise HTTPException(404, "Choose a completed analysis")
    request = _check_choice(body, user)
    request["description"] = mask_sensitive(body.description, list(MASK_RULES))  # masked before it is stored or sent anywhere
    request["overrides"] = body.overrides.model_dump(exclude_none=True)
    _no_duplicate(db, user, "incident", body.job_id, None)
    rid = workflows.create_run("incident", user.account_id, body.job_id, request)
    audit("incident_reported", user.username, entity="run", entity_id=rid, detail={"characters": len(body.description)})
    workflows.submit(rid)
    return {"run_id": rid}


# ---------- remediation actions -------------------------------------------------------------------
def action_out(a: RemediationAction) -> dict:
    return {k: getattr(a, k) for k in ("action_id", "solution_id", "job_id", "anomaly_id", "title", "steps", "rollback_plan", "risk_level", "status", "requires_role",
                                       "requested_by", "decided_by", "decision_note")} | {"created_at": iso(a.created_at), "decided_at": iso(a.decided_at),
                                                                                         "closed_at": iso(a.closed_at)}


@router.get("/actions")
def list_actions(job_id: int | None = None, status: str | None = None, _: Account = Depends(current_user), db: Session = Depends(get_db)):
    q = select(RemediationAction)
    if job_id is not None:
        q = q.where(RemediationAction.job_id == job_id)
    if status:
        q = q.where(RemediationAction.status == status)
    return [action_out(a) for a in db.scalars(q.order_by(RemediationAction.action_id.desc()).limit(200))]


@router.post("/solutions/{solution_id}/actions", status_code=201)
def create_action(solution_id: int, body: ActionCreate, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    a, replayed = act.create_action(db, user, solution_id, body.idempotency_key)
    return {**action_out(a), "replayed": replayed}


@router.post("/actions/{action_id}/decision")
def decide(action_id: int, body: Decision, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    return action_out(act.decide(db, user, action_id, body.approve, body.confirm, body.note))


@router.post("/actions/{action_id}/close")
def close_action(action_id: int, body: Closure, user: Account = Depends(require("engineer")), db: Session = Depends(get_db)):
    return action_out(act.close(db, user, action_id, body.result, body.note))
