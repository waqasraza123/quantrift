# Project State

## Product

QuantRift is the MIT-licensed Agentic AI platform for quantitative market intelligence, signal
analysis, and evidence-based research. `/` is the public platform landing page; product routes use
the existing Neon-backed FastAPI password-session architecture when `AUTH_MODE=session`. The
GitHub repository slug is `quantrift`, and the canonical web URL is
`https://www.quantrift.live` (`https://quantrift.live` redirects to `www`).

QuantRift has a deterministic market-intelligence backend and a read-only daily dashboard surface.
An optional historical research copilot explains stored evidence; the platform provides no broker
integration, automatic execution or personalized financial advice. It supports CSV/imported historical candle data and live market-data ingestion; both paths normalize
into the same candle model and feed the same deterministic analysis engine. Agentic workflows may
compose evidence and paper-only plans but cannot execute trades or rewrite deterministic signals.

## Current Architecture

- 2026-12-10 runtime review confirmed Neon still at `202612081200_futures_scanner`. The applied
  market-session and data-quality table contracts predate their runtime models. Draft forward
  reconciliations `202612101200_market_sessions` and `202612101230_data_quality` follow the pending
  Studio/discovery revisions, followed by `202612101300_legacy_contracts` for exports and playbooks.
  Unknown legacy confidence stays NULL. Public Neon catalog matched the applied migration replay.
  No changes applied to Neon. Readiness checks the affected contracts, starter commits artifacts and
  checkpoints together, and the test harness can verify a separately authorized Neon branch.
  Futures scanning defaults off. Audit and rollout: `docs/deployment.md`.

- Scheduled historical research discovery and private notification delivery are implemented in source,
  disabled by default (`SCHEDULED_RESEARCH_ENABLED`, `RESEARCH_NOTIFICATIONS_ENABLED`,
  `RESEARCH_EMAIL_DELIVERY_ENABLED`). The existing durable queue owns daily 08:00 Asia/Karachi
  scheduling, checkpointed native 4h/1h/5m public spot research, a server-enforced seven-calendar-day
  delay, bounded descriptive findings and independent in-app/opt-in verified Resend delivery. Existing
  native calculations/cache/charts, immutable snapshots, experiment compatibility, Copilot and manual
  Paper Lab boundaries are reused; no ingestion, execution, trade rankings or job framework is added.
- Unapplied revision `202612082000_research_discovery` follows `202612081600_indicator_studio`:
  three owner-scoped schedule/run/observation tables and existing queue/notification constraint updates.
  Source-only graph inventory: 113 revisions, one leaf, no missing parents. Private evidence/history,
  original-input checks, shared admission/leases and bounded retention are implemented, unverified.
  Tests/fixtures and exact deferred commands: `apps/api/docs/scheduled-research-scanner.md`.
  No tests, lint/type checks, builds, migrations, benchmarks, provider/delivery calls, deployment,
  commit or push ran. Source formatting only; Phase 7 and Native Studio release blockers remain.

- Native historical Indicator Studio is implemented in source and disabled by default through
  `NATIVE_INDICATOR_STUDIO_ENABLED=false`. Canonical Python `native_indicators_v1` calculators and
  an extensible typed registry feed existing Lightweight Charts 5.2.1 with stable panes/series,
  canvas overlays, dynamic settings, templates, private profiles/layout/drawings and selected-only
  deterministic explanations. Existing arithmetic RSI/SMA ATR/SMA-seeded research formulas remain
  unchanged; native Wilder/first-value variants are explicit. Pine source/export parity is absent.
- Studio uses finalized source-scoped historical boundaries, bounded dependencies/LRU cache and
  resource admission. Existing immutable snapshots hold native evidence/input manifests; internal
  read-only Copilot tools recheck revisions and external permissions are unchanged. Manual Paper
  Lab overlays require owned pinned native data at its exact clock. Existing experiment jobs remain
  explicit; there is no new execution/account/automatic allocation capability or job framework.
- Unapplied revision `202612081600_indicator_studio` follows the configured database's last recorded
  `202612081200_futures_scanner` and adds only three native owner-scoped persistence tables. Source
  graph inventory at the end of that phase preceded the subsequent discovery revision. Tests/fixtures/benchmark
  scenario are added, but no tests, lint/type checks, builds, migrations, live/provider calls,
  benchmark, deployment, commit or push ran. Source formatting only; Phase 7 remains NOT READY.
  Authoritative architecture/compatibility/extension/API/limits/deferred commands:
  `apps/api/docs/native-indicator-studio.md`.

- On 2026-12-08 the owner authorized applying migrations. The configured Neon database advanced
  from `202611011600_starter_content` through all seven pending revisions to
  `202612081200_futures_scanner`; readback confirmed that head plus representative tables/triggers.
  Native direct/pooled PostgreSQL connections timed out, so the exact Alembic-generated upgrade SQL
  ran as one guarded Neon HTTPS transaction. Paper Lab queue-constraint changes now use Alembic's
  naming convention consistently. This supersedes earlier unapplied migration notes below; tests,
  builds, disposable upgrade/downgrade, live feature acceptance and production readiness remain unverified.

- Explicit Binance USDT perpetual Futures shortlists are implemented in `futures_scanner` with
  Scanner and terminal Futures question controls. Both is the default: independent intraday 1h/5m
  and swing 4h/1h top-N long/short lists, never padded. Versioned deterministic EMA/RSI/ATR/volume/
  breakout scoring, liquidity/spread/funding/listing/freshness gates, capped universe and exclusions
  remain inspectable; scores are uncalibrated heuristics. No LLM or execution. Historical Copilot
  links to the screener without changing historical tool or as-of boundaries.
- Futures use isolated API-polling provenance and `.P` symbols through the shared candle normalizer,
  validator and bulk store. Immutable workspace-scoped scan results reference fingerprinted canonical
  input windows, with saved history/export and checked candle reads. Migration
  `202612081200_futures_scanner` follows Phase 6; applied to configured Neon on 2026-12-08. Originally defaulted on,
  uses bounded network/storage deadlines, cancellation, workspace/global admission and provider
  pacing/cooldown; shared multi-worker admission requires Redis. Existing Spot monitoring is preserved.
  Source previously published to main. Local updates batch symbol setup, archive candle evidence
  for displayed candidates and support direct links to saved runs. Local live public-data API and
  Chromium acceptance passed on disposable PostgreSQL on 2026-12-11. Runbook:
  `apps/api/docs/futures-scanner.md`. This feature and Phase 7 acceptance remain unverified.

- Phase 7 began with HEAD `71ee9c3`, 49 modified tracked paths and 62 untracked entries; all prior
  changes were preserved. The owner then reserved testing and prohibited builds. Only inventory/
  tooling audit and source edits occurred: no application tests, lint/type checks, migrations,
  builds, provider calls, deployment, commit or push. Release status is NOT READY.
- Unverified Phase 7 source candidates strengthen shared local disposable-DB admission (including
  alternate DSNs/target overrides), root pytest dotenv/network isolation, inactive queue lease
  rejection, historical replay pre/post-batch fencing, success/failure dispatcher ownership checks,
  terminal commit semantics and protected failure-message sanitization. Added regressions remain
  unrun. No schema, feature flags, accounting formulas, AI roles or execution capability changed.
  Remote disposable Neon tests/write-smoke targets are now intentionally refused; local test names
  require a separate `test` component. `docs/deployment.md` contains the authoritative release
  runbook, candidate defect IDs, verification matrix and pending controlled-staging gates.
- Initial tooling: Python 3.13.5/default Node 26 differ from image/CI Python 3.12/Node 22; Node 22
  and PostgreSQL 17 are installed, Go is absent from PATH, installed tzdata is missing despite its
  declaration. `pip check` passed installed metadata only. Docker info initially failed; Desktop
  launch was requested, no readiness recheck or containers followed. No environment readiness or
  Phase 1–6 integration/production-readiness claim is established. Owner verification is pending.


- Phase 6 opt-in `paper_lab` adds owner-private virtual USDT portfolios and independent immutable
  historical simulation versions. Existing finalized source-scoped candles are pinned by ID and
  exact content fingerprints. Users manually record hypothetical acquire/dispose decisions; the
  next finalized native close plus explicit adverse adjustment determines the simulated price.
  Decimal accounting, weighted-average basis, fees, immutable ledger, bounded historical valuation,
  completed equity/drawdown/performance and exact-compatible baselines remain deterministic.
  Missing/changed/conflicted data suspends the batch; no later price substitution or real orders.
- Migration `202612072000_paper_lab` follows Phase 5 with nine scoped tables, unique request/event
  identities, immutable configuration/completed artifacts, transaction-origin and deferred ledger/
  checkpoint guards. Existing journal tables hold private original notes and separate user-asserted
  retrospective reviews; legacy reads enforce owner scope and shared brief/routine aggregates omit
  Paper Lab notes. Research snapshots/experiments/assessments/paper plans remain distinct references.
- `/paper-lab` APIs and a dedicated historical terminal tab provide virtual portfolios, explicit
  preparation/step/pause/cancel/new-version operations, accounting, research inspection, reviews,
  compatible baselines and paginated reproducible exports. Existing queue `paper_simulations`, job
  `simulation.replay`, opt-in Compose profile `paper-lab` use bounded atomic batches, lease/attempt/
  deadline fencing and checkpoints. Native decision views omit live quotes and future candles.
- Eight private read-only Copilot tools explain explicitly selected completed simulations only in
  retrospective mode, using existing provider budgets/billing and exact numeric citations. User
  notes/review assertions cannot establish market/accounting facts; no additional AI agents or
  automatic model/transaction calls. Simulations are excluded from the external integration gateway.
  `PAPER_LAB_ENABLED=false` and twelve documented `PAPER_LAB_*` defaults are in `.env.example`;
  ignored local env files are unchanged. Runbook: `apps/api/docs/backtest-experiments.md` Phase 6.
- Phase 6 unit/disposable-PostgreSQL/mocked Playwright suites were added but not executed. No tests,
  builds, lint, type checks, migrations, providers, deployment, commit or push were performed.
  Phases 1–6 integration and all unapplied migration/accounting/lease/UI acceptance remain blocked
  on authorized Phase 7 verification. Simplified OHLCV prices are not guaranteed fills; no blinded
  experiment, calibrated future probability, optimization, real account access or order execution.


- Phase 5 opt-in `research_copilot` adds user-owned persistent conversations over immutable Phase 2
  snapshots, compatible Phase 3 cohorts/cases and completed Phase 4 findings. A bounded LangGraph
  planner/retrieval/answer/validation workflow reuses the structured provider, queue and billing;
  no replay/assessment generation or per-candle model calls occur. Fourteen typed read-only tools,
  deterministic citation/numeric/scope checks, explicit research modes and exact-context memory
  fence hindsight from as-of input. Older history uses bounded deterministic conversational summaries;
  preferences are explicit enum-only education settings. Interpretation remains model generated.
- Migration `202612071600_research_copilot` follows Phase 4 with eight scoped conversation/audit
  tables, immutable context/completed response/checkpoint guards, ordered/quota indexes and
  `research.chat` queue support. Existing research immutability is preserved. Worker queue
  `research_copilot` and Compose profile `research-copilot` handle progress, leases, safe recovery,
  cancellation and retention. Atomic first-call credit consumption and actual/unknown usage are
  retained; ambiguous provider completion needs explicit retry. No migrations were applied.
- `/research-copilot` provides owned history/context/messages/progress/cancel/retry/preferences/
  export. Terminal Copilot adds validated structured responses, saved context/mode/history and
  explicit deterministic chart citation navigation. A separately disabled read-only gateway uses
  existing narrowly scoped revocable API keys, workspace rate limits and audit receipts. No
  ChatGPT/MCP adapter or external vendor compatibility is claimed. All `RESEARCH_COPILOT_*`
  defaults/settings are in `.env.example`; ignored local env files are unchanged. Runbook:
  `apps/api/docs/llm-reasoning.md` Phase 5 section. Synthetic/disposable/mocked browser tests were
  added, not run. Phases 1–5 readiness remains blocked on authorized migration/integration/acceptance
  verification. No tests/builds/lint/type checks/provider calls/deployment/commit/push in this phase.

- Phase 4 opt-in `ai_research` interprets immutable Phase 2 snapshots and compatible completed
  Phase 3 evidence through LangGraph. Seven logical roles run in compact/detailed modes with bounded
  calls/tokens/deadlines/revisions, independent critical review, deterministic scoped/temporal/numeric
  citation checks and preserved contradictory evidence. As-of and retrospective modes remain separate;
  no automatic candle-triggered model calls, forecasts, account access or execution are introduced.
  New immutable assessment/request/role-call tables follow Phase 3 in migration
  `202612071200_ai_research` (not applied). Existing queue `research.assess` / `research_assessments`
  uses attempt fencing, heartbeat cancellation and matching completed-role reuse; unknown provider
  completion requires explicit reassessment. Existing billing consumes one credit atomically with
  the first provider-attempt record. AI Research extends terminal Intelligence/case inspection and
  prepares a workspace-bound read-only evidence contract. `AI_RESEARCH_ENABLED=false`; existing LLM
  configuration is reused, with cancellable OpenAI-compatible strict output required for this path.
  No ignored local env changes or publication. Tests added, source formatting only; tests/builds/
  lint/type checks/migrations/provider calls/deployment were not executed. Phases 1–4 remain
  unverified. Runbook/settings/API/limitations: `apps/api/docs/llm-reasoning.md` (Phase 4 section).

- Phase 3 snapshot-based historical research extends the existing backtest experiment table and
  persistent queue under `backtest_experiments/research`, opt-in via `HISTORICAL_RESEARCH_ENABLED`
  plus Phase 2 enablement. Immutable dataset/configuration identities, reference-only membership,
  bounded checkpoint jobs, cancellation/retry/lease recovery, and batch-scoped frame reuse compose
  Phase 2 snapshots with versioned outcomes. Pure statistics expose actual denominators, nominal
  Wilson intervals, deduplication/overlap exclusions, matched baselines, and chronological partitions;
  retained overlap withholds intervals. Existing case helpers compare as-of features without outcome
  leakage. Terminal Experiments adds progress/results, separate fingerprint-checked original/future
  charts, and raw paginated export. Existing signal backtests/calibration/profiles and Phases 1–2
  remain compatible by design. Migration `202612062000_historical_research` follows Phase 2, not
  applied. Tests added; no tests/builds/lint/type checks/migrations/deployment/publication executed.
  No orders, account access, live selection, new AI agent, or probability promises. Runbook:
  `apps/api/docs/backtest-experiments.md`. All phase acceptance remains unverified.

