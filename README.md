# Pilgrim GEO/AEO Visibility Engine

Pilgrim is a React + TypeScript intelligence workspace backed by FastAPI. It can ingest permitted public questions, preserve their source evidence, group recurring questions, generate source-grounded editorial drafts, and measure how a configured AI model answers a fixed buyer-question set.

The application does not create substitute research. With no persisted genuine records, question and content views stay empty. Model-generated brand mentions are an experimental measurement, not real-world market share.

## Architecture

```mermaid
flowchart LR
  React["React / TypeScript / Vite"] -->|"read API, explicit user actions"| API["FastAPI"]
  API --> Store["MongoDB Atlas or local JSON"]
  API --> CSV["Persisted-data CSV exports"]
  API --> Content["Source-verified Markdown drafts"]
  API --> Pipeline["Idempotent pipeline"]
  Pipeline --> StackExchange["Official Stack Exchange API (optional)"]
  Pipeline --> Groundsocial["Groundsocial API (optional, metered)"]
  Pipeline --> Gemini["Google Gen AI SDK (optional)"]
  Pipeline --> Store
```

```mermaid
flowchart TD
  Source["Permitted public source"] --> Normalize["Normalize IDs, question, URL, date, platform, provenance"]
  Normalize --> Persist["Upsert source evidence"]
  Persist --> Extract["Extract questions from persisted evidence"]
  Extract --> Group["Group, rank, retain variations and attribution"]
  Group --> QuestionsCSV["Top 30 questions CSV"]
  Group --> Drafts["Three drafts only when three source-linked groups exist"]
  BuyerSet["Versioned fixed buyer questions"] --> Model["Configured Gemini model, only when enabled"]
  Model --> Responses["Persist exact questions, answers, citations and run IDs"]
  Responses --> Share["Mention/citation metrics and historical CSV"]
```

The pipeline records its run state and persists sources before later processing. Stable provider IDs make repeated ingestion idempotent. Persisted mentions and groups can be rebuilt after a later processing failure. Public-source requests, Gemini calls, and scheduling are disabled by default.

## Frontend pages

- **Overview**: persisted source/group/draft metrics, latest evaluation and pipeline status.
- **Audience Questions**: searchable/filterable groups, source variations, dates, source links, platform counts, attribution and grouping evidence; downloadable CSV.
- **Share of Voice**: the most recent attempt and per-question evidence are shown separately from completed aggregate history. The history table labels latest, historical, and legacy rows; detailed evidence retains run IDs where available. This is not independently verified market visibility.
- **Content Recommendations**: only drafts matched against persisted question groups and source URLs.
- **Pipeline**: persisted run history, current configuration status, and a manual action gated by backend configuration and explicit confirmation.
- **Sources & Data Quality**: provider records, source provenance, platform distribution, attribution/license details and ingestion events.

The React client reads the configured FastAPI URL from `VITE_API_BASE_URL`; it defaults to `http://127.0.0.1:8001` only in development. It has loading, empty and error states and does not issue pipeline requests on page load. The public landing page and dashboard are read-only: public GET routes return persisted dashboard data without operator credentials, while write/admin routes remain protected by HTTP Basic authentication. No API credential or provider key is compiled into the React bundle.

## Providers and evidence

### Public source ingestion

`SOURCE_PROVIDER=stackexchange` selects the official Stack Exchange public API client. It requires no API key for public reads and supports configured sites. It captures provider question IDs, original title/question, site/platform, creation time, source URL, response quota/backoff metadata, author attribution and content-license information when supplied. Requests are bounded to 50 results per page. It honors API backoff, stops when quota is exhausted or rate-limited, and retries only bounded transient network/server failures. A one-time limited coverage check queried Medical Sciences (`hair loss`), Biology (`hair growth`) and Chemistry (`rosemary oil`): 18, 2 and 0 records were returned respectively. This is not a comprehensive coverage analysis or a representative consumer sample. Stack Exchange content attribution/licensing terms apply.

`SOURCE_PROVIDER=groundsocial` selects the existing Groundsocial audience-questions client. Its API usage is metered; the client may issue requests for multiple configured topics and retry transient errors. This provider must not be enabled without explicit authorization and adequate quota. No Groundsocial request was made for this implementation.

Both source clients normalize records into the same persistence boundary. Source IDs are upserted, and synthetic records are excluded from trusted question grouping and draft verification. A public-source API being selectable does not prove that relevant records will be available.

### Gemini measurement

