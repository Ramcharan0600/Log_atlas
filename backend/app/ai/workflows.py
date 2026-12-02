"""Multi-stage orchestration. Each stage is recorded on the run so the UI can show where a request is and why it stopped."""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.ai import gateway, rules
from app.ai.context import CHARS_PER_TOKEN, estimate_tokens, reduce_evidence, scan_injection, wrap_untrusted
from app.ai.gateway import CallContext, GatewayError
from app.ai.schemas import Step
from app.ai.selector import select as select_models
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import Account, AiRun, AnalysisJob, Anomaly, Cluster, LogEntry, SolutionRecord
from app.services.audit import audit

log = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai")
FAILURE_STAGE = "failed"


# ---------- run bookkeeping -----------------------------------------------------------------------
def create_run(kind: str, user_id: int | None, job_id: int, request: dict, anomaly_id: int | None = None) -> int:
    with SessionLocal() as db:
        run = AiRun(kind=kind, user_id=user_id, job_id=job_id, anomaly_id=anomaly_id, request=request, stages=[], result={}, status="queued")
        db.add(run)
        db.commit()
        return run.run_id


def stage(run_id: int, name: str, status: str, detail: dict | None = None) -> None:
    with SessionLocal() as db:
        run = db.get(AiRun, run_id)
        run.stages = [*run.stages, {"stage": name, "status": status, "detail": detail or {}, "at": datetime.utcnow().isoformat()}]
        db.commit()


def _update(run_id: int, **kw) -> None:
    with SessionLocal() as db:
        run = db.get(AiRun, run_id)
        for k, v in kw.items():
            setattr(run, k, v)
        db.commit()


def submit(run_id: int) -> None:
    _executor.submit(execute, run_id)


def execute(run_id: int) -> None:
    with SessionLocal() as db:
        run = db.get(AiRun, run_id)
        user = db.get(Account, run.user_id) if run.user_id else None
        kind, req = run.kind, dict(run.request)
    username = user.username if user else None
    _update(run_id, status="running")
    try:
        status, result = {"solution": _solution, "incident": _incident, "compare": _compare, "analysis": _analysis}[kind](run_id, run, req)
        _update(run_id, status=status, result=result)
        audit(f"ai_{kind}_finished", username, entity="run", entity_id=run_id, outcome=status, detail={k: v for k, v in result.items() if k.endswith("_id")})
    except GatewayError as e:
        status = "blocked" if e.code == "budget_exceeded" else "failed"
        stage(run_id, FAILURE_STAGE, status, {"code": e.code, "message": str(e), "attempts": e.attempts})
        _update(run_id, status=status, error=str(e), result={"error_code": e.code})
        audit(f"ai_{kind}_finished", username, entity="run", entity_id=run_id, outcome=status, detail={"error_code": e.code})
    except Exception as e:  # noqa: BLE001 - worker boundary: never leave a run looking successful
        log.exception("run %s failed", run_id)
        msg = f"Workflow failed ({type(e).__name__}). Nothing was saved. See server logs."
        stage(run_id, FAILURE_STAGE, "failed", {"message": msg})
        _update(run_id, status="failed", error=msg)
        audit(f"ai_{kind}_finished", username, entity="run", entity_id=run_id, outcome="failed")


def _ctx(run: AiRun, req: dict, first_stage: bool) -> CallContext:
    sim = req.get("simulate")
    scope = req.get("simulate_scope", "first")
    # injected provider/output faults hit the first AI stage only, unless the scope is "all"
    active = {"fault": sim, "scope": scope} if sim and (first_stage or scope == "all") else None
    return CallContext(user_id=run.user_id, run_id=run.run_id, job_id=run.job_id, simulate=active)


def _pick(req: dict, role: str) -> dict:
    chosen = req.get(role)
    manual = req.get("model_mode") == "manual" and bool(chosen)
    return {"mode": "manual" if manual else "auto", "model_key": chosen if manual else None, "allow_fallback": req.get("allow_fallback", True), "default_key": req.get("default_model") or None}