- Phase 2 opt-in historical intelligence is implemented under `market_research` with
  `MARKET_RESEARCH_ENABLED=false` and versioned default configuration JSON. Explicit UTC snapshots
  use only same-source finalized 1h/5m windows closed by the observation time; quality gaps withhold
  calculations. Existing indicators/swing predicates/regime resolver/candle/audit/RBAC/chart contracts
  support independent oscillator divergences, confirmation-aware structure/pattern lifecycle,
  volume/statistical deviations, competing hypotheses, bounded replay, and separately evaluated
  later outcomes. No LLM, new strategy, live alert, or execution path is introduced. Immutable
  workspace-scoped artifacts use durable identity/locks and migration `202612061600_market_research`
  after Phase 1. Terminal Intelligence adds explicit historical controls/evidence and cutoff-aware
  price-pivot overlays. Phase 1/manual scans are unchanged. Tests added; migration, tests, builds,
  lint/type checks, and runtime acceptance NOT executed per user instruction. No local env change
  or Phase 2 publication. Runbook: `apps/api/docs/analysis-run-lifecycle.md` (Phase 2 section).

- Phase 1 continuous Binance Spot/USDT monitoring is implemented under `market_monitoring`, opt-in
  through `BINANCE_MONITORING_ENABLED` plus a workspace configuration. Manual/automatic liquid
  universes reuse a separate managed watchlist, existing symbols, polling, live subscriptions,
  quality/conflict diagnostics, provider health, and deterministic scanner artifacts. REST history
  enters an `api_polling` source before an audited validated snapshot handoff to the live source;
  analysis always specifies that source. The existing scan worker coordinates resumable backfill,
  gap recovery, timeframe freshness, and LLM-free 5m scans. Go multiplexes Binance streams with
  bounded buffers/control pacing, leases, reconnect cooldown/jitter, and restart recovery; Python
  runtime leases exclude Binance. Transaction locks and unique scan candle identity protect
  ingestion/scans across restarts. Migration `202612061200_market_monitoring` adds monitoring config
  and nullable unique scan candle keys; not applied in this task. Tests added but not executed;
  latest user instruction prohibits tests/builds/checks. Runbook: `apps/api/docs/live-runtime.md`.

- Empty authenticated workspaces now prepare labeled, editable starter research by default via
  `starter_content` and `STARTER_CONTENT_ENABLED=true`. Existing market data is preserved. The
  source-isolated template includes BTC/ETH candles for seven timeframes, deterministic hourly
  analysis/evidence/outcomes, a paused sample scanner, watchlist/preferences, journal, brief, and
  read models. A durable workspace lease/checkpoint prevents concurrent/repeated seeding; opt-out
  persists. Product shells show progress/sample notices; chart exports retain a sample watermark.
  No sample identities, credentials, billing, fake AI output, or paid generation are created.
  Migration `202611011600_starter_content` was applied to the configured Neon database on
  2026-11-01; `alembic current` confirmed this revision as head.
  Details: `docs/starter-content.md`. No tests/builds run for this change.

- `/terminal` is the default authenticated chart workspace, with a scoped dark/light terminal shell,
  Lightweight Charts 5.2.1, real final-candle reads, 15-second visibility-aware refresh, older-window
  loading, browser-calculated indicators, saved signal overlays/evidence, scanner/setup links, and
  explicit existing signal AI generation. Panel sizes, favorites, drawings, and private research
  notes persist locally per user/workspace; they do not yet synchronize to the backend. Production
  live chart Q&A, browser WebSockets, shared research persistence, and drawing-anchor editing remain
  future work. Existing routes/public branding remain. The terminal avoids legacy shell identity
  reads and handles 401 once through an origin-protected cookie-expiry route; broader auth-provider
  consolidation remains. See `apps/web/docs/research-terminal.md`. No tests/builds run in this task.

- Web typography uses bundled Inter Variable via `next/font/local` in the root layout,
  `--font-inter`/`--font-sans` tokens, and inherited tabular numerals. Font and SIL OFL license
  live under `apps/web/app/fonts`; no external font requests are needed at build or runtime.

- Database runtime traffic uses `DATABASE_URL` (Neon pooled); Alembic prefers `DIRECT_URL`
  (same branch/database, direct endpoint), falling back to `DATABASE_URL` when unset or blank.
  Integration migrations override both with the disposable `TEST_DATABASE_URL`.
  The configured Neon database was upgraded on 2026-12-08; revision readback confirmed
  `202612081200_futures_scanner` matches the repository head. Tests and billing flow validation remain owner-run.

- Optional Stripe workspace subscriptions are implemented under `billing`, with public `/pricing`,
  `/billing`, `/team`, and `/invite` screens. Free retains core research; Pro is $29 USD/month with
  100 AI credits, Team $79 with 500 shared credits and five seats. Billing defaults off. A persisted
  activation cutoff grants older workspaces a one-time 30-day Pro transition; new workspaces are Free.
  Server-owned catalog, hosted checkout/portal, signed durable webhook receipts, a `billing` queue,
  reconciliation, and atomic generation reservations control paid access. Paired reviews consume
  one credit, ensembles one per generated constituent; saved reads/cached results remain free.
  Stripe retains one shared product; three portal configurations provide management and one target
  price per subscriber plan, preserving scheduled downgrades without duplicate monthly intervals.
  Setup prints two price IDs and three portal IDs; all are required. Sandbox flow validation remains.
- Workspace memberships retain home credentials and add shared access with owner/admin/analyst/user
  roles. Session switching validates membership; ORM research queries and API keys stay scoped.
  Password/session/MFA recovery is account-wide. Seven-day hashed invitations reserve Team seats;
  non-owners are suspended after a downgrade without deleting data. Migration:
  `202611010900_workspace_billing`. Stripe catalog/account setup and validation are owner-operated;
  no tests, builds, lint, type checks, migrations, browser checks, or live Stripe calls were run.
  Handoff: `docs/billing.md`.

- Existing non-terminal product pages use light surfaces, black/charcoal text, and dark army-green (`#303f22`,
  hover `#24331a`) accents regardless of OS theme. `apps/web/app/globals.css` owns neutral/army
  scales, brand/status tokens, and Tailwind v4 `@theme inline` mappings for existing utilities;
  other Tailwind color families are disabled. Dark variants require an explicit data attribute
  that the site does not set. Charts use army/black; warnings/errors keep explicit text/icons
  with neutral styling. Accent-filled controls use `--on-accent` for readable labels.
  Shared `AuthLayout`, fields, and scoped CSS cover login/signup, email
  verification, and optional `/mfa`. `/signup` aliases `/register`; local return paths are validated.
- Optional authenticator verification lives under `auth/mfa`. Existing credentials, Argon2id,
  workspace registration, and email verification are retained. `AUTH_MFA_REQUIRED=false` defaults
  off; enrolled accounts remain protected regardless of the flag. Enrollment/replacement uses
  encrypted, context-bound TOTP secrets, hashed challenges/recovery codes, transactional replay
  protection, lockout, and factor-version-bound sessions. BFF challenge tokens stay in HttpOnly
  Strict cookies. Deployment requires dependencies and migration `202610311600_auth_mfa` even
  with MFA off; activation additionally needs a stable server-only Fernet key. No migration or
  runtime verification was performed. Handoff: `apps/api/docs/auth.md#authenticator-verification`.

- The web product now centers Overview (`/command-center`), Markets (`/dashboard`), Setups
  (`/triage`), Scanner, and Journal. The homepage is a chart-first, product-focused presentation
  with explicitly illustrative interactive sample data. The hero leads with “Your chart. Your next
  trade.” and a public, stateless screenshot/link intake. Upload/drop/paste and supported TradingView
  snapshot/Imgur image links feed `/chart-setups/preview` through a bounded web proxy. A separate
  versioned deterministic paper policy returns conditional BUY/SELL/WAIT levels, with extraction
  gating, optional OCR, progressive two-tick price confirmation, and no LLM/DB writes/execution.
  This adds concrete paper levels without changing persisted signals or optional AI suggestions.
  See `docs/chart-setup-hero.md`; tests/builds/runtime checks remain unrun. Shared headers, responsive
  setup lists, and native disclosures simplify daily pages; research/configuration/diagnostic
  routes remain accessible through secondary navigation. Setup review gives the chart and
  separate AI assessment full width. Existing URLs, workspace scoping, API contracts, and
  auth flows are preserved. UI guidance: `apps/web/docs/product-experience.md`.

- Optional LangGraph trade suggestions live under `trade_agent/suggestions` and
  `/trade-agent/suggestions`. An on-demand analyst plus independent risk-review agent uses
  OpenAI Responses structured output over a bounded latest-final-candle snapshot. It persists
  separate `trade_suggestion_runs` and may propose BUY/SELL/WAIT independently of deterministic
  signals, with decimal level validation, minimum 2:1 reward/risk, one revision/four-call limit,
  workspace quotas, explicit RBAC, and expiring chart overlays. This is a scoped expansion of the
  older explanation-only AI boundary; it does not reclassify source signals or execute orders.
  Disabled by default; requires the `trade_suggestions` queue worker and migration
  `202610311200_trade_suggestions`. Configuration and handoff: `docs/trade-suggestions.md`.

- Production auth and workspace RBAC exist under `apps/api/app/modules/auth/` and `apps/api/app/modules/permissions/`. `AUTH_MODE=dev` with `AUTH_ENABLED=false` remains the local/test pass-through default; production modes support first-party password sessions backed by Postgres, user-owned password rotation plus session inventory/revocation/activity APIs, hashed auth activity events, legacy admin API-key compatibility, hashed persisted API keys, RS256 JWT identity lookup through `auth_identities`, workspace membership enforcement, permission dependencies, and `/auth/me` plus `/auth/context` without adding broker execution, auto-trading, copy trading, or financial-advice behavior.
- New password credentials use Argon2id while legacy PBKDF2-SHA256 credentials are upgraded after
  successful login. New accounts require expiring, single-use email verification backed by hashed
  tokens and provider-confirmed Resend or SMTP delivery before login can create a session; existing
  credentials are preserved as verified by the migration. The Next.js server keeps raw session tokens exclusively
  in HttpOnly, SameSite cookies, strips them from browser responses, forwards them for server reads
  and same-origin proxy calls, and authenticated users can update only their own display name
  through `PATCH /auth/profile`.
- The production hardening foundation branches are reconciled through Alembic merge revision `202605061100_production_hardening_merge`. Runtime supervisor state, provider credential references, dashboard read models, auth/RBAC, product readiness, job queue, candle ingestion performance, and observability SLO snapshots now converge to one migration head while preserving local/dev auth behavior and read-only cockpit fallbacks.
- The trade-agent and email-verification branches converge through Alembic merge revision
  `202610221000_auth_trade_agent_merge`. Alembic migrations disable asyncpg prepared-statement
  caches, resize the version column only when needed, and commit each revision independently so
  Neon schema upgrades do not reuse stale pooled query plans or lose earlier progress on failure.
  Historical migration blockers involving duplicate tables, constraint formatting, identifier
  length, and the reserved `limit` identifier are repaired; the configured Neon database was
  verified at this head on 2026-10-23.

- Workspace intelligence catalog metadata indexing and search endpoints exist for cross-artifact discovery without external search infrastructure or raw payload storage.

- Production runtime supervisor exists under `apps/api/app/modules/runtime_supervisor/` and
  `/runtime-supervisor` for worker definitions, optional worker heartbeats, stale instance marking,
  runtime health summaries, and safe run request records. It does not start OS processes, execute
  shell commands, call brokers, auto-trade, mutate signals outside existing backend-safe workflows,
  or provide financial advice.
- Distributed job queue platform exists under `apps/api/app/modules/job_queue/` and `/job-queue`
  with DB-backed durable jobs, definitions, events, idempotent enqueue, priority, scheduling,
  locking, heartbeat, retry/backoff, cancellation, dead-letter state, worker queues, payload
  validation, a Redis adapter path, and `python -m app.workers.job_queue_worker`. It is additive to
  existing workers and does not execute broker/order jobs, shell commands, arbitrary code,
  auto-trading, or financial-advice behavior.
- The first Go sidecar exists under `apps/go/market-worker` as an additive market data worker over
  existing Postgres contracts. It can claim provider polling work from `job_queue_items` or pending
  `provider_polling_requests`, fetch mock or Binance public REST candles, validate/normalize OHLC
  rows, preserve existing final/partial candle write semantics, record optional provider health,
  ingestion performance/conflict diagnostics, runtime heartbeats, and expose local health/metrics.
  Runtime live-stream candidate claiming now excludes subscriptions with stale `last_message_at` heartbeats
  when configured through `MARKET_WORKER_LIVE_STREAM_MESSAGE_STALE_SECONDS`; runtime sweeps also mark
  eligible rows as `stale` for operator visibility before skipping them from claim cycles. The first
  heartbeat after a stale period transitions each subscription back to `active` and increments
  `liveSubscriptionsRevived` in `/metrics.json`, so operators can confirm recovery.
  It supports `serve`, `once`, and `inspect` run modes, explicit terminal versus retryable failure
  handling, bounded parallel execution, provider backpressure controls, per-provider circuit
  breaking, claimed job lock renewal, bounded job/request execution timeouts, direct request stale
  reclaim for Go-owned fallback rows, explicit required/optional schema column compatibility
  checks, and an operations runbook. Production-grade runtime live subscription ingestion is now
  implemented in `apps/go/market-worker` when `jobs` mode and live stream settings are enabled:
  candidates are claimed with database leases, websocket streams are consumed with reconnection and
  heartbeat tracking, and stops/pauses release lease ownership promptly. Python remains the
  canonical API/product brain and no Python provider polling path is removed.
  Live websocket reconnection now uses bounded exponential backoff based on
  `MARKET_WORKER_LIVE_STREAM_RECONNECT_SECONDS` and
  `MARKET_WORKER_LIVE_STREAM_MAX_RECONNECT_SECONDS`, optional jitter via
  `MARKET_WORKER_LIVE_STREAM_RECONNECT_JITTER_PERCENT`, and bounded reconnect attempt
  protection via `MARKET_WORKER_LIVE_STREAM_MAX_RECONNECT_ATTEMPTS` to stop and fail subscriptions that
  repeatedly re-fail, preventing hot reconnection loops.