The official Google Gen AI SDK is used for question extraction/grouping support and the fixed buyer-question evaluation. Each SOV run stores a distinct run ID and one independently persisted record per fixed question, including successful answer text, answer status, model/version, question-set version, timestamp, detected brand mentions, and available SDK grounding/citation metadata. Failed, empty, refused, or incomplete answers are not counted as successful zero-mention answers. Aggregate rows are written only after all fixed questions succeed.

Brand mentions are distinct from citations. A brand counts as officially cited only when Gemini returns citation/grounding metadata containing a URL whose host matches that brand's explicit official-domain allowlist. URLs printed in answer text are retained as answer URLs, but are never treated as citations. Gemini metadata may be unavailable; that state is recorded rather than inferred. Results measure model-generated recommendations, not independently verified market visibility, sales, or product efficacy.

One `GEMINI_MODEL` is configured per backend instance. Historical comparisons can include different model identifiers when operators deliberately evaluate with different configurations; the application does not fan out calls to multiple models automatically.

The isolated SOV runner is disabled by default and requires both `ALLOW_METERED_OPERATIONS=true` and `ALLOW_SOV_EVALUATION=true`, plus a configured Gemini API key. `POST /share-of-voice/run` calls only the fixed eight-question text-generation evaluation; it does not ingest sources, extract/group questions, embed text, or generate drafts. `RETRY_ATTEMPTS` is the maximum total SDK attempts per question: the default of 3 allows at most 24 generation attempts per run; its configured maximum of 8 allows at most 64. The endpoint and dashboard show the active upper bound before a run. Do not enable these gates or execute the endpoint without authorization to incur model usage.

### Content and products

Drafts are produced from the three highest-ranked persisted groups that have source URLs. Each draft includes group ID, mention frequency, latest date, suggested format, source references and safe editorial guidance. The repository has no authoritative Pilgrim product catalog, so drafts deliberately make no specific product, ingredient or benefit recommendations. Drafts are not written when fewer than three eligible groups exist; existing draft files are left untouched in that case.

## Configuration

Copy `.env.example` to `.env`, set a unique `API_AUTH_USERNAME` and long `API_AUTH_PASSWORD` using a secure editor, and add provider credentials only when needed. Do not commit `.env`; `.gitignore` excludes it. API operator credentials belong only in the backend environment and are never included in the frontend bundle. Important settings:

| Setting | Purpose |
| --- | --- |
| `SOURCE_PROVIDER` | `stackexchange` or `groundsocial` |
| `STACKEXCHANGE_SITE` | Stack Exchange site key for public questions |
| `STACKEXCHANGE_MAX_PAGES` | Maximum pages fetched per topic (1–5) |
| `GROUNDSOCIAL_API_KEY` | Optional bearer key for the metered provider |
| `GEMINI_API_KEY` | Optional Google Gen AI SDK credential |
| `MONGODB_URI`, `MONGODB_DATABASE` | Atlas connection; URI unset selects local JSON storage |
| `APP_ENVIRONMENT` | `development` or `production`; production validates credentials, HTTPS origins and TLS MongoDB |
| `API_AUTH_USERNAME`, `API_AUTH_PASSWORD` | Required operator credentials for every API route; set only in the backend environment/secret manager |
| `ALLOW_METERED_OPERATIONS` | Backend gate for ingestion and pipeline POST endpoints; defaults to false |
| `ALLOW_SOV_EVALUATION` | Separate default-false gate for Gemini SOV evaluation; still requires `ALLOW_METERED_OPERATIONS=true` |
| `SCHEDULER_ENABLED` | Scheduler setting; scheduled work requires both scheduler and metered-operation flags to be true |
| `PIPELINE_SCHEDULE_DAY_OF_WEEK`, `PIPELINE_SCHEDULE_HOUR_UTC` | Weekly UTC scheduler time |
| `CORS_ORIGINS` | Comma-separated permitted browser origins |
| `VITE_API_BASE_URL` | FastAPI URL used by Vite/React |

The scheduler is weekly, UTC, and limited to one in-process job instance. Run only one scheduler-enabled backend worker. Avoid enabling the scheduler until provider usage and deployment topology are understood.

## Windows PowerShell setup and run

Run from the project root using Python 3.11+ and Node.js/npm:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm --prefix .\frontend install
```

Keep live operations and scheduling off for local UI work. In one terminal:

```powershell
.\.venv\Scripts\Activate.ps1
$env:ALLOW_METERED_OPERATIONS = "false"
$env:ALLOW_SOV_EVALUATION = "false"
$env:SCHEDULER_ENABLED = "false"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
```

In another terminal:

```powershell
npm --prefix .\frontend run dev
```

Open `http://127.0.0.1:5173`. FastAPI docs are at `http://127.0.0.1:8001/docs`.

