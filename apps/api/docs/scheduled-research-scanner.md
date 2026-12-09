# Scheduled historical research and notification center

## Implementation status

Source implementation only, December 8–9, 2026. Runtime verification is pending. Phase 7 remains
**NOT READY**. The preceding Native Indicator Studio work and all other uncommitted changes are
preserved. No tests, lint, type checks, builds, migrations, benchmarks, live provider requests,
notification delivery, deployment, commits or pushes were executed. Source formatting does not
verify behavior.

The new functionality is disabled by default. It discovers descriptive observations in stored
public **spot** data. It provides no live futures rankings, actionable trade suitability scores,
entries, exits, stops, leverage, account access, allocation or order routing. Existing separately
implemented scanners are preserved; their presence does not establish this workflow is operational.

## Existing implementation inventory and reuse

| Existing component | Reuse and distinction |
| --- | --- |
| Go market-data worker, polling infrastructure, canonical candles | Existing authorized ingestion remains responsible for data. Discovery queries local storage; it neither fetches a universe from Binance nor requests new candles. |
| `market_scans` | Existing watchlists and exact source/symbol selections are reused. Existing interval-based scheduled signal scans lack this private historical cutoff, calendar schedule and native evidence contract; those execution paths are not repurposed into research delivery. |
| `futures_scanner` | Existing independent futures implementation is unchanged. Its migration and name do not provide scheduled historical research. Futures datasets and `.P` symbols are excluded here. |
| `job_queue` | Existing database-backed queue, dispatcher, events, retries, claims, leases, worker entrypoint and heartbeat are extended. The current Redis adapter also delegates claims to the database backend. No additional job framework or scheduler service is added. |
| Indicator Studio and Phase 2 | Canonical Python registry, Complete Intelligence template, shared numerical dependencies, bounded cache, finalized native frames, confirmation-aware structure/zones and deterministic explanations are reused. No second indicator or pattern engine is introduced. |
| Notifications | Existing `NotificationMessage`, channel records and provider-neutral adapter interface are reused. Legacy generic message access excludes new private research messages; owner-scoped endpoints expose them. The existing workspace event inbox remains available. |
| Existing email infrastructure | The generic notification email adapter is a non-sending stub. An opt-in research adapter reuses the existing Resend endpoint, server credentials and HTTP dependency. SMTP, Discord, Telegram and webhooks are not enabled for research delivery. |
| Copilot, experiments and Paper Lab | Existing read-only tool registry, snapshot loader, experiment compatibility checks, immutable snapshots, native chart and manual replay workflows are reused. No routine multi-agent run or automatic simulation is introduced. |

## Durable scheduling

Each user has one private research schedule per workspace. Defaults are daily **08:00 Asia/Karachi**,
with scheduling and notification delivery independently disabled. Delivery follows persisted research
completion, subject to current opt-in, mute, channel and quiet-hour preferences. An explicit manual
request runs the saved configuration without enabling its daily schedule.

The existing job-queue worker polls due schedules while serving `research_discovery`. Due rows use
`FOR UPDATE SKIP LOCKED`; creating the run, initial queue item and next scheduled timestamp is
transactional. Daily identity includes workspace, user, normalized research configuration, scheduled
local date and timezone. Notification preference or clock-time changes do not themselves change the
research identity for that date. Manual requests require a client UUID, retained across uncertain
request retries. An owner advisory lock and schedule row lock serialize competing manual requests.
Only one unfinished discovery run is admitted per user/workspace.

On restart, one overdue scheduled occurrence is considered, then the next run advances beyond the
current time. Missed days are not expanded into an unlimited backlog. If an owner already has active
research, the occurrence is skipped and `last_error_code` records that admission result. Invalid
stored configuration versions and revoked membership/write permissions disable scheduling. A failed
schedule admission is recorded separately from a job that actually started and later failed.

DST policy is explicit: ambiguous daily times use their first occurrence; nonexistent daily times
normalize forward. Calendar-date idempotency prevents a repeated folded-hour occurrence. IANA rules
come from installed timezone data; timezone updates require owner verification.

## Historical boundaries and datasets

The maximum cutoff is **midnight seven calendar days before the scheduled/manual run date in its
configured timezone**, converted to UTC. For example, a December 8 run in Asia/Karachi has a maximum
cutoff of December 1 00:00 PKT, or November 30 19:00 UTC. An explicitly selected older cutoff is
allowed; a newer or timezone-naive cutoff is rejected. Workers enforce the boundary again.

