# Pilgrim GEO/AEO MVP build log

## Implementation plan

1. Replace Reddit ingestion and configuration with the documented Groundsocial audience-questions API.
2. Normalize questions and source metadata, preserve URL/date/platform, deduplicate, and persist records and provider provenance.
3. Keep Gemini embedding-based semantic grouping and share-of-voice evaluation intact; update dashboard and setup documentation for Groundsocial.
4. Add mocked API tests and a credential-gated live integration test, run the real integration when configured, and verify service/output behavior.

## Implementation

- Added `backend/app/services/groundsocial_client.py` for bearer-authenticated requests to `GET https://api.groundsocial.dev/v1/prism/audience-questions`.
- Configured the client to query five topics: hair fall, hair growth, rosemary oil, hair-care routines, and hair thinning.
- Normalized Groundsocial questions into source records, preserving original question text, source platform, actual source URL when supplied, publication date when supplied, and provider/endpoint/topic/fetch-time provenance.
- Deduplicated by actual source URL or stable provider identifier. Missing URLs remain empty; the client never creates a source URL.
- Added retry handling for transient failures, explicit no-results handling, and quota/authentication failure recording. HTTP 402 stops remaining topic calls without synthesizing replacement data.
- Removed Reddit OAuth settings and the official Reddit ingestion service from application code. A missing key or `DEMO_MODE` now skips collection and creates no synthetic research.
- Stored source provenance with Groundsocial source records and request events; exposed recent queries, API statuses, endpoint, and platform counts through the dashboard.
- Kept the Gemini client, semantic embeddings, and share-of-voice service intact. The pipeline feeds the original Groundsocial questions into the existing Gemini embedding grouper.
- Updated the README and `.env.example` for Groundsocial configuration and the metered endpoint.

## Verification

- `python -m pytest -q -s`: 21 passed, 1 skipped. The live test was skipped on the final suite run because the account had exhausted its Groundsocial quota.
- The credential-gated live integration test previously succeeded against the documented audience-questions endpoint and normalized 23 genuine source records, including source URLs.
- A subsequent full five-topic pipeline call reached the same endpoint but received HTTP 402 on its first topic. The quota event was persisted to MongoDB Atlas and visible through the dashboard; no source records were substituted.
- The pipeline still completed its configured Gemini share-of-voice evaluation and persisted six brand rows. No real Groundsocial questions were available to persist during that run.
- FastAPI `/health`, `/dashboard`, `/questions`, `/share-of-voice`, and `/content` returned HTTP 200. Dashboard provenance showed the Groundsocial endpoint and the recorded HTTP 402 event.
- Streamlit `AppTest` rendered the dashboard, manual-run control, and Groundsocial endpoint provenance without application exceptions.
- `python -m compileall -q backend frontend tests` passed; `python -m pip check` reported no broken requirements.

## Current generated outputs and limitation

- `output/questions.csv` has the required header but no question rows because the full pipeline was blocked by the exhausted Groundsocial quota.
- `output/share_of_voice.csv` contains six actual Gemini evaluation rows for the fixed buyer-question set.
- `output/content/` contains no drafts. Drafts are removed rather than generated from stale or synthetic records when there are no real source question groups; three source-grounded drafts require new Groundsocial results.
- The one successful live API response was used by the integration test and confirmed genuine data retrieval, but it was not stored in Atlas by that standalone test. The next successful pipeline run will persist results normally.

## Submission-readiness recovery (2026-12-20)

