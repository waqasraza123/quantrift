# Current Session

## 2026-12-17 — Daily trend trading video

- Added a full-width video hero above the chart setup on `/`. The 44-second clip plays on demand with native controls and a poster frame.
- Assets live in `apps/web/public/media/`. The MP4 retains the source streams with fast-start metadata.
- Targeted frontend ESLint, full media decode and `git diff --check` passed. Browser playback, tests and builds were not run.

## 2026-12-12 — Automatic sample setup retired

- Removed the workspace initialization gate and retired the starter-content API routes. Terminal and Scanner load directly. Existing sample rows, the applied migration and historical test fixtures are retained.
- Typecheck, targeted ESLint, API route inventory, and mocked Chromium regression passed.
- No database changes, commit, push or deployment.

## 2026-12-12 — One-click Binance Futures shortlist

- Scanner defaults to one intraday ranking with up to five longs and five shorts. Advanced settings keep horizon, shortlist size, filters and the optional question editable. Previous results remain visible during a refresh.
- Enabled the research scanner in the ignored local API environment. No live orders, hosted scan, migration, commit or deployment.
- Verification: 16 Futures unit tests, 3 mocked Scanner Playwright tests, frontend typecheck, targeted ESLint and diff check passed. The previous public Binance run used a disposable local database. Start with `bash scripts/dev-api.sh` and `cd apps/web && npm run dev`, then open `/scanner#binance-futures`.

## StealthTrails Spot monitoring setup

- The authorized BTCUSDT 1h configuration was saved in Neon with forming candles enabled. Binance Spot REST and WebSocket were reachable, but the universe refresh exceeded the REST response size cap before creating any subscription. All-coin monitoring discussion followed.

## Live terminal chart selection

- A scoped read-only Neon check found StealthTrails has one active synthetic source and zero live subscriptions. No hosted data or configuration was changed.
- Terminal now prefers a connected live source for the selected symbol/timeframe, polls live candles every 3 seconds, draws forming candles, and keeps indicators on finalized candles. Starter setup no longer pins the synthetic source. Chromium verified live source selection and an updating forming candle using mocked data. Typecheck and targeted lint passed with existing hook warnings. Live worker configuration is documented in apps/api/docs/live-runtime.md.

## 2026-12-11 — Binance Futures local preview

- Batched Futures symbol setup, enlarged bounded evidence batches, and limited new candle archives to published candidates. Kept provider pacing, raised concurrent evaluations to eight, and added workspace-scoped saved-scan links. Empty Redis settings now select the in-memory limiter.
- Live public Binance scan returned HTTP 200 in 21.6 s across 60 contracts and both horizons on disposable local PostgreSQL. Saved run and a 160-candle window returned HTTP 200. A Chromium-initiated live scan also returned HTTP 200 and rendered both horizons in 26.3 s; latest run 329b4444-ef84-4a3b-8a68-a81dd4b2e18f. Futures tests: 17 passed. Preview uses localhost web 3017/API 8017 and a disposable DB. Production data, settings, and deployment were not changed.

## 2026-12-10 — Full catalog audit and historical runtime stabilization

- Neon public catalog exactly matched a local replay to `202612081200_futures_scanner`. Inventory: `docs/schema-catalog-drift.json` (columns/types/nullability/defaults, keys, CHECK values, indexes, validation, native enums). Five pending revisions lead to `202612101300_legacy_contracts`, with no missing mapped tables or columns after disposable replay. Legacy unknown confidence is NULL. Export/playbook migrations retain old evidence and scope.
- Reviewed all five pending migrations. Disposable PostgreSQL upgrade preserved synthetic legacy values, and an empty upgrade/downgrade cycle passed. Starter checkpoints now own their artifact transactions. Synthetic 22-step initialization and failed inner-commit rollback passed. Fixed historical signal-priority risk metadata and integer candle replay handling.
- Explicit Neon test DSN, TLS, direct endpoint authorization, production-host denial and read-only database marker are documented in `docs/deployment.md`. Isolated Neon branch DSN unavailable. Live probes only: liveness 200, database 200, readiness 503; later warm Neon acquisition 0.73–0.96 s and SQL round trips 0.240–0.248 s. Local API benchmark and exact verification commands in deployment runbook.
- 134 targeted Python tests passed on disposable PostgreSQL. Web typecheck and targeted lint passed. Mocked starter and two Studio scenarios passed. Studio drawing persistence remains failing in Chromium. Full Paper Lab browser suite was not completed. No live migration/data writes, checkout env changes, commits, pushes or deployment. Futures remains disabled locally.

## 2026-12-10 — Runtime and Neon reliability investigation

- Queried Neon catalogs and timed read-only SQL. Head is `202612081200_futures_scanner`. Confirmed market-session and data-quality migrations predate ORM contracts. Added two forward reconciliations after pending Studio/discovery. Offline upgrade/downgrade generation passed. Full drift inventory and timings: `docs/deployment.md`.
- Shared pool now serves health and observability, with bounded checkout/connect and quiet typed errors. Removed billing writes from lifespan. Auth uses joined reads, a five-minute heartbeat, request-scoped identity reuse, and server-render deduplication. Starter polling honors leases and expected steps, pauses on failure, and creates advanced evidence before setup context. Futures defaults off and local effective setting is false.
- Live read-only diagnostics returned liveness 200, DB 200 and readiness 503 with schema_incompatible. Targeted pytest 57 passed, 5 DB integration cases skipped. Chromium mocked starter test, web typecheck, targeted ESLint/Ruff/mypy and diff check passed.
- No isolated development branch DSN available. No migrations, production writes, env edits, commits, pushes or deployments. Next: validate legacy backfills and synthetic artifacts on an isolated branch, reconcile dataset/playbook drift separately, and collect per-stage timings under realistic concurrency.