- Dashboard read model materialization exists under `apps/api/app/modules/read_models/` for rebuildable dashboard symbol, signal card, and command center snapshots. It reads existing deterministic artifacts only and does not mutate source artifacts, run scans/analysis/outcomes, call LLMs/providers, send notifications, execute broker workflows, auto-trade, or provide financial advice.

- The first frontend product surface exists under `apps/web` as a standalone Next.js App Router, TypeScript, Tailwind CSS dashboard. It is read-only, composes optional FastAPI endpoints through a typed client, tolerates missing backend modules with safe empty states, and does not implement broker execution, auto-trading, alerts, or financial-advice language.

- Intelligence capability registry metadata exists under `apps/api/app/modules/capabilities/` for backend module discovery, API/contract/artifact references, runtime availability, credential requirements, execution type, and safety level inspection.

- Deterministic synthetic candle fixture generation exists under `apps/api/app/modules/synthetic_fixtures/` for backend development, QA, parser validation, demos, and future golden tests without external data, database persistence, production data mutation, analysis execution, alerts, broker actions, auto-trading, or financial advice.

- A backend-only intelligence state machine registry exists under `apps/api/app/modules/state_machines/` for versioned lifecycle definitions, valid transition inspection, terminal states, optional transition validation, and validation audit records.

- Internal intelligence metrics endpoints and optional database snapshots exist for backend operational/product counters.
- Production observability exists under `apps/api/app/modules/observability/` and `/observability`
  for dependency-free service metrics, request latency/error counters, database-backed operational
  metrics, SLO status, persisted SLO snapshots, and optional tracing status. It is internal
  operational monitoring only and does not require external observability providers at startup,
  send user alerts, run workers, execute brokers, auto-trade, or provide financial advice.

- Operator review queue backend exists under `apps/api/app/modules/operator_reviews/` as a backend-only human workflow state layer for intelligence artifacts. It records review items and events only; it does not execute trades, send alerts, call LLMs, mutate signals, accept chart screenshot analysis, or change strategy profiles.
- Trading journal feedback exists under `apps/api/app/modules/trading_journal/` as a backend-only user/operator decision-note layer around deterministic setup artifacts. It records journal entries, attachments, and deterministic outcome comparisons without broker execution, broker imports, account-return calculations, financial advice, signal mutation, or outcome mutation.
- AI paper trading agent plans exist under `apps/api/app/modules/trade_agent/` and `/trade-agent` as a paper-only, human-review decision layer over stored signals, setup context, readiness, priority, market memory, scenarios, outcomes, historical searches, evidence, and risk notes. It persists paper plans, review decisions, and outcome observations, links reviews to journal entries, and is registered as a `human_review` / `paper_only` capability without broker credentials, live orders, autonomous execution, account P&L, copy trading, or financial-advice behavior.
- Market session context backend exists under `apps/api/app/modules/market_sessions/` as a deterministic context layer for analysis runs and signals. It stores rough UTC session labels for audit and later grouping without mutating signal classification, outcomes, diagnostics, or strategy profiles.
- Cross-asset context backend exists under `apps/api/app/modules/cross_asset_context/` as a deterministic final-candle-only layer for correlation, co-movement, divergence, and lead/lag context across related symbols. It does not infer causation, mutate signals, call LLMs, send alerts, execute broker actions, or provide financial advice.
- Rolling market state memory exists under `apps/api/app/modules/market_memory/` as a cached deterministic latest-context layer per workspace, symbol, optional source, timeframe, and state version. It reads persisted artifacts only and does not run analysis, evaluate outcomes, mutate signals, call LLMs, send alerts, execute brokers, or provide financial advice.
- Signal digests exist under `apps/api/app/modules/signal_digests/` as persisted read-only daily/session/custom/watchlist summaries over stored deterministic artifacts. They create digest run/item records only and do not run analysis, evaluate outcomes, call LLMs, classify or override signals, send notifications, execute brokers, auto-trade, copy-trade, or provide financial advice.
- Daily briefs exist under `apps/api/app/modules/daily_briefs/` as the canonical persisted backend contract for daily/session/intraday/watchlist command-center briefs. They compose stored digests, market memory, signal priority, setup context, provider health, data quality, outcomes, backend-safe actions, watchlists/scans, readiness, regimes/sessions, multi-timeframe context, cross-asset context, and journal follow-ups without triggering scans, polling, outcome evaluation, LLM calls, notifications, action execution, broker workflows, auto-trading, or financial advice.
- Signal priority scoring exists under `apps/api/app/modules/signal_priority/` as deterministic review-priority persistence over stored signal, setup, freshness, data-quality, multi-timeframe, cross-asset, historical-case, outcome, calibration, drift, readiness, quality, risk, and action-item artifacts. It ranks human review priority only and does not mutate signals, change classifiers, call LLMs, execute broker workflows, auto-trade, or provide financial advice.
- Personal strategy preference profiles exist under `apps/api/app/modules/preference_profiles/` as workspace/user review-filter preferences for markets, symbols, sessions, timeframes, patterns, confidence, setup quality, stale-data tolerance, confirmation requirements, avoid lists, and notification preference categories. They do not mutate deterministic strategy profiles, change signal classification, run analysis, execute broker workflows, auto-trade, copy-trade, or provide financial advice.
- Watchlist scanner presets exist under `apps/api/app/modules/scanner_presets/` as versioned templates for creating market watchlists and scheduled scan configs. Applying a preset records an application audit row and creates requested records only; it does not run scans on apply, create execution setups, send alerts, call brokers, auto-trade, or provide financial advice.
- Daily Trading Dashboard web app exists under `apps/web` with `/login`, `/register`, `/account`, `/command-center`, `/dashboard`, `/brief`, `/triage`, `/trade-agent`, `/scanner`, `/data/onboarding`, `/quality`, `/signals/[signalId]`, `/symbols/[symbolId]`, `/preferences/strategy`, `/review/outcomes`, and `/journal` routes. It uses `NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_APP_NAME`, a typed fetch wrapper with timeout/error handling, safe 404/missing-endpoint fallbacks, reusable auth/account/dashboard/detail/brief/onboarding/scanner/preference/review/journal/quality components, and non-advisory market-intelligence copy. The `/account` route manages first-party password rotation, session inventory, recent auth activity, and safe revocation through the same-origin proxy without exposing bearer tokens to browser JavaScript. The `/signals/[signalId]` route is now a full read-only setup detail view that prefers intelligence reports and falls back to setup context, evidence, outcomes, readiness, quality gates, scenario reasoning, historical cases, multi-timeframe context, cross-asset context, audit timeline, journal endpoints, and optional paper plan context.
- First-run onboarding exists under backend `/onboarding` and web `/onboarding` as a read-only status composition plus explicit safe setup actions, workspace selector support, command-center readiness banner, and demo workspace option. It reuses product readiness, workspace setup, demo mode, seed, symbol, source, watchlist, scanner, and daily workflow modules without hidden provider polling, broker execution, auto-trading, external notifications, or financial-advice behavior.
- The web app now has a Tailwind-native cockpit design system under `apps/web/src/components/ui`, `apps/web/src/components/layout`, `apps/web/src/components/status`, and `apps/web/src/lib/ui`, with responsive sidebar/topbar/mobile navigation, workspace context, safe API health status display, reusable surfaces, badges, state components, and safe-label helpers. The design system remains read-only and does not introduce broker execution, auto-trading, alerts, or financial-advice output.
- The web app now prefers read model endpoints for triage cards, dashboard symbol state, symbol detail state, and command center summary context when available, while keeping existing composed endpoint fallbacks.
- Motion rollout governance in `apps/web/docs/motion-ui.md` now includes typed density profiles, route manifests, and a production checklist so future UI surfaces inherit the same reveal rhythm without changing backend behavior.
- Motion API migration is now complete for shared web components: legacy `motionRevealClass()` usage in command center, brief, triage, and shell primitives has moved to preset-based `motionRevealPresetClass()` while preserving `motionRevealClass` compatibility.
- Motion compatibility helpers remain available for migration only and are now explicitly deprecated in code docs to keep future production additions on the preset/density/profile API.
- Motion compatibility helper invocations now emit one-time dev warnings, enabling easier migration audits in development and review without any runtime behavior changes in production traffic.
- Motion rollout governance now includes a route audit script (`apps/web/scripts/motion-rollout-audit.mjs`) and `apps/web/package.json` script `motion:rollout-audit` so route-level rollout coverage can be checked before merge.
- Motion rollout governance now enforces the audit via a manifest (`apps/web/scripts/motion-rollout-manifest.json`) and supports strict JSON/legacy-guard output modes from `motion:rollout-audit` and `motion:rollout-audit:json`.
- Motion rollout governance now supports markdown report generation in strict mode via `motion:rollout-audit:report` and `--report`/`--report-path`, with output tracked at `apps/web/docs/motion-rollout-audit-report.md` by default.
- Non-JSON invocation also supports `--report` for local markdown artifact-only exports while preserving strict JSON output in production-facing commands.
- Motion rollout governance now also performs drift coverage validation by scanning `apps/web/app/*/page.tsx` against the manifest and failing when discovered routes are untracked (with explicit, temporary `--allow-coverage-gaps` override).
- Manifest schema is now versioned and validates required route/page/requires fields plus optional `revealDensity`; strict mode (`motion:rollout-audit:strict` / `--strict`) enforces strict validation and route coverage/legacy checks.
- Command-center and triage interaction polish now uses a shared `MOTION_INTERACTIVE_CLASS` token for consistent `motion-hover-lift` + `focus-visible` behavior on interactive rows/links, with preserved data contracts and read-only safety postures.
- App-shell navigation surfaces now inherit the same interaction token in `Sidebar` and `MobileNav`, so top-level command and route pills keep consistent motion-hover-fallback and explicit `focus-visible` states across desktop and mobile layouts.
- Workspace selector inputs now participate in the motion interaction contract by using `MOTION_INTERACTIVE_CLASS` in `WorkspaceSelector`, keeping keyboard-focus and hover behavior consistent in desktop and mobile shells.
- Shared interaction polish is now consolidated in additional core primitives (`Card`, `Surface`, `Badge`, and `Button`) by using `MOTION_INTERACTIVE_CLASS` in interactive modes so focus-visible and hover-lift behavior remains centralized and production-consistent.
- Remaining motion-aware high-level wrappers are now consolidated (`MetricCard`, `Section`, and `PageHeader`) on `MOTION_INTERACTIVE_CLASS` so the hover/focus polish set remains consistent across static and interactive primitive surfaces.
- Final interaction normalization completed by removing direct `motion-hover-lift` from non-interactive paths in `Card`, `Surface`, and `Badge`, leaving motion-hover/focus effects only through explicit interactive composition with `MOTION_INTERACTIVE_CLASS`.
- Loading placeholder primitives now route legacy `Skeleton` usage through the shared `ShimmerSkeleton` implementation, keeping placeholder animation styles consistent across routes while preserving accessibility defaults.
- Route-level loading behavior was standardized by adding `apps/web/src/components/layout/RouteLoadingShell.tsx` and migrating all product-route `loading.tsx` files to this shared AppShell wrapper for consistent motion-safe suspense skeleton scaffolding.
- Scanner now has a route-level loading boundary (`apps/web/app/scanner/loading.tsx`) using the shared loading shell to keep first-load transitions visually consistent and low-risk.
- Scanner route reveal polish now applies staged `AnimatedListItem` transitions in `apps/web/app/scanner/page.tsx` for hero, controls, workflow/result panels, and list/error blocks while preserving all data contracts.
- Visual setup chart panels exist on `/signals/[signalId]` as SVG-only read-only market-intelligence context. They compose existing analysis-run, final candle, candle quality, setup context, outcome, advanced-feature, and report endpoints; show recent final candles, signal window, observation zones, invalidation context, target context zones, support/resistance context, latest final candle, review marker, setup quality/freshness/data-quality badges, warnings, and observed outcome markers; and do not add charting dependencies, backend mutations, broker workflows, auto-trading, or financial-advice output.
- Component-level production reveal polish now covers `symbols/[symbolId]` and `data/onboarding` internals:
  - `SymbolDetailView` now staggers section/panel and row-level reveals for memory cards, latest signal rows, scan cards, and analysis-run rows.
  - `OnboardingWorkflow` now staggers hero/header, provider health panel, step navigation, active step panel, and bottom controls.