- Recovery search was read-only; no Groundsocial or other external data endpoint was called.
- Inspected the session event log and recorded integration-test output, project `data/local_store.json`, MongoDB Atlas collections, pytest temporary directories, and current output files.
- The session log contains only the integration test's summary (`23 real audience-question sources`); it contains no response JSON, individual questions, source URLs, dates, or platforms. The original 23-record response is not recoverable from the available logs.
- The project local store contains only the earlier eight explicitly synthetic records. Atlas contains zero Groundsocial source records and one Groundsocial ingestion event with HTTP 402. Pytest temp directories contain mocked test fixtures, not the live response.
- Therefore no live records were recovered or ingested. `questions.csv` remains header-only, and `output/content/` remains empty. No questions, URLs, dates, drafts, or visibility results were fabricated.
- Recovery-pass validation: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` passed (21 passed, 1 credential-gated integration test deselected) to honor the instruction not to call Groundsocial again. On-disk verification found the required `questions.csv` header with 0 data rows, the required `share_of_voice.csv` header with 6 pre-existing rows, and 0 Markdown drafts. No visibility run was made during recovery.

## React application migration (2026-12-20)

- Added a Vite + React + TypeScript frontend as the primary application interface. The six implemented views are Overview, Audience Questions, Share of Voice, Content Recommendations, Pipeline, and Sources & Data Quality. The prior Streamlit entry point is retained but is no longer the documented primary UI.
- Connected the frontend to the existing FastAPI GET endpoints with a reusable API client, runtime response-shape validation, loading/error/empty states, search and platform filters, and environment-based `VITE_API_BASE_URL`.
- Added configurable FastAPI CORS origins through `CORS_ORIGINS`.
- Extended `/questions` with persisted Groundsocial source records and provenance linked to each group. Dashboard recent sources now include source IDs.
- Restricted `/content` and its dashboard count to drafts whose title matches a persisted question group and whose citations are source URLs linked to that group's persisted Groundsocial records. No drafts are generated by page load.
- Added a confirmation step and duplicate-submission guard to the manual pipeline control. The full pipeline endpoint was not invoked during this work because it can make metered Groundsocial requests.
- Local environment observation: `GET /health`, `/dashboard`, `/questions`, `/share-of-voice`, and `/content` returned HTTP 200 against the running FastAPI app with MongoDB storage. The observed data included 0 Groundsocial source records, 0 question groups, 0 verified drafts, and 6 persisted share-of-voice rows. This frontend work made no Groundsocial calls and changed no output records.
- Browser verification loaded the React app and exercised navigation across all six pages. The pipeline confirmation warning appeared and was canceled; no pipeline submission was made.
- Validation: offline backend suite passed (`27 passed, 1 deselected`); frontend TypeScript check passed; Vite production build passed (191 modules transformed). `npm install` reported 0 vulnerabilities. The native Rollup addon was blocked by the Windows application-control policy, so the frontend uses Rollup's WebAssembly Node package for a verified Windows build.
- Remaining limitations: no genuine audience question records were available in Atlas during this pass, so the audience-question and content views correctly show empty states. API-driven step-by-step pipeline progress and duplicate-skip counts are not exposed by the current backend. Authentication and hosted deployment are not implemented or verified.

## Full-assignment implementation follow-up (offline)

### Changes implemented

- Added a provider-neutral source result contract and an optional Stack Exchange official public-API client. It normalizes provider question IDs, original titles, platform/site, published dates, source links, attribution/license metadata, request parameters, quota and response timing. It honors API backoff, stops on rate limiting or exhausted quota, retries bounded transient network/server failures, and retains partial-failure events.
- Made Stack Exchange the default provider in configuration. Groundsocial remains optional and was not called. API ingestion and pipeline routes remain disabled by default; the weekly UTC scheduler requires both `SCHEDULER_ENABLED` and `ALLOW_METERED_OPERATIONS`.
- Wired the persisted source questions through the existing extractor, stable-key storage, semantic/lexical grouping, ranked top-30 export and source attribution. Synthetic source types remain excluded.
- Added stable per-run IDs/timestamps to AI visibility records so same-day model evaluations no longer overwrite each other. Exact fixed questions and returned answers are persisted, with extracted URLs and separately measured brand mentions and brand-linked citations.
- Made content generation require three source-linked groups, preserve existing drafts when there are too few groups, and include group/frequency/date/source context. Unsafe outcome claims are rejected. No product benefits are asserted because no authoritative Pilgrim product catalog is present.
- Added persisted-data CSV download endpoints, recent pipeline-run history in the dashboard, source attribution display, and share-of-voice CSV controls.
- Reworked README setup/provider/API/limitations documentation and clarified the opt-in settings in `.env.example`.

### Offline verification

- `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **42 passed, 1 deselected**. The excluded integration test can call a real provider. New provider tests use mocks; no external source or Gemini request was made.
- `npm --prefix .\frontend run typecheck` — **passed**.
- `npm --prefix .\frontend run build` — **passed**; Vite transformed 191 modules and emitted a production bundle.
- Read-only output inspection: `output/questions.csv` has the required header and zero data rows; `output/share_of_voice.csv` retains six earlier persisted Gemini rows, each for eight fixed questions; `output/content/` contains no Markdown drafts. This implementation did not query MongoDB, invoke any provider, or modify output/data records.

### Remaining submission blockers

- There are no verified source records/groups in the last observed persisted state, so genuine question rows and three defensible drafts cannot be produced without an authorized source-ingestion run. No substitute questions, URLs, dates, results or drafts were generated.
- Stack Exchange hair-care coverage for the configured site has not been checked; no live query was made. Groundsocial remains quota-metered and was not called.
- No authoritative Pilgrim product catalog is available, so product-specific recommendations are intentionally omitted.
- Authentication/authorization, rate limiting, hosted deployment, production security verification and a single-worker scheduler deployment are still outstanding.

## Authorized bounded Stack Exchange collection

- Confirmed active configuration without revealing credentials: `SOURCE_PROVIDER=stackexchange`, MongoDB mode, one page limit, scheduler configured but metered operations disabled, and Groundsocial/Gemini credentials present. No scheduler was started; no Groundsocial or Gemini call was made.
- Called the official `/2.3/sites` endpoint once (HTTP 200, 365 sites returned, quota 299, no backoff). The discovered relevant sites included Medical Sciences, Biology and Chemistry; the previously configured `health` key was not present among relevant site entries. Site discovery was not repeated.
- Performed exactly three distinct `/2.3/search` requests, each with one page and `pagesize=50`, with client retries set to one attempt for this run:
  - Medical Sciences, `hair loss`: HTTP 200, 18 items, quota 298.
  - Biology, `hair growth`: HTTP 200, 2 items, quota 297.
  - Chemistry, `rosemary oil`: HTTP 200, 0 items, quota 296.
