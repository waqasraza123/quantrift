# Backtest Experiments

Backtest experiments summarize historical behavior across existing persisted signals and signal outcomes. They are cohort analysis jobs, not broker simulations, trade execution systems, or financial-advice workflows.

The runner answers questions such as:

- How a profile or pattern behaved over a bounded historical period.
- How outcomes differed by symbol, timeframe, bias, classification status, confidence label, pattern, strategy profile, and available news correlation context.
- Which cohorts showed more continuation or reversal observations.
- Which cohorts have low or insufficient sample size.
- What observed follow-through characteristics were present in already evaluated outcomes.

## Product Boundary

Backtest experiments only read existing `signals`, `signal_outcomes`, and optional contextual rows such as `signal_news_correlations`. They do not create signal outcomes, evaluate future candles, mutate signals, change strategy profiles, run profile diagnostics, send alerts, place broker orders, or execute trades.

The output avoids broker-accounting and outcome-ratio sales terminology. Metrics are historical behavior observations over persisted outcome labels and movement fields.

## Cohorts

Supported cohort dimensions:

- `strategy_profile_key`
- `pattern_type`
- `symbol_id`
- `timeframe`
- `bias`
- `classification_status`
- `confidence_label`
- `news_correlation_label`

Optional dimensions such as `session_label` and `regime_label` are requestable for future compatibility but are skipped safely when no persisted source module exists.

Each cohort is grouped by the requested dimensions and one horizon. Cohorts persist:

- Sample and evaluated counts.
- Continuation, partial follow-through, no follow-through, reversal, and insufficient-data counts.
- Continuation, reversal, and no-follow-through rates.
- Average confidence score.
- Average favorable, adverse, and net movement fields when present.
- A cohort label: `strong_follow_through`, `mixed_behavior`, `reversal_prone`, `low_sample`, `insufficient_data`, or `neutral`.

## API

Run an experiment:

```http
POST /backtest-experiments/run
```

```json
{
  "workspaceId": "00000000-0000-0000-0000-000000000000",
  "name": "Breakout continuation behavior",
  "description": null,
  "filters": {
    "strategyProfileKey": "breakout_continuation",
    "symbolId": null,
    "timeframe": "1m",
    "startTime": null,
    "endTime": null,
    "limit": 5000
  },
  "cohortDimensions": ["pattern_type", "symbol_id", "timeframe"],
  "horizonsMinutes": [15, 30, 60],
  "minimumSampleSize": 20
}
```

List runs:

```http
GET /backtest-experiments/runs?workspace_id={workspace_id}&limit=100
```

Get one run:

```http
GET /backtest-experiments/runs/{run_id}
```

List run cohorts:

```http
GET /backtest-experiments/runs/{run_id}/cohorts
```

## Bounded Reads

`workspaceId` is required and `filters.limit` bounds the source read. The runner does not perform unbounded scans. If no existing outcomes match the filters, the run completes with warnings and no cohorts.
## Integrated Engine Boundary

Backtest experiments read stored signals, outcomes, and deterministic context. They do not call
provider polling, run analysis, evaluate missing outcomes, mutate strategy profiles, alter final
signals, calculate broker accounting, send alerts, or provide financial advice. Public metrics should
use observed behavior, historical follow-through, continuation rate, reversal rate, and cohort result
terminology.

## Phase 3: snapshot-based historical experiments

Phase 3 composes the existing experiment table, persistent job queue, Phase 2 research engine and
immutable snapshots/outcomes, historical-case comparison helpers, and chronological window contract.
Existing signal-based `/backtest-experiments/run`, run lists, cohort schemas, calibration, profiles,
and signal outcomes retain their behavior. Research experiments have a separate route namespace and
are excluded from legacy signal-run lists. No broker simulation, live selection, LLM statistics,
strategy optimization, or new backtesting application is introduced.

### Dataset and persistence contracts

`ResearchExperimentCreate` records workspace, explicit symbol/source pairs, UTC start/end (end
exclusive), frozen data cutoff, cadence in lower candles, both timeframes, the complete Phase 2
configuration, outcome definition, horizons, pattern selection, cohort dimensions/filters, sample
thresholds, confidence level, session definitions, deviation buckets, revision, and two chronological
partition boundaries. One explicit source per symbol is required. Resolved source provider and symbol
market type come from stored models; unknown venue context is not invented. Existing `crypto` market
type does not independently certify Spot/Futures venue semantics. Research never accesses accounts.

Dataset identity hashes its immutable definition and resolved series metadata. Experiment identity
additionally includes statistical selection/configuration; the display name does not create a new
logical submission. Exact repeated submissions reuse the run. The manifest records research,
feature, statistics, session, experiment, and outcome versions plus the fixed `both_frames_ready_v1`
quality policy. Lower-frame trend/momentum fields use the plain dimension names; `higher_*` fields
expose corresponding higher-frame observations. Complete snapshots remain the original evidence.

Storage extends `backtest_experiment_runs` with nullable research identity/state columns. Two new
**reference** tables associate experiments with snapshots and outcomes:

- `research_experiment_observations`: ordered observation/snapshot references, compact as-of features,
  exact input hash, and quality/exclusion reason.
- `research_experiment_outcome_refs`: each observation/horizon's immutable outcome reference or
  explicit insufficient/excluded status. Actual outcomes stay in `market_research_outcomes`.

