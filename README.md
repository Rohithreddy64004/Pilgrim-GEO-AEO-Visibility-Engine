# Pilgrim GEO/AEO Visibility Engine

Pilgrim GEO Intelligence is a public, read-only evidence workspace for understanding
how AI search sees a hair-care brand. It connects permitted public-source questions,
source-grounded editorial drafts, and a fixed buyer-question AI visibility
measurement.

The public dashboard is not a live research feed. It displays only persisted
evidence and clearly distinguishes source records, model-generated answers,
citations, and legacy data.

## Current assignment evidence

- 20 genuine Stack Exchange source records were processed.
- 3 relevant question groups were selected.
- 17 source records were excluded by documented scope rules.
- `output/questions.csv` contains the 3 selected groups and the exact required
  five-column schema.
- The top-30 question-group requirement is not satisfied. No synthetic groups
  were added to make the count look complete.
- One completed Gemini evaluation exists for 8 fixed buyer questions.
- The evaluation has no detected mentions of Pilgrim or the five tracked
  competitors.
- Citation metadata was unavailable for all 8 answers.
- Groundsocial is configured locally but remains unused because its quota/spend
  cap was previously exhausted.

## Main features

- Public landing page and read-only dashboard.
- Audience question grouping, frequency, recency, source links, filters, and
  sorting.
- Collection summary with 20 processed records, 3 selected groups, and 17
  exclusions.
- Original source URLs and exclusion reasons.
- AI share-of-voice comparison for:
  Pilgrim, Minimalist, Mamaearth, The Derma Co, Plum, and WOW Skin Science.
- Separate answer-mention and citation-evidence states.
- Historical run labels for completed, historical, and legacy measurements.
- Three genuine source-linked Markdown drafts.
- CSV exports generated from persisted data.
- Pipeline history and source-quality visibility.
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
- `SOURCE_PROVIDER`
- `STACKEXCHANGE_SITE`
- `STACKEXCHANGE_MAX_PAGES`
- `GROUNDSOCIAL_API_KEY`
- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- `GEMINI_EMBEDDING_MODEL`
- `ALLOW_METERED_OPERATIONS`
- `ALLOW_SOV_EVALUATION`
- `SCHEDULER_ENABLED`
- `PIPELINE_SCHEDULE_DAY_OF_WEEK`
- `PIPELINE_SCHEDULE_HOUR_UTC`
- `RETRY_ATTEMPTS`
- `REQUEST_TIMEOUT_SECONDS`

`VITE_API_BASE_URL` is a public frontend build-time value only. Never place
backend secrets in a `VITE_` variable.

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

## Assignment outputs

- `output/questions.csv`
  - Exact header:
    `group_id,question,mentions,latest_date,example_urls`
  - 3 genuine rows from the current evidence set.
- `output/share_of_voice.csv`
  - Exact header:
    `run_date,model,brand,answers_mentioning,total_questions`
  - Existing persisted evaluation rows only.
- `output/share_of_voice_evidence.csv`
  - Detailed per-question answer and citation evidence.
- `output/content/`
  - Three existing source-linked Markdown drafts.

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

The current 20 source records came from the official Stack Exchange API. They
are community questions, not verified Pilgrim customer research or clinical
evidence.

The 17 excluded records were rejected by documented scope rules. Their original
titles, URLs, dates, provider IDs, sites, reasons, and rule versions remain
available to the dashboard.

The 3 selected groups are single-source groups. The evidence is too limited to
support recurring customer-demand claims or the top-30 requirement.

The completed Gemini evaluation is model-generated recommendation evidence.
It is not independently verified market share, sales, popularity, or product
efficacy. Citation metadata was unavailable, so no official citation was
verified.

Groundsocial is not currently usable because its prior quota/spend cap was
exhausted. It is not called by the public dashboard or tests.

## Deployment architecture

The repository contains configuration for:

- Firebase Hosting: `firebase.json`, `.firebaserc`
- Render Web Service and weekly cron: `render.yaml`
- MongoDB Atlas: backend `MONGODB_URI`

Deployment is not live and has not been production-verified. The public
frontend must use an HTTPS `VITE_API_BASE_URL`; localhost is development-only.
The backend must use production CORS origins, MongoDB TLS, secure secret
management, HTTPS termination, and protected write/admin endpoints.

The included scheduler configuration is disabled by default. Production
scheduling requires explicit opt-in and a single controlled execution path.

## Security notes

- `.env`, local databases, virtual environments, node modules, build output,
  caches, and secret files are ignored.
- Backend secrets are never placed in `VITE_` variables.
- Public read routes are intentionally separate from protected write routes.
- The public UI has no operator credential fields.
- No hosted deployment, penetration test, TLS termination, production
  monitoring, or production security certification is claimed.