- All 20 returned items normalized with provider ID, HTTPS source URL, original title, site and publication date. None failed the title relevance filter; no items were unnormalizable. All 20 were newly persisted; 0 duplicates were skipped. Persisted records were verified in MongoDB after each request. Three ingestion events preserve query, site, status, quota and retrieval metadata.
- Representative genuine results:
  - “Nicotine (not smoked) and hair loss?” — https://medicalsciences.stackexchange.com/questions/31970/nicotine-not-smoked-and-hair-loss
  - “Does the duration of the head-hair growth phase differ between men and women?” — https://biology.stackexchange.com/questions/113355/does-the-duration-of-the-head-hair-growth-phase-differ-between-men-and-women
  - “Do people with higher body hair growth (eg. Women with hirutism) need more protein?” — https://biology.stackexchange.com/questions/94038/do-people-with-higher-body-hair-growth-eg-women-with-hirutism-need-more-prote
- No throttling, quota exhaustion or backoff instruction occurred. Total Stack Exchange API calls: 4 including the single site-directory discovery; 3 were source searches. No repeated identical request was made.
- Only `sources` (20 new records) and `ingestion_events` (3 events) were upserted; the existing DataStore ensured its configured indexes. No mentions, groups, pipeline run, AI visibility response, or drafts were generated. `questions.csv` remains header-only, the six existing SOV rows remain unchanged, and `output/content/` remains empty.
- Refreshed the React dashboard using read-only GETs: it displayed 20 provider records, 0 question groups and 0 verified drafts; Audience Questions showed its explicit empty state. No scheduler settings or output files were changed.
- Post-change offline validation: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **44 passed, 1 deselected**. Live Stack Exchange calls were made only for the authorized bounded collection above.
- These are Stack Exchange community questions, not evidence that the authors are Pilgrim customers. The collected set is weighted toward Medical Sciences and does not establish Indian hair-care demand or comprehensive coverage of shampoo/scalp-care topics.

## Offline question extraction and grouping (2026-12-20)

- Processed the 20 already-persisted Stack Exchange records using a source-title-only extractor and a conservative hair-care scope filter. No Stack Exchange, Groundsocial, Gemini, or other provider API was called, and the full pipeline and scheduler were not run.
- Preserved exact source titles, URLs, provider question IDs, sites, publication dates, source record IDs, and retrieval provenance in the persisted question mentions and group attributions.
- Accepted 3 source-backed questions and created 3 single-source groups. The other 17 records were persisted in `question_exclusions` with their original evidence and explicit scope reasons (non-scalp hair, medical causes/treatments, supplements, surgery, or chemotherapy procedure).
- Generated `output/questions.csv` with the exact required five columns and 3 real rows, ranked using the persisted publication dates and source counts. The three groups have one distinct source record each; the evidence is too limited to support recurring semantic clusters or customer-demand claims.
- The six existing share-of-voice records were preserved. No content drafts or pipeline run records were created.
- Validation: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **47 passed, 1 deselected**. The deselected integration test can make an external request; it was not run.

## Source-grounded content drafts (2026-12-20)

- Added exactly three Markdown editorial drafts under `output/content/`, each linked to its corresponding persisted Stack Exchange question and labeled for fact-checking and editorial review.
- Draft topics: the scalp-hair growth cycle and limits of a sex-based comparison; practical non-diagnostic hair-loss tracking; and daily washing, carefully distinguishing the source question's “body heat” premise from established evidence.
- Each draft identifies Stack Exchange as a community source, not clinical evidence or verified Pilgrim customer research. No product claims or recommendations were added because no verified Pilgrim catalog was supplied.
- No external APIs, database writes, pipeline runs, or changes to question groups, source records, or share-of-voice records were made for this content-only step.

## Evidence-aware isolated SOV measurement

- Added a default-off `ALLOW_SOV_EVALUATION` gate in addition to the existing `ALLOW_METERED_OPERATIONS` gate. The dedicated `POST /share-of-voice/run` path invokes only the eight fixed text-generation questions; the full pipeline also skips SOV measurement unless the separate gate is enabled. The scheduler setting was not changed and no evaluator/provider call was made.
- Kept Gemini SDK grounding and citation metadata when returned. Official citations require metadata plus a URL hostname matching the configured brand-domain allowlist; answer-text URLs are stored separately and never count as citations. Generic uses of “plum” and “minimalist” require brand context, except the distinctive “Plum Goodness” alias.
- Persisted a separate run and one response record per question with success, failed, empty, refused, or incomplete status. Partial runs retain successful evidence and do not write aggregate SOV rows. Complete runs append by unique run ID, preserving prior history.
- Added `GET /exports/share-of-voice-evidence.csv` and `output/share_of_voice_evidence.csv` generation. The required aggregate CSV columns remain unchanged. The API and React view separate the most recent attempt from completed aggregates, show per-question status/citation evidence, and mark legacy citation counts unverified.
- Recorded the configured request upper bound in the API and UI: 8 questions × 3 attempts by default = 24 maximum generation attempts; `RETRY_ATTEMPTS` permits a maximum of 8 attempts per question (64 total).
- Offline validation: 14 focused backend tests passed using mocked SDK responses; no external APIs, live evaluator, full pipeline, scheduler, MongoDB writes, or existing SOV/output records were used. React typecheck passed and Vite production build passed (191 modules transformed).

