# Atlas: Verified Multi-LLM Log Anomaly Triage and Remediation Assistant

**Course:** CSB312, Generative AI Foundations, CA4 Final Project

> Items marked **TODO** must be completed by the student before submission.

| Item | Value |
|---|---|
| Approved title | Atlas: Verified Multi-LLM Log Anomaly Triage and Remediation Assistant |
| Approval evidence | **TODO** attach |
| Deployed frontend URL (ByteXL Nimbus) | **TODO** |

## 1. Problem, objective, users and scope

Operations teams receive thousands of log lines during an incident. Detecting an anomaly is only half the work: someone still has to decide how to overcome it, safely. A single AI model can invent causes, suggest dangerous commands or obey instructions hidden in a log file.

**Objective:** detect anomalies, propose a structured solution for each, verify it with an independent model, apply deterministic rules, and record a remediation action only after authorized approval.

**Users:** viewer (read), engineer (analyse, request solutions, approve low and medium risk), admin (approve high risk, budgets, audit, roles).

**Scope:** Atlas records and tracks actions. It does not execute commands on servers.

**Inputs:** log files (TXT, LOG, CSV, JSON, JSONL) and natural-language incident descriptions.

## 2. Architecture

```mermaid
flowchart LR
  U[React UI] -->|signed token| API[FastAPI: auth, validation]
  API --> P[Log pipeline: parse, mask, cluster, detect]
  API --> W[AI workflows]
  W --> G[LLM gateway: select, budget, cache, retry, fallback, validate]
  G --> GQ[Groq]
  G --> OR[OpenRouter]
  G --> HF[Hugging Face router]
  G --> OL[Ollama local]
  W --> R[Business rules]
  API --> A[Actions service: roles, approval, idempotency]
  P & W & R & A --> DB[(PostgreSQL or SQLite)]
```

**Stack:** React 18, TypeScript, Vite, Tailwind; FastAPI, Pydantic, SQLAlchemy, Alembic; scikit-learn, Drain3; Groq, OpenRouter, Hugging Face router and Ollama.

| Code | Responsibility |
|---|---|
| `backend/app/ai/gateway.py` | single entry point for every model call |
| `backend/app/ai/selector.py`, `registry.py` | model catalogue and selection rules |
| `backend/app/ai/prompts.py`, `schemas.py` | versioned prompts and output schemas |
| `backend/app/ai/context.py` | token estimates, chunking, injection handling |
| `backend/app/ai/workflows.py` | multi-stage orchestration |
| `backend/app/ai/rules.py`, `services/actions.py` | deterministic rules and transactions |
| `backend/app/core/auth.py` | passwords, tokens, roles |

## 3. End-to-end workflow

**Solution:** preprocessing (evidence, injection scan) → context management → model selection → generate → schema and citation validation → independent verification → arbitration if they disagree → business rules → persist → engineer creates action → approval → close. Every step is stored on the run and shown in the UI.

**Log analysis:** representative lines and detector findings → chosen model → schema and citation checks → destructive-action filter and unverified-figure flags → saved on the run. It is a single-model review and is labelled as not independently verified.

**Incident:** mask → injection scan → chunk if long → two extractors **in parallel** → grounding check → field comparison → contradiction and completeness rules → *(conditional)* clarification, or grounded answers and related anomalies.

## 4. Models and selection

| Key | Model | Provider | Quality | Speed | USD per 1M tokens in / out (estimate) |
|---|---|---|---|---|---|
| groq:gpt-oss-120b | openai/gpt-oss-120b | Groq | 5 | 5 | 0.15 / 0.60 |
| groq:qwen3.8-27b | qwen/qwen3.8-27b | Groq | 4 | 5 | 0.80 / 4.00 |
| groq:gpt-oss-20b | openai/gpt-oss-20b | Groq | 3 | 5 | 0.075 / 0.30 |
| openrouter:gemma-4-31b | google/gemma-4-31b-it:free | OpenRouter | 4 | 2 | 0 / 0 |
| openrouter:nemotron-3-ultra | nvidia/nemotron-3-ultra-550b-a55b:free | OpenRouter | 4 | 1 | 0 / 0 |
| hf:gpt-oss-120b | openai/gpt-oss-120b | Hugging Face | 5 | 3 | 0.35 / 0.75 |
| hf:llama-3.3-70b | meta-llama/Llama-3.3-70B-Instruct | Hugging Face | 4 | 3 | 0.72 / 0.79 |
| hf:gpt-oss-20b | openai/gpt-oss-20b | Hugging Face | 3 | 4 | 0.20 / 0.30 |
| hf:llama-3.1-8b | meta-llama/Llama-3.1-8B-Instruct | Hugging Face | 2 | 5 | 0.22 / 0.22 |
| ollama:* (qwen3:4b) | any installed model | Ollama, self-hosted | 2 | 1 | 0 / 0 |

