# Pilgrim GEO/AEO Visibility Engine

Pilgrim GEO Intelligence is a public, read-only evidence workspace for understanding
how AI search sees a hair-care brand. It connects permitted public-source questions,
source-grounded editorial drafts, and a fixed buyer-question AI visibility
measurement.

The public dashboard is not a live research feed. It displays only persisted
evidence and clearly distinguishes source records, model-generated answers,
citations, and legacy data.

## Current assignment evidence

- 289 genuine Stack Exchange source records are persisted, including 205
  records appended during authorized collection and 84 previously persisted
  records. No existing source records were deleted.
- The records contain 221 distinct discussion URLs. Sixty-eight duplicate
  rows caused by the `health`/`medicalsciences` site alias are retained for
  audit history, explicitly excluded from grouping with reasons, and no longer
  requested by the default source configuration.
- Current `stackexchange-haircare-v7` processing extracted 33 in-scope source
  questions, produced 32 distinct groups, and recorded 256 exclusions
  (including duplicate aliases and out-of-scope records). Reprocessing the
  configured MongoDB data twice preserved the group IDs; the second pass added
  no source, mention, group, or exclusion records.
- `output/questions.csv` contains the 30 highest-ranked groups with the exact
  required schema. Source IDs, URLs, mention counts, latest dates, and current
  scope versions were checked against persisted records. Two qualifying groups
  fall outside the top-30 export.
- Exactly three source-verified Markdown drafts are present. Their cited
  Stack Exchange titles and URLs match current groups, and all pass the
  unsupported-claim safety check.
- One persisted Gemini visibility run covers 8 fixed buyer questions.
  Sixteen response evidence records exist across that run and legacy data;
  eight legacy records have unknown citation status. `output/share_of_voice.csv`
  contains 12 persisted aggregate rows, including legacy rows. This project
  did not make a new Gemini request.
- Citation metadata was unavailable for the recorded run, so citations are
  not presented as verified. Model-generated recommendations are not
  independently verified market visibility, and one run is not sufficient for
  a historical trend comparison.
- Reddit credentials/access are not configured and no Reddit request was
  made. Groundsocial remains disabled and unused; its prior quota/spend cap is
  exhausted.

## Main features

- Public landing page and read-only dashboard.
- Audience question grouping, frequency, recency, source links, filters, and
  sorting.
- Collection summary with current source records, selected groups, and
  exclusion reasons.
- Original source URLs and exclusion reasons.
- AI share-of-voice comparison for:
  Pilgrim, Minimalist, Mamaearth, The Derma Co, Plum, and WOW Skin Science.
- Separate answer-mention and citation-evidence states.
- Historical run labels for completed, historical, and legacy measurements.
- Three genuine source-linked Markdown drafts.
- CSV exports generated from persisted data.
- Pipeline history and source-quality visibility.
- Per-provider request status/error/quota summaries and scheduler owner,
  runtime gates, last run, and last successful run.
- Public read-only GET access with protected write/admin endpoints.

## Architecture

```mermaid
flowchart LR
  Visitor["Public visitor"] --> Landing["React landing page"]
  Landing --> Dashboard["React read-only dashboard"]
  Dashboard --> PublicAPI["FastAPI public GET routes"]
  PublicAPI --> Mongo["MongoDB Atlas or local JSON"]
  PublicAPI --> CSV["Persisted CSV exports"]
  PublicAPI --> Drafts["Source-linked Markdown drafts"]
  Admin["Authorized operator"] --> Protected["Protected POST/admin routes"]
  Protected --> Pipeline["Ingestion, grouping, SOV, scheduler"]
  Pipeline --> Mongo
```

The React frontend uses `VITE_API_BASE_URL` at build time. Public GET routes do
not require operator credentials. Write/admin routes remain protected by HTTP
Basic authentication and explicit metered-operation gates.

## Technology stack

- Python 3.11+
- FastAPI
- React 19, TypeScript, Vite
- MongoDB Atlas or local JSON storage
- Google Gen AI SDK
- Official Stack Exchange public API
- APScheduler
- pytest and Node frontend tests
- Firebase Hosting and Render deployment configuration

## Project structure

```text
backend/app/
  api/routes.py
  config.py
  database.py
  models.py
  security.py
  services/
frontend/
  src/
  tests/
  package.json
  vite.config.ts
output/
  questions.csv
  share_of_voice.csv
  share_of_voice_evidence.csv
  content/
tests/
render.yaml
firebase.json
.firebaserc
```

## Local setup on Windows PowerShell

Run from the project root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm --prefix .\frontend install
```

Edit `.env` with local placeholders only. Do not commit it.

Start the backend:

```powershell
.\.venv\Scripts\Activate.ps1
$env:ALLOW_METERED_OPERATIONS = "false"
$env:ALLOW_SOV_EVALUATION = "false"
$env:SCHEDULER_ENABLED = "false"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
```

Start the React frontend:

```powershell
npm --prefix .\frontend run dev
```

Open `http://127.0.0.1:5173`.