## API security and deployment hardening

- Added fail-closed HTTP Basic operator authentication to every API route. The React sign-in flow keeps credentials in memory only, provides sign-out, sends authorization on API and CSV export requests, and does not embed provider or operator secrets in the bundle.
- Added production configuration validation for strong operator credentials, TLS-enabled MongoDB, and explicit HTTPS CORS origins. Production disables interactive OpenAPI endpoints. CORS rejects wildcard/invalid origins, and permits the `Authorization` header for the configured frontend.
- Added process-local sliding-window limits, failed-authentication throttling, rejection of request bodies on provider/pipeline actions, safe validation and internal-error responses, security event logging, and response headers for no-store, anti-framing, MIME sniffing and referrer protection (HSTS in production).
- Added authenticated `/ready` persistence checks. Local JSON readiness validates the store file; MongoDB readiness uses a bounded server-selection timeout. The FastAPI lifespan closes the shared Mongo client. Existing primary and secondary indexes remain idempotently created on first write. The scheduler now also refuses startup without operator authentication, in addition to its existing metered-operation gates.
- Pipeline failures persist a generic operator-facing message instead of raw exception text; API serialization also redacts historical pipeline error messages.
- Tests use mocked MongoDB and local temporary storage. The complete offline backend command passed: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **69 passed, 1 deselected**. `npm --prefix .\frontend run typecheck` passed. `npm --prefix .\frontend run build` passed (191 modules transformed).
- No live provider/API request, full pipeline, scheduler start, real MongoDB connection, or production data/output CSV edit was performed during this hardening work. The integration-marked test remains deselected.
- Deployment is not verified. Remaining requirements include provisioning secrets and TLS MongoDB, configuring the HTTPS reverse proxy and trusted forwarded-header IPs, serving the React bundle over HTTPS, adding shared rate limiting/monitoring, and deciding whether to enable the metered gates or single-worker scheduler.

## Sign-in HTTP 429 regression fix

- The shared browser resource log showed duplicate requests to `GET /auth/check` during initial page load. React StrictMode replays the startup effect in development, and the API client's initial data load was not coalesced.
- The backend had a dedicated five-per-minute `/auth/check` request bucket. It counted successful checks as well as failures, so routine sign-in/refresh activity could exhaust it and return the generic `Request rate limit exceeded.` response. The separate failed-credential limiter already only counted failed authentication; it remains at 10 failures/minute. Successful checks now use the general request limit.
- Coalesced concurrent `fetchAppData()` calls for the same in-memory authorization value. The client still checks `/auth/check` first and only requests protected dashboard endpoints after that check succeeds.
- Added backend tests for repeated successful checks, failure-only throttling and the existing sliding window. Added frontend Node/Vite tests for duplicate StrictMode checks and authentication-before-protected-fetch ordering.
- Verification: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **70 passed, 1 deselected**; `npm --prefix .\frontend run test` — **2 passed**; frontend typecheck passed; production build passed (191 modules transformed).
- No credentials, MongoDB data, output files, provider services, pipeline, or scheduler were changed or invoked.

## Dashboard source provenance correction

- Changed dashboard `data_mode` to derive from verified persisted source record types rather than the latest pipeline execution or configured provider. With the existing 20 Stack Exchange records, the dashboard now reports Stack Exchange; an empty record set is explicitly labeled as having no persisted source data.
- Preserved pipeline history as stored. Partial Groundsocial runs receive the display label “Historical partial Groundsocial run” in the API and React overview/history; the Sources view now distinguishes configured provider settings from observed persisted records.
- Added a mocked dashboard regression test with 20 Stack Exchange source records and a partial Groundsocial history record. No production database, output CSV, pipeline, scheduler, or provider was accessed or changed.
- Verification: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **71 passed, 1 deselected**; frontend typecheck passed; production build passed (191 modules transformed).

## Final SOV evidence and documentation audit (2026-12-20)

- Used read-only MongoDB queries to compare persisted answers/runs/aggregate rows with local exports. The latest run is completed: 8 persisted and exported answers for 8 unique questions, all successful; zero detected mentions for each of the six brands; citation metadata unavailable for all eight.
- The evidence export contains 16 records total: the latest eight plus eight legacy records with no run ID or answer status. The previous renderer labeled those legacy citations as `citation_metadata_unavailable`; it now labels their citation state `legacy_unverified` and normalizes null run IDs during sorting. Refreshed `output/share_of_voice_evidence.csv` from persisted records; it matches the renderer exactly.
- `output/share_of_voice.csv` contains 12 rows (six legacy and six latest) and matches the persisted aggregate export. `output/questions.csv` has its required five-column schema, three rows, and matches persisted groups. Exactly three Markdown drafts exist; each has one source URL matching its persisted question-export group and carries the editorial-review label.
- The SOV UI already separated the latest attempt from aggregate history, but the history table did not identify latest versus legacy rows. Added explicit latest/historical/legacy run labels and chronological ordering. README now documents run-level review, evidence export, legacy provenance and the Node test suite.
- Git status could not be obtained because this workspace is not a Git repository. The root `.gitignore` excludes `.env`; `.env` presence was checked without reading values. A known-token-pattern scan found no matches in project source/build files, and no server-secret environment names appeared in frontend source. Secret values were not printed.
- No Gemini, Stack Exchange, Groundsocial, other provider, pipeline, or scheduler calls were made. MongoDB access was read-only; the only generated output refreshed was `output/share_of_voice_evidence.csv`.
- Offline verification: `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` — **72 passed, 1 deselected**; frontend typecheck passed; production build passed (191 modules transformed). Deployment and production readiness remain unverified.