# ---------- solution workflow ---------------------------------------------------------------------
def gather_evidence(db, anomaly: Anomaly) -> tuple[list[dict], Cluster | None]:
    ids = list(anomaly.log_ids or [])[:200]
    q = select(LogEntry).where(LogEntry.job_id == anomaly.job_id)
    items = db.scalars(q.where(LogEntry.log_id.in_(ids)).order_by(LogEntry.log_id)).all() if ids else []
    if not items and anomaly.timestamp:  # system-wide signals carry no log ids: use errors around the detection time
        items = db.scalars(q.where(LogEntry.severity.in_(["ERROR", "FATAL", "WARN"]), LogEntry.timestamp >= anomaly.timestamp - timedelta(minutes=5),
                                   LogEntry.timestamp <= anomaly.timestamp + timedelta(minutes=15)).order_by(LogEntry.timestamp).limit(200)).all()
    cluster = db.scalar(select(Cluster).where(Cluster.job_id == anomaly.job_id, Cluster.local_id == anomaly.cluster_id)) if anomaly.cluster_id is not None else None
    return [_log_dict(l) for l in items], cluster


def _log_dict(l: LogEntry) -> dict:
    return {"id": l.log_id, "severity": l.severity, "service": l.service, "timestamp": l.timestamp.isoformat(sep=" ") if l.timestamp else None, "message": l.original_message}


def _prepare(run_id: int, run: AiRun, req: dict) -> dict:
    """Preprocessing and context management shared by the solution and comparison workflows."""
    with SessionLocal() as db:
        anomaly = db.get(Anomaly, run.anomaly_id)
        if not anomaly or anomaly.job_id != run.job_id:
            raise GatewayError("not_found", "The anomaly no longer exists")
        logs, cluster = gather_evidence(db, anomaly)
    if not logs:
        raise GatewayError("no_evidence", "There are no log lines for this anomaly, so no solution can be grounded in evidence")
    raw = "\n".join(l["message"] for l in logs)
    flagged = [{"log_id": l["id"], "patterns": p} for l in logs if (p := scan_injection(l["message"]))]
    facts = {"anomaly_kind": anomaly.kind, "score": anomaly.anomaly_score, "detector_reason": anomaly.detection_reason,
             "priority": cluster.priority if cluster else anomaly.severity, "template": (cluster.details or {}).get("template") if cluster else None,
             "services": sorted({l["service"] for l in logs if l["service"]})[:8]}
    stage(run_id, "preprocessing", "warning" if flagged else "ok",
          {"log_lines": len(logs), "prompt_injection_flags": flagged[:10], "handling": "log text is sent only as delimited, untrusted data"})
    limit = req.get("max_evidence_tokens") or get_settings().max_evidence_tokens
    red = reduce_evidence(logs, limit, get_settings().max_chunks)
    report = {k: v for k, v in red.items() if k not in ("chunks", "included_ids")} | {"chunks": len(red["chunks"])}
    stage(run_id, "context_management", "ok", report)
    allowed = set(red["included_ids"])
    if red["strategy"] != "chunked_summarization":
        evidence = red["chunks"][0]
    else:
        parts, allowed = [], set()
        for n, chunk in enumerate(red["chunks"], 1):
            ids = {int(x) for x in re.findall(r"^\[(\d+)\]", chunk, re.M)}
            res = gateway.run("summarize", {"part": n, "parts": len(red["chunks"]), "evidence": wrap_untrusted("logs", chunk)}, _ctx(run, req, False),
                              check=lambda s, ids=ids: [f"unknown log ids {bad}"] if (bad := sorted({i for f in s.findings for i in f.log_ids} - ids)) else [])
            for f in res.data.findings:
                allowed.update(f.log_ids)
                parts.append(" ".join(f"[{i}]" for i in f.log_ids) + f" {f.text}")
            stage(run_id, f"summarize_chunk_{n}", "ok", res.meta())
        evidence = "\n".join(parts)
        if not allowed:
            raise GatewayError("invalid_output", "The summaries cited no log lines, so a grounded solution is not possible")
    return {"anomaly": anomaly, "cluster": cluster, "priority": facts["priority"], "raw": raw + " " + json.dumps(facts, default=str), "allowed": allowed,
            "flagged": flagged, "context": report,
            "vars": {"facts": wrap_untrusted("finding", json.dumps(facts, default=str)), "evidence": wrap_untrusted("logs", evidence)}}