No candle-history copies, duplicate signal outcomes, separate case-vector table, or duplicate
experiment-result table are introduced. Completed statistical results live in the existing run's
research state. Workspace-aware composite FKs, unique ordinals/horizons, and indexes support scoped
reads. UPDATE triggers protect membership rows, the original Phase 2 triggers remain intact, and
insertion guards permit membership creation only while its parent experiment is running. Dataset
configuration and terminal research results cannot be updated. Workspace/lifecycle deletion remains
subject to existing FK behavior; referenced snapshots/outcomes are protected from independent deletion.

Migration `202612062000_historical_research` follows `202612061600_market_research`. It extends
experiment statuses and queue job types, adds reference tables/constraints/triggers, and preserves
legacy rows. It has **not been applied**. The migration is required before deploying this backend revision, even
when the feature flag remains off, because the shared experiment model gains columns. Downgrade removes Phase 3 experiment/reference/job records;
use it only on an appropriate disposable target. No production migration was performed.

### Replay and worker operations

Enable both API/worker flags only after authorized schema and acceptance validation:

```dotenv
MARKET_RESEARCH_ENABLED=false
HISTORICAL_RESEARCH_ENABLED=false
HISTORICAL_RESEARCH_MAX_DAYS=366
HISTORICAL_RESEARCH_MAX_SYMBOLS=5
HISTORICAL_RESEARCH_BATCH_SIZE=5
HISTORICAL_RESEARCH_MAX_OBSERVATIONS=5000
HISTORICAL_RESEARCH_MAX_ACTIVE_EXPERIMENTS=2
HISTORICAL_RESEARCH_WORKER_CONCURRENCY=1
HISTORICAL_RESEARCH_MAX_COHORTS=64
HISTORICAL_RESEARCH_CASE_CANDIDATES=300
```

Defaults are conservative. `MAX_ACTIVE_EXPERIMENTS` applies per workspace, including retries;
`WORKER_CONCURRENCY` caps this queue per worker process. Multiple worker processes still share
queue leases and row fencing. Aggregate deployment concurrency also depends on the operator's
worker count. Existing queue polling, lock timeout, attempts, retry/backoff, connection pooling,
worker heartbeats, and shutdown settings continue to apply. No ignored local environment file was
modified. Phase 2 default configuration remains independent: the experiment stores a complete
explicit research configuration rather than silently reading changing defaults during replay.

Use the existing worker entry point (commands are documented, **not executed**):

```sh
cd apps/api
.venv/bin/python -m app.workers.job_queue_worker --queue historical_research --concurrency 1
```

Compose adds an opt-in `historical-research` profile and development worker override. After operator
configuration, the documented local startup is:

```sh
docker compose --profile historical-research up -d api web historical-research-worker
```

Submission is fast and asynchronous. Jobs process at most the frozen batch size/current lower
operator cap, committing snapshots, outcome references, counters, content fingerprint, and the next
checkpoint atomically with queue completion. Each checkpoint has a durable idempotency key. Claimed
job/experiment row locks fence expired or duplicated workers; queue reclaim uses skip-locked rows.
A crash before commit rolls back the batch; after commit the continuation already exists. Exhausted
expired attempts are reconciled into a failed experiment/dead-letter job. Explicit retry creates a
new queue generation from the last committed cursor. Unsupported recorded engine versions fail
instead of silently upgrading calculations.

Cancellation becomes effective at the current bounded transaction boundary. Pending continuation
jobs observe cancellation and stop. Completed/cancelled experiments remain immutable; failed ones
can be retried. Final statistics form a separate bounded checkpoint, and partial records never
appear as completed statistics. If a worker flag is off, that queue does not claim new work.

Replay calls Phase 2 services: only final candles closed by observation time enter either frame;
swings respect confirmation availability; later invalidation cannot rewrite an earlier snapshot.
At 10:35 UTC the hour closing at 11:00 remains unavailable. Snapshot reuse avoids indicator
recalculation. A frame cache exists only for the bounded batch and reuses identical higher-frame
inputs; its identity includes workspace/symbol/source, quality, configuration, and input fingerprint.
No latest market-memory, profile optimization, or future outcome is used to reconstruct features.
This is event-time replay over stored data, not historical network-arrival-time reconstruction.
Later corrected inputs produce Phase 2's explicit changed-input exclusion; a revised study is needed.

### Versioned outcomes

Phase 3 uses `research_outcomes_v2:<definition-hash>` within the existing outcome table. Phase 2's
v1 evaluator/API remains available. Outcome reads expose evaluation version so definitions cannot
be confused. Defaults: directional movement threshold 0.25%, range tolerance 0.25 original ATR, and
historical-mean distance reduction 50%; all are explicit versioned definition fields.

Each horizon contains complete lower-frame candles from the first open at/after the snapshot.
Default horizons are 15, 30, 60, 120, 240, and 1440 minutes. A horizon must contain 1–500 whole lower
candles, preserving Phase 2's storage bound; choose compatible horizons when changing lower timeframe.
Missing/conflicted future data is `insufficient_data`, never a zero/neutral outcome. Horizons crossing
partition boundaries are explicitly excluded before evaluation. Aggregate validation rejects an
eligible row with a conflicting outcome version or a partition/data-cutoff leak.

Measurements are separate from nullable binary classifications:

- Close change: `100 * (final close - original close) / original close`.
- Maximum upward movement: positive excursion of future highest high from the original close,
  clipped at zero; maximum downward movement is the negative excursion of future lowest low,
  clipped at zero.
- Realized volatility: `100 * sqrt(sum(log(close_t / close_previous)^2))`, including the original
  reference close. It is unannualized realized variation, not a forecast or normal-return model.
- Mean distance uses the **fixed original historical mean**, never a future rolling mean.
- Continuation/reversal apply only when the original lower-frame trend is UP/DOWN and signed final
  change crosses the configured threshold; they are unavailable for nondirectional contexts.