## Deployment preparation and assignment-critical fixes (2026-12-20)

- Fixed content verification to match each draft against its original persisted source title and source URL, instead of requiring the editorial H1 to equal the grouped question. The three existing Markdown drafts remain unchanged and are now eligible for the content API.
- Exposed `/questions` collection summary and persisted exclusion provenance. The UI now shows processed source records, selected groups, excluded records, original URLs, reasons, dates, and rule versions.
- Added completed-run-only filtering for the SOV historical trend. Legacy rows and incomplete runs are excluded; answer mentions remain separate from citation metadata.
- Added offline tests for repeated stable-ID source ingestion and genuinely new stable-ID appends.
- Added a gated scheduled-pipeline entry point and retained `max_instances=1`, `coalesce=True`, and `replace_existing=True`. The web service scheduler remains disabled; the Render cron service is configured as the one weekly execution path.
- Added production API URL validation: production builds require an HTTPS `VITE_API_BASE_URL`; localhost is development-only.
- Added public lightweight `/health`, `render.yaml`, `firebase.json`, `.firebaserc`, and production/development environment examples.
- Git was initialized at the project root and a clean release commit was created: `aa6d1cc12483bf79d4131ab133bf978d25b18a97`. `.env`, `data/`, virtualenv, node modules, caches, and `frontend/dist` are ignored and were not staged.
- Offline verification: backend **75 passed, 1 deselected**; frontend tests **5 passed**; frontend typecheck passed; production frontend build passed (193 modules transformed); production-mode FastAPI startup served `/health` with HTTP 200 on an isolated local port; `render.yaml` parsed with one web and one cron service.
- Firebase project `pilgrim-geo-intelligence` was created and the default Hosting URL is `https://pilgrim-geo-intelligence.web.app`. Hosting was not deployed because the actual Render backend URL is unavailable.
- Render deployment remains blocked at Render/GitHub authentication. No Render API key or CLI was available, and the browser login page required user sign-in/authorization. No live public URL or deployment success is claimed.

## Public read-only product upgrade (2026-12-20)

- Replaced the normal operator sign-in flow with public read-only dashboard access. The landing page and dashboard no longer show username/password fields or operator-account instructions.
- Split FastAPI routing into a public read-only router for dashboard, questions, share-of-voice, content, and CSV exports, while `/auth/check`, `/ready`, ingestion, pipeline, and isolated SOV write endpoints remain authenticated.
- Added public-read tests and protected-write tests. Public GET endpoints return HTTP 200 without credentials; protected POST endpoints return HTTP 401.
- Rebuilt the landing page around the exact hero message “See how AI sees your brand.” It now includes a persisted-data dashboard preview, actual audience questions, current SOV rows, existing source-linked drafts, source transparency, and a how-it-works section.
- Added a lightweight CSS-only animated beauty-tech silhouette. No Pilgrim product image asset existed in the repository, so the showcase is explicitly labeled illustrative and not actual packaging.
- Added public read-only indicators, removed API URL exposure from the public dashboard, and disabled all live-run controls in the public UI.
- Added question sorting by ranked priority, mentions, and latest date. Pipeline history now exposes duplicate-skipped counts where persisted or computed.
- Browser smoke verification at local ports confirmed public landing/dashboard access, three content drafts, 20 source records, 3 groups, 17 exclusions, completed SOV evidence, historical partial Groundsocial labeling, and no console errors or horizontal overflow at mobile width.
- Offline verification: backend **77 passed, 1 deselected**; frontend tests **4 passed**; frontend typecheck passed; production build passed (193 modules transformed). No provider call, scheduler run, database write, or metered operation was made.

## Public submission repository cleanup (2026-12-21)

- Audited the full tracked-file inventory and Git history before public push.
- Removed the empty root `package-lock.json`, which had no root `package.json` and was an accidental generated artifact. Kept the required frontend `package-lock.json`.
- Replaced the README with a public-submission guide covering architecture, local setup, environment placeholders, public/protected API routes, test commands, current evidence coverage, and deployment limitations.
- Aligned `.env.example` with the current Stack Exchange site and backend development port.
- Security audit: no actual secret pattern was found in the current tree or in any commit in Git history. `.env`, local database files, virtual environments, node modules, build output, caches, and Streamlit secrets remain ignored.
- The exact public submission repository was verified as existing, public, and empty before push. No deployment was performed.

## Local development public-demo mode fix (2026-12-21)