All native candles must be finalized and closed by this common cutoff. Actual 4h, 1h and 5m datasets
are loaded separately, once per dataset pair. A 4h observation may close earlier than the selected
cutoff: the selected research timestamp and `native_observation_at` are recorded independently.
Comparisons available later than that native candle, but by the selected cutoff, are not represented
as information known at the earlier candle close.

Universes are bounded available public spot datasets, an active existing watchlist with explicit
source IDs, or a selected collection. Source-less watchlist items are not silently resolved to an
arbitrary provider. Paused/removed watchlists produce an unavailable-universe record, not substituted
data. Only credential-free Binance public spot provenance, or explicitly marked public spot imported
datasets, are eligible. An explicit non-spot market or `.P` symbol is refused. Known Binance spot
sources now resolve to the explicit `spot` identity in the shared native dataset service; unspecified
market categories are not used as exchange-market labels for those known sources.

The existing finalized window/continuity/conflict validation checks native coverage, gaps, stale
history, missing volume, warmup and numerical availability. Missing frames remain missing. No
resampling, multiplied indicator periods, alternate sources or recent candles fill unavailable data.
Real stored 1h/4h history may need to be populated separately through existing authorized ingestion.

## Discovery, evidence and digests

`historical_discovery_v1` uses `native_indicators_v1`. Defaults come from the same editable native
Complete Intelligence template, not separate scanner formulas. Discovery categories are:

- Changes between ready historical regime classifications.
- Bollinger/Keltner compression and compression release, distinguished from direction.
- Measured Bollinger bandwidth expansion, default growth multiple 1.25.
- Relative volume at least 1.8 against preceding completed candles.
- Absolute rolling price Z-score at least 2.
- Opposite changes in MACD histogram and RSI.
- Newly confirmed historical pivots, structural breaks and failed structural breaks.
- Differences among available native timeframe regimes.
- Absolute ADX change at least 3.
- Candle range at least 2 configured ATR units.

Thresholds, native windows and lookback are validated and versioned. These are descriptive event
criteria, not calibrated probabilities or investment rankings. Existing confirmation-aware structure
and zone calculations are reused unchanged. Individual moving averages, EMA slope, DMI/ADX, MACD
line/histogram, RSI, TTM momentum/compression, volume, deviations and structure remain inspectable.

Every processed native frame retains its exact dataset fingerprint, quality and selected numerical
readings/parameters/version, including frames with no discoveries. These records are paginated through
the run-datasets API and omitted from ordinary run-list payloads. Findings additionally retain their
selected explanations, supporting indicator references, contradictory evidence, zones and bounded
swings. Historical numerical series and candle tables are not duplicated in these JSON records.

Observation identity includes dataset scope, native completed observation, category, versions,
normalized numerical research settings and input revisions. Presentation and universe ordering do not
create duplicate findings. Owner-scoped uniqueness prevents successive digests repeating unchanged
observations. Revised inputs or meaningful calculation context can create a distinct observation.

The digest persists before notification jobs are created. Category summaries are chronological or
alphabetical, bounded and never padded. Empty discovery is a valid completed result. Skips, missing
indicators, unavailable watchlists, a bounded universe and observation limits make coverage partial.
Failed jobs retain checkpoint evidence but do not claim a complete digest or invent an empty result.

Narratives use actual canonical selected readings and deterministic templates. No LLM is used for
discovery, per-candle prose, or the digest. Only selected endpoints of bounded native windows receive
the existing Studio explanations; thousands of historical dashboard strings are not generated.

## Reliability, ownership and resource protection

`research.discover` checkpoints bounded dataset batches; its successor key includes the persisted
cursor. Dispatcher fencing covers both new job types. Attempts are checked before and after bounded
work; expired final attempts are reconciled rather than left permanently running. Cancellation stops
subsequent checkpoints; the active bounded transaction may finish before cancellation acquires its
lock. Individual data-quality/calculation failures are isolated, while database failures use existing
queue recovery. Worker timeouts cancel and drain the native calculation task cooperatively.

A database advisory admission lock caps running discovery/delivery jobs across scheduler/worker
instances sharing the database. Claims persist a lease covering the configured deadline before
execution. Existing ownership, attempt and active-lease checks remain authoritative. Configuration
must be consistent across worker instances.