- This rollout keeps all data composition and read-only safety contracts unchanged while expanding the same shared motion API coverage via `@/lib/ui/motion`.
- `/triage` and `/signals/[signalId]` now form a premium setup review workflow in the web layer. Triage uses the six visible buckets Review First, Needs Confirmation, Conflicted, Avoid / No Directional, Stale / Data Issue, and Review Required with sticky filters, symbol search, preference-profile scoping, priority sorting, compact evidence/risk/outcome cards, and safe optional-endpoint fallbacks. Signal detail uses feature-local setup review components for a sticky setup header, visual context, evidence/confidence, wait/avoid, historical context, reasoning, journal, audit, quality-gate, multi-timeframe, and cross-asset sections. The workflow remains review-only and does not add broker execution, trade instructions, account-result metrics, or financial-advice output.
- Strategy preference profile UI exists under `apps/web/app/preferences/strategy/page.tsx` with reusable preference components and a typed API client. It manages review preference profiles only and does not add broker execution, auto-trading, copy trading, alerts, or advice language.
- Provider health snapshots exist under `apps/api/app/modules/provider_health/` and `/provider-health` as an operational data reliability layer over persisted sources, final candles, provider polling, gap recovery plans, data quality runs, live subscriptions, and market memory. They do not call external providers, mutate candles, create provider polling requests except through the explicit prepare-gap-recovery route, execute broker workflows, send alerts, auto-trade, or provide financial advice.
- Secure provider credential references exist under `apps/api/app/modules/provider_credentials/` and `/provider-credentials` as workspace-scoped secret-reference metadata for data providers and delivery channels. They store opaque `secret_ref` pointers and redacted public metadata, support safe connection-test records, and expose nullable references from data sources, live subscriptions, provider polling requests, notification channels, and webhook subscriptions without storing or returning raw secrets.
- High-volume candle ingestion performance tracking exists under `apps/api/app/modules/candle_ingestion_performance/` and `/candle-ingestion`. CSV imports, JSON imports, and provider polling use chunked validation and batch candle storage diagnostics while preserving existing final/partial candle source-of-truth rules and default final-candle analysis semantics.
- One-click daily workflow orchestration exists under `apps/api/app/modules/daily_workflows/` and `/daily-workflows`. It persists bounded run/step records for provider health refresh, gap recovery preparation, scheduled/watchlist scan execution, setup context generation, signal priority scoring, market memory refresh, signal digest generation, and optional daily brief generation when that backend module is installed. It does not execute notifications, broker actions, auto-trading, copy trading, or external provider polling unless explicitly enabled by both request and settings.
- Daily routine templates and runner exist under `apps/api/app/modules/daily_routines/` and `/daily-routines`. They seed named operator routines for pre-market, session-open, crypto 24h, close-of-day, stale-data repair, outcome review, quality review, and journal follow-up flows. Routine runs persist explicit bounded step records over backend-safe deterministic services only and do not place orders, call brokers, auto-trade, suggest directional order actions, deliver external notifications by default, or provide financial advice.
- Demo mode exists under `apps/api/app/modules/demo_mode/`, `/demo-mode`, and `apps/web/app/demo/page.tsx` for local/staging product smoke validation. It can seed a labeled demo workspace, demo symbols, synthetic fixture candles, JSON imports, deterministic analysis runs, signals, setup context, priority scores, observed outcomes, scanner artifacts, a daily brief, optional journal note, and readiness output without external providers, broker execution, auto-trading, production data, or financial-advice output.
- Daily Trading Command Center exists at `apps/web/app/command-center/page.tsx` as the default start page. It is a premium Tailwind-native daily cockpit over existing provider health, provider polling, product readiness, signal priority, preference profile, brief, triage, scanner, journal, market memory, signal digest, outcome, readiness, review, action item, workflow, runtime, and health clients. It turns the existing pages into a daily workflow for data readiness, review-first setups, confirmation needs, avoid/no-directional contexts, outcome review, workflow progress, notifications/review items, and navigation. It does not add backend routes, broker execution, auto-trading, external notifications, or financial-advice output.
- The five modern web UI/productization branches are integrated into one cohesive Tailwind-native product shell. `apps/web` now has one canonical app shell/navigation registry, shared UI/status primitives, typed fail-soft API clients, and coordinated page experiences for command center, brief, data onboarding, scanner, triage, setup detail, journal, outcome review, quality, notifications, dashboard, and preferences. Navigation preserves workspace context where available and the UI remains read-only and non-advisory.
- Product readiness checklist exists under `apps/api/app/modules/product_readiness/` and `apps/web/app/readiness/page.tsx`. It persists explicit readiness runs for API, DB, migrations, seed/workspace/user setup, symbols, data sources, provider credentials/health, candle freshness, watchlists, scan configs, daily workflow availability, worker status, optional notifications, journal readiness, web API configuration, and critical stale/missing data indicators. It validates readiness only and does not seed data, run scans, run daily workflows, start workers, call providers, send alerts, execute broker actions, auto-trade, or provide financial advice.
- Guided workspace setup exists under `apps/api/app/modules/workspace_setup/`, `/workspace-setup`, and `apps/web/app/setup/page.tsx`. It persists setup runs and step results for workspace, operator, symbols, data source, credential reference metadata, watchlist, scanner preset, preference profile, optional synthetic demo candles, readiness validation, and an optional explicit first deterministic scan. It does not store raw secrets, connect to brokers for orders, place trades, auto-trade, send trading alerts, run hidden scans, or provide financial advice.
- In-app notification inbox exists at `apps/web/app/notifications/page.tsx` over sanitized backend `notification_events`. It adds event inbox review state, read/acknowledge/archive APIs, filters, safe payload summaries, redaction warnings, delivery-attempt review, and source links without triggering external delivery, realtime notifications, broker workflows, trading alerts, or financial-advice output.
- Signal Quality Scoreboard exists at `apps/web/app/quality/page.tsx` as a read-only frontend composition over existing outcome performance, profile diagnostics, confidence calibration, walk-forward validation, cohort drift, pattern attribution, backtest experiment, workspace, symbol, and strategy profile APIs. It shows safe metrics only: continuation rate, reversal rate, no follow-through, confidence alignment, observed behavior, sample size, review recommended, degraded, and drift detected. It tolerates missing endpoints with empty states and does not trigger diagnostics automatically, execute broker workflows, or provide financial advice.
- The `/journal`, `/review/outcomes`, `/quality`, and `/notifications` web routes use polished daily review surfaces with a shared Tailwind review UI kit, consistent shell metrics, filters, tables, source links, strong empty states, and safe non-advisory labels. The journal supports optional symbol/timeframe filtering when analysis-run context is available; the outcome review route uses `apps/web/src/components/outcome-review/` for queue and diagnostic composition; the quality route includes a what-to-review focus panel; the notification route remains an in-app event inbox with read/acknowledge/archive actions only when backend APIs support them.
- Signal Triage Board web route exists under `apps/web/app/triage/page.tsx` as a read-only frontend composition over existing signal, signal priority, preference profile, market memory, setup context, outcome, readiness, report, quality, reasoning, review, and action item APIs. It does not add a backend triage endpoint, mutate artifacts, rank trades, execute broker actions, or provide financial advice.
- Workspace daily brief composition exists in the web layer under `apps/web/src/lib/api/brief.ts` and `apps/web/src/lib/brief/`. It now prefers `GET /workspaces/{workspace_id}/daily-brief/latest` and falls back to existing optional backend endpoints when the persisted backend brief is missing or unavailable. `/brief` renders a structured narrative summary with period, watchlist/filter context, summary stats, what changed, fresh symbols, review-first setups, confirmation needs, avoid conditions, outcomes ready, watch-next context, backend-safe actions, data-quality context, and graceful empty/backend-unavailable states.
- The daily web workflow is now integrated through shared navigation and workspace-aware links: verify provider freshness in `/data/onboarding`, run deterministic watchlist scans in `/scanner`, rank stored signals by review priority, triage signals in `/triage`, inspect setup context in `/signals/[signalId]`, add observational journal notes in `/journal`, review observed outcomes in `/review/outcomes`, and review quality diagnostics in `/quality`. These pages do not trigger notifications, broker execution, auto-trading, copy trading, or financial-advice output.
- Daily brief, daily workflow, scanner preset, quality scoreboard, and notification inbox branches are reconciled into one daily-use product workflow: data freshness -> explicit daily workflow run -> scanner preset setup -> persisted brief -> triage -> setup detail -> journal/outcome review, with notification events and quality warnings surfaced in the command center. Alembic now converges through `202605032000_daily_product_workflow_merge`.
- Market memory, cohort drift, pattern attribution, scenario outcomes, and synthetic fixtures are integrated behind one backend route/model/settings/documentation surface. Their schema-producing migrations converge through `202605031300_market_memory_drift_attribution_scenario_merge`; synthetic fixtures remain table-free and development-safe.
- Actionable setup context exists under `apps/api/app/modules/setup_context/` as a backend-only, non-advisory context layer over persisted signals and related artifacts. It stores invalidation context, observation zones, target context zones, wait conditions, avoid reasons, timeframe agreement, data-quality warnings, risk notes, and next backend-safe observations without mutating signals, strategy profiles, outcomes, action items, reports, alerts, brokers, or LLM classifications.

- Git repository uses local branch `main` tracking `origin/main`.
- Phase 1 backend foundation exists under `apps/api/`.
- Bounded backfill plan endpoints exist under `apps/api/app/modules/backfill_plans/` for creating dry-run plan and item records only.
- The backend uses FastAPI, Python 3.12+ packaging metadata, Pydantic v2 settings, async SQLAlchemy 2.x, asyncpg, Alembic, pytest, Ruff, and mypy.
- The API currently exposes health, workspace/user setup, symbol configuration, data source configuration, historical candle import, live feed ingestion foundation, candle query/quality, analysis run lifecycle and versioned replay, feature snapshot, indicator snapshot, pattern candidate, strategy profile, engine version, deterministic signal classification, deterministic signal digest summaries, deterministic explanation, deterministic news/event correlation, grounded LLM explanation, signal outcome evaluation, outcome-based profile diagnostics, multi-LLM scenario reasoning, backend-safe reasoning action plans with scheduled due execution, notification outbox/preference endpoints, backend-only market watchlist and scheduled scan endpoints, chart screenshot trend-prediction endpoints, read-only intelligence report endpoints, read-only audit timeline traceability endpoints, grounded AI intelligence analyst endpoints, and deterministic intelligence quality gate/shadow classification endpoints.
- Phase 2 core database schema models and migration exist under `apps/api/`.
- The shared candle validation and normalization layer exists under `apps/api/app/modules/candles/`.
- The live feed ingestion foundation exists under `apps/api/app/modules/live/`.
- Backend operational hardening now includes production-safe settings validation, configurable CORS, optional API key guard, request limits, Redis-backed rate limits, structured request logs, readiness/liveness/Redis/worker health routes, standalone worker entrypoints, and an optional supervised multi-worker process entrypoint.
- The analysis run lifecycle exists under `apps/api/app/modules/analysis/`.
- Deterministic feature engineering exists under `apps/api/app/modules/features/`.
- Deterministic advanced price-action feature snapshots exist under `apps/api/app/modules/advanced_features/`.
- Rule pack and reproducibility manifest persistence exists under `apps/api/app/modules/rule_packs/`.
- Event study and news reaction analysis exists under `apps/api/app/modules/event_studies/`.
- Confidence calibration curves and reliability table persistence exists under `apps/api/app/modules/confidence_calibration/`.
- Safe webhook outbox persistence exists under `apps/api/app/modules/webhook_outbox/`.
- Deterministic indicator calculation exists under `apps/api/app/modules/indicators/`.
- Deterministic pattern candidate detection exists under `apps/api/app/modules/patterns/`.
- Pattern detector attribution exists under `apps/api/app/modules/pattern_attribution/` as a diagnostic layer over stored pattern candidates, final signals, risk notes, and outcomes. It does not mutate candidates, detectors, final signal classification, or strategy profiles.
- Signal outcome evaluation exists under `apps/api/app/modules/outcomes/`.
- Outcome-based strategy profile and pattern diagnostics exist under `apps/api/app/modules/profile_diagnostics/`.
- Confidence calibration analytics exist under `apps/api/app/modules/confidence_calibration/` as a downstream reliability layer over persisted deterministic signals and outcomes.
- Backtest experiment cohort analysis exists under `apps/api/app/modules/backtest_experiments/`.
- Walk-forward validation exists under `apps/api/app/modules/walk_forward_validation/` as a historical stability layer over stored deterministic signals and outcomes.
- Scenario hypothesis outcome tracking exists under `apps/api/app/modules/scenario_outcomes/` as deterministic reasoning QA over persisted scenario hypotheses and stored signal outcomes.
- Signal cohort drift detection exists under `apps/api/app/modules/cohort_drift/` as a historical behavior monitoring layer that compares recent stored signal/outcome cohorts against a baseline period without mutating source artifacts.
- The durable backend roadmap is documented in `docs/backend-only-implementation-plan.md`.
- The Phase 0 backend architecture plan is documented in `docs/backend-phase-0-architecture-plan.md`.
- Durable project memory lives in this file.
- Local session memory lives in `docs/_local/current-session.md` and is intentionally ignored by Git.

## Non-Negotiable Rules

- Read `AGENTS.md`, then this file, before implementation decisions.
- Read `docs/_local/current-session.md` if it exists before starting work.
- Do not invent architecture before the first product slice establishes it.
- Follow `docs/backend-only-implementation-plan.md` for backend scope and build order unless a later durable decision supersedes it.
- Backend scope is FastAPI + Neon PostgreSQL first; the frontend is a read-only operator cockpit over existing backend artifacts. No broker execution, copy trading, social trading, auto-trading, or financial-advice output belongs in the product.
- CSV, JSON import, API polling, and live feed ingestion must converge through one candle validation/normalization/storage path.
- Live feed candles must track partial vs final state; analysis uses final candles by default and includes partial candles only when explicitly requested.
- Deterministic engines calculate and classify; AI/LLMs may explain only supplied evidence and must never classify or override signals.
- Store intermediate artifacts for audit/replay once implementation begins.
- Do not store secrets in repository memory or local session memory.
- Repository licensing is restrictive proprietary/all-rights-reserved; use, copying, modification,
  distribution, hosting, sublicensing, or commercialization requires prior written permission from
  the copyright holder.
- Keep durable state concise, factual, and grounded in repository files.
- Follow repository conventions once they exist; until then, choose conservative, minimal conventions for the first implementation slice.
- Code must be production-grade, strongly typed, validated, modular, testable, and scalable.
- Do not add comments in code; use descriptive and consistent names instead.
- Avoid hardcoded values, hacks, tightly coupled logic, and shortcuts.
- State assumptions explicitly when requirements are missing.
- Keep commit messages under 140 characters and commit/push completed work when requested.

## Current Roadmap