- Root cause: the frontend had no environment-based public-demo switch. The
  public read-only UI and hidden pipeline controls were hard-coded, so local
  development was indistinguishable from the public deployment.
- Added `VITE_PUBLIC_DEMO_MODE` with development default `false` and production
  default `true`. Production builds always resolve to public-demo mode.
- Restored authenticated local-development API access: the frontend requests
  `/auth/check`, keeps operator credentials only in memory, and sends them
  only to the configured API URL.
- Kept public production access credential-free and read-only. Public GET
  routes remain separate from protected write/admin routes.
- Restored local pipeline and SOV controls only for authenticated local mode.
  Backend gates remain the final authority; current local configuration keeps
  metered operations, SOV evaluation, and scheduler disabled.
- Added frontend tests for public mode, local authenticated mode, and mode
  resolution.
- No provider call, collection, live Gemini evaluation, scheduler start,
  database write, deployment, or push was performed.

### Local smoke verification

- The local `.env` now sets `VITE_PUBLIC_DEMO_MODE=false`; the file remains
  ignored and its values were not printed.
- Vite resolves the local development mode to `false`, and the configured API
  URL classifies as localhost.
- Started the backend on `127.0.0.1:8001` and Vite on `127.0.0.1:5173`.
- `/health` returned HTTP 200, authenticated `/auth/check` returned HTTP 200,
  local CORS OPTIONS returned HTTP 200, and the frontend root returned HTTP 200.
- Both local processes were stopped after verification.

## Project 05 completion pass (2026-12-21)

- Added multi-site official Stack Exchange collection across `health`,
  `medicalsciences`, and `biology`, plus broader hair-care topic coverage.
- Ran one authorized official Stack Exchange collection with no Gemini or
  Groundsocial call. The collection appended 56 sources in the first pass and
  8 additional sources in the second pass; persisted source records now total
  84.
- Ran isolated offline question extraction/grouping twice. The first pass
  created 49 mentions, 30 groups, and 35 exclusions; the second pass added zero
  duplicate mentions or exclusions. `output/questions.csv` now has the exact
  required header and 30 genuine rows.
- Expanded scope rules to accept relevant hair-care, scalp-care, dandruff,
  hair-growth, hair-loss, shampoo, and routine questions while retaining
  explicit exclusions for unrelated or medical-procedure topics.
- Added deterministic normalization, stable group IDs, reproducible ranking
  with an injectable `as_of_date`, and tests.
- Added official Reddit OAuth client support with safe unconfigured behavior,
  bounded retries, pagination, stable IDs, provenance, and offline mocks.
  Reddit credentials were not supplied, so no Reddit request was made.
- Disabled Groundsocial selection and pipeline use. Historical Groundsocial
  run records remain preserved, but no Groundsocial request is supported.
- Added a process-local/local-JSON and Mongo-compatible pipeline lock,
  cancellation, stage checkpoints, and graceful scheduler shutdown.
- Added source-health summary fields to the dashboard and API.
- Added question IDs, citation domains, and brand-mention evidence to SOV
  records and evidence exports. Existing historical SOV rows remain unchanged.
- Updated the three existing source-grounded Markdown drafts with search intent,
  target audience, suggested title, and meta description.
- Current evidence: 84 Stack Exchange source records, 49 question mentions,
  30 question groups, 35 exclusions, 16 SOV evidence records, 12 aggregate SOV
  rows, and 3 source-linked Markdown drafts.
- Groundsocial remains unused. No live Gemini evaluation, collection retry
  beyond the bounded connector behavior, deployment, push, or destructive
  database change was performed.

### Final offline verification (2026-12-21)

- Complete backend offline suite: **89 passed, 1 deselected**.
- Frontend tests: **6 passed**.
- Frontend TypeScript typecheck: passed.
- Frontend production build: passed, **194 modules transformed**.
- `git diff --check`: passed.
- Persisted/output verification:
  - 84 Stack Exchange source records.
  - 49 question mentions.
  - 30 question groups.
  - 35 exclusions.
  - `output/questions.csv`: exact header, 30 rows.
  - `output/share_of_voice.csv`: exact header, 12 rows.
  - `output/share_of_voice_evidence.csv`: exact detailed header, 16 rows.
  - Exactly 3 Markdown drafts, each with a real source URL and editorial-review label.
- Git history and current tracked-file secret scan: no known secret pattern.
- `.env`, local database, virtual environments, node modules, build output,
  caches, and Streamlit secrets remain ignored and untracked.
- No live Gemini call, live Reddit call, Groundsocial call, deployment, push,
  scheduler start, or destructive database change was performed.

## Question relevance and duplicate-frequency audit follow-up

- Reviewed the existing 30-row question export and found likely out-of-scope
  genetics/pigmentation, ear-hair, medical treatment-efficacy, unrelated
  skincare, and vague-title entries. Exact-title copies across Stack Exchange
  sites could also inflate group mention counts.
- Tightened scope rules and advanced their version to
  `stackexchange-haircare-v2`. Group frequency now conservatively counts exact
  normalized Stack Exchange titles once across sites, while preserving all
  source IDs and URLs. The question-processing export now writes only the
  current calculated groups rather than re-exporting stale persisted groups.