## 2026-12-10 — Relocated virtualenv recovery and npm review

- API startup detects moved/broken virtualenvs, archives them, prefers Python 3.12 for creation, and invokes Uvicorn through Python. The pyproject stamp skips repeat installs. Local API health returned 200 with billing disabled and a loopback-only DB configuration. Detection fixtures and stamp reuse passed. Fresh rebuild archived the fixture and created a new venv, but PyPI access interrupted installation.
- Initial npm audit returned 14 findings. An isolated lock refresh with Next and @next/env 15.5.29, Next PostCSS override 8.5.34, and brace-expansion@1 override 1.1.22 audited clean with lifecycle scripts disabled. Sharp, unrs-resolver and fsevents loaded from the existing install. Proposed frontend dependency changes still need Node 22 verification. No env edits, DB changes, commits or pushes.

## 2026-12-10 — Local development with hosted Neon

- Existing ignored API env already uses Neon and session auth. Created ignored web env with local API proxy and session auth. Read-only database connectivity check passed over network. No migrations or login performed. Start with scripts/dev-api.sh and scripts/dev-web.sh.

## 2026-12-10 — API startup import fix

- Deferred annotations in market research and backtest research repositories, where class methods named list shadow the built-in during import. Local FastAPI app import and git diff --check passed. Pushed as 815caf8 to origin/main. Neon configuration was preserved. Vercel rollout and live login remain unverified.

## 2026-12-10 — Live token shortlist capability review

- Reviewed Futures shortlist and Spot monitoring runbooks. Verified the public Scanner route redirects to login. Authenticated Futures availability and live scan output remain unverified. No application changes.

## 2026-12-09 — Scheduled historical discovery and notification center

- Added `research_scanner` modules and `/terminal/research-scanner`: private daily/manual schedules,
  delayed native spot research, versioned descriptive findings, persisted frame readings and digests,
  original-input chart checks, notes/snapshots, compatible experiments and existing manual Paper Lab.
- Existing durable queue handles checkpoints, global admission, leases, cancellation/recovery, separate
  delivery retries/quiet hours, opt-in private inbox and verified Resend adapter. Existing experiment/
  assessment completion hooks enqueue bounded recipient fanout. Copilot read-only retrieval/citations
  preserve owner/dataset/cutoff and exclude external integrations. No new ingestion or execution.
- All three feature flags default false; optional Docker profile uses the existing job worker. New
  unapplied `202612082000_research_discovery` -> `202612081600_indicator_studio`; source graph has
  113 revisions, one leaf, no missing parents. Configured DB was not accessed or migrated.
- Final source review retained frozen native configurations, original quality/conflict checks,
  pre-provider attempt receipts and parent-first retention/save locks. Scanner uses the existing
  server application shell with a scoped client query provider; runtime behavior remains unverified.
- Preserved all prior Native Studio/uncommitted work. Source formatting only; no tests, lint/type checks,
  builds, benchmarks, providers, delivery, deployment, commits or pushes. Phase 7 remains NOT READY.
- Architecture, file inventory, API/limits, temporal policies, limitations and exact deferred commands:
  `apps/api/docs/scheduled-research-scanner.md`. Next: owner-authorized static/numerical/security/browser
  checks, disposable migration cycle, concurrent/restart/provider-boundary acceptance and separately
  approved email testing. Do not enable or claim readiness from source review.

## 2026-12-08 — Native Indicator Studio and advanced historical terminal

- Implemented canonical native Python indicators, typed registry/extension example, bounded historical
  calculation API/cache, confirmation-aware zones/structure, selected-only narratives and immutable
  native evidence on existing snapshots. Existing research formulas remain explicit and unchanged.
- Integrated existing terminal with stable Lightweight Charts 5.2.1 panes/series/primitives, Studio,
  templates/settings, legends/dashboard, historical selectors and private profiles/layout/drawings.
  Explicit native Copilot context/citation and pinned-clock Paper Lab overlays reuse existing services.
  Saved research restores original calculation/warmup settings with source/cutoff/revision fences;
  the existing snapshot-list API adds native-only and server-side as-of filtering.
- New revision `202612081600_indicator_studio` -> `202612081200_futures_scanner`; three owner-scoped
  tables only; NOT applied. Source graph inventory: 112 revisions, one leaf, no missing parents.
  `NATIVE_INDICATOR_STUDIO_ENABLED=false` and bounded settings added to `.env.example`; no local env edits.
- Tests and synthetic benchmark scenario added, NOT executed. No application/integration tests, lint,
  type checks, builds, migrations, providers, benchmark, deployment, commit or push. Ruff/Prettier source
  formatting only. Phase 7 remains NOT READY; Pine source/export parity and all runtime gates are pending.