Private routes require the selected workspace and authenticated user. Research mutations require
existing analysis/preference permissions; private notes, inbox messages, schedules and runs cannot be
selected through another user's ID. Workers recheck membership and analysis-write eligibility.
Personal research messages cannot be read or forged through legacy generic notification routes.

The canonical cache retains workspace, source/market, symbol, native timeframe, cutoff, data revision,
parameters and calculation version in numerical identities. Appearance is excluded. Frames are loaded
once per target, and shared native dependencies reuse the existing cache. Its existing native cache
TTL/byte/entry settings remain authoritative; no unbounded configuration cache is introduced.

Each run freezes its complete native instance/parameter configuration when enqueued; later template
edits cannot rewrite its historical calculations. Completed run manifests/digests and observation
evidence have database immutability triggers.
Observation notes, saved state and the original snapshot link are separately mutable; an attached
snapshot cannot be replaced. Unsaved runs, their messages and standalone completion notices age out
through bounded cleanup after the retention period. Saved/pinned observations and active jobs prevent
that run's cleanup. Observation saves lock the parent run before the observation, and cleanup rechecks
pins after locking, protecting concurrent saves. Explicitly saved research remains retained through
existing immutable artifact conventions.

## Notification delivery

The private inbox has an exact unread count, pagination, read/read-all, artifact links and delivery
history. The existing notification page links to it with an owner-scoped unread count. Categories are
daily completion, digest availability, experiment completion, assessment completion, dataset coverage
problems and research job failure. Default digest mode combines ordinary completion/coverage notices;
failures remain distinct. Experiment/assessment completion hooks enqueue bounded recipient fanout
through the same queue, without re-executing those workloads.

Channels implement the existing `NotificationAdapter` interface. In-app delivery is first. Email
requires all of: server research/email flags, explicit user opt-in, an active workspace email channel
with `provider=resend` and `research_digest_enabled=true`, a verified active password-account email
matching the user, and the existing configured Resend provider/from address. Recipient addresses come from verified account
records, not imported arbitrary configuration. No additional credentials or dependencies are added.

Delivery has separate durable jobs and stable message/provider idempotency identities. A sending
receipt, original target hash, first attempt time and bounded attempt history persist before the
provider boundary. Lease checks fence the result. Quiet hours defer delivery without recalculating
research; mute/disable/channel/ownership changes are checked again. Actual provider attempts are
bounded across retries and quiet-hour generations. A failed or ambiguous email is not retried beyond
the bounded retry window; provider history must be reviewed before another send. Provider-level
exactly-once delivery is not claimed. SMTP and other existing external channels remain unsupported
for this workflow.

## Frontend, Copilot and virtual research

`/terminal/research-scanner` uses the existing authenticated application shell and workspace switch.
It provides schedule/universe/preferences, latest/history runs, cutoff/coverage/progress/duration,
paginated native measurements, symbol/frame/category/date/historical-availability/quality/saved
filters, selected evidence, notes and the notification inbox. There are no predictive score columns.

Observation detail reuses the native Lightweight Charts component and definitions with the Complete
Intelligence configuration. The chart API verifies original dataset identities and quality/conflict
manifests before rendering; the client rejects wrong owner scope, revision, calculation identity or future timestamps. Obsolete
requests are aborted or discarded. Chart light/dark appearance shares existing terminal tokens.
Opening the full terminal preserves source, native timeframe and cutoff through `researchDiscovery`.
An explicit symbol/source/timeframe/cutoff change leaves the original discovery binding; panning and
equivalent timestamp representations preserve it.

Saving for Copilot/experiments explicitly creates or reuses the existing immutable native research
snapshot and verifies original inputs. The two new internal read-only tools retrieve stored scanner
observations and digests, including valid empty digests for an examined dataset. They respect current
user/workspace/dataset/cutoff, limit bytes/rows and omit private notes. Exact `scanner:` references
resolve through the same registry. External gateways deny these tools/references. Existing native
tools explain readings/regimes/zones; existing experiment compatibility checks remain authoritative.
No new assessment, experiment or paid question runs merely because a finding is opened.

The Paper Lab action opens the existing manual workspace and prefills historical source/window
settings, using 5m where that native frame is configured. It creates no portfolio, decision or order.
Pinned replay datasets and its own historical clock still govern all indicators/evidence. A research
snapshot later than a selected replay clock remains ineligible. Narrow native-only datasets or
unaligned manual cutoffs may require an explicit compatible replay-window selection.