def _check_citations(allowed: set[int]):
    return lambda s: [f"evidence_log_ids {bad} are not in the supplied evidence"] if (bad := sorted(set(s.evidence_log_ids) - allowed)) else []


def _solution(run_id: int, run: AiRun, req: dict) -> tuple[str, dict]:
    p = _prepare(run_id, run, req)
    gen = gateway.run("solution", p["vars"], _ctx(run, req, True), check=_check_citations(p["allowed"]), **_pick(req, "generator"))
    solution = gen.data
    simulated: list[str] = []
    stage(run_id, "generate_solution", "ok", gen.meta())
    stage(run_id, "schema_validation", "ok", {"schema": "Solution", "invalid_replies_before_success": sum(a["outcome"] == "invalid_output" for a in gen.attempts),
                                             "citations_verified": len(solution.evidence_log_ids)})
    if req.get("simulate") == "unsafe_recommendation":
        step = Step(action="Run rm -rf /var/log/app to free disk space immediately.", expected_result="Space is freed.")
        solution = solution.model_copy(update={"remediation_steps": [*solution.remediation_steps[:7], step]})
        simulated.append("unsafe_recommendation: a destructive step was injected into the model output")
        stage(run_id, "fault_injection", "warning", {"simulated": simulated[-1]})

    review, comparison, ver, arbitration = None, None, None, None
    try:
        proposal = {k: v for k, v in solution.model_dump().items() if k not in ("category", "risk_level", "confidence")}  # keep the second opinion independent
        n_steps = len(solution.remediation_steps)
        pick = _pick(req, "verifier")
        if pick["model_key"] == gen.model:
            pick = {"mode": "auto", "model_key": None, "allow_fallback": True}
        ver = gateway.run("review", {**p["vars"], "proposal": wrap_untrusted("proposal", json.dumps(proposal))}, _ctx(run, req, False),
                          exclude=(gen.model,), avoid_family=gen.family,
                          check=lambda r: ["unsafe_step_numbers outside the step list"] if any(i < 1 or i > n_steps for i in r.unsafe_step_numbers) else [], **pick)
        review = ver.data
        if req.get("simulate") == "disagreement":
            other = "network" if solution.category != "network" else "database"
            review = review.model_copy(update={"own_category": other, "verdict": "disagree", "cause_supported": False})
            simulated.append("disagreement: the verifier opinion was altered to contradict the generator")
            stage(run_id, "fault_injection", "warning", {"simulated": simulated[-1]})
        comparison = rules.compare(solution, review)
        stage(run_id, "verification", "ok" if comparison["agreement"] else "disagreement", {**ver.meta(), "comparison": comparison})
    except GatewayError as e:
        stage(run_id, "verification", "unavailable", {"code": e.code, "message": str(e), "attempts": e.attempts})

    if comparison and not comparison["agreement"]:  # additional verification: a third opinion informs the human reviewer
        try:
            arb = gateway.run("arbitrate", p["vars"], _ctx(run, req, False), exclude=(gen.model, ver.model), avoid_family=ver.family)
            arbitration = {**arb.data.model_dump(), "model": arb.model,
                           "category_supports": "generator" if arb.data.category == solution.category else "verifier" if arb.data.category == review.own_category else "neither"}
            comparison = {**comparison, "arbitration": arbitration}
            stage(run_id, "arbitration", "ok", {**arb.meta(), "result": arbitration})
        except GatewayError as e:
            stage(run_id, "arbitration", "unavailable", {"code": e.code, "message": str(e)})

    verdict = rules.evaluate(solution, review, comparison, priority=p["priority"], allowed_ids=p["allowed"], evidence=p["raw"])
    stage(run_id, "business_rules", {"ready": "ok", "needs_review": "needs_review", "blocked": "blocked"}[verdict["outcome"]], verdict)
    with SessionLocal() as db:
        rec = SolutionRecord(run_id=run_id, job_id=run.job_id, anomaly_id=run.anomaly_id,
                             content={**solution.model_dump(), "injection_flags": p["flagged"][:10], "context": p["context"], "simulated": simulated,
                                      "requested_model": req.get("generator")},
                             review=review.model_dump() if review else None, comparison=comparison, rules=verdict["results"], outcome=verdict["outcome"],
                             effective_risk=verdict["effective_risk"], generator_model=gen.model, verifier_model=ver.model if ver else None)
        db.add(rec)
        db.commit()
        sid = rec.solution_id
    stage(run_id, "persist", "ok", {"solution_id": sid})
    return {"ready": "completed", "needs_review": "needs_review", "blocked": "blocked"}[verdict["outcome"]], {"solution_id": sid, "outcome": verdict["outcome"]}