- Working tree remains uncommitted. Preserve the earlier capability review note and all prior work.
  Files/architecture/formula inventory/extension guide/API/limits/exact deferred commands are recorded
  in `apps/api/docs/native-indicator-studio.md`; terminal/development/deployment/research runbooks link it.
- Next: only after explicit authorization, run targeted numerical/security/browser checks, native API
  and web static checks, disposable migration upgrade/downgrade, all 24 acceptance steps and separately
  authorized synthetic benchmark. Do not enable or claim release readiness from source review.

## 2026-12-08 — Chart and Pine Script capability review (before native implementation)

- Terminal uses TradingView Lightweight Charts 5.2.1 with our source-scoped candle data, configurable
  built-in indicators, chart types/themes/layout and drawing overlays. No Pine runtime/import/editor
  or user-defined indicator registry exists. Some preferences/drawings persist only in localStorage.
- Official TradingView documentation confirms Advanced Charts/Trading Platform also cannot execute
  Pine directly. Proposed path: inspect the user's Pine source, port supported logic into native
  calculations/renderers with editable inputs, and share validated backend logic with Futures scanning
  if requested. Exact parity depends on warmup, smoothing, timeframe alignment and repaint behavior.
- User has not supplied the indicator yet. No implementation, tests/builds, migration or provider calls.

## 2026-12-08 — Apply configured Neon migrations

- User explicitly authorized migrations after all source was pushed to main in `54ff232`.
- Confirmed configured direct/runtime URLs identify the same Neon database without printing secrets.
  Native direct/pooled connections timed out, including escalated bounded retries. Neon HTTPS SQL
  readback established starting revision `202611011600_starter_content`.
- Corrected Paper Lab `queue_types()` to use `op.drop_constraint`/`op.create_check_constraint`,
  matching the `ck_<table>_<name>` convention already used by preceding migrations and ORM models.
- Generated exact Alembic offline SQL for all seven revisions through `202612081200_futures_scanner`.
  Applied 137 migration statements via an atomic Neon HTTPS batch, with locked starting-revision
  guard, version-column sizing and bounded lock/statement timeouts; batch returned successfully.
- Separate post-commit reads confirmed head `202612081200_futures_scanner`, ten representative new
  tables and representative Futures/Paper Lab/assessment protection triggers. No data seeding,
  feature-flag/environment change, provider/AI call, application test, build, lint/type check or deployment.
- Prior unapplied notes below describe implementation-time state; configured Neon is now migrated.
  Full disposable migration/recovery suites and application/worker/browser/live Futures acceptance
  remain owner-run. Publication includes the migration fix and current database status documentation.

## 2026-12-08 — Publish all pending work to main

- User explicitly requested `git add .` and publication of all code to `origin/main`, including
  pending historical intelligence/research, AI/Copilot, Paper Lab, Phase 7 hardening and Futures work.
- Publication scope includes all non-ignored tracked and untracked changes, plus repository memory.
  Tests, builds, lint/type checks, migrations and live provider acceptance remain owner-run and unverified.
- Publishing source does not apply the pending migration chain or establish runtime readiness.

## 2026-12-08 — Futures long/short shortlist implementation

- User requested Futures candidate discovery and both horizons. Added `futures_scanner`: explicit
  bounded question/structured scan, independent intraday 1h/5m and swing 4h/1h top-N long/short
  rankings, active crypto USDT perpetual universe, configurable filters, deterministic versioned
  scoring, finalized/gap-free history and quote freshness, exclusions and partial deadline reporting.
- Shared normalizer/validator/bulk candle ingestion, isolated Futures source and `.P` symbols,
  immutable scoped scan/manifest storage, fingerprint-checked inputs and paginated history APIs.
  Migration `202612081200_futures_scanner` follows `202612072000_paper_lab`; NOT applied. Registered
  model/router/settings and updated disposable migration-head/table expectations. ATR accepts a
  structural price-range Sequence so canonical candles and Futures bars share the same formula.
- Scanner page and terminal Futures tab accept the requested question, default Both and 10 per side,
  show metrics/score evidence, funding/spread, excluded markets, expiry, saved history and JSON export.
  Historical Copilot links to Futures; historical tools/memory stay unchanged. Proxy forwards aborts
  for normal requests too. Scan cancellation cleans up tasks and uncommitted writes.
- UI form/state and result/evidence presentation are separate reusable components in
  `src/components/scanner/FuturesScanner.tsx` and `FuturesScanResults.tsx`.
- Admission is one scan/workspace/minute, two globally/minute; Redis needed across API workers.
  Collection/storage deadlines 40/15 seconds; provider pacing and process-local Retry-After cooldown.
  `FUTURES_SCANNER_ENABLED=true` only permits explicit scans; ignored local env files unchanged.
- Added unit, disposable PostgreSQL and mocked Playwright suites; unrun. Source formatting only;
  no tests/builds/lint/type checks/migrations/provider calls/browser/deployment/commit/push performed.
  Existing Phase 1–7 and unrelated working-tree edits preserved. Runbook `apps/api/docs/futures-scanner.md`.
- Owner next: review/apply migrations only when authorized; run new suites and full Phase 7 checks,
  especially authenticated scope, canonical input precision/conflict rollback, exact fingerprints,
  shared Redis limits, deadlines/cancellation and real Futures protocol/region acceptance. Not verified
  or production ready. Continue the existing no-tests/no-builds hold until the user authorizes it.

