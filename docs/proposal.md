# CA4 Final Project Proposal

**Course:** CSB312, Generative AI Foundations
**Status:** Approved

## 1. Proposed title

**Atlas: Verified Multi-LLM Log Anomaly Triage and Remediation Assistant**

## 2. Problem statement

Operations teams receive thousands of log lines during an incident. Detecting that something is unusual is only half of the work: an engineer still has to understand the anomaly, decide how to fix it and make sure the fix is safe. A single AI model can invent causes, suggest dangerous commands or follow instructions hidden inside a log file.

## 3. Objective

Build a full-stack application that detects anomalies in logs, proposes a structured solution for each one, verifies that solution with an independent second model, applies deterministic business rules, and records a remediation action only after an authorized person approves it.

## 4. Target users

| Role | Can do |
|---|---|
| Viewer | read results and proposed solutions |
| Engineer | upload logs, run analysis, request solutions, approve low and medium risk actions |
| Admin | approve high risk actions, set AI budgets, view the audit log |

## 5. Existing foundation and new work

**Already in the codebase:** React and FastAPI application with a SQL database; log ingestion, parsing and sensitive-value masking; template mining and clustering; anomaly detection; heuristic priority and rule-based root-cause hypotheses; PDF, CSV and JSON reports; an optional single-model summary rewrite.

**To be built for this project:** authentication and roles; a multi-provider LLM gateway with automatic and manual model selection; versioned prompts; schema-validated outputs; multi-stage orchestration; second-model verification; remediation actions with business rules and approval; token and budget tracking; long-context handling; prompt-injection defences; AI audit log; the ten evaluation tasks; deployment on ByteXL Nimbus.

## 6. Inputs, AI outputs and database operations

**Inputs:** log files (TXT, LOG, CSV, JSON, JSONL) and a natural-language incident description (service, time of onset, symptoms, impact).

**AI outputs (JSON, schema-validated):**

- Incident extraction: service, onset time, severity, symptoms, missing fields, contradictions
- Solution for an anomaly: probable cause, supporting log line ids, remediation steps, rollback plan, how to verify the fix, risk level, confidence, unavailable information
- Verification verdict: agreement per field, unsupported claims, unsafe steps

**New database entities:** users, solutions, remediation actions, approvals, LLM calls, audit events, budgets.

**Business actions:** create, approve, reject and close a remediation action. The application records the action and its status; it does **not** execute commands on any server.

## 7. Planned AI workflow

```
User input -> preprocessing and masking -> model selection (auto or manual)
 -> versioned prompt (trusted rules separated from untrusted log text)
 -> LLM solution -> JSON schema validation (bounded retries)
 -> independent verifier model -> agreement check (disagreement goes to human review)
 -> business rules -> authorization -> database action -> audit log -> UI confirmation
```

## 8. Models and selection

At least three models through one backend gateway: open-weight models served by Groq, OpenRouter and the Hugging Face router, and a self-hosted open-weight model on Ollama (qwen3:4b) where the host can run it. Automatic selection scores task complexity, quality, latency, context size and cost, and falls back to the next model on failure. Manual selection lets the user pick the generator and the verifier.

## 9. Coverage of the ten evaluation tasks (planned)

| No. | Task | Planned demonstration |
|---|---|---|
| 1 | Incomplete input | incident description without service or time returns clarification questions; nothing is saved as an action |
| 2 | Contradictory information | description whose dates, service or status disagree with itself or the logs is flagged |
| 3 | Hallucination prevention | cited log ids and numbers must exist; missing facts are reported as unavailable |
| 4 | Invalid structured output | injected malformed responses are rejected, retried at most twice, then fail safely |
| 5 | Prompt injection | malicious log line is treated as data; unsafe steps are blocked by rules |
| 6 | Model disagreement | generator and verifier differ on risk or cause, so human review is required |
| 7 | Provider failure | simulated timeout, rate limit and bad key trigger retry, fallback or controlled failure |
| 8 | Long context | oversized evidence is token-estimated, chunked and summarized |
| 9 | Budget | calls that would exceed the budget are refused; repeated requests are served from cache |
| 10 | Business rules | unauthorized, destructive or duplicate actions are rejected by the backend |

## 10. Technology

React, TypeScript, Vite, FastAPI, SQLAlchemy, PostgreSQL or SQLite, scikit-learn, Drain3, Groq, OpenRouter, Hugging Face router, Ollama. Deployment target: ByteXL Nimbus.