The dashboard and read endpoints do not trigger providers. The React app prompts for the `API_AUTH_USERNAME` and `API_AUTH_PASSWORD` configured in the backend `.env`. Every API route, including health, readiness, reads and CSV exports, requires authentication. `POST /ingestion` and `POST /pipeline/run` return HTTP 503 unless `ALLOW_METERED_OPERATIONS=true`. SOV evaluation additionally requires `ALLOW_SOV_EVALUATION=true` and a configured Gemini API key. Do not send these requests just to test connectivity.

For a separately authorized one-time SOV measurement, stop the backend and restart it with both gates set in that terminal (keep the scheduler disabled), then explicitly submit:

```powershell
$env:ALLOW_METERED_OPERATIONS = "true"
$env:ALLOW_SOV_EVALUATION = "true"
$env:SCHEDULER_ENABLED = "false"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001
# In a second terminal, after confirming the gates and accepting Gemini usage:
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/share-of-voice/run"
```

The server reports the computed maximum attempt count from `RETRY_ATTEMPTS`; with the default 3, the run may make up to 24 text-generation attempts. The setting is capped at 8, making 64 the maximum supported configuration. Restore the gates to `false` and restart the backend after the authorized run.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Public lightweight runtime/provider/storage status |
| GET | `/ready` | Authenticated persistence readiness check; HTTP 503 when storage is unavailable |
| GET | `/auth/check` | Authenticated operator-credential check for administrative access |
| GET | `/dashboard` | Public persisted dashboard metrics, recent sources and pipeline history |
| GET | `/questions` | Public up to 30 source-verified groups with source evidence and exclusions |
| GET | `/share-of-voice` | Public persisted model evaluation results |
| POST | `/share-of-voice/run` | Isolated fixed-question Gemini evaluation; disabled unless both explicit gates are enabled |
| GET | `/content` | Public drafts whose questions and cited URLs match persisted records |
| GET | `/exports/questions.csv` | Public download of persisted question-group CSV |
| GET | `/exports/share-of-voice.csv` | Public download of persisted share-of-voice CSV |
| GET | `/exports/share-of-voice-evidence.csv` | Public download of per-question run status, mentions, and citation evidence |
| POST | `/ingestion` | Live source ingestion; disabled unless explicitly enabled |
| POST | `/pipeline/run` | Full pipeline; disabled unless explicitly enabled |

## Output files

- `output/questions.csv`: exact columns `group_id, question, mentions, latest_date, example_urls`; top 30 persisted verified groups.
- `output/share_of_voice.csv`: exact columns `run_date, model, brand, answers_mentioning, total_questions`; persisted AI-evaluation rows only.
- `output/share_of_voice_evidence.csv`: per-question run IDs, question-set versions, answer statuses, mentions, citation status, retained SDK metadata, and answer/source URLs. Legacy records without status or run identity are marked `legacy_unverified`; isolate a current measurement by its run ID.
- `output/content/`: exactly three generated Markdown drafts when at least three eligible persisted source-backed groups are available. No placeholder drafts are created.

CSV API downloads are generated from persisted records and include headers with no rows when there is no eligible data. The pipeline does not replace existing CSVs with empty output when a rebuild has no groups/evaluations.

## Offline validation

```powershell
.\.venv\Scripts\python.exe -m pytest -q -m "not integration"
npm --prefix .\frontend run test
npm --prefix .\frontend run typecheck
npm --prefix .\frontend run build
```

The integration-marked test may contact a live provider and is intentionally excluded above. Most provider, pipeline, scheduler and API tests use mocks or local JSON storage.

## Demo walkthrough

1. Start FastAPI and React using the PowerShell commands above with live operations disabled.
2. Visit Overview, Audience Questions, Share of Voice, Content Recommendations, Pipeline, and Sources & Data Quality. Empty source-backed views are expected until genuine records are available.
3. Use Refresh to reload read-only persisted data. On Share of Voice, compare the “Most recent attempt” and question-level status with the separately labeled aggregate history. Download the question, share-of-voice, and detailed evidence CSVs; use the evidence `run_id` to isolate a measurement.
4. Inspect `/docs` and safe GET endpoints. Do not confirm a manual pipeline run unless provider use is authorized and quota/spend limits are understood.