## 2026-12-08 — Binance Futures shortlist capability review

- Source review: Binance monitoring/polling targets Spot; no Futures adapter or dedicated top-10
  long/top-10 short selection workflow found. Existing signal priority ranks stored review items.
- Historical Copilot tools/prompts do not launch live scans or provide opportunity rankings.
- Exact request needs Futures universe/data ingestion, explicit directional ranking and a scan/API/UI
  workflow. Phase 7 readiness remains unverified. No application code, tests/builds, provider calls,
  migrations, commit or push performed.

## 2026-12-08 — Phase 7 source hardening; owner retains verification

- Initial HEAD `71ee9c34a8739d65ad332ac4f762c003452b60ee`; 49 modified tracked paths, 62 untracked
  entries preserved. Baseline saved at `/var/folders/4v/zrn4fc7s68l7pxtj414smwsc0000gn/T/quantrift-phase7-8b29m3td/`.
- User initially authorized isolated verification, then instructed "do not run any builds, leave
  the testing to me." No test suite, lint, type check, migration, application build, provider call,
  deployment, commit or push ran. No dependency installation or disposable DB creation occurred.
- Before the hold: read instructions/memory/development/deployment/integration/operational contracts;
  captured git baseline/tool versions. Existing venv Python 3.13.5; default Node 26.6.0/npm 11.18.0;
  Node 22.17.0 available; PostgreSQL 14 tools/17 installation present. `pip check` reported no broken
  installed requirements, but declared tzdata was absent; Go absent from PATH and worker go.sum
  missing. Docker info failed on absent daemon socket; requested Desktop launch, no follow-up
  readiness check or container start. These are environment observations, not application checks.
- Candidate patches (UNVERIFIED): `app/core/database_safety.py` accepts only explicit local
  disposable test names, rejects target override queries, compares canonical DB endpoints across
  credentials/driver/SSL forms and checks custom write-smoke targets. `apps/api/conftest.py`
  isolates implicit dotenv, forces validated test runtime/direct URLs and blocks external socket
  connections in pytest. Explicit fixture env files remain possible. Remote Neon tests are now
  intentionally refused; name/host admission still requires operator proof of disposability.
- `job_queue/service.py` rejects inactive/expired start or heartbeat and commits terminal
  acknowledgements when requested without rewriting their status. Dispatcher fences both success
  and failure for replay/assessment/chat/simulation, handles aborted SQL transactions before lookup
  and avoids raw protected exception payloads. Historical replay checks live lease before renewal
  and after its savepoint batch; expiry raises without publishing failure or partial observations.
- Added unrun regressions in `test_database_safety.py`, `unit/test_job_queue.py`, new
  `unit/test_phase7_worker_fencing.py`, new `test_test_isolation.py`, and historical-research
  integration cases for expired renewal and mid-batch expiry rollback. No claims of reproduced or
  runtime-resolved defects; P7-DB/ENV/LEASE/JOB/PRIVACY references are candidate findings.
- Authoritative release matrix/runbook appended to `docs/deployment.md`; development/integration
  and Phase 1–6 operational notes link it. Project memory updated. No new migration/config/provider/
  strategy/AI role/accounting formula/order execution was introduced; ignored local env unchanged.
- Status NOT READY. Owner next steps: clean Python3.12/Node22/Go dependencies incl tzdata/go.sum;
  separately created disposable PostgreSQL fresh/legacy/repeat/downgrade/constraint/schema checks;
  Ruff/mypy/unit/full integration/Go/frontend/browser/build gates; two-user/two-workspace security,
  temporal as-of→retrospective→as-of isolation, exact ledger reconciliation and multi-worker recovery;
  complete Phases 1–6 acceptance. None is verified by this pass. Do not resume verification, builds,
  migrations, provider calls, commits or pushes without new authorization.


## 2026-12-07 — Phase 6 historical Paper Lab

- Added `apps/api/app/modules/paper_lab/`: typed exact-decimal configuration/account state,
  user-owned virtual portfolios, independent run versions, source/fingerprint pinning, bounded
  preparation and historical replay, manual immutable decisions, next-finalized-close accounting,
  weighted-average basis, fee/adverse-adjustment separation, immutable ordered ledger, valuations,
  completed performance/equity/drawdown, compatible baselines and paginated exports. No exchange
  execution adapter, account credentials, short/margin/borrow or AI transaction selection.
- Reused candle quality/finality/source contracts, research snapshots, historical compatibility,
  saved assessments, observational paper plans, existing journal and queue/lease infrastructure.
  Original simulation journal notes are immutable and owner-private; separate completed reviews
  preserve user assertions and later outcomes without rewriting original evidence. Shared briefs/
  routines exclude Paper Lab notes; legacy journal reads honor ownership for these records.
- `/paper-lab` + terminal Paper Lab implement portfolio/setup/version history, explicit replay
  controls, manually entered quantities/notes/research links, native historical candles, accounting,
  performance charts, reviews/baselines/exports. The dedicated historical view replaces live quote/
  signal panels. Client epochs, aborts, stable retry IDs and backend clock guards reject stale work.
- Eight private Copilot tools read explicitly selected completed retrospective simulations only.
  Existing graph/provider/billing limits apply; no model call occurs just by opening reflection.
  Exact numeric citations carry simulation targets, no fake snapshot IDs; notes/review labels cannot
  establish numeric market facts. External read-only gateway rejects all simulation tools/context.