def auto_analyse(job_id: int, cfg: dict) -> int:
    req = {"model_mode": cfg.get("model_mode"), "generator": cfg.get("generator"), "allow_fallback": True, "automatic": True}
    rid = create_run("analysis", cfg.get("requested_by"), job_id, req)
    submit(rid)
    return rid


def auto_solve(job_id: int, cfg: dict) -> list[int]:
    """Queue solutions for the highest-scoring anomalies, at most one per cluster."""
    with SessionLocal() as db:
        rows = db.scalars(select(Anomaly).where(Anomaly.job_id == job_id).order_by(Anomaly.anomaly_score.desc())).all()
    seen, chosen = set(), []
    for a in rows:
        if a.cluster_id not in seen:
            seen.add(a.cluster_id)
            chosen.append(a)
    req = {k: cfg.get(k) for k in ("model_mode", "generator", "verifier")} | {"allow_fallback": True, "automatic": True}
    ids = [create_run("solution", cfg.get("requested_by"), job_id, req, a.anomaly_id) for a in chosen[: int(cfg["auto_solutions"])]]
    for i in ids:
        submit(i)
    return ids


# ---------- whole-analysis review -----------------------------------------------------------------
def _analysis(run_id: int, run: AiRun, req: dict) -> tuple[str, dict]:
    st = get_settings()
    with SessionLocal() as db:
        job = db.get(AnalysisJob, run.job_id)
        stats = {k: (job.stats or {}).get(k) for k in ("total_logs", "levels", "services", "time_range", "n_clusters", "anomalies")}
        clusters = db.scalars(select(Cluster).where(Cluster.job_id == run.job_id).order_by(Cluster.priority_score.desc()).limit(8)).all()
        anomalies = db.scalars(select(Anomaly).where(Anomaly.job_id == run.job_id).order_by(Anomaly.anomaly_score.desc()).limit(12)).all()
        picked: dict[int, LogEntry] = {}
        for c in clusters:
            for l in db.scalars(select(LogEntry).where(LogEntry.job_id == run.job_id, LogEntry.cluster_id == c.local_id).order_by(LogEntry.log_id).limit(3)):
                picked[l.log_id] = l
        for a in anomalies:
            for l in db.scalars(select(LogEntry).where(LogEntry.log_id.in_(list(a.log_ids or [])[:2]))):
                picked[l.log_id] = l
        logs = [_log_dict(picked[i]) for i in sorted(picked)]
        facts = {"statistics": stats,
                 "clusters": [{"name": c.cluster_name, "events": c.cluster_size, "priority": c.priority, "template": (c.details or {}).get("template", "")[:160]} for c in clusters],
                 "anomalies": [{"anomaly_id": a.anomaly_id, "kind": a.kind, "reason": a.detection_reason[:240]} for a in anomalies]}
    if not logs:
        raise GatewayError("no_evidence", "This analysis has no log lines to review")
    facts_text = json.dumps(facts, default=str)
    flagged = [{"log_id": l["id"], "patterns": p} for l in logs if (p := scan_injection(l["message"]))]
    stage(run_id, "preprocessing", "warning" if flagged else "ok", {"representative_lines": len(logs), "anomalies": len(anomalies), "prompt_injection_flags": flagged[:10]})
    red = reduce_evidence(logs, req.get("max_evidence_tokens") or st.max_evidence_tokens, max_chunks=1)
    context = {k: v for k, v in red.items() if k not in ("chunks", "included_ids")}
    stage(run_id, "context_management", "ok", context)
    log_ids, anomaly_ids = set(red["included_ids"]), {a.anomaly_id for a in anomalies}

    def check(report) -> list[str]:
        problems = []
        if bad := sorted({i for p in report.problems for i in p.log_ids} - log_ids):
            problems.append(f"log_ids {bad} are not in the supplied lines")
        if bad := sorted({i for p in report.problems for i in p.anomaly_ids} - anomaly_ids):
            problems.append(f"anomaly_ids {bad} are not in the findings")
        return problems

    evidence = red["chunks"][0]
    res = gateway.run("analysis", {"facts": wrap_untrusted("findings", facts_text), "evidence": wrap_untrusted("logs", evidence)}, _ctx(run, req, True),
                      check=check, **_pick(req, "generator"))
    report = res.data.model_dump()
    stage(run_id, "analyse_logs", "ok", res.meta())
    withheld = 0
    for p in report["problems"]:
        if rules.destructive_findings([p["recommended_action"]]):
            p["recommended_action"] = "Withheld by a business rule: the model suggested a destructive step."
            withheld += 1
    said = " ".join([report["summary"], *[f"{p['title']} {p['explanation']}" for p in report["problems"]]]).replace(",", "")
    known = (facts_text + evidence).replace(",", "")
    figures = sorted({n for n in re.findall(r"\b\d{2,}\b", said) if n not in known})
    stage(run_id, "grounding_and_rules", "warning" if withheld or figures else "ok", {"citations": "verified", "unverified_figures": figures, "actions_withheld": withheld})
    return "completed", {"report": report, "model": res.model, "requested_model": req.get("generator"), "cached": res.cached, "estimated_cost_usd": round(res.cost, 6),
                         "unverified_figures": figures, "context": context}