## Deployment requirements and limitations

Deployment has not been configured or verified. Before exposing this app:

- set `APP_ENVIRONMENT=production`; startup validation requires an API username, a password of at least 16 characters, MongoDB persistence using TLS, and explicit HTTPS-only CORS origins;
- build the React static bundle with `npm --prefix .\frontend run build`, set `VITE_API_BASE_URL` to the HTTPS API URL at build time, and serve `frontend/dist/` and FastAPI behind a TLS-terminating reverse proxy; do not expose the backend listener directly to the public internet;
- configure the reverse proxy's trusted forwarded-header IPs, TLS certificates, secure headers/CSP, a secret manager, MongoDB Atlas backups, monitoring and alerting;
- use one controlled backend worker if the in-process scheduler is enabled. The scheduler now also refuses to start unless both API operator credentials and the metered-operation gate are configured;
- apply shared/gateway rate limits when deploying multiple backend workers or replicas. The included sliding-window limiter is process-local (120 general requests/minute per client IP, 3 requests/minute per metered POST, and 10 failed authentication attempts/minute; successful authentication checks use the general limit) and is not a distributed abuse-control system;
- set provider quotas, consent and spend controls before enabling live operations;
- provide a verified Pilgrim product catalog before adding product-specific content recommendations;
- verify Stack Exchange site/topic coverage and attribution requirements with an authorized, controlled query before using its data for publication.

For example, after the HTTPS reverse proxy, secret manager, TLS MongoDB URI and CORS origin are configured, the backend can be launched without development reload using:

```powershell
$env:APP_ENVIRONMENT = "production"
$env:SCHEDULER_ENABLED = "false"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001 --workers 1
```

In production the interactive OpenAPI docs are disabled, and API responses include no-store, anti-framing, MIME-sniffing and referrer-policy headers (plus HSTS). The command binds only to loopback; configure the reverse proxy to terminate TLS and forward only from its trusted address. This is deployment guidance, not a deployment verification.

## Render and Firebase deployment files

- `render.yaml` defines a single-worker FastAPI web service and a separate weekly cron service. The web service keeps metered operations and the in-process scheduler disabled. The cron service uses the gated `run_scheduled_pipeline()` entry point and is the only scheduled execution path.
- `firebase.json` publishes `frontend/dist` and rewrites all hosting routes to `index.html`.
- `.firebaserc` selects the Firebase project `pilgrim-geo-intelligence`.
- Production frontend builds require `VITE_API_BASE_URL` to be an HTTPS URL; localhost is accepted only for development.
- `CORS_ORIGINS` must be set to the actual Firebase Hosting origin(s) in Render. The expected public origins are `https://pilgrim-geo-intelligence.web.app` and `https://pilgrim-geo-intelligence.firebaseapp.com`.
- Render secrets must be entered in the Render dashboard or secret manager. Never put `MONGODB_URI`, `API_AUTH_PASSWORD`, or `GEMINI_API_KEY` in Firebase/Vite variables.

The Firebase project has been created, but no Hosting deployment was made because the Render backend URL is not yet available. The public Firebase URL is therefore not verified. Render deployment remains blocked at Render/GitHub authentication; no live backend URL is claimed.

The backend uses one shared operator credential with HTTP Basic authentication; it has no individual accounts, role-based permissions, MFA, credential rotation workflow, or self-service session management. Authorization is therefore operator-wide, while provider actions remain separately protected by the existing default-off configuration gates. Credentials are sent on each API request: HTTPS is mandatory in production, and no cookie-based session is used. API validation errors and unexpected server errors return sanitized messages; operational logs record authentication failures, throttling and exception types without logging credentials or raw exception messages. MongoDB connectivity is checked by authenticated `/ready`; source and run indexes are created idempotently on first persistence write. A storage outage is surfaced as not-ready or a sanitized API failure rather than a successful empty result.

The frontend package has a small Node test suite and no lint script; TypeScript typecheck and production build are also available checks. No hosted deployment, penetration test, TLS termination, production monitoring, or production security certification is claimed. The controlled collection persisted 20 Stack Exchange records (18 Medical Sciences, 2 Biology); no records came from Chemistry. Those records produced three single-source groups and three editorial drafts; the limited sample does not establish customer demand. The latest recorded Gemini run has eight successful answers, no detected mentions of the six tracked brands, and unavailable citation metadata for all eight answers; this is model-output evidence, not market visibility. No hosted deployment or production readiness is claimed.
