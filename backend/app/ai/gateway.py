"""The single entry point for model calls: selection, budget, cache, retries, fallback, schema validation and call logging."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable

from pydantic import BaseModel, ValidationError

from app.ai import budget, providers
from app.ai.context import estimate_tokens
from app.ai.prompts import GUARD, PROMPTS
from app.ai.registry import block_model, block_provider
from app.ai.schemas import SCHEMAS
from app.ai.selector import TASKS, estimate_cost, select
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models import LlmCache

MAX_MODELS = 3             # candidates tried per stage
MAX_TRANSIENT_RETRIES = 2  # per model
MAX_INVALID_RETRIES = 2    # per stage, then controlled failure

PROVIDER_FAULTS = {"timeout", "rate_limit", "auth", "unavailable", "network"}
OUTPUT_FAULTS = {
    "malformed_json": '{"probable_cause": "truncated answer", "category": ',
    "missing_field": "{}",
    "wrong_type": '{"probable_cause": 12345, "category": true, "evidence_log_ids": "all", "risk_level": "extreme", "confidence": "very high"}',
    "invalid_value": '{"probable_cause": "A value outside the allowed range was returned.", "category": "gremlins", "evidence_log_ids": [-1], "remediation_steps": [], '
                     '"rollback_plan": "", "verification_steps": [], "risk_level": "extreme", "confidence": 7, "unavailable_information": []}',
}


@dataclass
class CallContext:
    user_id: int | None = None
    run_id: int | None = None
    job_id: int | None = None
    simulate: dict | None = None  # {"fault": str, "scope": "first" | "all"}; only set when fault injection is enabled


class GatewayError(Exception):
    def __init__(self, code: str, message: str, attempts: list[dict] | None = None):
        super().__init__(message)
        self.code, self.attempts = code, attempts or []


@dataclass
class Result:
    data: BaseModel
    model: str
    family: str
    reason: str
    cached: bool
    prompt_version: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    latency_ms: int = 0
    attempts: list[dict] = field(default_factory=list)

    def meta(self) -> dict:
        return {"model": self.model, "selection_reason": self.reason, "cached": self.cached, "prompt_version": self.prompt_version, "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens, "estimated_cost_usd": round(self.cost, 6), "latency_ms": self.latency_ms, "attempts": self.attempts}


WORDS = {"auth": "the provider rejected the API key", "quota": "the provider account has no credit left", "rate_limit": "rate limited", "timeout": "timed out",
         "unavailable": "service unavailable", "network": "network error", "bad_request": "request rejected", "invalid_output": "returned output that failed validation",
         "blocked_budget": "blocked by the budget"}


def _failures(attempts: list[dict], rejected: list[dict] | None = None) -> str:
    """One line per model with the error that ended it, so the user sees exactly why each failed."""
    last: dict[str, dict] = {}
    for a in attempts:
        last[a["model"]] = a
    parts = [f"{m}: {WORDS.get(a['outcome'], a['outcome'])}" + (f" ({a['detail']})" if a.get("detail") else "") for m, a in last.items()]
    parts += [f"{r['model']}: not used ({r['reason']})" for r in (rejected or []) if r["model"] not in last and not r["reason"].startswith("excluded")][:3]
    return "Failed - " + "; ".join(parts) + "."


def parse_output(text: str, schema: type[BaseModel], check: Callable | None = None) -> tuple[BaseModel | None, str]:
    """Extract the JSON object (tolerating code fences or reasoning preambles), validate it, then run the semantic check."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        return None, "response contains no complete JSON object"
    try:
        obj = json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        return None, f"malformed JSON: {e.msg} at position {e.pos}"
    try:
        data = schema.model_validate(obj)
    except ValidationError as e:
        return None, "schema violations: " + "; ".join(f"{'.'.join(map(str, x['loc'])) or '(root)'}: {x['msg']}" for x in e.errors()[:6])
    problems = check(data) if check else []
    return (None, "semantic violations: " + "; ".join(problems)) if problems else (data, "")


def build_messages(task: str, variables: dict) -> tuple[list[dict], dict, str]:
    p = PROMPTS[task]
    schema = SCHEMAS[p["schema"]].model_json_schema()
    system = f"{p['system']}\n\n{GUARD}\nJSON schema:\n{json.dumps(schema, separators=(',', ':'))}"
    return [{"role": "system", "content": system}, {"role": "user", "content": p["user"].format(**variables)}], schema, p["version"]