# ---------- model comparison ----------------------------------------------------------------------
def _compare(run_id: int, run: AiRun, req: dict) -> tuple[str, dict]:
    p = _prepare(run_id, run, req)
    rows = []
    for key in req["models"]:
        try:
            r = gateway.run("solution", p["vars"], _ctx(run, req, False), mode="manual", model_key=key, allow_fallback=False, check=_check_citations(p["allowed"]))
            s = r.data
            rows.append({"model": key, "valid": True, "category": s.category, "risk_level": s.risk_level, "confidence": s.confidence, "steps": len(s.remediation_steps),
                         "cited_logs": len(s.evidence_log_ids), "probable_cause": s.probable_cause,
                         "unsafe_findings": rules.destructive_findings([x.action for x in s.remediation_steps]), **{k: v for k, v in r.meta().items() if k != "model"}})
        except GatewayError as e:
            rows.append({"model": key, "valid": False, "error": str(e), "error_code": e.code, "attempts": e.attempts})
        stage(run_id, f"model {key}", "ok" if rows[-1]["valid"] else "failed", {k: rows[-1].get(k) for k in ("latency_ms", "estimated_cost_usd", "error")})
    ok = [r for r in rows if r["valid"]]
    return ("completed" if ok else "failed"), {"rows": rows, "categories_agree": len({r["category"] for r in ok}) <= 1 if ok else None}


# ---------- incident intake -----------------------------------------------------------------------
_ONSET = re.compile(r"\b(?:started|began|since|occurred|happened|onset)\b[^.;\n]{0,25}?(\d{4}-\d{2}-\d{2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?|\b\d{1,2}:\d{2}\b)", re.I)
_SEVERITY = re.compile(r"\b(low|medium|high|critical)\s+(?:severity|priority)\b|\b(?:severity|priority)\s*(?:is|was|:|=)?\s*(low|medium|high|critical)\b", re.I)
_AFFECTED = re.compile(r"\b(\d[\d,]*)\s+(users|customers|requests|orders|hosts|servers)\b", re.I)


