# Deployment & troubleshooting

**Demo on Render + Vercel (free tiers)**
1. Push the repo to GitHub.
2. Render: *New, Blueprint*, choose the repo. `render.yaml` creates the API (`atlas-api`); create the free PostgreSQL database in the dashboard first and paste its URL when the blueprint asks for DATABASE_URL. The API runs `alembic upgrade head` on start, and the app converts Render's `postgresql://` URL to the `postgresql+psycopg://` form automatically. Open `https://<service>.onrender.com/api/health` to confirm.
3. Vercel: *Add New, Project*, same repo, Root Directory `frontend`, environment variable `VITE_API_URL=https://<service>.onrender.com` (no trailing slash, no `/api`). Deploy.
4. Back on Render, set `CORS_ORIGINS` on `atlas-api` to the exact Vercel URL (no trailing slash) and let it redeploy.
5. To inspect the hosted data, register a server in pgAdmin with the database's *External* connection details from Render.
Demo limits: embeddings are off (512 MB RAM), the free API sleeps after 15 idle minutes (first request takes about a minute), uploaded files live on an ephemeral disk and disappear on redeploy (add a paid persistent disk at `/app/data` to keep them), the free database expires after 30 days. Sign-in is required: set ADMIN_PASSWORD before the first start.

**Docker Compose** (`docker-compose.yml`): `db` (PostgreSQL 16), `backend` (runs `alembic upgrade head`, then uvicorn), `frontend` (nginx serving the build and proxying `/api` to the backend). Set `POSTGRES_PASSWORD`, `CORS_ORIGINS`, `ADMIN_PASSWORD` and `HF_TOKEN` in `.env`. The Docker build was not executed in the authoring environment; run `docker compose up --build` and report issues.

**Split hosting**
- Frontend → Vercel (root `frontend/`, build `npm run build`, output `dist`, env `VITE_API_URL=https://<backend>`); `vercel.json` rewrites SPA routes.
- Backend → any container host (Render/Railway/Fly.io) using `backend/Dockerfile`; set `DATABASE_URL=postgresql+psycopg://...` (managed PostgreSQL), `CORS_ORIGINS=<frontend origin>`, a persistent volume for `/app/data` (uploads, embedding cache, HF model cache). Allow ≥2 GB RAM for sentence-transformers or set `EMBEDDINGS_ENABLED=false`.
- Multi-instance deployments need a shared job queue and rate limiter (not provided).

**ByteXL Nimbus (required for the CA4 submission)**
These are the steps the application needs on any Linux workspace. They have **not** been run on Nimbus; adjust ports and URLs to what Nimbus provides.
1. Clone the repository in the workspace. Create `.env` from `.env.example`; set `HF_TOKEN`, `ADMIN_PASSWORD`, `AUTH_SECRET`, `OLLAMA_ENABLED=false` (unless Ollama runs there) and, for the demonstration, `ALLOW_FAULT_INJECTION=true`.
2. Backend: `cd backend && pip install -r requirements.txt && alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000`. Set `EMBEDDINGS_ENABLED=false` if memory is limited.
3. Frontend: `cd frontend && npm install && VITE_API_URL=<public backend URL> npm run build`, then serve `dist/` (for example `npm run preview -- --host 0.0.0.0 --port 4173`; set `preview.allowedHosts` in `vite.config.ts` if Vite rejects the host name).
4. Set `CORS_ORIGINS=<public frontend URL>` and restart the backend.
5. Verify the deployed version: sign in, load a dataset, analyse, generate a solution, then run `ATLAS_URL=<public backend URL> ATLAS_ADMIN_PASSWORD=... python scripts/run_evaluation_tasks.py`.

**Upgrading an existing database:** run `cd backend && alembic upgrade head` once. If your tables were created by the app itself on SQLite, no action is needed.

**Troubleshooting**
- `ENOSPC: no space left on device` during `npm install` can leave `frontend/node_modules` empty. Either free space, or install on another drive and link it: copy `package.json` and `package-lock.json` to a folder on that drive, run `npm ci` there, then in PowerShell `New-Item -ItemType Junction -Path <repo>\frontend\node_modules -Target <folder>\node_modules`. Run `npm install` again only when dependencies change.
- `ENOSPC` / `parser.ps1 ENOENT` during `npm install` on Windows: the drive is full or a shim write failed; free space or install `node_modules` on another drive and junction it.
- Embeddings fall back to LSA: no internet / HF blocked; the UI warns on the Evaluation page.
- Large files: limit is `MAX_UPLOAD_MB` (default 50).