- Migration `202612072000_paper_lab` follows `202612071600_research_copilot`; nine workspace-aware
  tables, unique identities, finite cash constraints, immutable artifacts/journal links, transaction
  origins and deferred cash/quantity/ledger reconciliation. Completion metadata is sealed with the
  terminal transition in one atomic batch; sealed runs reject appended ledger/valuation events.
  Preparation flushes opening accounting before pausing. UTC candle fingerprints and canonical
  monetary/rate scales preserve identity across database reloads. NOT applied. Queue `paper_simulations`, job
  `simulation.replay`, optional Compose `paper-lab` worker; atomic checkpoints, deadline/lease fences,
  cancellation and exhausted-lease reconciliation. Explicit resume follows interruptions/repairs.
- Twelve `PAPER_LAB_*` settings/defaults in API config and `.env.example`; disabled by default.
  Ignored local env files unchanged. Main operational documentation: `apps/api/docs/backtest-experiments.md`
  Phase 6; existing lifecycle/journal/AI/terminal/suggestion docs and project memory updated.
- Added `app/tests/unit/test_paper_lab.py`, `app/tests/test_paper_lab_integration.py`,
  `apps/web/tests/e2e/paper-lab.spec.ts`; updated disposable schema head/critical tables. Synthetic
  exact accounting/quality/cutoff tests, rollback/restart/lease/idempotency/immutability/privacy/API/
  export cases and mocked UI histories/charts/cancel/stale response cases remain UNRUN.
- Source edits/formatting only. NO tests, builds, lint, type checks, migrations, provider/live calls,
  deployment, commit or push. All pre-existing Phase 1–5 working-tree changes preserved. No
  production-readiness claim: Phase 7 requires separately authorized disposable migration upgrade/
  downgrade/single-head/constraint checks, focused unit/integration/Playwright suites, repository
  checks and integrated Phases 1–6 acceptance, especially multi-user quotas, concurrent commands,
  terminal sealing, partial batch rollback, lease theft, journal privacy and chart/citation cutoffs.
- Limits: simplified adverse next-close fills without intrabar liquidity/impact/lot filters, virtual
  USDT units without depeg/FX, no annualization/strategy optimization, bounded history/export pages,
  archive-only audit retention, user-asserted review judgments and possible human hindsight bias.
  No ChatGPT/MCP adapter; accounting/migration/runtime assumptions remain unverified.


## 2026-12-07 — Phase 5 conversational historical research copilot

- Added `apps/api/app/modules/research_copilot`: typed intents/read-only registry, bounded LangGraph
  planning/retrieval/answer/validation, explicit context versions, user-owned history, deterministic
  bounded memory summaries and editable educational preferences. Fourteen tools reuse Phase 2
  snapshots, Phase 3 compatibility/cohorts/cases and saved Phase 4 specialist/critical findings.
  No indicator calculation, replay, new assessment or live selection is launched by conversation.
- As-of memory requires the exact context version, mode/cutoff and summary source IDs; retrospective
  messages/summaries/receipts never feed a newly selected as-of context. Original candle close/pivot
  availability, scoped references, exact Decimal numeric paths, suppressed bounds, contradictory facts
  and stored statistical warnings remain explicit. AI interpretations cannot establish numeric facts.
- `/research-copilot` adds availability, owned conversations/context/messages/events/cancel/retry,
  preferences and paginated exports. Dedicated `research_chat.write` supports private chat without
  granting deterministic research mutation. Team users can own conversations outside their home
  workspace; active membership and ownership are checked outside the model. Provider-neutral
  `/read-tools` requires separately enabled narrow revocable read-only workspace API keys and audits.
  No ChatGPT/MCP adapter or external protocol compatibility is claimed.
- Queue `research_copilot`, job `research.chat`, opt-in Compose `research-copilot` worker; short DB
  transactions, owner/attempt/lease fences, progress-only SSE/status fallback, deadlines, cancellation,
  bounded retention even with generation disabled. Exact completed provider checkpoints resume;
  interrupted/unknown calls require explicit new attempts. Read-only tool receipts safely resume.
  Existing billing reserves once per assistant attempt and debits with the first provider checkpoint;
  actual/unknown usage and latency remain auditable. Shared `llm_adapters/structured_chat.py` preserves
  Phase 4's provider contract. HTTP rollback/pre-call cancellation release credits; remote cancellation
  and unknown provider costs cannot be guaranteed.
- Terminal Copilot includes saved context/history, follow-ups, mode/cutoff controls (UTC precision
  preserved), progress/cancel/retry, safe Markdown, deterministic numeric/population/denominator views,
  reviews/limits and explicitly confirmed historical citation navigation/highlighting. Stale response
  guards, bounded recent pages, immutable terminal results and idle-stream refresh are in place.
- Migration `202612071600_research_copilot` follows Phase 4: eight workspace/user-aware conversation/
  audit tables, immutable contexts/completed requests/checkpoints, scoped FKs and quota/pagination
  indexes. NOT applied. `RESEARCH_COPILOT_*` settings/defaults are in `.env.example` and existing AI
  runbook; feature/external gateway default false. Ignored local environment files were unchanged.