- Continue backend-first development while maintaining the first read-only dashboard surface under `apps/web`.
- Use `docs/backend-only-implementation-plan.md` as the phase-by-phase roadmap.
- Phase 1 FastAPI + Neon foundation is implemented.
- Phase 2 core database schema is implemented for workspaces, users, symbols, data_sources, import_batches, import_errors, candles, live_feed_subscriptions, live_feed_events, analysis_runs, analysis_audit_logs, and engine_versions.
- Phase 3 symbol and data source configuration services are implemented.
- Unified candle validation and normalization is implemented as an internal service layer.
- Historical CSV/JSON import pipeline wiring is implemented.
- Live feed ingestion foundation is implemented with provider adapters, subscription lifecycle APIs, raw event audit storage, stale checks, and shared candle normalization.
- Market data provider polling is implemented under `apps/api/app/modules/provider_polling/` for backend-only historical/recent OHLC ingestion through `api_polling` data sources and the shared candle normalization/storage path.
- Real-time candle gap recovery planning exists under `apps/api/app/modules/candle_gap_recovery/` as planning metadata for missing final candles and optional pending provider polling request creation without external fetch execution.
- Candle query and data quality APIs are implemented.
- Analysis run lifecycle is implemented with historical/live-window run creation, candle preflight, audit logs, retry handling, insufficient-data status, feature snapshot persistence, indicator snapshot persistence, pattern candidate persistence, deterministic signal classification persistence, and deterministic explanation persistence.
- Deterministic feature engineering snapshots are implemented.
- Deterministic indicator snapshots are implemented.
- Deterministic pattern candidates are implemented.
- Deterministic strategy profiles, signal classification, signal evidence, confidence components, risk notes, and golden intelligence tests are implemented.
- Deterministic explanations are implemented on top of persisted signals, evidence, confidence components, risk notes, strategy profile snapshots, feature snapshots, and indicator snapshots.
- Deterministic news/event correlation is implemented on top of manually/imported events and persisted signals. It is contextual only, avoids causation language, and does not override signal classification or confidence.
- Historical case retrieval is implemented as deterministic JSON similarity over persisted signal, profile, pattern, feature, indicator, news-correlation, outcome, and explanation artifacts. It does not require an external vector database or pgvector and does not predict, advise, alert, or execute.
- Intelligence dataset exports are implemented as bounded, redacted JSON/JSONL-ready packages of persisted deterministic intelligence artifacts for future evaluation, model testing, offline analysis, and QA. They do not train models, upload datasets externally, mutate source artifacts, include secrets/raw images/raw full candle series by default, or provide financial advice.
- Grounded LLM explanations are implemented as an optional layer on top of deterministic explanation artifacts, with mock/OpenAI provider abstraction, safety checks, grounding checks, and deterministic fallback behavior.
- Multi-LLM scenario reasoning is implemented as an optional manual layer on top of persisted deterministic artifacts, with provider-agnostic adapters, bounded grounded inputs, safety checks, grounding checks, fallback persistence, and scenario hypotheses that never classify, override, advise, execute, or make certainty claims.
- Backend-safe reasoning action planning is implemented as an optional manual layer that converts persisted scenario suggestions into validated, idempotent, auditable backend follow-up items for outcome evaluation, replay, news correlation, waiting for final candles, human review, or no action.
- Signal outcome evaluation is implemented as a separate truth loop after persisted deterministic signals. It measures observed final-candle follow-through, favorable movement, adverse movement, reversal, insufficient data, and historical behavior by horizon without calculating broker accounting or changing signal classification.
- Outcome-based profile diagnostics are implemented downstream of stored signals and outcomes. They persist profile/pattern diagnostics and advisory calibration recommendations for operator review without auto-changing strategy profiles, classifier thresholds, action plans, or execution behavior.
- Pattern detector attribution is implemented downstream of stored pattern candidates, final signals, signal risk notes, and outcomes. It persists selected/rejected/blocked candidate diagnostics and detector review labels without mutating candidates, detectors, final signal classification, outcomes, strategy profiles, alerts, LLM behavior, or execution behavior.
- Confidence calibration analytics are implemented downstream of stored deterministic signals and outcomes. They persist confidence-bin reliability tables by horizon and optional filters without mutating signals, confidence scores, classifiers, outcomes, strategy profiles, alerts, or execution behavior.
- Walk-forward validation is implemented downstream of stored deterministic signals and outcomes. It persists validation runs, time-window aggregates, and horizon comparisons for observed follow-through, reversal behavior, confidence alignment, stability, degradation, and sample-size coverage without evaluating missing outcomes, mutating signals, changing strategy profiles, sending alerts, executing broker actions, or providing financial advice.
- Scenario hypothesis outcome tracking is implemented downstream of persisted scenario reasoning and stored signal outcomes. It persists support/contradiction/inconclusive labels for scenario hypotheses without generating new reasoning, evaluating candles directly, mutating source artifacts, calling LLMs, alerting, executing broker actions, or providing financial advice.
- Signal cohort drift detection is implemented downstream of stored deterministic signals and outcomes. It persists baseline-versus-recent cohort drift runs and results for observed behavior, follow-through change, reversal change, no-follow-through change, confidence alignment drift, low-sample coverage, and review recommendations without evaluating missing outcomes, mutating signals/outcomes, changing strategy profiles, sending alerts, executing broker actions, calling LLMs, or providing financial advice.
- Trading journal feedback is implemented downstream of deterministic signals and outcomes. It persists user decision notes, optional artifact attachments, and deterministic reflection rows using safe labels for outcome comparison without mutating signals or outcomes, calculating account returns, importing broker data, or providing financial advice.
- Read-only intelligence reports are implemented as a composition layer over persisted deterministic, LLM, reasoning, action-plan, outcome, diagnostics, audit, and screenshot artifacts. They do not mutate signals, run replay, execute actions, evaluate outcomes, run diagnostics, or generate LLM output.
- Read-only audit timelines are implemented as chronological traceability views over persisted analysis, signal, explanation, news, outcome, reasoning, action-plan, replay, chart screenshot, diagnostic, and audit artifacts. They expose artifact graphs, missing-section reporting, redacted/truncated metadata, and deterministic completeness scores without mutating source artifacts or running backend work.
- Grounded AI intelligence analyst runs are implemented downstream of read-only intelligence reports. They persist advisory insight cards and claim-level citations to stored artifacts, but they do not classify signals, override deterministic outputs, create executable action items, mutate strategy profiles, send notifications, or perform broker/order/position work.
- Deterministic intelligence quality gates are implemented downstream of persisted analysis artifacts and signals. They persist quality runs, quality findings, diagnostic shadow classification comparisons, and review recommendations without mutating final signals, selecting candidates, changing strategy profiles, running replay, evaluating outcomes, executing actions, triggering LLM calls, or producing trading advice.
- Explanation comparison is implemented as deterministic review intelligence over persisted deterministic explanations, grounded LLM explanations, scenario reasoning, scenario ensembles, signal evidence, risk notes, and news correlations. It persists alignment runs and findings without calling LLMs, generating explanations, mutating signals/explanations, classifying signals, alerting, executing brokers, or providing financial advice.
- Operator notifications are implemented as a safe persisted outbox with user preferences, in-app delivery, idempotency, leases, and worker-ready dispatch state. The notification delivery engine adds provider-configured backend intelligence event delivery with sanitized payloads, dedupe, quiet hours, severity routing, delivery attempts, and explicit webhook HTTP POST gated by `NOTIFICATIONS_ENABLED=true`. Email, Telegram, and Discord adapters remain safe stubs until secret resolution and provider-specific sending are implemented. Notifications must not become trading alerts, financial-advice messages, broker workflows, auto-trading, or unsafe external delivery.
- Advanced price-action feature snapshots are implemented as an optional deterministic layer over final candles for impulse, correction, wick pressure, movement efficiency, compression/expansion, swing structure, support/resistance zones, exhaustion risk, and liquidity sweep candidate context. They do not mutate signals, change classification behavior, auto-run broker workflows, send alerts, or provide financial advice.
- Rule packs and reproducibility manifests are audit/provenance artifacts for deterministic replay and reporting. They must not change signal classification behavior unless a future explicit replay path consumes them.
- Event studies describe observed reactions around persisted news events and must not claim causation or modify news correlation, signals, outcomes, or strategy profiles.
- Confidence calibration summarizes historical reliability alignment and must not train models, rewrite confidence scores, or auto-adjust strategy profiles.
- Scenario hypothesis outcome tracking reads stored scenario hypotheses and signal outcomes only. It must not generate scenario reasoning, call LLMs, mutate hypotheses/signals/outcomes, evaluate candles directly, send alerts, execute broker workflows, or provide financial advice.
- Webhook outbox stores held backend events only. This merge does not implement webhook delivery, alerts, target secret management, or external notification dispatch.
- Market watchlists and scheduled scans are implemented as backend-only orchestration over stored candle data. They create bounded deterministic analysis runs from final candles by default, optionally request existing reasoning/action-plan layers when configured, and do not send alerts/notifications, execute action items, call brokers, fetch external market data, or provide financial advice.
- Watchlist scanner controls are implemented in the web app at `/scanner` as a frontend orchestration surface over existing market watchlist and scheduled scan endpoints. The page can manage watchlists/items/configs, run due scans, run one config, and review returned scan run details/signals without adding backend endpoints, calling notification endpoints, executing action items, or requiring live providers.
- Multi-timeframe candle aggregation is implemented as a deterministic backend layer that derives complete higher-timeframe candles from final lower-timeframe candles, records lineage and completeness, and stores multi-timeframe context without mutating existing signal classifications.
- Later phases add live scanning, deeper external integrations, and performance tuning.
- Chart screenshot ingestion accepts manually or externally extracted OHLC rows and deterministic PNG/JPEG candlestick or OHLC bar image uploads, supports write-free image extraction preview with request-scoped parser tuning, optional Google Vision OCR axis calibration, structured unsupported-chart rejection for non-OHLC charts, low-confidence review-required gating before deterministic analysis, shared candle storage, deterministic trend hypotheses, human review/correction, optional analysis triggering, decision/report/lineage endpoints, and OCR/calibration audit metadata without storing raw image bytes.
- Add tests with the first meaningful code path and keep verification commands current here.
- Update this file when architecture, roadmap, constraints, or important decisions become durable.

## Completed Major Slices

- Implemented workspace intelligence catalog and search index metadata table, indexing service, search APIs, and documentation for cross-artifact discovery.
- Implemented dashboard read model materialization tables, rebuild/query APIs, builders, docs, and frontend read model fallbacks for cockpit performance.

- Implemented persisted backend daily briefs with `daily_brief_runs` and `daily_brief_items`, deterministic section building from stored artifacts, safe-language sanitization, API routes, frontend preference with fallback composition, docs, and focused builder tests.

- Implemented intelligence_capabilities persistence, default capability registry, runtime availability summaries, capability APIs, and documentation.

- Implemented deterministic synthetic candle fixture generator, guarded dev API, stdout-only CLI export helper, CSV/JSON import payload exports, and documentation.

- Implemented intelligence state machine registry persistence, default lifecycle definitions, optional transition validation APIs, and documentation.

- Implemented intelligence_metric_snapshots persistence, reusable intelligence metrics collector/repository/service/routes, missing-module warnings, operational health summary counters, and docs.

- Implemented rule_packs and analysis_reproducibility_manifests persistence, default deterministic rule pack seeding, manifest generation APIs for analysis runs and signals, replay support status checks against the current engine registry, and rule-pack documentation.

- Implemented deterministic candle/data quality intelligence monitor with persisted runs/findings, candle range checks, data source checks, live subscription stale checks, quality labels, analysis-use metadata, API routes, and documentation.

- Implemented `operator_review_items` and `operator_review_events` persistence, operator review APIs, idempotent active-source review creation, optional source adapter helpers, safety boundaries, and docs.
- Implemented `market_session_contexts` persistence, deterministic market-session classifier, analysis-run/signal generation and retrieval APIs, settings, safety boundaries, and docs.

- Initialized Git repository.
- Added repo-driven Codex context system with durable and local memory files.
- Added the backend-only implementation plan that became the QuantRift intelligence platform.
- Added Phase 0 backend architecture plan covering the FastAPI + Neon foundation and unified CSV/live ingestion boundary.
- Implemented Phase 1 FastAPI + Neon backend foundation under `apps/api/`.
- Implemented Phase 2 core SQLAlchemy models, Alembic migration, and schema documentation.
- Implemented Phase 3 symbol and data source schemas, repositories, services, routes, seed payloads, and documentation.
- Implemented shared candle normalization, validation, quality calculation, repository upsert rules, and internal service documentation.
- Implemented historical CSV/JSON import routes, parsing, batch/error persistence, candle storage wiring, and documentation.
- Implemented live feed provider abstraction, mock/Binance normalizers, subscription lifecycle routes, raw live event audit persistence, stale checks, live candle storage wiring, and documentation.
- Implemented production-grade Go market worker live websocket runtime controls with bounded exponential
  reconnect, capped delays, inspect-mode visibility of reconnect caps, and configurable reconnect jitter
  to reduce thundering-herd effects.