## Environment configuration

Safe templates are provided in:

- `.env.example`
- `.env.development.example`
- `.env.production.example`

Backend variables are read from the backend environment:

- `APP_ENVIRONMENT`
- `API_AUTH_USERNAME`
- `API_AUTH_PASSWORD`
- `MONGODB_URI`
- `MONGODB_DATABASE`
- `CORS_ORIGINS`
- `SOURCE_PROVIDER` (`stackexchange` or `reddit`)
- `STACKEXCHANGE_SITE`, `STACKEXCHANGE_SITES`
- `STACKEXCHANGE_MAX_PAGES`
- `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`
- `REDDIT_USERNAME`, `REDDIT_PASSWORD`, `REDDIT_USER_AGENT`
- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- `GEMINI_EMBEDDING_MODEL`
- `ALLOW_METERED_OPERATIONS`
- `ALLOW_SOV_EVALUATION`
- `SCHEDULER_ENABLED`
- `SCHEDULER_OWNER` (`apscheduler` or `render_cron`)
- `PIPELINE_SCHEDULE_DAY_OF_WEEK`
- `PIPELINE_SCHEDULE_HOUR_UTC`
- `RETRY_ATTEMPTS`
- `RETRY_JITTER_SECONDS`
- `REQUEST_TIMEOUT_SECONDS`

`VITE_API_BASE_URL` is a public frontend build-time value only. Never place
backend secrets in a `VITE_` variable.

`VITE_PUBLIC_DEMO_MODE` controls the frontend experience:

- Development: `false` (authenticated local workspace; the backend operator
  credentials are requested in memory).
- Production: `true` (public read-only dashboard; no operator credentials
  or sign-in instructions are shown).

The public production build always uses public-demo mode, even if the flag is
accidentally set to false.

## Public API overview

Public read-only routes:

- `GET /health`
- `GET /dashboard`
- `GET /questions`
- `GET /share-of-voice`
- `GET /content`
- `GET /exports/questions.csv`
- `GET /exports/share-of-voice.csv`
- `GET /exports/share-of-voice-evidence.csv`

Protected administrative routes:

- `GET /ready`
- `GET /auth/check`
- `POST /ingestion`
- `POST /share-of-voice/run`
- `POST /pipeline/run`

The public dashboard cannot execute ingestion, Gemini evaluation, pipeline
operations, or scheduler controls.

In local development, the frontend authenticates to `/auth/check` before
loading the dashboard. It can display authorized development controls, but
`ALLOW_METERED_OPERATIONS=false`, `ALLOW_SOV_EVALUATION=false`, and
`SCHEDULER_ENABLED=false` keep collection, Gemini evaluation, and scheduling
disabled until explicitly enabled.

The weekly job is UTC-configured by `PIPELINE_SCHEDULE_DAY_OF_WEEK` and
`PIPELINE_SCHEDULE_HOUR_UTC`. Use exactly one owner: `apscheduler` for an
in-process worker or `render_cron` for the separate Render Cron service. The
included Render web service has the scheduler disabled; its Cron service is
the only configured production owner.

## Assignment outputs

- `output/questions.csv`
  - Exact header:
    `group_id,question,mentions,latest_date,example_urls`
  - 30 source-verified rows from 32 current distinct groups.
- `output/share_of_voice.csv`
  - Exact header:
    `run_date,model,brand,answers_mentioning,total_questions`
  - Existing persisted evaluation rows only.
- `output/share_of_voice_evidence.csv`
  - Detailed per-question answer and citation evidence.
- `output/content/`
  - Exactly three source-verified, safety-checked Markdown drafts.

No synthetic questions, metrics, citations, or successful runs are used to fill
the current evidence gaps.

## Testing