- Range maintenance requires all future highs/lows to remain inside original swing range plus/minus
  the configured original ATR tolerance; unavailable range boundaries yield unavailable labels.
- Boundary exceeded uses original active pattern levels/tolerances and future extrema.
- Return toward the mean requires the configured reduction in absolute distance. An original close
  already at the mean has no applicable mean-reversion denominator.
- Pattern activity checks original active levels against subsequent closes and their recorded expiry.
  It does not rerun a detector using future pivots or claim that every possible future structural
  interpretation has been evaluated. Already inactive original patterns remain excluded.

Every outcome records its definition, future candle references/content fingerprint, measured window,
original reference, measurements, and independent classifications. These never enter snapshot features.

### Cohorts, duplication, and overlap

Request 1–4 grouping dimensions and at most eight explicit filters. Available dimensions include
symbol/provider/market type/timeframe pair, active pattern combinations, RSI/MACD/PPO conditions,
momentum disagreements, lower and higher trend/volatility/momentum context, volume condition,
configured price-deviation bucket, weekday, versioned session labels, and configuration version.
Filters match available snapshot values; unsupported dimensions are rejected. Pattern combinations
form one context label rather than creating independent rows for every oscillator. The configured
cohort limit bounds fragmentation; excess fragmentation fails explicitly instead of truncating data.

Logical event identity uses symbol/source, pattern kind, corresponding pivot timestamps, original
availability time, and configuration version. Oscillator detections of the same price-pattern event
do not create independent events. Repeated active detections are removed per horizon. The first
observed event is selected before inspecting its outcome; a missing/negative first outcome is not
replaced opportunistically by a later detection. Default sampling also excludes overlapping future
horizons per symbol/source and cohort-vs-control population. The optional `deduplicated` policy keeps
nonduplicate overlapping windows, reports their dependence, and suppresses Wilson interval bounds.

Results separate all raw observations, quality exclusions, selected cohort rows, nonmatching controls,
deduplicated/sample counts, overlap exclusions, eligible outcomes, missing outcomes, and partition
exclusions. Raw replay counters and post-sampling counts answer different questions. Exported immutable
membership records preserve the original reason even when sampling exclusion takes precedence in an
aggregate counter. No absent outcome is included in a frequency denominator.

### Statistics and uncertainty

Pure Decimal calculators provide mean, median, sample SD (`n-1`, unavailable for n<2), IQR,
min/max, and 5/25/50/75/95 percentiles. Percentiles use linear interpolation at `(n-1)*q` (type 7).
Empty statistics are unavailable, not zero. Each binary frequency includes successes, its actual
applicable denominator, and not-applicable count. Frequencies are fractions in the API and displayed
as percentages in the UI; return changes are already percentage units.

Wilson intervals use configured confidence level (95% default), normal critical score `z`, sample
proportion `p=k/n`, and:

```txt
center = (p + z²/(2n)) / (1 + z²/n)
radius = z * sqrt(p*(1-p)/n + z²/(4n²)) / (1 + z²/n)
```

Bounds are clipped to [0,1]. The normal critical score is part of the binomial score interval; it
is **not** an assumption that cryptocurrency returns are normal. These are nominal intervals under
independence, not deterministic confidence scores or guaranteed future probabilities. Non-overlap
reduces mechanical dependence but does not eliminate serial dependence, market correlation, regime
concentration, or selection effects. Retained overlap marks evidence insufficient and withholds
interval bounds. No continuous bootstrap or mean confidence interval is implemented; descriptive
SD/IQR/percentiles expose dispersion without unsupported independence assumptions.

Versioned sample thresholds default to minimum 20, moderate 100, large 500. Counts below minimum are
`INSUFFICIENT_SAMPLE`; 20–99 small, 100–499 moderate, 500+ large. These labels describe counts only.
`INSUFFICIENT_EVIDENCE` remains explicit for insufficient applicable denominators or retained overlap.
Symbol/month concentration, regime breakdown, missingness, and outcome consistency remain visible.
Multiple exploratory comparisons are not significance tests; no automatic promotion or optimization
of a pattern follows from a favorable point estimate.

### Baselines and chronological validation

Controls are nonmatching observations from the same recorded dataset. Comparisons are stratified by
symbol/source/provider/market type, timeframe combination, configuration version, original lower-frame
trend/volatility, and chronological partition. Different populations are never silently pooled into
one purported matched baseline. Missing required context or an empty compatible control stratum yields
an explicit comparability warning and unavailable difference. Reports include both frequencies,
denominators, Wilson intervals, and absolute percentage-point differences. Cross-population horizons
may overlap: differences are descriptive, not significance or causal claims.

`walk_forward_validation/research.py` reuses the existing chronological window contract for development,
validation, and reserved evaluation. Boundaries are UTC, half-open, aligned to lower candles, and frozen
at submission. Every full outcome horizon must fit its own partition. For each binary measure,
comparisons report sufficient partition counts, maximum historical frequency spread, configured
material-change threshold, and insufficient-evidence status where comparison is unavailable. Reserved
results never tune settings. Existing signal walk-forward and deterministic-confidence calibration
remain unchanged; statistical intervals are intentionally not fed into calibration scores.

UTC sessions default to three explicitly named eight-hour UTC buckets. Optional IANA timezone
windows use historical timezone conversion, including daylight saving and overnight windows. Names,
boundaries, timezone, session version, and exact timezone-rule file fingerprints are recorded. Workers
reject a mismatch instead of silently replaying with updated rules. UTC needs no external rules;
regional sessions use system IANA data or the declared `tzdata` fallback package (runtime constraint
2025.2). Dependency installation/image rebuild is pending, not performed in this task. Session categories
cannot establish participant identity or geographic causation in continuous cryptocurrency markets.