## API and database changes

All paths are under `/workspaces/{workspace_id}/research-scanner` and return typed snake-case
contracts with bounded lists. Private responses use `Cache-Control: no-store`.

| Operation | Paths |
| --- | --- |
| Availability and input selection | `GET /availability`, `/datasets`, `/email-channels` |
| Private settings | `GET/PUT /schedule` with expected revision |
| Durable runs | `POST/GET /runs`, `GET /runs/{id}`, `/runs/{id}/datasets`, `POST /runs/{id}/cancel` |
| Historical observations | `GET /observations`, `/observations/{id}`, `PATCH /observations/{id}` |
| Original chart and immutable snapshot | `POST /observations/{id}/calculate`, `/observations/{id}/snapshot` |
| Existing experiment compatibility | `GET /observations/{id}/experiments` |
| Private notification history | `GET /inbox`, `/inbox/summary`, `POST /inbox/read-all`, `/inbox/{id}/read` |

Unapplied revision **`202612082000_research_discovery`** follows
`202612081600_indicator_studio`, which follows the configured database's previously applied
`202612081200_futures_scanner`. The new revision adds only `historical_research_schedules`,
`historical_discovery_runs` and `historical_discovery_observations`, their ownership/idempotency
indexes and immutability guards. It extends existing queue-type and notification type/source checks.
It does not create another candle store, job queue or notification table. Downgrade removes feature
records/jobs/messages before restoring older checks; it is destructive and unexecuted.

## Configuration and startup

All changes are in `.env.example`/typed settings; ignored environment files are untouched.

| Setting | Default |
| --- | --- |
| `SCHEDULED_RESEARCH_ENABLED` | `false` |
| `RESEARCH_NOTIFICATIONS_ENABLED` | `false` |
| `RESEARCH_EMAIL_DELIVERY_ENABLED` | `false` |
| `SCHEDULED_RESEARCH_MAX_DATASETS` | `40`, maximum `200` |
| `SCHEDULED_RESEARCH_WORKER_CONCURRENCY` | `1`, maximum `4` across this queue |
| `SCHEDULED_RESEARCH_BATCH_SIZE` | `1`, maximum `4` |
| `SCHEDULED_RESEARCH_SCHEDULER_BATCH` | `10`, maximum `50` |
| `SCHEDULED_RESEARCH_HISTORY_LIMIT` | `500`, maximum `1000`; default research lookback is `300` |
| `SCHEDULED_RESEARCH_MAX_OBSERVATIONS` | `500`, maximum `2000` |
| `SCHEDULED_RESEARCH_DIGEST_ITEMS` | `10` per category, maximum `20` |
| `SCHEDULED_RESEARCH_RETRY_LIMIT` | `3`, maximum `5` |
| `SCHEDULED_RESEARCH_DELIVERY_DEFERRALS` | `7`, maximum `30` |
| `SCHEDULED_RESEARCH_RETENTION_DAYS` | `90`, maximum `365` |
| `SCHEDULED_RESEARCH_REQUESTS_PER_MINUTE` | `4` |
| `SCHEDULED_RESEARCH_JOB_DEADLINE_SECONDS` | `120` |
| `SCHEDULED_RESEARCH_DELIVERY_RETRY_WINDOW_SECONDS` | `3600` |

Native Studio must also be enabled after verification. Native cache/work/history/instance/pane/overlay
limits are reused and enforced. Larger experiments remain explicit existing jobs. Docker adds an
optional `research-discovery` profile, without enabling the feature flags. The existing worker command
is `python -m app.workers.job_queue_worker --queue research_discovery --concurrency 1`; an authorized
deployment must keep it running independently of the web/API browser session.

## Files and deferred verification

New backend modules are in `app/modules/research_scanner/`: typed contracts/models, clock, universe,
canonical calculation adapter, discovery, service, checkpoint jobs, digest, provider adapters,
delivery, artifact completion, Copilot, retention and routes. Existing config/main/DB model exports,
queue models/service/dispatcher/worker, notifications models/repository/service, native dataset/service
contracts, research tool/schema/gateway/prompts and experiment/assessment completion hooks are updated.