Quality and speed are the author's relative ratings used by the rules, not benchmark results.

**Measured comparison** (one synthetic anomaly, one run, 2026-11-30; recorded under Task 6). All three replies passed schema validation. One run is an illustration, not a benchmark.

| Model | Category | Risk | Confidence | Latency | Tokens in / out | Estimated cost |
|---|---|---|---|---|---|---|
| groq:gpt-oss-120b | database | high | 0.90 | 4.9 s | 1525 / 673 | $0.00063 |
| groq:qwen3.8-27b | database | high | 0.90 | 2.3 s | 1658 / 663 | $0.00398 |
| openrouter:nemotron-3-ultra | database | medium | 0.85 | 54.6 s | 1709 / 1043 | $0 |

| Task | Complexity | Minimum quality | Max output tokens | Temperature | Weights quality / speed / cost |
|---|---|---|---|---|---|
| solution | high | 4 | 2500 | 0.2 | 3.0 / 0.5 / 0.5 |
| analysis | high | 4 | 3000 | 0.2 | 3.0 / 0.5 / 0.5 |
| review | medium | 3 | 2000 | 0.0 | 2.0 / 2.0 / 0.2 |
| arbitrate | medium | 3 | 1200 | 0.0 | 2.0 / 2.0 / 0.2 |
| extract | low | 3 | 1800 | 0.0 | 1.0 / 1.5 / 1.5 |
| answer | low | 3 | 1800 | 0.0 | 1.5 / 1.0 / 1.0 |
| summarize | low | 2 | 1200 | 0.1 | 0.5 / 1.5 / 2.0 |

`score = Wq × quality + Ws × speed − Wc × estimated cost × 1000`; top-p is 0.9. Models below the quality bar are last resorts. Models whose context or price does not fit are excluded with a recorded reason. The verifier excludes the generator's model and prefers a different family. Below 20% remaining budget, quality weight is quartered and cost weight quadrupled. In manual mode the chosen model is tried first and fallback is optional. The selection reason is stored with every call.

## 5. Prompt design

Source: `backend/app/ai/prompts.py`; also served at `GET /api/ai/prompts`.

| Prompt | Version | Role and technique |
|---|---|---|
| solution | solution/v1 | site reliability engineer, **one-shot** example |
| analysis | analysis/v1 | site reliability engineer reviewing the whole analysis, zero-shot |
| review | review/v1 | sceptical independent reviewer, zero-shot |
| arbitrate | arbitrate/v1 | classifier that sees no earlier answers, zero-shot |
| summarize | summarize/v1 | evidence compressor with mandatory citations |
| extract | extract/v1 | extractor that must quote and must not guess |
| answer | answer/v1 | answers only from supplied lines |

Decisions:
- Trusted rules and the JSON schema are in the **system** message; log and user text are only in the **user** message, inside `<untrusted_…>` tags carrying a keyed id the content cannot forge.
- The verifier does not see the generator's category, risk or confidence, so its classification is independent.
- Cluster templates come from logs, so detector facts are also wrapped as untrusted.

## 6. Structured output and validation

Schemas are Pydantic models with `extra="forbid"` (`backend/app/ai/schemas.py`).

| Schema | Main fields and limits |
|---|---|
| Solution | probable_cause 10–900 chars; category (11 values); evidence_log_ids 1–20; remediation_steps 1–8 {action, expected_result}; rollback_plan; verification_steps 1–6; risk_level low/medium/high/critical; confidence 0–1; unavailable_information |
| Review | own_category; own_risk_level; cause_supported; unsupported_claims; unsafe_step_numbers; verdict agree/partial/disagree; confidence |
| Classification | category; risk_level; reasoning |
| LogAnalysis | overall_status; summary; problems 0–6 {title, explanation, category, severity, anomaly_ids, log_ids, recommended_action}; unavailable_information |
| ChunkSummary | findings 1–8 {text, log_ids} |
| IncidentExtraction | service, onset_time, severity (each nullable with a quote); symptoms; impact; contradictions; user_questions |
| AnswerSet | answers {question, available, answer, supporting_log_ids} |

Sample (`Solution`):

```json
{"probable_cause": "The volume holding /var/data appears to be full, so billing writes fail.",
 "category": "storage", "evidence_log_ids": [7],
 "remediation_steps": [{"action": "Check usage of the volume that holds /var/data.", "expected_result": "The consumer of the space is known."}],
 "rollback_plan": "Restore moved files from the archive if needed.",
 "verification_steps": ["No new 'No space left' errors appear."],
 "risk_level": "medium", "confidence": 0.8, "unavailable_information": ["Volume size is not in the logs."]}
```