- Implemented candle query, count, latest, quality APIs, final-by-default read policy, warmup/baseline service helpers, and documentation.
- Implemented analysis run lifecycle routes, historical/live-window preflight, data sufficiency handling, retry policy, audit logs, and documentation.
- Implemented feature_snapshots migration/model, deterministic movement/candle-shape/range/volatility/trend feature engines, feature persistence wiring, feature retrieval route, and documentation.
- Implemented indicator_snapshots migration/model, deterministic EMA/RSI/MACD/ATR engines, indicator persistence wiring, indicator retrieval route, and documentation.
- Implemented pattern_candidates migration/model, deterministic rule detectors, pattern persistence wiring, pattern retrieval route, and documentation.
- Implemented strategy_profiles, signals, signal_confidence_components, signal_evidence, and signal_risk_notes migrations/models, default profile seed data, deterministic classifier service, lifecycle integration, retrieval APIs, audit events, documentation, and intelligence tests.
- Implemented deterministic_explanations migration/model, deterministic explanation templates, safety checker, idempotent persistence service, lifecycle/manual classification integration, retrieval/generation APIs, audit events, documentation, and explanation unit tests.
- Implemented news_events and signal_news_correlations migration/models, manual/import JSON event ingestion APIs, deterministic relevance/scoring service, manual correlation APIs, optional include_news_correlation lifecycle hook, cautious risk-note integration, documentation, and tests.
- Implemented historical_case_vectors and historical_case_searches migration/models, deterministic case-vector builder, weighted case similarity search, bounded backfill APIs, audit search persistence, documentation, and future reasoning/report helper.
- Implemented intelligence_dataset_exports and intelligence_dataset_export_items migration/models, dataset builder, redaction policy, inline JSON/manifest-only storage modes, JSONL endpoint, documentation, and bounded APIs for signal supervision, outcome evaluation, reasoning grounding, quality review, screenshot review, and mixed intelligence datasets.
- Implemented llm_explanations migration/model, grounded LLM input builder, prompt, mock/OpenAI provider abstraction, safety and grounding checks, LLM explanation APIs, optional include_ai_explanation lifecycle hook, documentation, and tests.
- Implemented llm_reasoning_runs and scenario_hypotheses persistence, multi-LLM adapter layer, scenario reasoning input/prompt/parser/safety/grounding/service/repository/routes, documentation, and tests.
- Implemented reasoning_action_plans and reasoning_action_items persistence, backend-safe action validation, scenario-to-action planner, due action executor, scheduled reasoning action worker, action plan APIs, audit events, documentation, and unit tests.
- Implemented signal_outcomes and outcome_evaluation_runs migration/models, deterministic outcome calculator, bounded backfill service, signal/analysis outcome APIs, on-demand aggregation APIs for patterns/strategy profiles/symbols, audit events, documentation, and unit tests.
- Implemented strategy_profile_diagnostic_runs, strategy_profile_diagnostics, pattern_outcome_diagnostics, and calibration_recommendations migration/models, deterministic diagnostic calculator, advisory recommender, bounded diagnostic APIs, documentation, and unit tests.
- Implemented pattern_attribution_runs and pattern_attribution_results persistence, selected/rejected/blocked candidate attribution calculator, bounded attribution APIs, settings, documentation, and focused calculator tests.
- Implemented confidence_calibration_runs and confidence_calibration_bins persistence, confidence-bin reliability calculator, bounded calibration APIs, settings defaults, and documentation.
- Implemented chart_screenshot_runs migration/model, chart_screenshot data source type, screenshot-derived candle storage linkage, deterministic trend-hypothesis service, manual/external OHLC APIs, deterministic PNG candlestick extraction preview and persistence APIs with request-scoped parser tuning, human review/correction workflow, optional analysis-run triggering, chart decision response API, chart audit report API, chart correction lineage API, and documentation.
- Implemented read-only intelligence report builder and API contracts for signal, analysis run, reasoning run, outcome, signal outcome, and screenshot decision reports with bounded sections, redaction, missing-section metadata, docs, and unit tests.
- Implemented read-only audit timeline traceability APIs for analysis runs, signals, reasoning runs, action plans, outcomes, and chart screenshot runs with bounded chronological events, artifact graphs, completeness scoring, redaction/truncation, docs, and unit tests.
- Implemented grounded AI intelligence analyst runs, insights, and claims with citation validation, safety checks, mock-provider support, API routes, docs, and unit tests.
- Implemented deterministic intelligence quality gates and shadow classification validation with persisted quality runs, findings, profile comparison results, review recommendations, API routes, docs, and unit tests.
- Implemented explanation comparison and disagreement analysis with persisted comparison runs/findings, deterministic text/structured artifact checks, alignment scoring, API routes, settings, migration, and docs.
- Implemented notification_preferences, notification_messages, and notification_worker_runs persistence, notification APIs, in-app outbox dispatch, safety checks, idempotency, worker runtime/entrypoint, docs, and unit tests.
- Implemented notification_channels, notification_events, and notification_delivery_attempts persistence, delivery adapter interfaces, real explicit webhook POST delivery, safe email/Telegram/Discord stubs, safety filtering, dedupe, quiet-hours handling, severity routing, APIs, docs, and focused unit tests.
- Implemented notification event inbox state and the web notification inbox for reviewing backend-safe intelligence events inside the product.
- Implemented market_watchlists, market_watchlist_items, scheduled_scan_configs, scheduled_scan_runs, and scheduled_scan_run_items persistence, watchlist/config/run APIs, bounded due scan executor, optional `python -m app.workers.market_scan_worker`, supervisor registration, docs, and unit tests.
- Implemented scanner_presets and scanner_preset_applications persistence, ten default scanner presets, idempotent seeding, preset apply APIs, scanner preset docs, and `/scanner` preset gallery/apply modal.
- Implemented chart screenshot hardening with Pillow/OpenCV image decoding, Google Vision OCR provider abstraction, axis calibration metadata, candlestick/OHLC bar extraction, line/area unsupported-chart handling, low-confidence review-required gating, docs, and unit tests.
- Implemented advanced_feature_snapshots persistence, deterministic advanced price-action calculator, analysis-run and signal APIs, settings, docs, and migration.
- Integrated rule_packs, analysis_reproducibility_manifests, event_study_runs, event_study_results, confidence_calibration_runs, confidence_calibration_bins, webhook_subscriptions, webhook_outbox_events, and webhook_delivery_attempts into shared settings, route registration, model registration, docs, and Alembic merge metadata.
- Integrated chart screenshot hardening, scheduled scans, audit timeline traceability, and intelligence quality gates into one backend surface with settings-backed defaults, read-only scan/screenshot/quality timeline provenance, diagnostic screenshot quality findings, and a single Alembic head.
- Documented the advanced deterministic context integration contract for market regime context, historical case retrieval, operator reviews, and decision readiness. These modules are backend-only diagnostic/readiness layers and must not mutate signals, auto-apply calibration, execute action items, call brokers, send alerts, or provide financial advice.
- Implemented analysis replay metadata/API for latest-engine deterministic replay, golden intelligence fixture structure, and TEST_DATABASE_URL-gated async DB integration test foundation.
- Implemented workspace/user APIs, idempotent backend seed command/service, engine version registry/query APIs, analysis engine/rule-set snapshots, and current-v1 same-engine replay support.
- Implemented disposable DB validation hardening, backend integration smoke coverage, and a safe `python -m app.cli smoke` command for read-only or explicit write checks against non-production databases.
- Implemented backend security and observability hardening: settings validation, CORS configuration, optional API key guard, request/upload limits, rate-limit foundation, request duration logs, safe error responses with request IDs, health/readiness/worker health endpoints, live worker/stale monitor process hardening, operational docs, and env examples.
- Implemented production Redis-backed rate limiting with local/test in-memory fallback, staging/production Redis configuration validation, Redis health checks, operational docs, and unit coverage.
- Implemented production worker supervisor orchestration for live feed, stale monitor, reasoning action, and notification runtimes with component selection, graceful shutdown, fail-fast child monitoring, docs, and unit tests.
- Implemented production runtime supervisor control plane with worker definition/instance/run-request
  tables, default worker seeding, heartbeat hooks for existing workers, stale marking, health API,
  safe unsupported/run-request handling, command-center worker health panel, docs, and focused tests.
- Implemented production observability primitives with `/observability/metrics`,
  `/observability/metrics.json`, `/observability/slo`, `/observability/slo/snapshot`, and
  `/observability/tracing/status`, request duration/error recording, database-backed operational
  counters, SLO snapshot persistence, docs, settings, and focused SLO tests.
- Implemented data contract schema registry and validation tracking for important backend JSONB artifacts with default v1 contracts, strict/loose validation, source-payload validation support, API routes, migration, docs, and focused validator tests.
- Implemented intelligence backfill plan and item persistence, bounded dry-run planner contracts, missing outcome/context/stale/module plan APIs, safety metadata, docs, and migration.
- Implemented product readiness checklist persistence, read-only readiness checks, guided setup API contracts, `/readiness` web page, remediation links, docs, and migration.
- Implemented intelligence artifact dependency graph and invalidation infrastructure for artifact registration, dependency paths, stale marking, invalidation events/items, recomputation candidate listing, API routes, docs, and database schema.
- Implemented workspace data retention policy planning with dry-run-first run records, itemized cleanup candidates, safe payload redaction apply flow, and data retention documentation.
- Implemented backtest experiment cohort analysis over existing persisted signals and outcomes with bounded filters, cohort persistence, safe observed behavior metrics, docs, and APIs.
- Implemented walk-forward validation over stored deterministic signals and outcomes with bounded filters, inferred or explicit validation periods, window persistence, horizon comparisons, safe stability/degradation metrics, docs, and APIs.
- Implemented scenario hypothesis outcome tracking over persisted scenario hypotheses and stored signal outcomes with deterministic mapping rules, support labels, summary runs, docs, and APIs.
- Implemented signal cohort drift detection over stored signals and outcomes with baseline/recent windows, cohort result persistence, safe rate deltas, confidence alignment drift, sample-size gating, docs, and APIs.
- Implemented multi-timeframe aggregation and context persistence with derived candle lineage, completion accounting, higher-timeframe agreement scoring, APIs, docs, and settings.
- Integrated multi-timeframe aggregation, strategy profile governance, provider polling, scenario ensembles, and backtest experiments behind one backend route/model/settings/migration surface with a merge migration.
- Implemented real-time candle gap recovery plan and item persistence, final-candle gap detection, provider polling preparation metadata, optional pending provider polling request row creation, APIs, docs, and settings.
- Implemented cross-asset context runs/results, deterministic correlation and lead/lag calculation, analysis-run and signal APIs, settings, docs, and migration.
- Integrated cross-asset context, walk-forward validation, candle gap recovery, explanation comparison, and capability registry behind one route/model/settings/documentation surface with a final Alembic merge migration.
- Implemented rolling market state memory snapshots with freshness/data-quality labels, bounded context and warning JSON, idempotent snapshot upsert APIs, workspace refresh, settings, docs, and migration.
- Implemented signal_digest_runs and signal_digest_items persistence, deterministic digest builder, daily/session/custom APIs, safe digest wording, docs, settings, migration, and focused unit tests for read-only market-intelligence summaries.
- Implemented trading journal feedback with `journal_entries`, `journal_entry_reviews`, and `journal_entry_attachments`, deterministic reflection templates, journal APIs, capability metadata, docs, and focused reflection tests.
- Implemented Signal Triage Board in `apps/web` with six deterministic review columns: High Quality Context, Needs Confirmation, Conflicted, Avoid / No Directional Signal, Stale / Data Issue, and Review Required. Classification is composed in the frontend from existing read-only backend artifacts and uses safe market-intelligence language only.
- Implemented visual setup chart panels in `apps/web` with reusable SVG candlestick components, chart scale/overlay utilities, setup detail API composition, signal detail integration, and documentation.
- Implemented demo mode product smoke flow with guarded backend APIs, CLI entrypoint, deterministic synthetic candle import, analysis/signal/context/priority/outcome/scan/brief/journal/readiness artifact creation, web `/demo` page, and docs.
- Implemented workspace overview and workspace quick-action APIs plus command-center overview integration. The daily cockpit now prefers one backend-composed read-only workspace payload, exposes explicit backend-safe deterministic actions, and keeps frontend fallback composition for local/dev or partially available modules.
- Implemented the `/data/onboarding` web workflow for operator source selection, symbol/timeframe selection, final-candle freshness checks, data quality runs, market memory/live/polling status review, candle gap recovery planning, and prepare-only provider polling metadata. The workflow uses existing backend endpoints and does not execute provider fetches, broker actions, alerts, or financial advice.
- Redesigned `/scanner` and `/data/onboarding` as guided Tailwind-native workflows with scanner health metrics, preset and run-now flows, watchlist/config management, provider health matrix, credential status, gap recovery planning, and safe non-advisory copy.
- Implemented deterministic signal priority scoring with `signal_priority_scores`, review priority labels/buckets, component/penalty/booster JSON, signal/workspace APIs, docs, focused scorer tests, and triage-board priority sorting fallback.
- Implemented personal strategy preference profiles with persistence, APIs, matcher reasons/warnings, docs, and `/preferences/strategy` web management UI for safe review personalization.
- Integrated provider health into `/data/onboarding` with source/provider status, symbol/timeframe freshness, missing candle counts, recent polling failures, prepare-only gap recovery, provider polling request metadata, and deterministic-analysis readiness.

## Important Decisions

- The workspace RBAC layer uses a static role-to-permission registry for now instead of a database table. Roles are still stored on existing `users.role`; dynamic permission persistence should wait until there is a real identity provider and role-management surface. Permission dependencies must not force OAuth/JWT, must preserve `AUTH_ENABLED=false` local/test behavior, and must not expose secrets in audit logs.

- Intelligence catalog rows are workspace-scoped metadata pointers to source artifacts. They store bounded titles, summaries, labels, tags, searchable text, and metadata only; source artifacts remain authoritative and are not mutated by indexing.

- Capability registry rows are global backend metadata records. They describe module existence, contracts, routes, artifacts, dependencies, credentials, execution type, and safety boundaries only; they do not execute modules, mutate intelligence artifacts, start workers, call providers, send alerts, run broker workflows, or provide financial advice.

- Synthetic candle fixtures are generated inputs for development/testing only. They may be exported as candle dictionaries, CSV, or JSON import payloads, but they must not fetch external data, mutate production data, run analysis automatically, create alerts, execute broker workflows, or provide financial advice.

- The state machine registry is additive. It preserves existing status strings and database constraints, does not force existing services to validate transitions yet, and exists for operator inspection plus future service-by-service adoption.

- Intelligence metrics are internal operational counters only. Missing optional metric source tables are recorded as warnings and do not fail collection. They must not become trading performance claims, broker accounting, alerts, external observability, or financial-advice output.

- Rule packs are registry records for deterministic engine versions, strategy profile references, parser/OCR versions, thresholds, module versions, and replay compatibility metadata. They do not change active strategy profiles automatically.
- Reproducibility manifests describe persisted analysis and signal provenance for audit/replay compatibility. They snapshot existing artifacts, do not run replay, do not recalculate artifacts, and do not mutate historical analysis or signal outputs.
- Signal digests are persisted summaries, not source-of-truth artifacts. Source signals, outcomes, quality gates, readiness assessments, action items, news correlations, and market memory remain authoritative.
- Preference profiles are review filters only. Deterministic strategy profiles, signal classification, outcomes, setup context, market memory, digests, and scanner artifacts remain authoritative and are not mutated by preference matching.

- Data quality intelligence persists deterministic candle/source health runs and findings. It reads candles, data sources, and live subscriptions, but does not mutate candle storage, analysis runs, signals, outcomes, alerts, broker execution, or LLM classifications.