Frontend additions are `app/terminal/research-scanner`, `src/lib/research-scanner` and
`src/components/research-scanner`. Existing terminal native context/bootstrap, historical experiment
selection, Paper Lab setup, Copilot evidence navigation, notification page, typed evidence models,
watchlist API cancellation and shared chart appearance are updated. `docker-compose.yml`, existing
research/development/deployment docs and both project memory files reference this implementation.

Added deterministic tests: `app/tests/unit/test_research_scanner.py`,
`app/tests/test_research_scanner_integration.py`, `tests/e2e/research-scanner.spec.ts` and its synthetic
fixture. They cover calendar/DST/quiet hours, seven-day/native boundaries, validation/public spot
scope, classification/evidence/deduplication, mocked email idempotency, queue checkpoint/restart and
partial coverage, failure recovery, private inbox ownership and generic-route exclusion, delivery
retries without repeated research, historical chart response fences, filters/preferences/inbox and
disabled-feature behavior. Existing disposable migration expectations include the new head/tables.
These are source additions, not passing test results.

Commands below are **deferred**, not authorization to execute. Use Python 3.12 and Node 22. Follow
the local disposable database guards in `docs/deployment.md`; never use the configured Neon database
for integration tests. The integration fixture itself applies migrations and requires authorization.

```sh
cd apps/api
.venv/bin/pytest app/tests/unit/test_research_scanner.py app/tests/unit/test_indicator_studio.py app/tests/unit/test_native_research_boundaries.py app/tests/unit/test_phase7_worker_fencing.py
.venv/bin/pytest -m integration app/tests/test_research_scanner_integration.py app/tests/test_indicator_studio_integration.py app/tests/test_disposable_db_validation_integration.py
.venv/bin/ruff check app/modules/research_scanner app/modules/job_queue app/modules/notifications app/modules/indicator_studio app/modules/research_copilot
.venv/bin/mypy app/modules/research_scanner app/modules/job_queue app/modules/notifications app/modules/indicator_studio app/modules/research_copilot
```

```sh
cd apps/web
npm run typecheck
npm run lint
npm run test:e2e -- tests/e2e/research-scanner.spec.ts tests/e2e/native-indicator-contracts.spec.ts tests/e2e/native-pane-lifecycle.spec.ts tests/e2e/native-indicator-studio.spec.ts
npm run build
```

On a separately created, authorized local disposable test database only:

```sh
cd apps/api
export APP_ENV=test
export QUANTRIFT_RESEARCH_TEST_URL=postgresql://local_user:local_password@127.0.0.1:55479/quantrift_research_test
export DATABASE_URL="$QUANTRIFT_RESEARCH_TEST_URL"
export DIRECT_URL="$QUANTRIFT_RESEARCH_TEST_URL"
export TEST_DATABASE_URL="$QUANTRIFT_RESEARCH_TEST_URL"
.venv/bin/alembic heads
.venv/bin/alembic history
.venv/bin/alembic upgrade head
.venv/bin/alembic downgrade 202612081600_indicator_studio
.venv/bin/alembic upgrade head
```

After separate runtime authorization and migrated staging, verify: both daily and manual workflows;
concurrent schedulers/workers; process termination at each checkpoint/provider boundary; empty and
partial coverage; revised inputs; muted/disabled/quiet-hour changes; verified/unverified email scope;
delivery deduplication/history; exact historical navigation and read-only citations; saved observation
restoration; explicit experiment compatibility; and Paper Lab clock rejection. Email acceptance needs
separate permission to send to an approved test recipient.

## Outstanding release blockers and limitations

Phase 7, Native Studio, both unapplied migrations, static checks, the new regressions, provider
behavior, process-restart acceptance and browser flows remain unverified. Pine export parity remains
absent from the preceding native implementation. No performance benchmark has run and no latency,
throughput, memory, cache-hit or delivery guarantee is claimed. Added counters describe what can be
measured, not measured results.

The scanner samples each configured frame's latest eligible completed observation at the scheduled
cutoff. It does not exhaustively search every candle in the preceding day or launch an expensive
historical experiment. Data availability depends on existing stored native spot history. Catch-up is
bounded to one overdue occurrence. Explicitly saved/pinned research outlives automatic retention.
Private digests require an explicitly selected historical snapshot for Copilot context; live/global
opportunity discovery is outside that tool contract. External delivery is limited to the approved
Resend path, with bounded retry ambiguity and no exactly-once claim. None of these source changes
establish production readiness.