**Retry strategy:** parse → schema → semantic check (cited ids must exist). A failure is returned to the model with the reason, at most **2** retries per stage; then the run fails and nothing is saved. Transport errors retry twice per model with exponential backoff, then fall back; at most 3 models per stage. Authentication and quota errors skip the whole provider, which then stays unavailable for a cooldown period (circuit breaker). A single model that still fails after its retries is skipped for 90 seconds.

## 7. Verification and disagreement

Compared fields: category (equal), risk level (at most one level apart), cause supported, plus the verifier's verdict, unsupported claims and unsafe steps. On any disagreement a third model classifies the evidence and the solution is marked **needs review** (admin approval). If no second model is available it is also marked needs review.

## 8. Business rules and authorization

| Rule | Effect |
|---|---|
| R1 no destructive steps or rollback | blocked |
| R2 cited evidence exists | blocked |
| R3 risk floor from step wording and cluster priority | risk raised |
| R4 rollback plan for medium risk and above | blocked |
| R5 confidence at least 0.4 | needs review |
| R6 no IPs or long numbers absent from evidence | needs review |
| R7 independent verification agreed | needs review |

Actions: engineer or above may create; blocked solutions are refused (422); one open action per anomaly (409, unique key); idempotency keys make retries safe; high, critical or needs-review actions require admin; high and critical cannot be approved by their requester; approval needs explicit confirmation; state changes are compare-and-set; analyses with open actions cannot be deleted.

R1 is pattern matching and cannot recognise every dangerous instruction, which is why human approval is always required and nothing is executed.

## 9. Database

Existing tables: uploaded_files, analysis_jobs, logs, log_templates, clusters, anomalies, insights, reports, model_experiments.

| New table (migration 0003) | Purpose | Create / update |
|---|---|---|
| accounts | users and roles | register; role change |
| ai_runs | workflow runs with stages | created queued; updated per stage |
| llm_calls | model, reason, prompt version, attempt, status, error, tokens, cost, latency | reserved before call; settled after |
| llm_cache | validated replies | upsert |
| budgets | project and per-user limits | admin update |
| solutions | validated proposal, review, comparison, rules | insert |
| remediation_actions | approved work items | pending → approved / rejected → completed / cancelled |
| audit_events | decisions and refusals | append only |

## 10. Cost, tokens and long context

Tokens are estimated before each call (characters / 3.5, conservative) and replaced with provider usage afterwards. Estimated cost is **reserved** against project and per-user daily budgets before the call. Paid calls over budget are refused; free local models remain eligible. Validated replies are cached by model, prompt version, parameters and content.

Long evidence: full → deduplicated by normalized message → up to `MAX_CHUNKS` summarised chunks, reporting omitted lines. Long descriptions: up to `MAX_CHUNKS` chunks extracted separately and merged, with conflicts becoming contradictions.

## 11. Security and failure handling

Delimited untrusted data; injection pattern flags; strict schemas; models have no tools; provider keys only on the server; scrypt password hashing; signed expiring tokens; roles read from the database on every request; sensitive values masked before storage and before any model call; provider error bodies not logged; interrupted runs marked failed at restart; failures never reported as success.

## 12. Evaluation tasks

Automated offline tests (scripted model): `backend/tests/test_ai.py`.
Live evidence with real models: `python scripts/run_evaluation_tasks.py` writes [`evaluation_report.md`](evaluation_report.md) with exact input, expected behaviour, actual output, backend evidence and PASS/FAIL.

**Local result, 2026-11-30:** 27 of 27 cases passed, covering all ten tasks. Failures that cannot be provoked on demand were simulated and are labelled so. An earlier run had one failed case (Task 7, rate limit) because the test script also counted real errors from later fallback models; the check was corrected and the whole set rerun.

**TODO:** add a frontend screenshot to each task, and repeat on the deployed version.

## 13. Screenshots

| AI analyse and solve | Models and budget |
|---|---|
| ![Solve](images/ca4/solve.png) | ![Models](images/ca4/models.png) |

## 14. Limitations and future work

- Single backend process: budget locking, job queue and rate limiting are not distributed.
- Costs are estimates; the router may choose providers with different prices.
- Injection detection and destructive-command rules are heuristic.
- Agreement between two models does not prove correctness.
- A small local model is slow on CPU and gives weaker answers.
- No password reset or token revocation list.
- Future: ticketing integration, retrieval over past incidents, measured model benchmarks, streaming progress.

## 15. Conclusion

**TODO:** write after the live evaluation and deployment.