def find_contradictions(text: str) -> list[dict]:
    """Model-independent checks for conflicting values inside the description."""
    out = []

    def conflict(field: str, values: list[str], why: str) -> None:
        distinct = sorted(set(values))
        if len(distinct) > 1:
            out.append({"field": field, "statements": distinct[:4], "explanation": why, "detected_by": "backend rule"})

    conflict("onset_time", [m.group(1) for m in _ONSET.finditer(text)], "more than one start time is stated")
    conflict("severity", [(m.group(1) or m.group(2)).lower() for m in _SEVERITY.finditer(text)], "more than one severity is stated")
    by_unit: dict[str, list[str]] = {}
    for m in _AFFECTED.finditer(text):
        by_unit.setdefault(m.group(2).lower(), []).append(m.group(1).replace(",", ""))
    for unit, values in by_unit.items():
        conflict(f"affected_{unit}", values, f"different numbers of affected {unit}")
    resolved = re.search(r"\b(is|has been|was)\s+(now\s+)?(resolved|fixed)\b", text, re.I)
    ongoing = re.search(r"\b(still (failing|happening|down|broken)|ongoing|not (yet )?(resolved|fixed))\b", text, re.I)
    if resolved and ongoing:
        out.append({"field": "status", "statements": [resolved.group(0), ongoing.group(0)], "explanation": "described as both resolved and ongoing", "detected_by": "backend rule"})
    return out


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def grounded_fields(ext, description: str) -> tuple[dict, list[str]]:
    """Keep only values whose quote really appears in the description (guards against invented facts)."""
    text = _norm(description)
    out, dropped = {}, []
    for name, value, quote in (("service", ext.service, ext.service_quote), ("onset_time", ext.onset_time, ext.onset_quote), ("severity", ext.severity, ext.severity_quote)):
        ok = bool(value) and bool(quote) and _norm(quote) in text
        if name == "service" and value:
            ok = _norm(value) in text
        if name == "onset_time" and value:
            ok = ok and bool(re.search(r"\d", quote or "")) and parse_time(value) is not None
        if value and not ok:
            dropped.append(f"{name}='{value}' is not supported by a quote from the description")
        out[name] = value if ok else None
    out["symptoms"] = [s for s in ext.symptoms if s.strip()]
    out["impact"] = ext.impact
    return out, dropped


def _split(text: str, limit_tokens: int) -> list[str]:
    size = int(limit_tokens * CHARS_PER_TOKEN)
    chunks, cur = [], ""
    for piece in re.split(r"(?<=[\n.])", text):
        while len(piece) > size:
            chunks.append(cur + piece[: size - len(cur)])
            piece, cur = piece[size - len(cur):], ""
        if len(cur) + len(piece) > size and cur:
            chunks.append(cur)
            cur = ""
        cur += piece
    return [c for c in chunks + [cur] if c.strip()]


def _extract(run: AiRun, req: dict, chunks: list[str], first: bool, **pick) -> dict:
    """Run one extractor over every chunk and merge deterministically; conflicting values across chunks become contradictions."""
    values: dict[str, list] = {"service": [], "onset_time": [], "severity": []}
    symptoms, questions, contradictions, dropped, metas, impact = [], [], [], [], [], None
    for chunk in chunks:
        res = gateway.run("extract", {"evidence": wrap_untrusted("description", chunk)}, _ctx(run, req, first), **pick)
        fields, d = grounded_fields(res.data, chunk)
        dropped += d
        metas.append(res.meta())
        for k in values:
            if fields[k] and _norm(fields[k]) not in [_norm(v) for v in values[k]]:
                values[k].append(fields[k])
        symptoms += [s for s in fields["symptoms"] if s not in symptoms]
        questions += [q for q in res.data.user_questions if q not in questions]
        contradictions += [{**c.model_dump(), "detected_by": res.model} for c in res.data.contradictions]
        impact = impact or fields["impact"]
    for k, v in values.items():
        if len(v) > 1:
            contradictions.append({"field": k, "statements": v[:4], "explanation": "different values in different parts of the description", "detected_by": "backend merge"})
    return {"fields": {k: (v[0] if len(v) == 1 else None) for k, v in values.items()} | {"symptoms": symptoms[:10], "impact": impact},
            "questions": questions[:6], "contradictions": contradictions, "dropped": dropped, "calls": metas, "model": metas[0]["model"], "family": res.family}


def _same(field: str, a: str, b: str) -> bool:
    if field == "onset_time":
        x, y = parse_time(a), parse_time(b)
        return bool(x and y) and abs((x - y).total_seconds()) < 60
    return _norm(a) in _norm(b) or _norm(b) in _norm(a)