### API, cases, export, and future explanation contract

All routes below use `/backtest-experiments/research`. Analysis-read permission and explicit workspace
identity checks apply to reads, cases, charts, summary, and exports. Writes also require analysis-write.
The historical flag gates submission/retry and worker processing; existing saved reads remain available.

```txt
GET  /configuration
POST /runs
GET  /runs?workspace_id=...&limit=20&offset=0
GET  /runs/{id}?workspace_id=...
POST /runs/{id}/cancel?workspace_id=...
POST /runs/{id}/retry?workspace_id=...       body: {"reason":"..."}
GET  /runs/{id}/statistics?workspace_id=...
GET  /runs/{id}/observations?workspace_id=...&limit=25&offset=0
POST /runs/{id}/cases?workspace_id=...      body: {"snapshotId":"...","limit":10}
GET  /runs/{id}/observations/{observation_id}/charts?workspace_id=...&horizon_minutes=15
GET  /runs/{id}/summary?workspace_id=...
GET  /runs/{id}/export?workspace_id=...&limit=100&offset=0
```

Statistics contain cohort distributions/frequencies, matched baselines, chronological stability, and
regime/temporal comparisons. Run lists cap at 50; observation/export pages cap at 100; cases cap at 30
within the bounded candidate pool. Export includes complete results/configuration plus a membership
page and next offset; retrieve all pages for the complete reference manifest. The terminal exports
its current observation page explicitly. Reads never run months of replay synchronously.

Historical case similarity extends existing deterministic weighted-match/overlap helpers. It compares
only stored as-of features, excludes subsequent outcomes from scoring, and restricts candidates to
prior complete observations in the same experiment/symbol/source/configuration. Seven categorical
and four set-valued dimensions have equal weight; available price-Z distance contributes
`1/(1+abs(delta))` as one further feature. Missing comparisons do not fabricate matches. Returned
scores explain feature similarity, not future probability. Outcomes unavailable by the query snapshot
timestamp are withheld separately. Search is bounded and does not require embeddings/vector services.

Original/future charts are separate. Original candle fingerprints must still match the snapshot;
future fingerprints must match their stored outcome. Changed history withholds the affected chart,
preserving original artifacts. Browser filtering additionally enforces original close-time and future
start/end boundaries. Decimal evidence remains exact; plotted browser prices use ordinary chart floats.

`/summary` is a structured read-only future-AI contract containing experiment/dataset/config versions,
actual persisted statistics, sample counts, baselines, temporal stability, quality limitations, and
bounded case references. No new AI agent is implemented and no consumer can modify statistics through
this endpoint. Existing latest market memory is not used to reconstruct historical features.

### Tests and current verification status

Added `app/tests/unit/test_historical_research.py`, disposable-local-Postgres integration tests in
`app/tests/test_historical_research_integration.py`, and mocked Playwright coverage in
`apps/web/tests/e2e/historical-research.spec.ts`. Coverage includes dataset bounds, formulas/Wilson,
missing/undefined values, pattern deduplication, overlap, baseline reversals, incompatible controls,
chronology/version leakage, DST sessions, outcome-independent similarity, queue recovery/cancellation,
immutable records, workspace/export scope, snapshot reuse, and separated chart inputs. Phase 2's
existing alignment/confirmation/future-exclusion regressions remain applicable.

No tests, builds, lint, type checks, migrations, runtime/browser acceptance, live connectivity,
deployment, commit, or push have been executed for Phase 3. Formatting edits are not verification.
Phases 1–3 must not be considered production-ready until authorized integration and acceptance pass.
Deferred commands, only after authorization:

```sh
cd apps/api
.venv/bin/pytest app/tests/unit/test_market_research.py app/tests/unit/test_historical_research.py
TEST_DATABASE_URL=postgresql://user:password@localhost:5432/quantrift_test .venv/bin/pytest app/tests/test_historical_research_integration.py app/tests/test_market_research_integration.py app/tests/test_disposable_db_validation_integration.py
```

Research integration fixtures reject remote databases and require a local test-named target; the
existing fixture migrates only that disposable target. Never use production Neon. Repository checks
remain `make api-check`, `make web-check`, and Go tests when authorized. Frontend:
`npm run test:e2e -- tests/e2e/historical-research.spec.ts` in `apps/web` with the existing mock setup.
Manual acceptance remains pending: provision disposable schema, enable both flags, queue a bounded
multi-symbol dataset, interrupt/restart the worker, inspect exclusion/deduplication counters, verify
one membership per ordinal, compare supported baselines/partitions, inspect original/future charts,
export every reference page, and confirm legacy signal-based research and Phase 1 monitoring continue.

### Scope limitations and changed files

Selection/survivorship bias remains possible in operator-selected symbols and stored historical
coverage; this phase does not reconstruct a historical exchange universe. Native same-source frames
must already exist. Historical network arrival times, fees/slippage/positions, bootstrap inference,
causal inference, multiple-testing correction, automatic detector tuning, and distributed aggregate
worker capacity enforcement are outside this implementation. Bounds and warnings are part of every
study. Production readiness remains blocked on migrations and the full authorized acceptance suite.