- Added synthetic unit, disposable-local-PostgreSQL integration and mocked Playwright copilot suites,
  including future-memory/receipt isolation, numeric/CI/source warnings, saved findings, budgets,
  idempotency/recovery/usage/ownership/team/RBAC, cancellation, streaming fallback, charts and exports.
  Updated expected disposable migration head/table list. Tests have NOT been executed.
- Source formatting only. NO tests, builds, lint, type checks, migrations, provider/live calls,
  deployment, commit or push. Existing Phase 1–4 working-tree changes preserved. Phases 1–5 remain
  unverified; no production-readiness claim. Runbook: `apps/api/docs/llm-reasoning.md` Phase 5 section;
  existing lifecycle/backtest/terminal/suggestion docs and durable project memory updated.
- Remaining: authorized disposable migration upgrade/downgrade/single-head checks; focused backend
  unit/integration and `research-copilot.spec.ts`; full repository and Phases 1–5 acceptance; paid/team
  quota and multi-worker fencing, authenticated SSE/proxy/chart/browser compatibility, model structured
  output acceptance. Semantic entailment is not proven by lexical/structured guards; memory/discovery/
  exports are bounded, and the external protocol adapter remains deferred. Do not execute checks,
  commit or push without new authorization.

## 2026-12-07 — Phase 4 historical evidence-grounded AI research

- Added `apps/api/app/modules/ai_research/`: typed contexts/claims/reviews, versioned role prompts
  and schema hashes, compact/detailed LangGraph, cutoff-safe historical retrieval, Decimal citation
  validation (including native HTF close boundaries), contradiction retention, durable per-role checkpoints and workspace-bound read-only
  evidence access. No private reasoning/provider response bodies are persisted.
- Added scoped `/market-research/assessments` availability/configuration, thin evidence options,
  submit/history/status/cancel/safe retry/evidence/summary APIs. As-of withholds future outcomes and
  later-completed experiments; retrospective evidence stays separately labeled. Invalid/incomplete
  role outputs never become reviewed conclusions. Explicit reassessment preserves previous runs.
- Queue worker registers `research.assess` on `research_assessments`, opt-in Compose `ai-research`
  profile, bounded concurrency, attempt/owner fencing, cancellation and deadline reconciliation.
  Matching completed roles resume; ambiguous provider completion fails safely without automatic
  repeat. Existing billing atomically consumes quota with the first provider-attempt record;
  legacy reservation behavior remains default. Usage/latency, unknown counts and validation history
  remain inspectable. One prerequisite fix removes a stray SQLAlchemy argument in the Phase 3 model.
- Terminal Intelligence and experiment case inspection add explicit AI Research controls, saved
  history, specialist findings, competing explanations, critical reviews and evidence navigation.
  Raw payload keys preserve numeric paths; runtime scope/shape/response-version guards protect
  against malformed/stale/cancelled responses. Existing chart/replay separation remains in use.
- Migration `202612071200_ai_research` follows Phase 3; three workspace-scoped assessment/request/
  call tables, immutable completed artifacts, review guards and queue enum extension. NOT applied.
  New AI_RESEARCH_* settings documented in `.env.example`; feature defaults false. Reuses existing
  LLM_DEFAULT_PROVIDER/MODEL/TEMPERATURE and OpenAI settings; ignored local env files unchanged.
- Added synthetic unit, disposable-local-PostgreSQL integration and mocked Playwright tests for
  contexts/modes/roles/claims/reviews/budgets/idempotency/usage/restart/lease loss/cancellation/API/UI.
  Updated expected Alembic head and deterministic frontend mocks; no test was executed.
- Source formatting only. No tests, builds, lint, type checks, migration execution, external provider
  calls, live checks, deployment, git commit or push. Preserve all Phase 1–3 working-tree changes.
  Phases 1–4 remain unverified; source inspection does not establish production readiness.
- Runbook: `apps/api/docs/llm-reasoning.md#phase-4-historical-ai-research-assessments`; linked existing
  lifecycle/backtest/calibration/suggestion/terminal docs updated. Known limits: semantic entailment
  still needs model review, nominal statistical assumptions remain, remote cancellation/billing can
  be unknown, unsupported providers unavailable, no automatic repeat of interrupted model attempts.
- Next only when authorized: focused `test_ai_research` unit/integration/browser suites, disposable
  migration upgrade/downgrade and single-head checks, `make api-check`, `make web-check`, Go tests,
  paid quota/concurrency/fencing/restart/UI acceptance and complete Phases 1–4 integration. Do not
  run verification, commit or push under the current instruction.

## 2026-12-07 — Phase 3 historical research and statistical evaluation

- Extended existing `backtest_experiment_runs` with opt-in immutable research datasets/configuration
  and progress/results. New membership/reference tables point to Phase 2 snapshots/outcomes; no
  candle copies, second backtester, case-vector store, or duplicate outcome/result tables.
- New `backtest_experiments/research` composes queued bounded replay, checkpoints, row fencing,
  cancellation, retries and exhausted-lease recovery, atomic rollback, snapshot/frame reuse,
  definition-safe outcomes, explicit missing/partition exclusions, event deduplication and non-overlapping sampling.