- Added offline coverage for the scope exclusions, cross-site duplicates,
  preservation of stale persisted records, and exclusion of stale groups from
  the regenerated CSV.
- The configured datastore is MongoDB Atlas. To avoid accessing or modifying
  production data, these revised rules have not been run against the persisted
  source set. The checked-in `output/questions.csv` still reflects the prior
  30-candidate pass and is not certified as 30 valid groups; README documents
  this gap. No external API or database call was made.
- Offline backend suite: **92 passed, 1 integration test deselected**. Frontend:
  **6 tests passed**, TypeScript typecheck passed, production build passed
  (194 modules transformed) using a placeholder HTTPS Render URL for the
  build-time API base.
- Output schema checks still pass: questions CSV has 30 existing data rows
  with the required header; SOV CSV has 12 rows and the required header; three
  Markdown drafts remain source-linked and editorial-review labeled. These
  output rows were inspected only and not rewritten.

## Final source, scheduler, and output verification (2026-12-21)

- Used only previously persisted official Stack Exchange records for this
  follow-up. No provider API, Gemini, Reddit, Groundsocial, scheduler,
  deployment, or GitHub push was invoked.
- Audited the 289 persisted Stack Exchange records and found 221 distinct
  canonical discussion URLs. Sixty-eight duplicate rows came from the
  `health`/`medicalsciences` alias. All records remain stored; duplicate URLs
  now receive explicit exclusion reasons and only their canonical records
  participate in grouping. The connector derives stable source IDs from the
  canonical Stack Exchange host, and default site configuration no longer
  includes the alias.
- Persisted provenance-site counts are Biology 65, Chemistry 25, DIY 4,
  Fitness 2, `health` alias 68, Medical Sciences 68, and Skeptics 57. These
  sum to 289 rows; the alias rows resolve to canonical Medical Sciences URLs.
- Reprocessed the configured MongoDB data twice with
  `stackexchange-haircare-v7`: 33 in-scope source questions, 32 distinct
  groups, 188 out-of-scope records, and 68 duplicate aliases (256 exclusions
  total). The CSV contains the top 30. Both passes retained the same group IDs;
  the second pass added zero source records, mentions, groups, or exclusions.
  No persisted source records were deleted.
- Verified every exported row against current group/source records: group IDs,
  distinct source URLs, mentions, and latest dates match. No duplicate URLs
  remain inside current groups. The API returns 32 current groups and excludes
  stale v6 groups.
- Replaced the prior daily-washing draft, whose source was no longer in scope,
  with an onion-juice evidence-check draft for the top-ranked group, then
  replaced the older monitoring draft with a shampoo-question draft for the
  second-ranked group. The hair-growth-cycle draft covers rank three. All three
  Markdown drafts now pass current-group/source-link verification and the
  content safety validator.
- Normalized local `.env` settings without printing credentials:
  `SCHEDULER_ENABLED=false`, `SCHEDULER_OWNER=apscheduler`,
  `STACKEXCHANGE_SITE=medicalsciences`, and
  `STACKEXCHANGE_SITES=biology,chemistry,skeptics`. Metered operations and
  SOV evaluation remain disabled.
- Added canonical-host deduplication and duplicate-exclusion provenance,
  dashboard source-provider status/quota/error summaries, scheduler owner and
  last-successful-run health, and UI display for excluded URL aliases.
- Scheduler ownership is exclusive: the Render web process does not own the
  job, Render Cron is the configured production owner, and APScheduler callback
  execution is owner-gated. The weekly UTC scheduler remains disabled locally;
  tests invoke callbacks with mocks and do not start a live schedule.
- Persisted SOV evidence remains one visibility run over 8 fixed questions,
  plus 8 legacy/unassociated response records; the 12 aggregate CSV rows also
  include legacy rows. Citation metadata was unavailable for the recorded run.
  No live evaluation was performed.
- Disabled the legacy controlled Groundsocial recovery entry point so it fails
  before any provider request; added a regression test that verifies the client
  is never called.

### Final acceptance checks

- Backend offline tests: **101 passed, 1 integration test deselected**. The
  deselected test is the live Groundsocial integration test; it was not run.
- Frontend tests: **6 passed**. TypeScript typecheck passed. Production build
  passed with 194 modules transformed and a placeholder HTTPS Render API URL.
- Read-only API smoke checks returned HTTP 200 for `/dashboard`, `/questions`,
  `/content`, `/share-of-voice`, and both required CSV exports. The dashboard
  reported 289 source records, 32 current groups, 3 verified drafts, and a
  disabled local scheduler.
- Required CSV headers and row counts were checked: 30 question rows and 12
  persisted SOV aggregate rows. Source URL attribution, deduplicated mention
  counts, latest dates, and all three draft links were checked against MongoDB;
  all three drafts pass the content safety validator.
- Changed source, documentation, frontend, configuration, tests, and requested
  outputs pass targeted `git diff --check`. The whole-worktree check still
  reports a trailing whitespace on line 94 of the pre-existing
  `output/share_of_voice_evidence.csv`; that captured answer evidence was not
  edited to remove whitespace.