Main new files are `app/modules/backtest_experiments/research/{schemas,models,repository,service,replay,
jobs,features,session_rules,sampling,statistics,aggregation,charts,routes}.py`, `outcomes/research_statistics.py`,
`walk_forward_validation/research.py`, `historical_cases/research.py`, migration
`alembic/versions/202612062000_add_historical_research.py`, and the new test files noted above.
Shared experiment models/repository/service, research engine/service/outcome contracts, queue
models/service/worker registration, API/model registry/settings, and disposable-head expectations are
extended. Web additions are the `HistoricalExperiment*`/`HistoricalCaseCharts` terminal components,
`useHistoricalExperiments`, `lib/historical-research/{types,charts}.ts`, fixtures/tests, tab/style
extensions, and an optional raw-response mode in the existing API client for exact exports. Compose
adds an opt-in worker; `.env.example` documents settings and the API dependency manifests declare
the portable timezone-data fallback. Existing operational docs and repository
memory are updated. Ignored local environment files and existing working-tree changes are preserved.

## Phase 4 read-only AI interpretation

Explicit historical AI assessments can consume completed Phase 3 results through the existing
research summaries, feature comparisons and case retrieval helpers. They never start a new replay,
recalculate frequencies, modify outcomes, pool incompatible cohorts or optimize configurations.
Exact symbol/source, engine/configuration/outcome/features/statistics versions, timezone rules,
trend/volatility cohort matching and the selected cutoff determine eligibility. As-of mode withholds
experiments completed after the selected observation or whose data cutoff is later; retrospective
mode separately labels later evidence. Missing/insufficient/incompatible populations stay visible.

The terminal case inspector can pass the selected experiment UUID to AI Research. Assessment
contexts preserve stored denominators, nominal/suppressed intervals, baselines, partition stability,
case identities and statistical limitations. Numerical citations resolve into exact saved payload
keys; clients must retain those keys when following numeric paths. Historical frequencies remain
historical frequencies, never model-generated future probabilities.