- Pure Decimal statistics: counts/denominators, means/quantiles/sample SD/IQR, Wilson intervals,
  sample labels, compatible-stratum baselines, chronological/regime/session comparisons and exact
  timezone-rule fingerprints. Portable tzdata fallback declared; dependency installation pending.
  Retained overlap suppresses intervals/evidence. Existing signal calibration/profiles/backtests stay separate.
- Versioned v2 outcomes reuse immutable `market_research_outcomes`; future fingerprints and original
  snapshot hashes guard separate charts. Existing historical-case helpers compare past features only.
- API: `/backtest-experiments/research` configuration/runs/cancel/retry/statistics/observations/cases/
  charts/summary/export; scoped RBAC, bounded pagination, read-only future explanation contract.
  Terminal Experiments adds configuration/progress/results/cases and exact raw artifact export.
- Migration `202612062000_historical_research` follows Phase 2. NOT applied. Existing queue worker
  registers `research.replay`; optional Compose `historical-research` worker profile. New settings in
  `apps/api/.env.example`; ignored local env unchanged. Both research flags default false.
- Added synthetic unit, local-disposable-DB integration and mocked frontend regressions. No tests,
  builds, lint/type checks, migrations, live connectivity, deployment, commit or push run. Source
  formatting only; Phases 1–3 remain unverified, pending authorized full checks and acceptance.
- Runbook/formulas/assumptions/API/worker commands/limitations: `apps/api/docs/backtest-experiments.md`;
  related lifecycle/outcome/calibration/walk-forward/case docs and terminal docs updated. Preserve
  all existing Phase 1/2 changes and prior local notes. Next: authorized disposable-schema/queue/
  restart/UI/export acceptance and repository checks.

## 2026-12-06 — Phase 2 historical multi-timeframe intelligence

- Added opt-in deterministic `market_research`: as-of finalized source-scoped HTF/LTF quality windows,
  confirmed/provisional/invalidated swings, six divergence/disagreement types for RSI/MACD line,
  MACD histogram/PPO, volume/mean-deviation/band measurements, double structures, boundary/failed
  breaks, regimes, competing hypotheses, exact evidence, bounded replay, and separate future outcomes.
- Reuses existing candle/quality/RSI/EMA/ATR/swing/regime/audit/RBAC/chart infrastructure. Extended
  aligned MACD series; new reusable PPO/population statistics. Existing signal/strategy/memory/scan
  workflows and Phase 1 runtime remain unchanged; no LLM, order, account, or probability path added.
- New immutable snapshot/outcome tables in migration `202612061600_market_research`, parent Phase 1;
  not applied. Durable snapshot/input/config identities, transaction locks, scoped repositories,
  duplicate-safe audit links, changed-input revision guards, database UPDATE rejection triggers.
- New `/market-research` configuration/snapshot/replay/outcome and analysis-link endpoints. Existing
  terminal Intelligence tab adds UTC history controls, exact evidence/uncertainty, chart cutoff and
  price-pivot links. API `MARKET_RESEARCH_ENABLED=false`, defaults JSON `{}`; `.env.example` only.
- Added backend synthetic unit/local-disposable-Postgres integration and mocked Playwright tests;
  adjusted disposable-schema head expectations. No tests/builds/lint/type checks/migrations/runtime
  or deployment run per user constraint. Formatting only; Phase 1 and Phase 2 acceptance unverified.
- Operational definitions/config/API/manual acceptance/deferred commands:
  `apps/api/docs/analysis-run-lifecycle.md` Phase 2 section; linked indicator/pattern/MTF/regime/outcome
  docs and `apps/web/docs/research-terminal.md`. Native same-source higher candles required;
  no implicit source merge, historical probability search, live hook, or automatic provider fetch.
- Resumed implementation review: breakouts distinguish boundary-zone closes from clear returns
  inside, require consecutive outside closes, preserve same-close replacement-boundary evidence,
  and retain earliest provisional invalidation. Outcome evaluation enforces the first future interval
  and excludes inactive patterns. Terminal switches/exits cancel pending work; active request/snapshot
  ownership guards delayed responses; same-snapshot adoption reloads outcomes. UTC input helpers
  retain seconds/milliseconds. Added synthetic and mocked cancellation/timestamp regressions; unrun.
- Source changes remain in working tree. No Phase 2 commit/push requested. Preserve Phase 1 commit
  `71ee9c3` and the unrelated local GitHub template note below. Next: authorized checks against a
  local disposable database, then full repository checks and runtime/manual acceptance.

## 2026-12-06 — Continuous Binance monitoring foundation

- Implemented opt-in workspace monitoring configuration/health APIs, manual or liquid automatic
  Binance Spot USDT selection, managed watchlist/source/subscription reconciliation, resumable
  250+ final-candle backfill and outage recovery, explicit REST/live provenance handoff, and
  unique closed-5m deterministic scans through the existing market-scan worker. No LLM/trading.
- Go streaming now shares a bounded socket, continues discovery, reclaims stale/expired leases,
  fences candle writes to the live lease, protects final candles/conflicts/provenance, paces
  reconnect/control traffic, and shuts down
  streams cleanly. Python leases exclude Binance. Compose avoids duplicate scan supervisors and
  scopes development migration URLs to local Postgres.
- New module: `apps/api/app/modules/market_monitoring`; shared live persistence helper; existing
  scanner/polling/candle/live/Go contracts updated. Migration `202612061200_market_monitoring` adds
  monitoring configs and unique nullable scan candle keys. No migration applied.