def run(task: str, variables: dict, ctx: CallContext, *, mode: str = "auto", model_key: str | None = None, allow_fallback: bool = True,
        exclude: tuple[str, ...] = (), avoid_family: str | None = None, default_key: str | None = None, check: Callable | None = None) -> Result:
    st = get_settings()
    profile = TASKS[task]
    messages, schema_json, version = build_messages(task, variables)
    schema = SCHEMAS[PROMPTS[task]["schema"]]
    input_est = sum(estimate_tokens(m["content"]) for m in messages)
    with SessionLocal() as db:
        b = budget.status(db, ctx.user_id)
    cands, rejected = select(task, input_est, mode=mode, model_key=model_key, allow_fallback=allow_fallback, exclude=exclude, avoid_family=avoid_family, default_key=default_key,
                             remaining_usd=b["remaining_usd"], remaining_share=b["remaining_share"])
    base = {"run_id": ctx.run_id, "job_id": ctx.job_id, "user_id": ctx.user_id, "task": task, "prompt_version": version}
    if not cands:
        why = "; ".join(f"{r['model']}: {r['reason']}" for r in rejected) or "no models configured"
        over = any("budget" in r["reason"] for r in rejected)
        code = "budget_exceeded" if over else "context_too_large" if any("context" in r["reason"] for r in rejected) else "no_model_available"
        budget.record({**base, "provider": "-", "model": model_key or "-", "status": "blocked_budget" if over else "blocked", "error_type": code, "error_detail": why[:1000]})
        raise GatewayError(code, f"No model can take this request. {why}", rejected)

    attempts: list[dict] = []
    invalid_left = MAX_INVALID_RETRIES
    dead_providers: set[str] = set()
    fault = (ctx.simulate or {}).get("fault")
    fault_all = (ctx.simulate or {}).get("scope") == "all"
    tried = 0
    for idx, cand in enumerate(cands):
        spec = cand["spec"]
        if tried >= MAX_MODELS:
            break
        if spec.provider in dead_providers:
            continue
        tried += 1
        row = {**base, "provider": spec.provider, "model": spec.key, "selection_reason": cand["reason"][:500]}
        msgs = list(messages)
        cache_key = hashlib.sha256(json.dumps([spec.key, version, msgs, profile.temperature, profile.top_p, profile.max_output]).encode()).hexdigest()
        if st.llm_cache_enabled and not fault:
            with SessionLocal() as db:
                hit = db.get(LlmCache, cache_key)
            if hit:
                data, _ = parse_output(hit.response, schema, check)
                if data is not None:
                    budget.record({**row, "status": "cached", "cached": True, "attempt": 1})
                    return Result(data, spec.key, spec.family, cand["reason"], True, version, attempts=attempts)
        transient, attempt = 0, 0
        while True:
            attempt += 1
            call_id = budget.reserve({**row, "attempt": attempt, "estimated_cost": estimate_cost(spec, input_est, profile.max_output), "input_tokens": input_est})
            if call_id is None:
                budget.record({**row, "attempt": attempt, "status": "blocked_budget", "error_type": "budget_exceeded"})
                attempts.append({"model": spec.key, "attempt": attempt, "outcome": "blocked_budget"})
                break
            # scope "first": provider faults hit every try of the first model (so fallback is exercised);
            # output faults hit only the very first reply (so the repair retry is exercised). scope "all": every call.
            applies = bool(fault) and (fault_all or (tried == 1 and (fault in PROVIDER_FAULTS or attempt == 1)))
            try:
                if applies and fault in PROVIDER_FAULTS:
                    raise providers.ProviderError(fault, f"SIMULATED {fault} (fault injection)")
                if applies and fault in OUTPUT_FAULTS:
                    done = providers.Completion(OUTPUT_FAULTS[fault], 0, 0, 0)
                else:
                    params = {"temperature": profile.temperature, "top_p": profile.top_p, "max_tokens": profile.max_output}
                    done = providers.complete(spec, msgs, params, schema_json)
            except providers.ProviderError as e:
                budget.settle(call_id, status="error", error_type=e.kind, error_detail=str(e)[:500], estimated_cost=0.0, input_tokens=0)
                attempts.append({"model": spec.key, "attempt": attempt, "outcome": e.kind, "detail": str(e)})
                if e.retryable and transient < MAX_TRANSIENT_RETRIES:
                    transient += 1
                    time.sleep(min(e.retry_after or st.llm_backoff_seconds * 2 ** (transient - 1), 10.0))
                    continue
                if e.kind in providers.PROVIDER_WIDE:
                    dead_providers.add(spec.provider)
                    if not applies:  # a simulated failure must not disable the real provider for other requests
                        block_provider(spec.provider, e.kind)
                elif e.retryable and not applies:
                    block_model(spec.key, e.kind)
                break  # next candidate
            cost = estimate_cost(spec, done.input_tokens, done.output_tokens)
            data, problem = parse_output(done.text, schema, check)
            if problem and applies and fault in OUTPUT_FAULTS:
                problem = f"SIMULATED {fault}: {problem}"
            outcome = "ok" if data is not None else "invalid_output"
            budget.settle(call_id, status=outcome, error_type=None if data is not None else outcome, error_detail=problem[:1000] or None,
                          input_tokens=done.input_tokens, output_tokens=done.output_tokens, estimated_cost=cost, latency_ms=done.latency_ms)
            attempts.append({"model": spec.key, "attempt": attempt, "outcome": outcome, **({"detail": problem} if problem else {})})
            if data is not None:
                if st.llm_cache_enabled and not fault:
                    with SessionLocal() as db:
                        db.merge(LlmCache(cache_key=cache_key, model=spec.key, response=done.text))
                        db.commit()
                return Result(data, spec.key, spec.family, cand["reason"], False, version, done.input_tokens, done.output_tokens, cost, done.latency_ms, attempts)
            if invalid_left == 0:
                if model_key and idx < len(cands) - 1:  # a chosen model with a default behind it: hand over instead of giving up
                    invalid_left = MAX_INVALID_RETRIES
                    break
                raise GatewayError("invalid_output", f"{_failures(attempts)} Nothing was saved. Last problem: {problem}" if len(attempts) and len({a['model'] for a in attempts}) > 1
                                   else f"The model output failed validation after {MAX_INVALID_RETRIES} retries; nothing was saved. Last problem: {problem}", attempts)
            invalid_left -= 1
            msgs = messages + [{"role": "assistant", "content": done.text[:3000]},
                               {"role": "user", "content": f"That reply was rejected: {problem[:600]}. Reply again with one corrected JSON object only."}]
    only_budget = bool(attempts) and all(a["outcome"] == "blocked_budget" for a in attempts)
    raise GatewayError("budget_exceeded" if only_budget else "all_providers_failed",
                       "The AI budget does not allow this call." if only_budget else f"{_failures(attempts, [r for r in rejected if r['model'] in (model_key, default_key)])} No result was produced.", attempts)