See [the Phase 4 runbook](llm-reasoning.md#phase-4-historical-ai-research-assessments). Existing
signal-based experiment endpoints, Phase 3 replay jobs and their disabled-by-default configuration
retain their behavior. No migrations or automated acceptance checks have been run for this phase.


Phase 5 adds an explicitly requested historical conversational interface over existing snapshots,
completed experiments and saved assessments. It cannot mutate these artifacts or start replay,
specialist generation or execution. Context versions, temporal memory, scoped read-only tools,
validated citations, worker operations and unverified acceptance are documented in
[the AI runbook](llm-reasoning.md#phase-5-conversational-historical-research-copilot).

## Phase 6: Historical Paper Lab

`paper_lab` adds explicitly user-directed, cash-funded virtual Spot simulations to the existing
application. It is separate from signal cohort experiments, deterministic research snapshots,
AI assessments and observational `trade_agent` paper plans. Those artifacts remain references,
not transactions. No execution adapter, exchange account, credentials, live selection, margin,
borrowing, short position, optimization engine or new AI platform is introduced.

Implementation is **unverified**. No migration, test, build, lint, type check, provider call or
deployment has been run. Phase 7 must verify the complete application before readiness is claimed.

### Portfolio and replay lifecycle

A virtual portfolio belongs to one authenticated user in one authorized workspace. It fixes its
name, positive starting virtual funds and USDT-denominated accounting units. Each historical run
has an immutable configuration, independent opening funds, explicit source per symbol, UTC start/
end boundaries, native timeframe, costs, engine version and accounting convention. Separate runs
are independent educational versions, not transfers or shared cash pools. Reset explicitly creates
a new run linked by `previous_run_id`; the previous ledger and findings remain intact. Archive
prevents new simulation activity while retaining history. Pausing/completion/cancellation applies
to the selected run. Completed and cancelled versions cannot be rewritten or resumed.

Run creation queues bounded dataset preparation on `paper_simulations`, job `simulation.replay`.
Preparation verifies finalized, valid, contiguous candles for the selected historical period plus
one starting boundary candle. It pins candle IDs and canonical OHLCV fingerprints without copying
candle histories. Partial preparation resumes at its stored native-boundary count. The rolling
manifest identity is independent of batch boundaries and includes configuration/source identities.
It stabilizes after preparation completes. Missing/partial/conflicting/invalid data produces
`incomplete`, never invented candles or a healthy flag. Source histories are never silently merged.

States: `preparing`, `paused`, `running`, `incomplete`, `completed`, `cancelled`, `failed`.
Preparation ends paused. A user explicitly requests a bounded step count; the worker advances only
to that target, then pauses, or completes at the configured end. Opening the browser never starts
new decisions or advances the clock automatically. Closing the browser does not stop an already
requested bounded job. Pause/cancel operates on the latest locked checkpoint, even when the
browser's observed clock has advanced. Other mutations require an exact expected-clock match.
Cancellation preserves committed historical accounting; it does not undo events. Explicit resume
or dataset preparation is required after an interruption/data repair. Permanent input changes
require restoring the pinned inputs or creating a new version.

The worker validates each required source window against pinned fingerprints before accounting.
It reuses existing candle repositories, timeframe boundaries, invalid-candle detection and final
conflict records. Conflicts are conservatively blocking. Source metadata must identify Spot crypto
with USDT quote units; known leveraged-token suffix/underlying relationships reuse monitoring
configuration and registered base assets. Binance's existing public-data contract defaults to
Spot; other imported sources must declare Spot explicitly. Accurate source/product metadata is an
operator prerequisite; OHLCV alone cannot establish what instrument was imported.

### Decisions and historical price convention

Users manually choose acquisition/disposal, quantity, reasoning and uncertainty at a paused,
synchronized historical clock. AI cannot choose assets, quantities, prices or transactions.
Optional snapshot references must match the exact decision clock, symbol, source and lower
native timeframe, with READY higher/lower research quality. Existing experiments must pass the
Phase 4 compatibility and as-of availability checks. Saved assessments must be completed as-of
assessments of that snapshot, with eligible cutoff. Evidence IDs must resolve to supplied eligible
research. Observational paper plans remain links and must predate the historical decision.

**Convention: next finalized candle close.** A decision at T is eligible only at T + native duration.
The following candle's close is unavailable to the decision interface at T. Once that candle is
closed, the simulator records its close, applies the configured adverse adjustment and books the
transaction at that later boundary. Records distinguish decision time, eligible/accounting time,
candle open, candle availability, raw reference close and recorded simulated price. A replay step
cannot use a candle closed beyond its target. No intrabar stop/limit sequence or actual executable
fill is inferred from OHLCV. Null/zero traded volume rejects the hypothetical fill as unresolved;
positive volume still does not prove sufficient liquidity or a realistic fill.

Decision intent and original notes are immutable. A processed record cannot be corrected by editing
history. An explicit equal-quantity opposite decision can reference `correction_of`; it creates a
new prospective offset at the next eligible close with its own costs. It does not erase the original
transaction, restore past cash retroactively or guarantee an equal financial reversal. There are no
manual ledger adjustment, deposit, withdrawal or transfer endpoints. Reset is another explicit new
simulation version.

### Exact accounting and simulated costs

All authoritative arithmetic uses Decimal with a local precision of 80 and PostgreSQL NUMERIC(38,18).
API fund/quantity/cost inputs require exact decimal strings or integers; binary floats, nonfinite
values, unsupported precision and out-of-range values are rejected. Currency quantities use eight
decimal places; asset quantities and simulated prices use twelve. These are virtual conventions,
not exchange tick/lot filters. Money admission is bounded; unsupported valuation ranges suspend
calculation rather than overflow or invent a value.

- Acquisition price = reference close × (1 + adjustment_bps / 10000), rounded upward to twelve places.
- Disposal price = reference close × (1 − adjustment_bps / 10000), rounded downward.
- Gross value = quantity × adjusted price, rounded adversely to eight monetary places.
- Percentage fee = gross value × fee_percent / 100, rounded upward to eight places.
- Acquisition cash debit = gross value + percentage fee + fixed cost.
- Disposal cash credit = gross value − percentage fee − fixed cost.
- Adverse adjustment cost = |adjusted price − reference close| × quantity, rounded upward.
- Total modeled cost = percentage fee + fixed cost + adverse adjustment cost.

The recorded price already includes the adverse adjustment; the ledger does **not** deduct that
adjustment again. Principal, percentage fee and fixed cost are separate immutable events, including
explicit zero-cost events. Every event has a unique run identity, ordered running cash balance and
transaction origin; opening virtual funds reference the run. The service refuses negative cash,
excess disposals and disposal costs exceeding proceeds. Requests, transaction-per-decision identities,
ledger sequences and database guards prevent retry duplication.

Cost basis is weighted average including acquisition costs. A partial disposal removes its rounded
proportion of remaining basis; the final disposal removes the exact residual basis. Realized result
= net disposal proceeds − removed basis. Unrealized result = eligible historical holdings value −
remaining acquisition basis. Quantities, basis and realized results remain separate per symbol.
A zero-quantity position has zero remaining basis. No FX conversion, borrowing, financing, staking,
rebasing, dividends, taxes, market impact or account-specific fee discounts are modeled.

### Valuation and performance definitions

Valuation marks every held asset at a finalized same-source close eligible at the historical clock.
A missing/invalid required mark makes holdings value, equity and unrealized result unavailable; cash
remains separately known. The clock does not pass an invalid accounting batch. Failed valuation
attempts are retained as incomplete records. A later successful valuation at that boundary is a new
record, preserving the failure; charts use the eligible completed point rather than duplicate times.
An incomplete run exposes its last valid historical checkpoint and explicit failure, not a fresh
current signal or finalized performance.

Performance is finalized only when the configured period completes:

- Net return % = (ending equity − starting equity) / starting equity × 100.
- Gross return % = (ending equity + recorded modeled costs − starting equity) / starting equity × 100.
- Drawdown % = (previous eligible equity peak − current eligible equity) / peak × 100.
- Maximum drawdown is the largest **observed native-close** drawdown across eligible valuations.

Gross return adds recorded costs back as idle cash over the same manually chosen quantities. It is
not a separate allocation/reinvestment strategy or a claim of achievable cost-free performance.
Missing denominators/ending marks produce unavailable metrics. Intraperiod equity peaks/drawdowns
are not known from the recorded close-boundary portfolio curve. Transaction count includes
acquisitions and disposals. Positive/negative/neutral counts apply to realized disposals, including
partial disposals; they are not independent trade episodes or statistically calibrated win rates.
Acquisitions and missing outcomes are not neutral completed results. No annualization, Sharpe,
causal effect or future-performance probability is produced.

A cash baseline holds the same nominal virtual USDT units with no transactions, interest, inflation,
depeg or counterparty effects. A user-defined passive holding can be represented as another manual
run. Completed run comparisons require exact starting balance, period, source/candle fingerprint
manifest, cadence, cost assumptions and accounting configuration. Differences are descriptive;
incompatible baselines are rejected. No asset ranking or automatic optimization occurs.

### Research, journal and retrospective reflection

Each decision links original snapshot, experiment, assessment, optional paper plan, supporting and
contradictory evidence and a new entry in the **existing** journal. It preserves immutable original
reasoning. An optional previous journal entry is an authorized reference, not reinterpreted as a
financial transaction or frozen in place. New simulation-owned journal originals are immutable;
legacy entries retain their conventions. Later notes use separate existing journal review records
linked to immutable Paper Lab reviews. Owner-private simulation notes are filtered from other users'
legacy journal reads and shared daily brief/routine aggregation. No second journal is created.

A completed decision review keeps original observed features/research references, transaction
accounting, optional separately stored outcomes and later same-source snapshot/pattern lifecycle
information. User labels (`supported`/`disputed`/`not_evaluated`, and `consistent`/`inconsistent`/
`inconclusive`) are explicitly user assertions, not an accounting engine's factual verdict. Original
hypotheses and AI assessments are never rewritten. Profit does not verify reasoning and loss does
not invalidate an observed fact. Missing subsequent research remains unresolved.

The optional Copilot reflection action creates a new explicitly retrospective conversation over
the selected completed owned simulation, anchored to an original research snapshot when one exists.
It does not issue a model call until the user sends a question. Existing Phase 5 budgets, provider
settings, usage accounting, evidence validation and context-version memory fencing remain in use.
No seven-role workflow or new agent platform is launched.

Eight additional typed **read-only** tools: `get_simulation_summary`, `get_virtual_portfolio`,
`get_historical_equity_curve`, `get_simulated_transaction`, `get_hypothetical_decision`,
`get_decision_review`, `get_simulation_cost_breakdown`, `compare_completed_simulations`.
They require an actual owning user, an explicitly selected completed simulation, retrospective mode
and cutoff after simulation completion. Reviews also respect their actual creation/availability
cutoff. Summary projection omits full curves; other reads use bounded pages. Numeric citations
resolve to deterministic stored accounting, never AI-recalculated balances. User review prose is
not authoritative numerical evidence. Comparisons preserve incompatible-population warnings.

All simulation tools and simulation context selections are rejected by the external read-only
gateway, even with an otherwise valid key. No ChatGPT/MCP adapter is added. Switching to as-of mode
clears the simulation selection and creates a new context version, excluding retrospective messages,
summaries and cached results. The backend independently rejects future simulation evidence in as-of
mode. Application filtering cannot erase a researcher's prior knowledge of historical outcomes;
this is not a blinded experiment or proof that selection/hindsight bias is absent.

### Transactions, leases and recovery

Replay uses bounded source/valuation batches and immutable progress checkpoints in the existing
queue. Each batch locks the run and current job, verifies workspace, owner, attempt, live lease,
job identity and deadline, then applies transactions, ledger, decisions, valuations and cursor in
one transaction. A failure rolls back the whole current batch; earlier committed batches remain
valid checkpoints. Ownership/deadline is checked again before committing. Expired/reclaimed workers
cannot update the job or apply another batch. No provider/network work occurs inside the simulator.

A process restart safely resumes the committed native clock and pending decisions. Unique dataset,
transaction, command and ledger identities protect retries. Pause/cancel invalidates the run's active
job identity; a stale job finishes with warnings without applying more events. Reconciliation marks
expired/failed/exhausted jobs incomplete, including while generation is disabled. Operators/users
explicitly resume after repair or interruptions. No incomplete run is presented as a completed
performance report. Keep only the intended queue consumers; existing queue leases govern ownership.

### Database and configuration

Migration `202612072000_paper_lab` follows `202612071600_research_copilot`, designed as one head.
It adds nine tables: virtual portfolios, simulation runs, candle references, hypothetical decisions,
simulated transactions, ledger entries, valuations, reviews and command identities. Composite
workspace-aware foreign keys, user ownership, unique identities, cash/quantity guards, deferred
checkpoint/ledger reconciliation, immutable source/configuration/completed accounting and journal
protections preserve auditability. Existing research immutability triggers are not weakened.
Completed runs also reject appended ledger/valuation events, while retrospective reviews stay
separate. Opening accounting flushes before the prepared-to-paused transition; final completion
metadata is sealed in the same atomic update as completion. The migration and all accounting
constraints remain **unapplied and unverified**.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `PAPER_LAB_ENABLED` | `false` | Explicit simulation write/worker enablement |
| `PAPER_LAB_MAX_PORTFOLIOS` | `10` | Owned virtual portfolio bound |
| `PAPER_LAB_MAX_RUNS_PER_PORTFOLIO` | `50` | Retained independent version bound |
| `PAPER_LAB_MAX_DAYS` | `365` | Historical period limit |
| `PAPER_LAB_MAX_OBSERVATIONS` | `10000` | Native replay interval bound |
| `PAPER_LAB_MAX_DECISIONS` | `1000` | Manually authored decisions per run |
| `PAPER_LAB_MAX_SYMBOLS` | `5` | Explicit historical Spot source pairs |
| `PAPER_LAB_BATCH_SIZE` | `50` | Native boundaries per atomic worker batch |
| `PAPER_LAB_WORKER_CONCURRENCY` | `1` | Existing worker concurrency cap |
| `PAPER_LAB_WORKSPACE_CONCURRENCY` | `2` | Active workspace simulations |
| `PAPER_LAB_JOB_DEADLINE_SECONDS` | `600` | Preparation/advance deadline before explicit resume |
| `PAPER_LAB_EXPORT_PAGE_SIZE` | `100` | Bounded completed export page |

Only `.env.example` was updated; ignored local environment files were not modified. No account or
broker credentials are needed. Completed accounting/audit records have no automatic destructive
retention; archive retains them and version/portfolio quotas bound growth. Operational disposal of
immutable records is outside the native API and requires a separately reviewed retention policy.

Once separately authorized, migrations and acceptance must first be verified against disposable
PostgreSQL. Worker startup uses the existing infrastructure:

```sh
python -m app.workers.job_queue_worker --queue paper_simulations --concurrency 1
docker compose --profile paper-lab up -d postgres api web paper-lab-worker
```

For development use both existing Compose files. API and worker must receive consistent settings.
The profile is opt-in and generation remains disabled until configured. Live monitoring and other
research workers remain independent. No startup, deployment, provider call or migration was executed.

### API, interface and exports

`/paper-lab` requires workspace authentication and actual user ownership; API keys do not own
portfolios. Reads require `analysis.read`, state changes `paper_lab.write`. User and analyst roles
receive only this additional simulation permission, not exchange or deterministic-engine mutation
rights. Lists are bounded. All responses identify virtual/simulated semantics.

- `GET /availability`; `POST/GET /portfolios`; `GET /portfolios/{id}`; `POST .../archive`.
- `POST/GET /portfolios/{id}/runs`; `GET /runs/{id}`.
- `POST /runs/{id}/commands` (`prepare`, `advance`, `pause`, `resume`, `cancel`) with request UUID,
  observed historical clock and bounded step count.
- `POST/GET /runs/{id}/decisions`; `GET .../transactions`, `/ledger`, `/valuations`.
- `GET /runs/{id}/context?symbol_id=...` and `/snapshot/{snapshot_id}` enforce the backend replay
  boundary and exact source/symbol scope. Future candles/outcomes never enter these responses.
- `GET .../performance`, `/comparison?baseline_id=...` require completed compatible artifacts.
- `POST .../decisions/{decision_id}/reviews`; `GET .../reviews` keeps retrospective notes separate.
- `GET .../export?section=dataset|decisions|transactions|ledger|valuations|reviews&offset=0&limit=100`.

Exports preserve original IDs, configuration, engine/cost assumptions, candle fingerprints, research
links, exact Decimal strings, accounting, quality warnings and stored statistics. Follow `nextOffset`
for complete sections; terminal downloads one bounded section page. Reproducing a run requires its
referenced historical candle values to remain available and match their pinned fingerprints.

The terminal's Paper Lab workspace hides the normal live quote/signals view while making decisions;
background main-market queries are disabled. Its native chart uses only the backend-scoped finalized
candles closed by the displayed replay clock. Portfolio values remain exact strings; Number conversion
is used only for chart display. Existing Lightweight Charts renders historical candles, equity and
drawdown. Controls expose manual decisions, original evidence, transactions/costs/ledger, pause/
cancel/reset, version history, compatible baselines, separate journal reviews and explicit optional
Copilot reflection. No AI-generated action/quantity is prefilled. Request epochs, aborts, clock checks
and response versions prevent stale updates after workspace/run changes. History views are bounded;
use paginated APIs/exports for full records. Missing data and failed jobs stay visible.

### Added tests and Phase 7 verification

Added synthetic `app/tests/unit/test_paper_lab.py`, disposable-local-PostgreSQL
`app/tests/test_paper_lab_integration.py`, mocked `apps/web/tests/e2e/paper-lab.spec.ts`, and updated
single-head/critical-table expectations. Tests cover exact cost/basis/cash/holdings/P&L/drawdown,
empty/missing/neutral observations, historical availability and fingerprints, idempotency, rollback,
restart/lease/cancel, source/owner/feature isolation, journal privacy/immutability, research cutoff,
read-only reflection, exports and terminal historical-mode/evidence/stale-response behavior. None
has been executed. Integration fixtures reject non-local/non-test database targets.

When authorized in Phase 7: run those suites, disposable migration upgrade/downgrade/constraint and
single-head checks, full `make api-check`, `make web-check`, Go tests and end-to-end Phases 1–6
acceptance. Specifically exercise multi-symbol quantity reconciliation, concurrent commands and
worker lease theft, injected mid-batch failure, paid/team Copilot usage, historical snapshot/
experiment/assessment cutoffs, journal privacy through legacy endpoints/shared briefs, source
corrections, export round trips, browser/native chart filtering and schema/provider compatibility.
Source formatting/review does not establish runtime, migration or accounting correctness.


## Phase 7 release verification record

The latest instruction reserves testing/builds for the owner. This source hardening pass did not
execute migrations, application tests, lint/type checks, builds, providers or acceptance workflows.
Earlier implementation statements remain unverified. Shared candidate changes address disposable
DB/env isolation and queue lease/terminal persistence; they do not establish numerical, temporal,
security or end-to-end correctness. See the authoritative
[release runbook and verification matrix](../../../docs/deployment.md#phase-7-release-runbook-and-readiness-record)
for source defect references, environment observations, pending commands and controlled staging gates.

## Native indicator overlays and saved evidence

[Native Indicator Studio](native-indicator-studio.md) adds versioned evidence to existing immutable
research observations and optional read-only Paper Lab overlays. Replay requests must match the owned
run, pinned source/native timeframe and replay clock. Early warmup can remain unavailable; no unpinned
higher-timeframe approximation is used. Existing Phase 3 cohort formulas and queue behavior remain
unchanged; Studio does not automatically run experiments or evaluate native parameter grids.
The feature is disabled by default and all integration/migration acceptance remains unverified.

## Research digest integration

Completed explicitly requested historical experiments enqueue optional private research notifications
through the existing queue. Digest delivery does not repeat the experiment. Scanner findings use the
existing read-only experiment compatibility checks at the selected historical cutoff; no experiment
starts automatically. See [scheduled research](scheduled-research-scanner.md) for source status and
deferred regression/migration commands. Paper Lab accounting and clock contracts are unchanged.