Run the complete offline backend suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -m "not integration"
```

Run frontend checks:

```powershell
npm --prefix .\frontend run test
npm --prefix .\frontend run typecheck
npm --prefix .\frontend run build
```

The integration-marked test may contact a live provider and is intentionally
excluded from the offline command.

## Data methodology and limitations

All source discussions came from the official Stack Exchange API and are
community posts, not verified Pilgrim customer research or clinical evidence.
Persisted records span the Biology, Chemistry, DIY, Fitness, Medical Sciences,
and Skeptics communities. The recurring connector is now configured for
Medical Sciences, Biology, Chemistry, and Skeptics. The prior `health`
API-site alias returned canonical Medical Sciences URLs; these duplicate
records remain preserved but are excluded from frequency and group
attribution. The current connector derives stable IDs from the canonical
question host, and current processing deduplicates exact source URLs before
scope filtering.

The current grouping is deterministic lexical similarity, not Gemini semantic
embeddings. Mention counts use distinct canonical source discussions and
conservatively collapse exact-title cross-site copies. Latest dates and source
links come from persisted Stack Exchange records. The group count describes
public discussion topics, not customer counts or market demand.

The completed Gemini evaluation is model-generated recommendation evidence.
It is not independently verified market share, sales, popularity, or product
efficacy. Citation metadata was unavailable, so no official citation was
verified.

Groundsocial is disabled and never called. The prior quota/spend cap is not
used as a supported source.

## Docker image

The root `Dockerfile` packages only the FastAPI backend and persisted assignment
outputs. It installs the backend runtime dependencies from
`requirements-backend.txt`, runs as a non-root user, binds to Render's `PORT`
(defaulting to 8000 locally), and exposes `/health` as its container health
check. The regular `requirements.txt` includes that backend manifest plus the
existing Streamlit and test dependencies for local development; the backend
image does not build or copy the React frontend.

Build locally with:

```powershell
docker build -t pilgrim-geo-api .
```

Render's web service uses this root Dockerfile. Configure `MONGODB_URI`,
`API_AUTH_USERNAME`, and `API_AUTH_PASSWORD` as Render environment secrets.
Set `CORS_ORIGINS` to only the exact HTTPS Firebase Hosting origin after that
frontend URL is known; the repository intentionally does not invent a
production domain or allow a wildcard. Keep the Firebase frontend build-time
`VITE_API_BASE_URL` pointed at the eventual HTTPS Render service URL and never
put backend secrets in a `VITE_` variable.

The separate Render Cron service remains the sole configured scheduler owner,
but both scheduler and metered-operation flags are disabled until collection
is separately authorized. Live SOV evaluation remains disabled. No deployment
is performed by this repository configuration. The image was built locally
and smoke-tested in a network-isolated container; this is not a Render
deployment verification.

## Deployment architecture

The repository contains configuration for:

- Firebase Hosting: `firebase.json`, `.firebaserc`
- Render Web Service and weekly cron: `render.yaml`
- MongoDB Atlas: backend `MONGODB_URI`

Deployment is not live and has not been production-verified. The public
frontend must use an HTTPS `VITE_API_BASE_URL`; localhost is development-only.
The backend must use production CORS origins, MongoDB TLS, secure secret
management, HTTPS termination, and protected write/admin endpoints.

The included scheduler configuration is disabled in local development.
Render's web service is not the scheduler owner; the separate Render Cron
service is configured as the sole production owner. APScheduler and Render
Cron cannot both own the weekly job. The Render configuration is not deployed
or live-verified. Scheduling and collection remain disabled locally.

## Security notes

- `.env`, local databases, virtual environments, node modules, build output,
  caches, and secret files are ignored.
- Backend secrets are never placed in `VITE_` variables.
- Public read routes are intentionally separate from protected write routes.
- The public UI has no operator credential fields.
- No hosted deployment, penetration test, TLS termination, production
  monitoring, or production security certification is claimed.

## Final local demo readiness (verified 2026-12-21)

- Read-only MongoDB checks found 289 persisted Stack Exchange records, 32
  current groups, 30 exported question groups, and exactly three verified
  drafts. Both required CSV schemas are exact; the SOV export has 12 rows.
- All 30 exported groups were checked against persisted group/source records
  for current scope, discussion URLs, distinct-source mention counts, and
  latest dates. All three drafts match current groups and source links and
  pass the content safety validator.
- A local browser walkthrough rendered all six dashboard sections and showed
  consistent persisted counts: Overview, Audience Questions, Share of Voice,
  Content Recommendations, Pipeline, and Sources & Data Quality.
- Local mode is authenticated; public GET routes are read-only and operator
  write routes require Basic authentication. Production frontend builds force
  the public read-only mode. These behaviors passed offline tests; no live
  production deployment was checked.
- Local scheduler, metered operations, and SOV evaluation are disabled. The
  configured production schedule has one owner (Render Cron), weekly Monday
  at 09:00 UTC. Render is configuration only and has not been deployed.
- No Groundsocial or Gemini request was made during this audit. Groundsocial's
  prior quota/spend cap remains exhausted; a historical partial run is retained
  in the dashboard. The existing Gemini evidence is one 8-question evaluation;
  citation metadata is unavailable, so it is not verified market visibility
  and does not support a historical trend.
- Secret-pattern checks found no real credential in tracked files, scanned
  history, or the production frontend bundle. The only tracked-file pattern
  match is a deliberately fake MongoDB URI in a security-redaction test.
- Offline verification: backend 101 passed (1 live integration test
  deselected), frontend 6 passed, TypeScript typecheck passed, and the
  production build passed. `git diff --check` is clean outside the preserved
  historical `output/share_of_voice_evidence.csv` trailing whitespace at line
  94.
