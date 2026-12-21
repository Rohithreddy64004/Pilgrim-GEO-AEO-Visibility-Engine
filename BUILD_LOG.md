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