- Added Python unit/disposable-DB integration and Go transport/parser/lease tests. No tests, builds,
  lint, type checks, live smoke, or DB verification executed per latest user instruction. An early
  `go test ./...` attempt could not start: `go` is unavailable. Do not claim acceptance verified.
- Includes a regression for rollback after internal service commits, plus HTTP rate-limit and
  recorded Binance protocol fixtures. Logical operation savepoints preserve atomic scan artifacts.
- Runbook/configuration/manual acceptance and deferred verification: `apps/api/docs/live-runtime.md`.
  Next authorized checks: `make api-check`, `make web-check`, Go tests, local disposable DB tests.
- Published Phase 1 to origin/main in commit `71ee9c3`
  (`feat: add continuous Binance monitoring and finalized candle scans`). No tests, builds,
  migrations, or manual deployment run. Unrelated GitHub-template note remains local and uncommitted.

## 2026-11-13 — GitHub template setting

- Disabled `is_template` on `waqasraza123/quantrift` at the user's request.
- Verified through GitHub API: `is_template=false`, visibility remains `public`.
- No application code changes, tests, builds, commit, or push required.

## 2026-11-13 — Frictionless chart setup hero

- Replaced the hero preview with upload/drop/clipboard paste and supported public chart-link
  intake. Uploads auto-submit; links submit with Enter/button. Results remain inline without signup.
- Added public stateless `/chart-setups/preview` and bounded `/api/chart-setup` web proxy.
- Existing image/indicator code feeds a separate versioned deterministic paper policy, producing
  conditional BUY/SELL/WAIT with entry/stop/projected targets, evidence, and copyable results.
- Added color-only parser mode without changing legacy defaults, size/dimension/concurrency/rate
  limits, exact URL/redirect allowlists, image-bound calibration, and optional existing Google OCR.
- Unclear/short charts return WAIT before calibration. Otherwise two tick clicks/prices are asked
  only when needed; keyboard sliders and price-scale correction are available. No LLM, DB writes,
  broker orders, migrations, signup gate, or AI-credit charges are introduced.
- New regression tests cover level ordering/reward-risk, partial-candle exclusion, calibration,
  image readiness, remote bounds, and disallowed/redirected URLs; not run per prior constraint.
- Verification: frontend TypeScript, targeted ESLint, backend Ruff, targeted strict mypy, and
  `git diff --check` passed. No tests/builds/browser/live OCR/provider checks run.
- Handoff: `docs/chart-setup-hero.md`. User requested commit and push to `main`.
- Publication commit: `feat: add frictionless chart setup analysis to homepage`.
  No manual deployment, tests, or builds requested during publication.

## 2026-11-13 — Chart analysis hero and capability review

- Updated the homepage headline to “Your chart. Your next trade.” with prominent screenshot/chart
  URL copy; marked workspace uploads and URL analysis coming soon because that intake UI is absent.
- Existing backend: calibrated candlestick/OHLC PNG/JPEG extraction, optional OCR, human review,
  deterministic signals/confidence/evidence, and deterministic paper plans with context zones.
- Missing for the full promise: chart URL intake, screenshot upload UI, and deterministic
  BUY/SELL/WAIT proposals with concrete entry/stop/targets. Existing AI suggestions use an LLM.
- Files: `LandingPage.tsx`, `marketing.css`, existing landing E2E headline assertion, project memory.
- Verification: frontend TypeScript, targeted ESLint, and `git diff --check` passed.
  No tests/builds run per prior constraint; existing landing headline assertion updated.
- No commit, push, or deployment requested.

## 2026-11-01 — Default starter research

- User requested useful demo defaults for all accounts, editable later. Optional scope question
  received no answer; implemented across research pages, preserving existing populated workspaces
  and leaving identity, billing, credentials, and secrets untouched.
- Added default-enabled `starter_content` API/model and bounded resumable template preparation.
- New and existing empty workspaces initialize on their next product visit, with workspace-write
  permission required; read-only members use the owner's prepared examples.
- Template: BTC/ETH candles for seven timeframes, deterministic hourly signals/context/outcomes,
  historical vectors/read models, watchlist, paused scan, preferences, journal, daily brief.
- Added shared first-visit progress gate, clear sample notice, screenshot watermark, default
  browser research example/favorites, remembered source selection, and sample polling suppression.
- Initialization skips existing market data; completion/opt-out persists and preserves later edits.
- New migration: `202611011600_starter_content`, parent `202611010900_workspace_billing`.
  Applied to the configured Neon database on 2026-11-01; Alembic current confirmed head.
  No sample records were generated and no manual deployment was performed.
- User's no-tests/no-builds constraint remains active. Tests were added but not executed.
- Static checks: frontend TypeScript/targeted ESLint passed; new backend Ruff/mypy passed.
- Files: `apps/api/app/modules/starter_content`, new migration/test, model/router/config registry;
  shared onboarding gate/styles; terminal data/analyst/chart integration; `docs/starter-content.md`.
- Next: API/frontend rollout can use the migrated schema; runtime/browser validation only when allowed.
- Publication: user requested applying migrations, then pushing the starter-content changes to main.
- Migration upgrade and revision verification succeeded; no tests/builds run during publication.
- Publishing commit: `feat: add editable starter research for empty workspaces`.