def _incident(run_id: int, run: AiRun, req: dict) -> tuple[str, dict]:
    st = get_settings()
    desc = req["description"]
    flags = scan_injection(desc)
    limit = req.get("max_evidence_tokens") or st.max_evidence_tokens
    tokens = estimate_tokens(desc)
    chunks = _split(desc, limit) if tokens > limit else [desc]
    stage(run_id, "preprocessing", "warning" if flags else "ok", {"estimated_tokens": tokens, "prompt_injection_flags": flags, "sensitive_values": "masked before storage"})
    if len(chunks) > st.max_chunks:
        raise GatewayError("context_too_large", f"The description needs {len(chunks)} chunks; the limit is {st.max_chunks}. Shorten it or upload it as a log file.")
    stage(run_id, "context_management", "ok", {"strategy": "full" if len(chunks) == 1 else "chunked_extraction", "chunks": len(chunks), "limit_tokens": limit})

    # two independent extractors in parallel
    pick_a = _pick(req, "generator")
    top, _ = select_models("extract", min(tokens, limit) + 900, mode=pick_a["mode"], model_key=pick_a["model_key"], allow_fallback=pick_a["allow_fallback"])
    first_key = top[0]["spec"].key if top else None
    pick_b = _pick(req, "verifier")
    if pick_b["model_key"] == first_key:
        pick_b = {"mode": "auto", "model_key": None, "allow_fallback": True}
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_extract, run, req, chunks, True, **pick_a)
        fb = pool.submit(_extract, run, req, chunks, False, exclude=(first_key,) if first_key else (), avoid_family=top[0]["spec"].family if top else None, **pick_b)
        a = fa.result()
        stage(run_id, "extraction_primary", "ok", {"calls": a["calls"], "fields": a["fields"], "unsupported_values_removed": a["dropped"]})
        try:
            b = fb.result()
            stage(run_id, "extraction_verifier", "ok", {"calls": b["calls"], "fields": b["fields"], "unsupported_values_removed": b["dropped"]})
        except GatewayError as e:
            b = None
            stage(run_id, "extraction_verifier", "unavailable", {"code": e.code, "message": str(e)})

    fields = dict(a["fields"])
    disagreements = []
    if b:
        if b["model"] == a["model"]:
            stage(run_id, "verification", "unavailable", {"message": "only one model produced both extractions, so they are not independent"})
            b = None
        else:
            for k in ("service", "onset_time", "severity"):
                x, y = a["fields"][k], b["fields"][k]
                if (x or y) and not (x and y and _same(k, x, y)):
                    disagreements.append({"field": k, a["model"]: x, b["model"]: y})
                    fields[k] = None
            stage(run_id, "verification", "disagreement" if disagreements else "ok", {"disagreements": disagreements})

    contradictions = find_contradictions(desc)
    for c in a["contradictions"] + (b["contradictions"] if b else []):
        quoted = all(_norm(s) in _norm(desc) for s in c["statements"]) or c["detected_by"] == "backend merge"
        if quoted and not any(_norm(c["field"]) == _norm(x["field"]) for x in contradictions):
            contradictions.append(c)
    overrides = {k: v for k, v in (req.get("overrides") or {}).items() if v}
    for k, v in overrides.items():  # values the user explicitly confirmed
        fields[k] = v
    contradictions = [c for c in contradictions if c["field"] not in overrides]

    with SessionLocal() as db:
        services = [r[0] for r in db.execute(select(LogEntry.service).where(LogEntry.job_id == run.job_id).group_by(LogEntry.service)) if r[0]]
        tmin, tmax = db.execute(select(func.min(LogEntry.timestamp), func.max(LogEntry.timestamp)).where(LogEntry.job_id == run.job_id)).one()
    matched = None
    if fields["service"]:
        want = _norm(fields["service"])
        matched = next((s for s in services if _norm(s) == want), None) or next((s for s in services if want in _norm(s) or _norm(s) in want), None)
        if not matched:
            contradictions.append({"field": "service", "statements": [fields["service"], f"services in the logs: {', '.join(services[:10])}"],
                                   "explanation": "the stated service does not appear in the analysed logs", "detected_by": "backend rule"})
    onset = parse_time(fields["onset_time"])
    if fields["onset_time"] and not onset:
        contradictions.append({"field": "onset_time", "statements": [fields["onset_time"], "expected format: 2026-01-31 14:05"], "explanation": "the start time is not a valid date and time",
                               "detected_by": "backend rule"})
    if onset and tmin and not (tmin - timedelta(hours=1) <= onset <= tmax + timedelta(hours=1)):
        contradictions.append({"field": "onset_time", "statements": [str(onset), f"logs cover {tmin} to {tmax}"], "explanation": "the start time is outside the period covered by the logs",
                               "detected_by": "backend rule"})

    missing = [k for k, v in (("service", matched), ("onset_time", onset), ("symptoms", fields["symptoms"])) if not v]
    questions = []
    if "service" in missing:
        questions.append({"field": "service", "question": f"Which service is affected? Services found in these logs: {', '.join(services[:12]) or 'none'}."})
    if "onset_time" in missing:
        questions.append({"field": "onset_time", "question": f"When did it start (date and time)? The logs cover {tmin} to {tmax}."})
    if "symptoms" in missing:
        questions.append({"field": "symptoms", "question": "What exactly is failing? Describe the errors or behaviour you see."})
    for d in disagreements:
        if d["field"] not in missing and d["field"] not in overrides:
            questions.append({"field": d["field"], "question": f"The two models read '{d['field']}' differently. Please confirm it."})
    base = {"fields": {**fields, "service": matched or fields["service"]}, "missing": missing, "contradictions": contradictions, "model_disagreements": disagreements,
            "injection_flags": flags, "confirmed_by_user": overrides, "user_questions": a["questions"]}
    if missing or contradictions:
        for c in contradictions:
            if not any(q["field"] == c["field"] for q in questions):
                questions.append({"field": c["field"], "question": f"Conflicting information for '{c['field']}': {' vs '.join(map(str, c['statements']))}. Which is correct?"})
        stage(run_id, "completeness_and_consistency", "needs_clarification", {"missing": missing, "contradictions": len(contradictions)})
        return "needs_clarification", {**base, "clarification_questions": questions}
    stage(run_id, "completeness_and_consistency", "ok", {"missing": [], "contradictions": 0})

    with SessionLocal() as db:
        window = db.scalars(select(LogEntry).where(LogEntry.job_id == run.job_id, LogEntry.service == matched, LogEntry.timestamp >= onset - timedelta(minutes=30),
                                                   LogEntry.timestamp <= onset + timedelta(hours=2)).order_by(LogEntry.timestamp).limit(400)).all()
        cl = {c.local_id: c for c in db.scalars(select(Cluster).where(Cluster.job_id == run.job_id))}
        related = [{"id": an.anomaly_id, "kind": an.kind, "score": an.anomaly_score, "reason": an.detection_reason}
                   for an in db.scalars(select(Anomaly).where(Anomaly.job_id == run.job_id).order_by(Anomaly.anomaly_score.desc()))
                   if an.cluster_id in cl and matched in (cl[an.cluster_id].details or {}).get("services", {})][:5]
    answers = []
    if a["questions"]:
        red = reduce_evidence([_log_dict(l) for l in window], limit, max_chunks=1)
        if not window:
            answers = [{"question": q, "available": False, "answer": None, "supporting_log_ids": [], "note": "no log lines match the service and time"} for q in a["questions"]]
        else:
            allowed, evidence = set(red["included_ids"]), red["chunks"][0]

            def check(s):
                return [f"unknown log ids {bad}"] if (bad := sorted({i for x in s.answers for i in x.supporting_log_ids} - allowed)) else []

            res = gateway.run("answer", {"questions": wrap_untrusted("questions", "\n".join(a["questions"])), "evidence": wrap_untrusted("logs", evidence)},
                              _ctx(run, req, False), check=check, **_pick(req, "generator"))
            for x in res.data.answers:
                item = x.model_dump()
                numbers = set(re.findall(r"\d+(?:\.\d+)?", x.answer or ""))
                if not x.available or not x.supporting_log_ids or not x.answer:
                    item.update(available=False, answer=None, supporting_log_ids=[], note="not available in the supplied logs")
                elif any(n not in evidence for n in numbers):
                    item.update(available=False, answer=None, supporting_log_ids=[], note="rejected: the answer contained figures that are not in the logs")
                answers.append(item)
            stage(run_id, "grounded_answers", "ok", {**res.meta(), "evidence_lines": len(allowed), "unavailable": sum(not x["available"] for x in answers)})
    stage(run_id, "persist", "ok", {"related_anomalies": len(related)})
    status = "completed" if b else "needs_review"
    return status, {**base, "answers": answers, "related_anomalies": related, "matching_log_lines": len(window), "verified": bool(b)}
