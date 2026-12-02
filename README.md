# Atlas: Log Clustering, Anomaly Detection and Root-Cause Triage

Atlas reads application and server logs and tells you which problems matter. It groups thousands of similar error lines into a small number of clusters, flags unusual behaviour such as spikes and brand-new error patterns, ranks everything by priority, and suggests evidence-backed, clearly unconfirmed root-cause hypotheses. Optional language models propose fixes that the backend validates before you can act on them. Results are explored in an interactive dashboard and can be exported as PDF, CSV or JSON.

> **Atlas has no sign-in.** Anyone who can reach it can view and delete analyses, change the budget limits and use your model API keys up to those limits. Run it locally, or put your own access control in front of it.

![Overview dashboard](docs/images/overview.jpg)

**Documentation:** topic pages live in [`docs/`](docs), with a combined [`docs/Atlas_Documentation.pdf`](docs/Atlas_Documentation.pdf) (regenerate with `python backend/scripts/build_docs_pdf.py`).

## Quick start

Requirements: Python 3.11+ and Node 20+. PostgreSQL is optional, because SQLite is the default.

Start the backend and the frontend in **two separate terminals**, each opened in the project root.

Terminal 1, backend (http://localhost:8000, API docs at `/docs`):

```bash
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Terminal 2, frontend (proxies `/api` to port 8000):

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. Go to **Upload & Analysis**, load a dataset (a bundled *Synthetic* one works offline, *BGL (Loghub 2k)* downloads real data) or drop your own file, then press **Start analysis**. Press `Ctrl+C` in each terminal to stop.

Log analysis needs no API key. Sentence-Transformer weights download on first use; if that is not possible, a clearly labelled LSA approximation is used instead.

### Turning on the AI features

Copy `.env.example` to `.env` in the project root (skip this if you already have a `.env`), set at least one of the following, then restart the backend:

| Provider | What to set |
|---|---|
| Groq | `GROQ_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |
| Hugging Face | `HF_TOKEN` (a fine-grained token needs the permission *Make calls to Inference Providers*) |
| Ollama (local) | no key: run Ollama and install a model |

`.env` is git-ignored. Keep secrets only there, never in code or in other copies of the file.

## What it does

1. **Ingest**: TXT, LOG, CSV, JSON and JSONL files up to 50 MB (configurable). Encoding is detected, multi-line stack traces are merged, bad lines are counted rather than silently dropped.
2. **Parse**: pulls timestamp, severity, service, host, IP, request id and message out of Apache/Nginx, Python, Java, syslog, HDFS, BGL, HealthApp and custom bracketed formats. CSV and JSON use their own fields. A CSV with unusual headers can be mapped column by column in the UI.
3. **Mask**: emails, phone numbers, tokens, passwords and API keys are masked before log lines are written to the database.
4. **Normalize and mine templates**: variable parts become placeholders (`<IP>`, `<NUM>`, `<UUID>` and so on) and Drain3 collapses lines such as `Payment failed for order 1001` and `...order 1002` into one template.
5. **Vectorize**: TF-IDF (word plus character n-grams) or Sentence-Transformer embeddings.
6. **Cluster**: DBSCAN (default), HDBSCAN or K-Means on the unique messages. Noise is re-attached to template groups so every log belongs to a cluster.
7. **Detect anomalies**: Isolation Forest, rolling z-score spikes (1 min, 5 min, 1 h), per-cluster spikes, new and rare patterns, error-ratio shifts and component outliers. Each anomaly stores a human-readable reason.
8. **Prioritise**: a transparent heuristic score gives each cluster Critical, High, Medium or Low, and the UI shows the factor breakdown.
9. **Explain**: root-cause hypotheses with typed evidence (observed fact, statistical finding, model prediction), possible upstream triggers and suggested investigation steps. 
10. **Evaluate and report**: compares TF-IDF vs embeddings across the three algorithms, using ground truth when the data has labels, and exports reports.

| Clusters | Anomalies |
|---|---|
| ![Cluster explorer](docs/images/clusters.jpg) | ![Anomaly center](docs/images/anomalies.jpg) |
| **Root-cause insights** | **Model evaluation** |
| ![Root-cause insights](docs/images/insights.jpg) | ![Model evaluation](docs/images/evaluation.jpg) |

## Verified AI solutions (multi-model)

Every anomaly shows an instant rule-based fix. An engineer can also request an AI solution: probable cause, remediation steps, rollback plan and confirmation checks.

- **Model selection** is **Automatic** (complexity, quality, speed, context and cost rules, with fallback) or **Manual** (choose generator and verifier) from the UI.
- **Providers:** Groq, OpenRouter, the Hugging Face router and any model installed in a local Ollama. A provider is offered only when its key is set.
- **Safety:** schema validation with bounded retries, citation checks, an independent verifier model, third-model arbitration on disagreement, deterministic business rules, role-based approval, budgets, caching, and a full audit trail. Atlas records actions; it never runs commands.

**First run:** set `ADMIN_PASSWORD` in `.env` (or register the first account, which becomes admin). Set at least one of `GROQ_API_KEY`, `OPENROUTER_API_KEY` or `HF_TOKEN`, or run Ollama. A fine-grained Hugging Face token needs the permission *Make calls to Inference Providers*. On an existing PostgreSQL database run `cd backend && alembic upgrade head`.

**No login:** set `AUTH_ENABLED=false` in `.env` and restart the backend. Every request then acts as a built-in local admin, so use this only on your own machine. High and critical risk actions still need a second person to approve them, so they can only be rejected in this mode.

Details: [`docs/report.md`](docs/report.md).

## Dashboard pages

| Page | Purpose |
|---|---|
| Overview | counts, log volume and error timeline, severity split, top clusters, recent anomalies |
| Log Explorer | search and filter every log by text, severity, service, cluster, anomaly flag and time range |
| Cluster Explorer | all clusters with priority, size, severity, time range and services; each opens a detail page with template, trend, priority explanation and member logs |
| Anomaly Center | detected anomalies with score, reason, impact and the logs involved |
| AI Analyse & Solve | choose a model, have it analyse the logs, and get a solution for each anomaly |
| Root-Cause Insights | hypotheses, evidence, potential causes, investigation steps, timeline |
| Incident Intake | describe a problem and check the facts extracted from it |
| Remediation Actions | approve, reject and close tracked actions |
| Models & Budget | model availability, automatic choices, spend, budget, side-by-side comparison |
| Audit Trail | model calls and business events |
| Model Evaluation | feature and algorithm comparison, supervised and unsupervised metrics, runtime and memory, custom parameter runs |
| AI Analyse & Solve | pick a model by name, have it analyse the logs, and get a solution for each anomaly |
| Incident Intake | describe a problem in plain language; missing or conflicting facts are sent back for clarification |
| Remediation Actions | approve, reject and close tracked actions |
| Models & Budget | model availability, automatic choices, spend, budget, side-by-side comparison |
| Audit Trail | every model call and business action; user roles |
| Upload and Analysis | file upload, CSV column mapping, dataset catalog, analysis configuration, live progress |
| Reports | PDF, CSV and JSON export |

Light and dark themes are both supported.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Recharts, React Router |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| ML and NLP | scikit-learn (DBSCAN, HDBSCAN, K-Means, Isolation Forest), Drain3, sentence-transformers, pandas, NumPy |
| Language models | Groq, OpenRouter, Hugging Face, Ollama (called over HTTP from the backend) |
| Database | PostgreSQL (recommended), SQLite for quick local runs |
| Reports | ReportLab |
| Packaging | Docker Compose, nginx |

## Quick start

Requirements: Python 3.11+ and Node 20+. PostgreSQL is optional for a first run, because SQLite is the default.

```bash
# backend: http://localhost:8000, API docs at /docs
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# frontend: http://localhost:5173, proxies /api to :8000
cd frontend
npm install
npm run dev
```

Open **Upload and Analysis**, load a dataset (a bundled *Synthetic* one works offline, *BGL (Loghub 2k)* downloads real data) or drop your own file, then press **Start analysis**. No API key is needed for the log analysis; AI solutions need a Hugging Face token or Ollama. Sentence-Transformer weights download on first use; if that is not possible, a clearly labelled LSA approximation is used instead.

## Using PostgreSQL (and pgAdmin)

1. In pgAdmin, connect to your server, expand it, right-click **Databases, Create, Database** and create one (for example `atlas`).
2. Put the connection string in `.env` at the project root:

   ```
   DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/atlas
   ```

   If the password contains special characters, URL-encode them (`@` becomes `%40`).
3. Create or update the tables, then start the backend:

   ```bash
   cd backend
   python -m alembic upgrade head
   python -m uvicorn app.main:app --port 8000
   ```

4. In pgAdmin refresh **atlas, Schemas, public, Tables**.

| Table | Holds |
|---|---|
| `uploaded_files` | stored files, detected format and encoding, optional CSV column map |
| `analysis_jobs` | each run: status, progress, configuration, statistics |
| `logs` | every parsed log line with its template, cluster and anomaly flag |
| `log_templates` | mined templates and counts |
| `clusters` | named clusters with priority, size and time range |
| `anomalies` | detected anomalies with reason and impact |
| `insights` | root-cause hypotheses and evidence |
| `model_experiments` | stored evaluation runs |
| `reports` | generated report records |
| `ai_runs` | AI workflows with their stage-by-stage trace |
| `llm_calls` | every model call: tokens, estimated cost, outcome |
| `llm_cache` | cached model replies |
| `budgets` | saved spending limits |
| `solutions` | validated AI solutions |
| `remediation_actions` | tracked actions and decisions |
| `audit_events` | audit trail |
| `accounts` | the built-in `local` account that actions and spend are recorded against |
| `users` | reserved, not used |

With SQLite the tables are created automatically at startup. With PostgreSQL the schema is managed by Alembic only, so run `alembic upgrade head` again after updating the code. Data is not copied from SQLite to PostgreSQL.

## Importing a CSV with your own column names

Standard headers (`timestamp`, `level`, `service`, `message`, and similar) are recognised automatically. For anything else:

1. Upload the CSV on the **Upload & Analysis** page.
2. Open **Map CSV columns** on the file card. Atlas suggests a mapping from the header names.
3. Choose which column feeds each field: `message` (required), `timestamp`, `level`, `service`, `component`, `host`, `ip`, `pid`, `thread`, `request_id`, `error_code`, `label`.
4. Press **Apply mapping**. The preview refreshes with the extracted fields. The mapping is saved with the file and used when you start the analysis.

A `label` column holding `normal` or `anomaly` is treated as anomaly ground truth; other values are treated as cluster truth.

## Docker

With Docker running, and a `.env` in the project root (copy `.env.example` if you have none):

```bash
docker compose up --build        # UI http://localhost:8080, API http://localhost:8000/docs, PostgreSQL included
```

- The backend container runs `alembic upgrade head` before starting.
- Compose sets `DATABASE_URL` itself and passes only the variables listed in [`docker-compose.yml`](docker-compose.yml).
- To use Ollama on your computer from the container, remove the `OLLAMA_URL` line from `.env` (the Compose default is `http://host.docker.internal:11434`).
- Ports 8000 and 8080 are published on all network interfaces, so other devices on your network may reach the app, which has no sign-in.
- The Docker build has not been exercised in the authoring environment, so please report any problems.

## Deploy a demo (Render and Vercel)

Read the warning at the top first: a public deployment is open to everyone who has the URL.

`render.yaml` creates the API on Render (you create the free PostgreSQL database in the dashboard and paste its URL as `DATABASE_URL`); the frontend goes on Vercel. Short version:

1. Render: **New, Blueprint**, pick this repo. For AI features add `GROQ_API_KEY`, `OPENROUTER_API_KEY` or `HF_TOKEN`. Wait for `atlas-api` to go live and check `https://<service>.onrender.com/api/health`.
2. Vercel: import the repo, set **Root Directory** to `frontend`, add `VITE_API_URL=https://<service>.onrender.com` (no trailing slash, no `/api`), deploy.
3. Render: set `CORS_ORIGINS` on `atlas-api` to your exact Vercel URL. This limits which websites can call the API from a browser; it does not stop direct requests.

Free-tier limits and the pgAdmin hookup for the hosted database are in [`docs/deployment.md`](docs/deployment.md).

## Configuration

Set in `.env` (the backend reads `../.env` or `backend/.env`). An empty value means "use the default". See `.env.example`.

### General

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | local SQLite file | `postgresql+psycopg://user:password@host:5432/db` for PostgreSQL |
| `CORS_ORIGINS` | localhost dev ports | allowed browser origins |
| `MAX_UPLOAD_MB` | 50 | upload size limit |
| `RATE_LIMIT_PER_MINUTE` | 600 | in-memory request limit (0 disables) |
| `MASK_RULES` | `email,phone,token,password,apikey` | also `ip`, `identifier`, or `none` |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | any Hugging Face sentence-embedding model |
| `EMBEDDINGS_ENABLED` | true | set false to skip embeddings entirely |
| `LOG_LEVEL` | `INFO` | backend log level |
| `POSTGRES_PASSWORD` | `logmind` | Docker Compose database password |
| `VITE_API_URL` | proxied | frontend build-time backend URL when hosted separately |

### AI

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY`, `OPENROUTER_API_KEY` | empty | hosted model providers |
| `HF_TOKEN` | empty | Hugging Face hosted models, and private or gated embedding models |
| `GROQ_MODEL`, `OPENROUTER_MODEL` | empty | one extra model id to offer |
| `OLLAMA_ENABLED` | true | discover local models |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | empty | offer only this installed model |
| `OLLAMA_CONTEXT_TOKENS` | 8192 | context size assumed for local models |
| `LLM_TIMEOUT_SECONDS`, `OLLAMA_TIMEOUT_SECONDS` | 60, 300 | request timeouts |
| `MAX_EVIDENCE_TOKENS` (or `CHUNK_TOKENS`) | 3000 | larger evidence is deduplicated, then chunked |
| `MAX_CHUNKS` | 4 | most chunks per request |
| `PROJECT_BUDGET_USD` | 1.0 | total spending limit |
| `USER_DAILY_BUDGET_USD` (or `USER_BUDGET_USD`) | 0.25 | daily spending limit |
| `LLM_CACHE_ENABLED` | true | reuse validated replies |
| `ALLOW_FAULT_INJECTION` (or `ENABLE_FAULT_INJECTION`) | false | allow simulated failures for the evaluation tasks; leave off on a shared server |

## API

Interactive docs at `http://localhost:8000/docs`. All routes are under `/api`, and none require authentication. Highlights:

| Method | Path | Purpose |
|---|---|---|
| POST | `/logs/upload` | validate and store files |
| GET, PUT | `/files/{id}/columns`, `/files/{id}/column-map` | inspect CSV headers, save a column mapping |
| POST | `/analysis/start` | start a background analysis (returns 202) |
| GET | `/analysis/{id}/status` | poll progress |
| GET | `/analysis/{id}/summary`, `/timeline`, `/logs`, `/clusters`, `/anomalies`, `/insights`, `/evaluation` | dashboard data |
| GET | `/analysis/{id}/export?format=pdf\|csv\|json` | report download |
| DELETE | `/analysis/{id}` | delete an analysis that is not running and has no open action |
| GET | `/models` | model availability and automatic choices |
| POST | `/analysis/{id}/ai-analysis` | model review of a whole run (returns 202) |
| GET, POST | `/analysis/{id}/anomalies/{anomaly_id}/solutions` | read or request solutions |
| POST | `/analysis/{id}/compare` | compare models on one anomaly |
| POST | `/incidents` | report an incident |
| GET | `/ai/runs/{run_id}` | progress and result of an AI request |
| GET | `/actions` | list remediation actions |
| POST | `/solutions/{id}/actions` | create an action (needs an idempotency key) |
| POST | `/actions/{id}/decision`, `/actions/{id}/close` | approve or reject; close an approved action |
| GET, PUT | `/budget` | spend and limits |
| GET | `/ai/calls`, `/ai/audit` | model calls and audit events |

The analysis routes are described further in [`docs/api.md`](docs/api.md).

## Project layout

```
backend/app/{ai,api,core,database,models,schemas,services,utils}
backend/app/pipelines/{ingestion,parsing,preprocessing,templates,features,clustering,
                       anomaly_detection,root_cause,summarization,evaluation}
backend/{tests,migrations,scripts,sample_data}
frontend/src/{components,pages,layouts,charts,services,hooks,types,utils}
docs/            topic pages, reports, screenshots and PDFs
```

## Tests

Backend (79 tests, offline, isolated SQLite database, scripted stand-in for the language models):

```bash
cd backend
python -m pytest
```

Frontend, from the project root:

```bash
cd frontend
npm test
npx tsc --noEmit
```

The backend suite covers parsing, preprocessing, templates, features, clustering, anomalies, root-cause logic, the API workflow, secret masking, CSV column mapping and the AI workflows. UI flows are not covered by automated browser tests.

## Evaluation and experiments

**AI evaluation tasks** run against a running server with real models. Start the backend with `ALLOW_FAULT_INJECTION=true`, then in another terminal:

```bash
cd backend
python scripts/run_evaluation_tasks.py
```

Use a disposable database: the script adds data and temporarily changes the budget. It can spend model credit, and it **overwrites** `docs/evaluation_report.md` and `docs/evaluation_results.json`.

**Clustering experiments:**

```bash
cd backend
python scripts/run_experiments.py      # downloads Loghub samples, writes docs/experiments.md
```

Findings from the executed runs on six real Loghub 2k samples (single run, small samples, see [`docs/experiments_findings.md`](docs/experiments_findings.md)):

- Drain3 beat regex-only template extraction on most datasets (for example Apache 1.000 vs 0.582 grouping accuracy).
- TF-IDF matched or beat sentence embeddings on clustering ARI for these template-driven logs.
- DBSCAN with a k-distance eps was more stable than HDBSCAN, which labelled a large share of points as noise.
- On BGL, a severity-only baseline detected alerts better than Isolation Forest. Content-based unsupervised detection was weak on that sample.

## Design principles

- Observed facts, statistical findings and model predictions are labelled separately.
- Root causes are always "potential, unconfirmed". Evidence strength (Strong, Moderate, Limited) is a count of independent signals, not a probability.
- Priority is a transparent heuristic and its factors are shown.
- Synthetic demo data is always flagged in the UI, in job records and in reports.
- Every metric shown comes from an executed run on the selected data.
- Log text is treated as untrusted data when it is sent to a model.
- Sensitive values are masked before storage. Filenames are sanitised, uploads are size and type limited, search is escaped, 5xx responses never include stack traces.

## Limitations

- There is no authentication or roles. Every request acts as the same built-in account, so one person can both request and approve an action.
- Jobs run in an in-process thread pool, and the budget check is guarded within one process. A multi-instance deployment would need a shared queue, rate limiter and budget lock.
- Model quality ratings and prices in the model catalogue are fixed estimates.
- Priority weights are heuristic and not validated against operator judgement.
- Evaluation used small samples. Do not extrapolate the numbers to full-scale datasets.
- The embedding model needs internet access on first use, with an LSA fallback when it is unavailable.

## Demo workflow

1. Upload & Analysis: load *Synthetic: application service log* (offline) or *BGL (Loghub 2k)*, press Start analysis.
2. Overview: counts, timeline, severity, top clusters.
3. Cluster Explorer: open a cluster to see its template, trend, priority explanation and logs.
4. Anomaly Center: select an anomaly for its reason, impact and logs.
5. AI Analyse & Solve (needs a provider): analyse the logs, request a solution, create an action.
6. Remediation Actions and Audit Trail: approve and close the action, then see what was recorded.
7. Root-Cause Insights: evidence, potential causes, investigation steps.
8. Model Evaluation: compare feature and algorithm combinations or run your own parameters.
9. Reports: download PDF, CSV or JSON.

## Further reading

[Architecture](docs/architecture.md) · [Methodology](docs/methodology.md) · [Datasets](docs/dataset.md) · [API](docs/api.md) · [Testing](docs/testing.md) · [Deployment](docs/deployment.md) · [Experiments](docs/experiments.md) · [Findings](docs/experiments_findings.md)

[Project report](docs/report.md) and [evaluation results](docs/evaluation_report.md) were written while Atlas still had sign-in and user roles, so those parts no longer match the code.