- Ignored-file checks confirm `.env`, local JSON storage, `.venv`,
  `frontend/node_modules`, and `frontend/dist` are ignored, and `.env` is not
  tracked. The only high-confidence secret-pattern scan match is the
  intentionally fake MongoDB credential string in the security-redaction
  test fixture; no real credential was found in the worktree or scanned Git
  history.
- No live Stack Exchange, Reddit, Gemini, or Groundsocial request was made in
  this follow-up. No scheduler was started, and no deployment or push occurred.

### Final local demo readiness audit — 2026-12-21

- Read-only persistence/output verification: 289 verified source records, 32
  current question groups, and 30 CSV rows. Every row matched a current group
  and source evidence for URL attribution, deduplicated mention count, and
  latest publication date. Required question and SOV CSV headers matched
  exactly; the SOV CSV contains 12 aggregate rows. The evidence CSV retains
  its 22-column schema and 16 evidence rows.
- Exactly three Markdown drafts were present. All three passed current group,
  source URL/title, and safety validation; four source references were matched
  to persisted provider records.
- A browser smoke walkthrough rendered each of the six sections against the
  local FastAPI API and persisted MongoDB data. Overview, question coverage,
  six-brand SOV, three drafts, historical pipeline status, and Stack Exchange
  provenance were visible. No write route or external provider was invoked.
- Local settings read without printing values: MongoDB storage; Stack Exchange
  source; operator auth configured; `ALLOW_METERED_OPERATIONS=false`,
  `ALLOW_SOV_EVALUATION=false`, `SCHEDULER_ENABLED=false`, owner
  `apscheduler`, weekly setting Monday 09:00 UTC. Render configuration assigns
  the sole production schedule to its separate `render_cron` owner at Monday
  09:00 UTC; it remains undeployed.
- API security and frontend mode checks passed: public GET endpoints work
  without credentials; ingestion, pipeline, and SOV writes require operator
  authentication; frontend tests cover local authenticated mode and
  production read-only mode. Production behavior is verified from code/tests,
  not from a live deployment.
- Groundsocial and Gemini configuration-presence indicators were observed
  without revealing values. Groundsocial remains unusable due to its exhausted
  quota/spend cap; the active provider is Stack Exchange, the pipeline refuses
  Groundsocial selection, and controlled recovery fails before any request.
  SOV and metered gates are off locally. No Groundsocial or Gemini request was
  made, no pipeline was run, and no scheduler was started.
- Secret scan: `.env` is ignored and untracked; 4 reachable Git commits were
  scanned without finding a secret pattern; the production bundle had zero
  high-confidence secret-pattern findings. One working-tree pattern match is
  the deliberately fake MongoDB URI in `tests/test_security.py`.
- Tests/build: `pytest -q -m "not integration"` — 101 passed, 1 deselected;
  frontend tests — 6 passed; TypeScript typecheck passed; production build
  passed with 194 modules transformed. The browser audit rendered all six
  sections from persisted data.
- The historical SOV evidence file was not edited in this audit; its SHA-256
  at verification was
  `8A9C099C2C359A17CB7675561640563C307CBB90A8364DA73AD3D1571C557883`.
  Full `git diff --check` reports only its existing trailing whitespace at
  line 94, preserved as requested; the remaining diff passes.
- Remaining limitations: only 32 current question groups exist (30 exported);
  SOV evidence is one 8-question Gemini run with unavailable citation
  metadata; there is no verified SOV trend, no Reddit collection, Groundsocial
  is unavailable, and no production deployment or production security review
  has been performed. The local demonstration script is intentionally not part
  of the public release.

### Docker and Render release candidate — 2026-12-21

- Added a root Dockerfile using `python:3.11-slim-bookworm`, a dedicated
  backend-only runtime requirements manifest, a non-root `app` user, a dynamic
  `PORT` command, and a `/health` container health check. `requirements.txt`
  now includes that backend manifest plus the existing Streamlit and test
  dependencies for local development.
- Added `.dockerignore` rules for Git metadata, virtual environments, caches,
  environment/credential files, local databases, logs, test files, frontend
  dependencies/build output, recordings, and the local-only `DEMO_SCRIPT.md`.
  The Docker build context retained the required `output/` files and three
  drafts.
- Docker build passed. A temporary container ran with `--network none`, no
  MongoDB URI, and safe test settings. Its `/health` endpoint returned HTTP
  200; container health became `healthy`; it ran as `app`; `/app/.env` and
  frontend files were absent; required output CSV and all three drafts were
  present. The named test container was stopped and removed.
- Updated the Render web service to use the root Dockerfile and kept
  `/health`, `autoDeploy: false`, environment-supplied MongoDB Atlas and API
  authentication, and a strict explicit-origin CORS setting. The exact
  Firebase Hosting origin remains to be set in Render; no domain was invented.
- Kept Render Cron as the sole configured scheduler owner, but disabled both
  its scheduler and metered operations; SOV evaluation remains disabled for
  web and Cron. No Groundsocial setting was added. Neither service was
  deployed.
- Offline backend suite: 101 passed, 1 live integration test deselected.
  Frontend tests: 6 passed. TypeScript check passed. Production build passed
  with 194 modules transformed. Required CSV headers/row counts remained
  valid.