- Operator reviews are operator-facing workflow records only. They may point at chart screenshots, signals, analysis runs, reasoning runs, action items, quality findings, calibration recommendations, outcomes, or manual sources, but they must not mutate those sources or become trade approvals, alerts, notifications, broker workflows, copy trading, auto-trading, or financial advice.
- Market session context uses rough UTC windows for forex, classifies crypto as 24/7, and deliberately avoids invented stock/index/commodity exchange hours without an exchange calendar. It is market context only and must not become financial advice, alerts, broker execution, or signal mutation.
- Cross-asset context reads stored final candles only, aligns symbols by timestamp, stores contextual correlation/divergence/lead-lag labels, and must not become causation inference, deterministic signal mutation, directional recommendation, alerting, broker execution, or financial advice.
- Rolling market state memory is a cache over deterministic artifacts. Final candles and persisted analysis, signal, context, quality, and outcome artifacts remain the source of truth; market memory must not trigger recomputation, LLM classification, outcome evaluation, signal mutation, alerts, broker workflows, or financial advice.
- Setup context is structured market-intelligence context only. Invalidation context is not a risk-management instruction, observation zones are not directional action points, target context is not target guidance, and next observations must remain backend-safe review steps.
- Trading journal feedback is a user/operator learning layer only. It may compare a user decision note with stored deterministic outcomes, but it must not mutate signal classification, mutate outcomes, calculate account returns, import broker records, create broker workflows, trigger alerts, or provide financial advice.
- Setup detail journal UI may create a simple saved journal note linked to the signal, analysis run, and setup context when workspace context is known. It must not collect account metrics, order fields, margin fields, or broker data.
- The integrated context/diagnostics modules are additive. They may persist contextual records and readiness/report evidence for future consumers, but they must not mutate final signals, auto-trigger provider polling, call LLMs for classification, create alerts, execute broker workflows, claim causation, or provide financial advice.

- `docs/project-state.md` is committed durable memory and should describe long-lived project facts.
- `docs/_local/current-session.md` is local scratch memory and should not be committed.
- The initial product direction is backend-only: FastAPI controls workflow, Neon stores truth, deterministic engines calculate/classify, and AI only explains.
- The candle table is the planned source-of-truth model for both imported historical data and live-originated data.
- `candles` enforces final/partial candle state through `is_final`; analysis must default to final candles only.
- `candles` enforces one row per workspace, symbol, source, timeframe, and timestamp.
- Repository coding standards are durable: no code comments, strong typing, validation everywhere, modular files, explicit assumptions, and short commit messages.
- Phase 1 intentionally keeps `DATABASE_URL` optional at app startup so local health can run without secrets; `/health/db` reports unhealthy until a database URL is configured.
- Async SQLAlchemy normalizes `postgresql://` and `postgres://` URLs to `postgresql+asyncpg://` for Neon compatibility, and translates Neon pooler `sslmode`/`channel_binding` query parameters into asyncpg-compatible SSL settings.
- Phase 2 owns the first business schema; Phase 3 should add services/routes without changing the ingestion truth boundary.
- Symbol and data source services are the first business configuration APIs; they do not perform imports, live ingestion, or analysis.
- Candle normalization accepts future CSV, JSON, API polling, live feed, and manual seed origins through one `NormalizedCandleInput` path.
- Existing final candles are not overwritten by later partial candles or conflicting final candles.
- Historical imports must use the shared candle normalization and repository path; they do not bypass candle validation.
- CSV imports require `csv_upload` sources; JSON imports require `json_import` sources.
- Provider polling requires `api_polling` sources and supported adapters. It is market-data ingestion only, with no broker execution, order placement, alerts, UI, auto-trading, financial advice, or paid provider key requirement at startup.
- Candle gap recovery is planning-only. It reads final candles, records missing final-candle ranges, can create pending provider polling request rows when explicitly requested, and must not call providers, mutate candles directly, send alerts, execute brokers, auto-trade, or provide financial advice.
- Live subscriptions require `websocket_live` data sources and supported provider adapters.
- Live provider messages are persisted as `live_feed_events` before candle processing, and provider workers should call the same live ingestion service boundary.
- The current Binance adapter normalizes kline payloads only; persistent websocket lifecycle remains a later worker slice.
- Candle read APIs default to final candles; partial candles are returned only when `is_final=false` or inspected through quality reporting.
- Future analysis code should use `CandleService` read helpers instead of querying candle models directly.
- Analysis run `completed` currently means lifecycle preflight, deterministic feature snapshot, deterministic indicator snapshot, deterministic pattern candidates, deterministic signal classification, and deterministic explanation generation completed.
- Analysis preflight writes audit logs and marks runs `insufficient_data` when candle windows lack required final candles.
- Feature snapshots serialize Decimal market values as strings in JSONB to preserve precision.
- Indicator snapshots serialize Decimal market values as strings in JSONB and use `isReady` flags instead of guessing when warmup/baseline data is thin.
- Pattern candidates serialize Decimal market values as strings in JSONB and mark a selected candidate only when the strongest score clears the deterministic selection threshold.
- Analysis retry replaces prior pattern candidate rows for the same analysis run until a future analysis-attempt model exists.
- Strategy profiles are deterministic market-reading configurations for signal classification; they are not broker strategies, trade execution, auto-trading, or financial advice.
- Optional LLM explanations must remain downstream of deterministic artifacts and must not classify, override signals, invent news, claim causation, or provide trade instructions.
- Optional LLM scenario reasoning must remain manual by default, downstream of deterministic artifacts, and limited to scenario monitoring language plus backend-safe follow-up actions.
- Intelligence reports must remain read-only operator/UI payloads composed from existing persisted artifacts. They must not become a persistence system, classifier, replay runner, diagnostics runner, outcome evaluator, action executor, alert system, broker workflow, or LLM generation path.
- Audit timelines must remain read-only traceability payloads composed from existing persisted artifacts. They must not mutate source artifacts, run analysis, run replay, evaluate outcomes, run scenario reasoning, execute action items, send alerts, perform broker workflows, or provide financial advice.
- AI intelligence analyst outputs must remain advisory and citation-backed. They may identify inconsistencies, uncertainty, missing data, diagnostic context, risk context, and safe investigation steps, but they must not become deterministic truth, signal classification, strategy auto-tuning, action execution, alerts, broker execution, or financial advice.
- Intelligence quality gates and shadow classification are diagnostic-only validation layers. They may persist findings and review recommendations, but they must not mutate signals, mark pattern candidates selected, change strategy profiles, run replay, evaluate outcomes, execute action items, call LLM providers, create alerts, or perform broker/order/position work.
- Notifications are operator-facing backend messages only. Current dispatch supports in-app persistence; email and webhook are modeled as future channels but fail closed as not configured until explicit provider integrations exist.
- Workspace data retention is an operational hygiene layer only. It defaults to dry-run, preserves itemized audit records, prefers payload redaction over deletion, has no automatic worker, and skips unsupported destructive actions.
- Reasoning action plans may persist and execute only backend-safe follow-up work. Order instructions, position management, leverage requests, copy-trading requests, or trade execution requests are rejected and never persisted as executable items.
- Due reasoning action execution is operational through a separate scheduled worker and the shared `POST /action-items/execute-due` API path. It claims items with database leases, executes only backend-safe deterministic work, records worker runs, skips replay-of-replay by default, and leaves human review pending for a person or future review workflow.
- Outcome evaluation is downstream of persisted signals and final candles only. It evaluates observed historical behavior after classification, does not mutate original signals, does not calculate broker accounting, and does not produce financial advice.
- Historical case retrieval is downstream of persisted deterministic artifacts only. It stores deterministic JSON vectors and bounded search records, does not mutate signals or outcomes, does not require pgvector, and must use similar-case/observed-outcome terminology instead of prediction or advice language.
- Intelligence dataset exports are downstream of persisted artifacts only. They create auditable manifests and redacted records for offline evaluation and QA, not ML training or external upload, and must not include secrets, raw images, raw provider payloads, or raw full candle series by default.
- Profile diagnostics are downstream of persisted signal outcomes only. They use observed behavior, historical follow-through, confidence calibration, evidence quality, and threshold-review terminology; they do not imply certainty and do not use broker-accounting language.
- Pattern detector attribution is diagnostic-only attribution over stored candidates, final signals, risk notes, and outcomes. It uses detector attribution, candidate contribution, selected/rejected/blocked candidate, observed outcome, follow-through, and detector review terminology, and must not auto-tune, mutate candidates or detectors, change signals, call LLM classifiers, alert, execute brokers, or use broker-accounting language.
- Confidence calibration is reliability analysis only. It compares deterministic confidence bins with observed follow-through outcomes, excludes insufficient data from alignment denominators, reports insufficient data separately, and must not become financial advice, signal mutation, classifier override, profile auto-tuning, alerts, broker execution, auto-trading, or broker-accounting reporting.
- Backtest experiments are downstream of existing persisted signals and outcomes only. They group bounded historical outcome rows into cohorts, never auto-evaluate missing outcomes, never mutate signals or strategy profiles, and never use broker-accounting, directional advice, alerts, or broker execution behavior.
- Walk-forward validation is downstream of existing persisted signals and outcomes only. It groups stored outcomes into chronological validation windows, compares sufficient windows by horizon, never auto-evaluates missing outcomes, never mutates signals or strategy profiles, and must use observed follow-through, reversal behavior, confidence alignment, stability, degradation, and sample-size terminology.
- Replay signal outcomes are stored separately for replay signals and must not mutate original signal outcomes.
- Replay runs are stored as normal `analysis_runs` with `analysis_mode='replay'`, `replayed_from_analysis_run_id`, `replay_mode`, `engine_snapshot_json`, and `rule_set_snapshot_json`; `latest_engine_version` uses current registered engines/profiles, and `same_engine_version` supports registered current v1 snapshots or returns `unsupported_engine_version`.
- DB integration tests require explicit `TEST_DATABASE_URL`; unit tests must not fall back to production Neon `DATABASE_URL`.
- Golden integration tests assert deterministic signal outputs and deterministic explanations for completed analysis runs.
- Integration tests migrate and truncate only the explicit `TEST_DATABASE_URL` database and refuse to run when it equals `DATABASE_URL` under production-like `APP_ENV` or `ENV`.
- The smoke CLI defaults to `TEST_DATABASE_URL`, skips writes unless `--include-write-tests` is passed, refuses unsafe production-like `TEST_DATABASE_URL`/`DATABASE_URL` reuse, and refuses write checks under production-like `APP_ENV` or `ENV`.
- `AUTH_ENABLED=false` remains the local/test default; when enabled, mutating routes require the configured API key header while health/readiness routes stay public.
- Rate limiting is disabled by default; local/test can use the in-memory fallback, while staging/production require `REDIS_URL` when rate limiting is enabled and return a stable backend-unavailable error if Redis cannot be reached.
- API readiness requires database connectivity and critical configuration, but does not require the live worker to be running.
- Worker process entrypoints are `python -m app.workers.live_feed_worker`, `python -m app.workers.live_stale_monitor`, `python -m app.workers.reasoning_actions_worker`, `python -m app.workers.notification_worker`, `python -m app.workers.market_scan_worker`, and optional orchestrator `python -m app.workers.supervisor`.
- Chart screenshot OCR uses Google Vision through Application Default Credentials only when `CHART_OCR_ENABLED=true`; manual calibration remains supported and raw uploaded image bytes are not persisted.
- Chart screenshot deterministic analysis can run only from normalized OHLC candles. Non-OHLC chart types are not converted into synthetic candles, and low extraction/OCR confidence requires accepted human review or correction before analysis triggering.
- Data contract validation is additive and centralizes compatibility checks for JSONB artifacts. It does not replace existing module-owned Pydantic schemas, mutate stored artifacts, classify signals, generate financial advice, or execute actions.
- Backfill plans are planning contracts only. They persist bounded plan/item records for missing or stale derived artifacts, default to dry-run behavior, never run automatically, and must not mutate source artifacts or call external providers.
- Advanced feature snapshots use `CandleService` final-candle reads and persist deterministic context only. They are not trading signals, do not classify directional entries, do not update existing signal classification, and do not use LLMs.
- Reliability modules must use safe terminology: observed reaction, possible relationship, historical follow-through rate, continuation rate, calibration alignment, held outbox event, and deterministic context. Avoid broker-accounting, certainty, directional advice, causation claims, and webhook alert delivery language.
- Multi-timeframe aggregation only persists complete derived candles, skips incomplete windows, uses a `derived_aggregation` data source, and preserves existing final candle conflict semantics.
- The scalable intelligence engine integration keeps timeframe aggregation, profile governance, provider polling, scenario ensembles, and backtest experiments as backend-only deterministic or diagnostic layers. They may read each other's persisted artifacts through explicit services, but they must not auto-promote profile drafts, mutate final signals, run broker workflows, send alerts, train models, or provide financial advice.
- Audit timeline defaults are settings-backed and remain read-only; timeline routes may include persisted scheduled scan provenance, chart screenshot provenance, quality findings, and shadow classifications, but they must not run or mutate those systems.
- Decision readiness, market regime context, historical case retrieval, and operator reviews are diagnostic context modules. They may read persisted artifacts and store their own records, but they must not classify signals, override deterministic outputs, auto-create downstream work except through explicit APIs, execute action items, or mutate existing analysis artifacts.

## Recent Durable Update

- Market regime context is implemented as a deterministic backend-only layer under `apps/api/app/modules/market_regimes/`.
- `market_regime_contexts` stores trend, volatility, range, data quality, warnings, inputs, confidence, and summary metadata per `analysis_run_id + regime_version`.
- Market regime generation is manual through analysis-run and signal endpoints. It reads persisted analysis, feature, indicator, signal, and pattern artifacts without mutating signals, strategy profiles, outcomes, notifications, chart screenshot modules, or scheduled scan behavior.
- The layer is contextual reporting metadata only and must not become financial advice, signal override, execution, copy trading, alerting, or auto-trading behavior.

## Latest Durable Update

- Integrated the daily dashboard, signal digest, setup context, notification delivery engine, and trading journal surfaces into one coherent backend/frontend product pass.
- Alembic revision metadata now has unique revision IDs for merged branch migrations and one current head: `202605031600_dashboard_digest_notifications_journal`.
- `signal_digest_items.setup_context_id` and `journal_entries.setup_context_id` now link to `setup_contexts.id` when provided.
- The dashboard reads setup context and signal digests defensively; missing optional endpoints render empty states instead of blocking the cockpit.
- Notification delivery remains opt-in, safety-filtered, deduped, quiet-hours aware, and never auto-sent by digest/setup-context generation.
- Journal reviews remain deterministic outcome comparisons and do not calculate account returns or mutate source artifacts.

## Previous Durable Update

- Market data provider polling is implemented under `apps/api/app/modules/provider_polling/` with `provider_polling_requests` and `provider_polling_errors` persistence.
- Supported v1 adapters are `mock_polling`, `binance_public_rest` public klines, and a safe `generic_ohlc_http` stub for future provider mappings.
- Provider polling normalizes adapter candles into `NormalizedCandleInput` with `api_polling` origin and stores through existing candle validation/repository behavior, so conflicting final candles are not overwritten.
- Provider polling APIs are documented in `apps/api/docs/provider-polling.md` and exposed under `/provider-polling`.
- Decision readiness assessments are implemented under `apps/api/app/modules/decision_readiness/` with persistence in `decision_readiness_assessments`.
- Decision readiness reads already persisted signal, analysis, evidence, confidence, explanation, LLM safety/grounding, news, outcome, reasoning, action-plan, profile-diagnostic, audit, and chart screenshot artifacts.
- Decision readiness is backend intelligence readiness for operator consumption only. It is not execution readiness, directional entry readiness, broker workflow, alerting, LLM classification, replay, outcome evaluation, or financial advice.
- Decision readiness APIs are documented in `apps/api/docs/decision-readiness.md` and exposed under `/decision-readiness`.
- Operator playbook policies are implemented under `apps/api/app/modules/operator_playbooks/` with `operator_playbooks` and `operator_playbook_evaluations` persistence.
- Operator playbooks map persisted backend states to safe workflow recommendations only. They do not execute action items, create alerts, send notifications, mutate strategy profiles, call LLMs, perform broker work, or provide financial advice.
- Default operator playbooks cover inconsistent quality, missing evidence, blocked readiness, low follow-through, low-confidence chart extraction, blocked LLM output, and ready-signal no-action states.
- Operator playbook APIs are documented in `apps/api/docs/operator-playbooks.md` and exposed under `/operator-playbooks`.
- Scenario ensemble consensus diagnostics are implemented under `apps/api/app/modules/scenario_ensembles/` with `scenario_ensemble_runs`, `scenario_ensemble_items`, and `scenario_consensus_results` persistence.
- Scenario ensembles run multiple grounded scenario reasoning provider/model requests over the same signal input, store linked reasoning run IDs, exclude unsafe or ungrounded outputs from consensus, and persist scenario-level agreement/disagreement diagnostics.
- Scenario ensembles do not classify signals, override deterministic outputs, create final signals, execute actions, send alerts, call brokers, mutate existing reasoning runs, or provide financial advice.
- Scenario ensemble APIs are documented in `apps/api/docs/scenario-ensembles.md`.

- Intelligence artifact graph records traceability and invalidation state only. It can mark downstream artifacts stale and record invalidation paths, but it does not delete artifacts, recompute artifacts, run tasks, mutate signal classifications, send notifications, execute broker workflows, or produce financial advice.

## Deferred / Not Yet Implemented

- Full external live provider websocket integrations beyond the current runtime/provider foundation.
- Automatic data retention cleanup worker.
- Historical engine code execution beyond registered current-v1 replay, news, and scanner modules.
- External API integrations beyond current live provider adapters.
- Chart screenshot support is hardened for candlestick/OHLC bar images; broader non-OHLC chart families remain unsupported for analysis by design.

## Risks / Watchouts

- The repository name implies trading/financial functionality, but no code currently defines scope, data sources, or risk controls.
- Financial data integrations may require API keys; keep all secrets out of committed and local memory docs.
- Future trading-related features should avoid implying financial advice unless the product explicitly defines compliant behavior.
- Phase 1 set initial backend conventions; later phases should preserve the small-file modular structure under `apps/api/app/`.
- Do not start with `candles -> GPT -> answer`; the durable plan requires deterministic intelligence first and AI explanations second.
- Do not delay the signal/evidence/confidence/risk layer behind optional AI language, news, UI, scanner, or deployment polish.

## Event Study Reaction Analysis

- Deterministic event-study reaction analysis is implemented on top of persisted news/economic events and final candle data.
- Event studies store pre-event movement, post-event movement, volatility reaction, direction labels, reaction labels, data-quality labels, and summary metadata.
- Event studies must not claim causation, mutate signals, classify signals, send alerts, call LLMs, execute broker actions, or provide financial advice.
- Event-study APIs are `POST /event-studies/run`, `GET /event-studies/runs/{run_id}`, `GET /event-studies/runs/{run_id}/results`, and `GET /news-events/{news_event_id}/event-studies`.

## Latest Local Update

- Equity research mode is implemented as an additive deterministic stock research workflow under
  `/equity-research`.
- New artifacts are `equity_universes`, `equity_universe_members`, `equity_swing_scan_runs`,
  `equity_swing_candidates`, and `equity_catalyst_contexts`.
- The module supports manual stock universes, swing scan profiles, ranked setup candidates,
  component scoring, manual catalyst context, and a web page at `/equity-research`.
- Equity data provider foundations are implemented under `/equity-data` and
  `apps/api/app/modules/equity_data/` for deterministic mock import, CSV/JSON row import, stock
  symbol creation, universe attachment, metadata snapshots, fundamentals snapshots, earnings
  events, provider request audit records, import errors, credential-reference-aware external provider
  requests, earnings-to-catalyst conversion, and `/equity-research` enrichment panels.
- Equity data background operations are implemented with `equity_data_operations`, the
  `equity_data.operation` job queue type on the `equity_data` queue, operation progress/counters
  APIs, CSV file-upload parsing with sync/queued/auto modes, safe credential-reference readiness,
  idempotent JSON operation submissions, cooperative operator cancellation, and `/equity-research`
  panels for file import, queued enrichment, operation history, backend operation summary, operation
  review queue, linked job/provider request context, selected operation detail, operation
  audit bundle, recovery plan, retry readiness, retry lineage, operation diagnostics timeline,
  row-level import error review, and safe stop/retry controls for pending, running, warning, failed,
  or cancelled operations. Retry readiness preflights replayable payload availability, provider
  readiness, and queued/sync mode feasibility without creating work. Recovery plans compose safe
  next-step guidance from diagnostics, retry readiness, row errors, and review context without
  executing actions. The audit bundle composes detail, diagnostics, lineage, retry readiness,
  recovery plan, row errors, and optional review context into a read-only operator package. Retry
  creates a new operation only from replayable persisted payloads and rejects compacted row
  summaries. Raw CSV file bytes and raw provider secrets are not persisted.
  Environment-backed secret references are now opt-in through
  `EQUITY_DATA_ALLOW_EXTERNAL_REQUESTS=true` and
  `EQUITY_DATA_ENV_SECRET_RESOLUTION_ENABLED=true`; Polygon read-only ticker/reference,
  ratios/fundamentals, and earnings fetches plus Alpaca read-only asset metadata fetches are
  implemented. Provider HTTP calls now use bounded retry/backoff for transient `429`/`5xx` failures,
  and Polygon universe imports use cursor pagination bounded by `EQUITY_DATA_PROVIDER_MAX_PAGES`
  without following arbitrary provider URLs. Managed secret-manager value retrieval remains deferred.
- Scope remains market intelligence only: no broker execution, auto-trading, copy trading,
  direct action instructions, signal-classification overrides, or financial advice.

- Implemented safe webhook outbox records for future integrations with `webhook_subscriptions`, `webhook_outbox_events`, and `webhook_delivery_attempts`.
- Webhook outbox is separate from notifications, does not deliver alerts or HTTP requests, and stores sanitized payloads only.
- Payload redaction excludes secrets, signing secret plaintext, raw images, full candle series, unsafe blocked LLM output, and direct trading-instruction language.

## Latest Durable Update

- Implemented engine execution registry as shared backend intelligence operation tracking with `engine_execution_records`, `engine_execution_events`, service/repository/routes, adapter helpers, idempotency, attempts, produced artifacts, error fields, and worker-ready lock fields.
- Engine execution records do not run tasks automatically and must not become broker, order, position, auto-trading, alerting, or financial-advice workflows.

## Standard Verification

- `git status --short`
- `cd apps/api && python3 -m venv .venv`
- `cd apps/api && .venv/bin/python -m pip install -e ".[dev]"`
- `cd apps/api && .venv/bin/ruff check .`
- `cd apps/api && .venv/bin/mypy app`
- `cd apps/api && .venv/bin/pytest`
- `cd apps/api && TEST_DATABASE_URL=postgresql://user:password@localhost:5432/trading_test .venv/bin/pytest -m integration`
- `cd apps/api && TEST_DATABASE_URL=postgresql://user:password@localhost:5432/trading_test .venv/bin/python -m app.cli smoke`
- `cd apps/api && .venv/bin/alembic history`
- `cd apps/api && .venv/bin/uvicorn app.main:app --reload`

## Latest Durable Update

- Implemented strategy profile simulation sandbox endpoints and persistence for diagnostic what-if review.
- The sandbox compares hypothetical strategy profile config overrides against persisted historical signals, pattern candidates, feature/indicator snapshots, and observed outcomes.
- Simulation artifacts are stored separately in `strategy_profile_simulation_runs` and `strategy_profile_simulation_results`.
- Profile simulations do not mutate `strategy_profiles`, final `signals`, selected pattern candidates, diagnostics, classifier behavior, action plans, notifications, broker execution, auto-trading, copy trading, or financial-advice outputs.
- Documentation lives in `apps/api/docs/profile-simulations.md`.
- Integrated advanced intelligence operations modules for data quality runs/findings, intelligence dataset JSONL exports, market session contexts, and operator playbook evaluations.
- New operation tables are `data_quality_runs`, `data_quality_findings`, `intelligence_dataset_exports`, `intelligence_dataset_export_items`, `market_session_contexts`, `operator_playbooks`, and `operator_playbook_evaluations`.
- These modules are backend-only diagnostic/read-only/operator-review layers and do not execute broker actions, auto-apply recommendations, mutate final signals, send alerts, export secrets/raw images/full candle series by default, or provide financial advice.
# Current Session Addition

- Strategy profile governance is implemented as a manual operator workflow for drafts, deterministic validation, review, approval, explicit promotion, and audit history. Draft approval does not activate a profile, promotion is explicit, older active versions remain active unless `deactivatePrevious=true` is requested, and past signals keep their original strategy profile snapshots.
## Safety Policy Engine

Added a backend-only unified Safety Policy Engine module at `apps/api/app/modules/safety_policies/`.

Durable decisions:

- Default policy set is `core_market_intelligence` version `v1`.
- Policy sets and evaluations are persisted in `safety_policy_sets` and `safety_policy_evaluations`.
- The engine centralizes blocked trading actions, unsafe language, causation review flags, invented evidence review flags, prohibited claims, provider payload exposure checks, secret redaction, and public response sanitization.
- This phase is additive and does not broadly refactor existing deterministic explanations, LLM explanations, reasoning, scenario ensembles, action plans, reports, datasets, webhook outbox, operator playbooks, or decision readiness.
- Future adoption should call `SafetyPolicyService` from low-risk public output and payload paths first, then move toward existing safety checks after parity coverage exists.
## Context Pack Update

- Unified analysis context packs are implemented as a canonical read-only composition layer over persisted signal, analysis run, reasoning run, outcome, chart screenshot, replay, evidence, explanation, audit, quality, decision readiness, report, and optional market-context artifacts.
- Context packs produce bounded, redacted, typed source-of-truth artifact snapshots for downstream backend modules and do not mutate signals, trigger LLM calls, run replay, evaluate outcomes, execute actions, call external providers, send alerts, or provide financial advice.
- Context pack APIs are `GET /context-packs/signals/{signal_id}`, `GET /context-packs/analysis-runs/{analysis_run_id}`, `GET /context-packs/reasoning-runs/{reasoning_run_id}`, `GET /context-packs/outcomes/{outcome_id}`, and `GET /context-packs/chart-screenshot-runs/{run_id}`.

## Outcome Journal Review Loop UI

- Added `/review/outcomes` as a frontend composition layer over recent analysis runs, signal outcomes, journal entries, signal digests, profile diagnostics, confidence calibration, cohort drift, and pattern attribution endpoints.
- Added `/journal` and `/journal/[entryId]` for reflection note creation, editing, archival, and backend-supported review against observed outcomes.
- The workflow is for review and learning only. It excludes broker execution, auto-trading, broker imports, account-result fields, order fields, margin fields, sizing fields, and financial advice.
- No backend changes were required; missing optional endpoints render unavailable, hidden, or empty states.

## Frontend Design System Polish

- Added a shared web UI layer under `apps/web/src/components/ui`, status badge wrappers under `apps/web/src/components/status`, and safe UI helpers under `apps/web/src/lib/ui`.
- Daily cockpit navigation is centralized in `apps/web/src/lib/ui/navigation.ts` and rendered through the app shell with active route highlighting.
- The command center, brief, dashboard, data onboarding, scanner, triage, signal detail, symbol detail, quality, notifications, journal, outcome review, and strategy preferences now share page/header/state/badge conventions without adding backend execution logic.
- The frontend remains a read-only market-intelligence cockpit: no broker execution, auto-trading, external trading alerts, account-result language, or financial-advice output.

## Production Docker CI Dev Setup

- Production API Docker image is multi-stage, installs runtime dependencies only, runs as a non-root user, exposes `8000`, includes Alembic migrations, and uses `/health/live` for liveness.
- Production web Docker image uses npm with `apps/web/package-lock.json`, builds Next.js standalone output, runs as the non-root `node` user, and treats `NEXT_PUBLIC_*` values as public configuration only.
- Local reproducible setup is rooted in `docker-compose.yml`, `docker-compose.dev.yml`, `Makefile`, and `scripts/` wrappers for API/web dev, checks, migrations, seed, and workers.
- CI is centralized in `.github/workflows/ci.yml` with backend lint/type/test/Alembic checks, frontend lint/type/build, and Docker image builds. Integration tests remain gated by explicit `TEST_DATABASE_URL`.

## Daily Workflow E2E Smoke Harness

- The web app now has a Playwright E2E smoke foundation under `apps/web/tests/e2e` with a local deterministic mock API server.
- The harness covers first-run onboarding, workspace/default context, command-center readiness, overview sections, backend-safe quick actions, core daily navigation, optional endpoint fallbacks, and visible safe-copy checks.
- The smoke suite does not require `DATABASE_URL`, a running API process, external providers, LLM credentials, notification delivery, broker execution, hidden scans, or financial-advice behavior.
