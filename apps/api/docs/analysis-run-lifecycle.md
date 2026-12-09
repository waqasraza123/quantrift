# Analysis Run Lifecycle

This document describes analysis orchestration and the deterministic artifact engines currently wired into it.

## Boundary

Implemented:

```txt
create historical analysis run
create live-window analysis run
resolve analysis window
resolve warmup and baseline windows
load candles through CandleService
calculate candle quality
write audit logs
transition run status
retry failed or insufficient-data runs
replay completed runs from stored candles with latest deterministic engine version
replay completed runs from stored candles with same registered deterministic engine version
```

Not implemented:

```txt
background worker execution
```

## API Endpoints

```txt
POST /analysis-runs
POST /analysis-runs/live-window
GET /analysis-runs
GET /analysis-runs/{analysis_run_id}
GET /analysis-runs/{analysis_run_id}/audit-logs
GET /analysis-runs/{analysis_run_id}/features
GET /analysis-runs/{analysis_run_id}/indicators
GET /analysis-runs/{analysis_run_id}/patterns
POST /analysis-runs/{analysis_run_id}/correlate-news
GET /analysis-runs/{analysis_run_id}/news-correlations
POST /analysis-runs/{analysis_run_id}/retry
POST /analysis-runs/{analysis_run_id}/replay
GET /analysis-runs/{analysis_run_id}/replays
```

## Historical Run

`POST /analysis-runs` creates a historical analysis run.

Required fields:

```txt
workspace_id
symbol_id
timeframe
start_time
end_time
```

Optional fields:

```txt
user_id
source_id
warmup_start_time
baseline_start_time
include_partial_live_candle
include_news_correlation
include_ai_explanation
```

The endpoint accepts only:

```txt
analysis_mode = historical
```

## Live-Window Run

`POST /analysis-runs/live-window` creates an analysis run from the latest stored candle.

Required fields:

```txt
workspace_id
symbol_id
timeframe
lookback_minutes
```

Optional fields:

```txt
user_id
source_id
warmup_candles
baseline_candles
include_partial_live_candle
include_news_correlation
include_ai_explanation
```

Default behavior:

```txt
latest final candle determines end_time
start_time = end_time - lookback_minutes
```

If `include_partial_live_candle=true`, latest final or partial candle may determine `end_time`.

## Status Transitions

This slice performs synchronous lifecycle preflight because background workers are not implemented yet.

Current transitions:

```txt
queued -> running -> completed
queued -> running -> insufficient_data
queued -> running -> failed
failed -> queued -> running -> completed
insufficient_data -> queued -> running -> completed
cancelled -> queued -> running -> completed
completed -> replay queued -> running -> completed
```

## Replay

`POST /analysis-runs/{analysis_run_id}/replay` creates a new analysis run with:

```txt
analysis_mode = replay
replayed_from_analysis_run_id = original run id
replay_mode = latest_engine_version
engine_snapshot_json = active engine version snapshot
rule_set_snapshot_json = active rule/profile snapshot
```

Replay copies the original workspace, user, symbol, source, timeframe, analysis window,
warmup window, baseline window, partial-candle setting, news-correlation flag, and AI-explanation
flag. It then reuses the same
synchronous lifecycle over stored candles and persists new feature, indicator, pattern,
signal, confidence, evidence, risk, and deterministic explanation artifacts for the
replay run.

`latest_engine_version` re-runs with the currently registered deterministic engine versions
and active strategy profiles.

`same_engine_version` re-runs with the original run's stored engine snapshot and rule-set
snapshot when those versions are registered in this codebase. It reuses the original signal's
strategy profile snapshot for classification when one exists. If a snapshot references an
unregistered version, replay returns `unsupported_engine_version` and does not silently fall
back to latest behavior.

Replay does not mutate the original run or its artifacts. Each request creates a new linked
replay run.

In this phase, `completed` means:

```txt
candle windows were loaded
quality was calculated
audit logs were written
feature snapshot was calculated and persisted
indicator snapshot was calculated and persisted
pattern candidates were calculated and persisted
deterministic signal classification was calculated and persisted
optional deterministic news correlations were calculated when requested
deterministic explanation was generated and persisted
optional grounded LLM explanation was attempted when requested
```

Future engine phases continue from stored artifacts into scanners and external provider
integrations.

## Data Sufficiency Policy

A run is marked `insufficient_data` when:

```txt
analysis window has zero candles
expected candle count is zero
final candles are missing from the analysis window
```

Exception:

```txt
include_partial_live_candle=true
and exactly one final candle is missing
and the latest expected candle exists as partial
```

That exception supports live-window analysis that explicitly opts into the current partial candle.

## Audit Events

Current audit events:

```txt
analysis_created
analysis_running
candles_loaded
analysis_windows_resolved
features_calculated
indicators_calculated
patterns_detected
signal_classification_started
strategy_profiles_loaded
pattern_candidates_ranked
signal_selected
no_signal_generated
signal_classification_completed
signals_calculated
news_correlation_started
news_correlation_completed
news_correlation_failed
analysis_replay_requested
analysis_replay_created
analysis_replay_started
analysis_replay_completed
analysis_replay_failed
analysis_replay_unsupported_engine_version
deterministic_explanation_started
deterministic_explanation_generated
deterministic_explanation_blocked
deterministic_explanation_failed
deterministic_explanations_calculated
llm_explanation_requested
llm_explanation_input_built
llm_explanation_generated
llm_explanation_blocked
llm_explanation_grounding_failed
llm_explanation_fallback_used
llm_explanation_failed
llm_explanations_calculated
insufficient_data
analysis_completed
analysis_failed
analysis_retry_queued
```

Audit metadata stores window counts and data quality snapshots. It does not store secrets.

## Engine Version Fields

Until later intelligence engines exist, runs use:

```txt
engine_version = analysis_lifecycle_0.1.0
rule_set_version = preflight_0.1.0
```

These values identify analysis lifecycle plus feature, indicator, and pattern candidate runs and should change when broader deterministic engines are added.

## Retry Policy

`POST /analysis-runs/{analysis_run_id}/retry` accepts runs with status:

```txt
failed
insufficient_data
cancelled
```

Retry clears errors, queues the run, and performs lifecycle preflight again.

## Future Worker Boundary

When workers are added, they should reuse the service boundary:

```txt
AnalysisService.process_preflight
```

Workers should preserve audit logging and status transition semantics rather than writing analysis status directly.

## Phase 2: deterministic historical market research

`app/modules/market_research` adds an explicit, historical research operation alongside the
existing analysis lifecycle. It reuses candle repositories and quality calculations, RSI/EMA/ATR,
MACD, swing predicates, market-regime trend resolution, audit logs, permissions, and charting.
It does not change signal classifications, strategy profiles, scan workers, Phase 1 ingestion,
confidence calibration, market memory, or existing single-timeframe APIs. It never calls an LLM
or submits orders. Latest market-memory and historical-case reads are deliberately excluded from
as-of snapshots: they could contain information acquired after the observation timestamp.

### Activation and storage

New API environment settings, also listed in `.env.example`:

```dotenv
MARKET_RESEARCH_ENABLED=false
MARKET_RESEARCH_DEFAULT_CONFIGURATION_JSON={}
```

The flag enables snapshot/replay creation, analysis linking, and outcome evaluation. Reads of
stored artifacts remain available when disabled. No local `.env` has been changed for Phase 2.
An operator can set the flag to `true` after validation; the JSON setting accepts configuration
field names in snake_case or camelCase. No exchange credentials or new workers are required.
Use the existing API and terminal deployment. Phase 1 monitoring remains independently configured.

Migration `202612061600_market_research`, parent `202612061200_market_monitoring`, introduces
`market_research_snapshots` and `market_research_outcomes`. The existing signal evidence schema
requires a classified signal, so historical research uses a separate typed artifact rather than
creating artificial signals. Both tables have database UPDATE rejection triggers; workspace and
analysis lifecycle deletion/cascades still apply. Outcomes have a composite snapshot/workspace FK.
**Neither Phase 2 migration nor acceptance checks have been executed.**

Snapshot identity includes workspace, symbol, source, normalized observation timestamp, complete
configuration hash, and engine version. PostgreSQL transaction advisory locks plus a unique key
prevent duplicate artifacts. The same request returns its stored snapshot without recalculating
indicators. Canonical input hashes retain exact numeric values, candle IDs, and conflict IDs.
Changed history under an existing identity returns `409 research_inputs_changed`; study corrections
with a new explicit `revision`. Stored evidence and original hypotheses remain unchanged.
Analysis/replay links reuse `analysis_audit_logs` (`market_research_snapshot_linked`), allowing
multiple runs to reference one immutable observation without producing duplicate signals.

### Closed-candle alignment and quality

Every request specifies `observationAt`. Timestamps normalize to UTC. For each timeframe the
engine selects exactly `candleWindow` expected intervals ending at the latest closed boundary.
A candle must be final and satisfy `open timestamp + timeframe duration <= observationAt`.
At 10:35 UTC, the latest eligible 5m candle opens at 10:30; the latest eligible 1h candle opens
at 09:00. The 10:00 hour, which closes at 11:00, is excluded even if its final values are already
stored during historical replay. Extra future, partial, foreign-workspace, symbol, and source
candles are excluded before computation.

Both frames use the explicit source. The engine reads stored native timeframe candles; it does
not silently combine REST/live/derived sources, fill gaps, fetch providers, or aggregate an
unfinished hour. Phase 1's validated REST-to-live handoff supplies compatible native history.
For other sources, prepare both timeframes through existing ingestion/aggregation contracts and
select a source that actually contains both. Insufficient, stale, missing, duplicate, invalid OHLCV,
or conflicting finalized intervals withhold the affected frame's indicators and patterns. Output
includes expected/latest boundaries, missing timestamps/counts, invalid candle IDs, and conflict IDs.
Readiness is relative to historical observation time, not today's wall clock. A connected socket
does not establish data quality. Future conflict diagnostics can conservatively make a historical
reconstruction conflicted; this is candle event-time replay, not a reconstruction of historical
network arrival times.

### Calculations and configuration

`GET /market-research/configuration` returns the complete defaults and engine version. Requests
persist the complete validated configuration. Engine `market_research_v1`, configuration
`research_config_v1:revision`, and the input hash identify the deterministic result. Unknown
configuration fields, invalid thresholds, insufficient warmup windows, and non-integral timeframe
relationships are rejected. Same numeric inputs/configuration/version yield deterministic results;
EMA seeding uses the bounded input window, so a different window is a different configuration.

| Parameters | Defaults and definitions |
| --- | --- |
| `higherTimeframe`, `lowerTimeframe`, `candleWindow` | `1h`, `5m`, 250. Window 20–1000 and at least the largest required warmup; higher must be a larger whole multiple. |
| `swingLeft`, `swingRight` | 3, 3; 1–20 candles each. Unique extrema against left/right bars. |
| `priceAtrTolerance`, `priceFractionTolerance` | 0.25, 0.001; equality tolerance is the greater of ATR-scaled distance and absolute price times fraction; pair uses the greater pivot tolerance. |
| `minSwingSeparation`, `maxSwingSeparation` | 4, 80 candles; compare adjacent same-side pivots within these limits. |
| `requireConfirmedSwings`, `patternExpiryBars`, `maxObservations` | true, 40, 150. Output retains most recent patterns/swings, capped at 500; truncation is explicit. |
| `rsiPeriod` | 14; existing rolling simple mean of gains/losses, preserving repository semantics, not Wilder smoothing. Flat RSI is 50. |
| `rsiExtremeLow`, `rsiLow`, `rsiMidpoint`, `rsiHigh`, `rsiExtremeHigh` | 20, 30, 50, 70, 80; strictly increasing. |
| `rsiTolerance`, `macdAtrTolerance`, `ppoTolerance` | 2 RSI points, 0.02 times greater pivot ATR, 0.05 percentage points. Oscillator change must exceed its tolerance. |
| `macdFast`, `macdSlow`, `macdSignal` | 12, 26, 9; SMA-seeded EMAs, separately aligned line, signal, histogram. PPO uses the same periods. |
| `atrPeriod` | 14; rolling mean of existing true ranges, preserving repository ATR semantics. |
| `volumeWindow`, `volumeExpansion`, `volumeContraction`, `volumeClimaxZ` | 20, 1.5, 0.7, 3. Relative volume and Z compare the current value against the **previous** window. |
| `deviationWindows`, `movingAveragePeriods`, `referenceMeanPeriod` | [20,50,100], [9,21,50] EMA, 50 SMA. Lists permit 1–8 distinct periods, each 2–200. |
| `bollingerPeriod`, `bollingerMultiplier` | 20, 2; rolling SMA plus/minus population standard deviation times multiplier. |
| `volatilityExpansion`, `volatilityCompression`, `regimeMaAtrTolerance` | 1.25, 0.75, 0.1; current ATR versus ATR one ATR-period earlier; EMA trend tolerance is ATR-scaled. |
| `rejectionWickFraction`, `doublePatternRecoveryAtr` | 0.5, 1; rejection wick share and intervening recovery in ATR units. |
| `breakoutAcceptanceBars`, `breakoutFailureBars` | 2, 6; consecutive closed candles outside and bounded return-inside observation window. |
| `revision` | `1`; operator-selected identifier for a corrected-input study. |

PPO line is `100 * (fast EMA - slow EMA) / slow EMA`; signal is an EMA of that line, histogram
is line minus signal, all in percentage points. Zero denominators and missing warmup produce
unavailable values. MACD uses price units and keeps line, signal, and histogram distinct. RSI
extremes, midpoint crossings, recovery/deterioration, histogram expansion/contraction, and turning
points describe measurements, without directional instructions.

Price Z is `(close - rolling mean) / population standard deviation`, including the current close.
EMA deviation is `100 * (close - EMA) / EMA`. ATR deviation is `(close - reference SMA) / ATR`;
its expanding/contracting condition compares absolute distances against the prior observation.
Bollinger bandwidth is `(upper - lower) / middle`; percent B is `(close - lower) / (upper - lower)`.
Both are fractions, not percentages. Zero standard deviation makes Z unavailable, and zero band
width makes percent B unavailable. Neither Z nor statistical distance is a probability or forecast.
Decimal calculations use a bounded 60-digit research context; JSON preserves decimals as strings.

Total volume includes both counterparties. Candle color never establishes buying/selling volume.
Relative volume with a zero/missing baseline is unavailable; missing observations reset the rolling
window. A volume Z-score requires nonzero baseline variance. Evidence compares volume at price
retests, across consecutive swing movements (total and per-candle), and at structural excursions.
When the latest final Binance WebSocket event retains validated `k.V`, its taker-buy base volume
is exposed separately as an aggressive trade-side proxy. Missing REST/raw-event provenance leaves
this unavailable. It is not inferred, reconstructed, or a measurement of hidden liquidity.

### Swing, divergence, and pattern lifecycle

Each swing contains occurrence candle, first available time, confirmation candle/time, price,
volatility tolerance, indicator values at the **price pivot**, and status. A pivot is confirmed only
once all configured right-side candles have closed. Provisional extrema that are superseded before
confirmation are retained as invalidated with the time the invalidating candle closed. Confirmed
swing structure can be HH/HL, LH/LL, approximately equal highs/lows, range, or transitional; missing
structure returns UNKNOWN. Provisional pivots do not determine confirmed trend structure.

RSI, MACD line, MACD histogram, and PPO comparisons are independent. For corresponding same-side
price pivots, an oscillator increase/decrease must exceed its configured tolerance:

| Price relationship | Oscillator relationship | Observation |
| --- | --- | --- |
| Lower low | Higher low | Regular bullish divergence |
| Higher high | Lower high | Regular bearish divergence |
| Higher low | Lower low | Hidden bullish divergence |
| Lower high | Higher high | Hidden bearish divergence |
| Equal low within tolerance | Meaningfully lower | Equal-low momentum disagreement |
| Equal high within tolerance | Meaningfully higher | Equal-high momentum disagreement |

Equal-level disagreements are never relabeled regular divergences. Oscillators that disagree at
the same pivots produce contradictory evidence; agreement is not mandatory. Stable IDs include
workspace/symbol/source, pivot timestamps, oscillator, and configuration. Confirmed-only comparisons
first become observable at the second confirmation close. Optional provisional comparisons keep
their original first-observable timestamp when later confirmed. IDs remain stable as status changes.
A close beyond the second pivot and tolerance invalidates a divergence/double structure; expiration
is bounded by `patternExpiryBars`. Later snapshots record new status without rewriting earlier ones.

Double tops/bottoms require comparable pivots, configured separation, and meaningful intervening
recovery. Output records RSI, MACD line/histogram, volume, both pivots, and recovery evidence.
Confirmed equal-level pivots do not establish a reversal. Structural breaks use only previously
confirmed swing boundaries; wick excursions differ from outside closes. Consecutive closes beyond
the boundary plus tolerance establish acceptance. Closes within the
boundary tolerance zone reset that consecutive count without establishing a failed break. A clear
close inside the boundary beyond tolerance invalidates the break and can establish a failed-break
observation. Measurements include outside-close count, longest consecutive run, and boundary-zone
count. `duration_beyond_seconds` is a closed-candle-duration proxy, not directly observed intrabar
time outside the level. A closing candle that also confirms a replacement boundary is processed
before supersession; acceptance/return evidence at that same close remains recorded.
Superseded boundaries and expiration end active break observations. These are observations, not orders.

Potential selling/buying absorption requires equal-level momentum disagreement and expanded relative
volume. Potential selling/buying exhaustion requires regular divergence, contracting relative volume,
and an observed rejection wick. These rules expose measured facts plus three competing explanations,
always unconfirmed and without an invented probability. They cannot establish participant intentions.
Trend and volatility are separate dimensions; disagreement between higher/lower trends is explicit.

### Evidence, replay, and API

The typed immutable snapshot carries workspace/symbol/source, UTC observation time, both frames,
quality/freshness, structure/regimes/momentum/volume/deviations/patterns, supporting and contradictory
evidence, hypotheses, warnings, engine/config versions, and exact input hash. Evidence has a stable ID,
kind (observable/calculated/pattern/contradiction), exact values, candle IDs, open timestamps,
timeframes, and availability timestamps. Facts, calculations, detected patterns, explanations, and
later outcomes remain separate. All referenced candles closed no later than the snapshot.

```txt
GET  /market-research/configuration
POST /market-research/snapshots
GET  /market-research/snapshots?workspace_id=...&symbol_id=...&source_id=...
GET  /market-research/snapshots/{id}?workspace_id=...
POST /analysis-runs/{id}/research-snapshot?workspace_id=...
GET  /analysis-runs/{id}/research-snapshots?workspace_id=...
POST /market-research/replay
POST /market-research/snapshots/{id}/outcomes?workspace_id=...
GET  /market-research/snapshots/{id}/outcomes?workspace_id=...
```

Creating a snapshot requires `workspaceId`, `symbolId`, `sourceId`, `observationAt`, and optional
`configuration`. Omitted configuration uses server defaults. Analysis linking requires a completed
final-candle run with an explicit source and matching lower timeframe; observation time is
`analysis.end_time + lower timeframe duration`. This also works for existing historical replay runs.
Replay accepts the same input plus `endAt`, `stepCandles` (1–100, default 1), and `maxObservations`
(1–25, default 10). It reuses the same engine/service and processes a bounded prefix atomically;
repeat identical requests reuse identities. Future observation/end times are rejected. No second
backtester or automatic real-time research scan hook is introduced.

Reads require existing analysis-read permission; writes additionally require analysis-write.
Identity workspace access and explicit source/workspace checks apply. List reads cap at 25.
Creation and replay run synchronously, bounded to two windows of at most 1000 candles each per
snapshot. There are no external requests, new queues, or unbounded in-memory streams.

Outcomes accept `horizonCandles` (1–500, default 12) and an explicit `evaluatedAt`. Both original
frames must be READY. Future evaluation begins at the first lower-timeframe open at/after the
snapshot, includes exactly the requested complete finalized horizon, and must close by evaluatedAt
and wall clock. Missing, invalid, or conflicted future history prevents evaluation. A unique
snapshot/horizon/evaluation-version key and transaction lock prevent duplicate outcomes. Outcomes
record later price range, final close/change, and level-maintained/new-close/recovery/unresolved
labels separately; original research remains immutable. Inactive (invalidated/expired) patterns at
observation time are listed in `excludedPatternIds`, rather than receiving fresh outcome labels.
Each evaluated pattern records `statusAtObservation`. The pure evaluator, like the service, rejects
a shifted horizon that omits the first eligible future interval. No probabilities, optimization, or
execution
metrics are inferred. Later corrections do not rewrite an already persisted outcome.

### Tests and deferred acceptance

Added synthetic unit tests cover structure/confirmation, all six divergence relationships across
four oscillators and negative cases, oscillator conflict, lifecycle, PPO, volume/statistics/bands,
regimes, quality gaps, MTF alignment/future exclusion, identity/evidence, and separate outcome scope.
Disposable-DB integration tests cover immutable storage, changed inputs/revision, workspace/source
isolation, bounded/deduplicated API replay, existing-analysis/replay audit links, disabled writes,
and mature/missing future horizons. Additional regressions cover boundary-zone ambiguity,
consecutive acceptance, replacement-boundary close ordering, expiration, earliest provisional-pivot
invalidation, shifted outcome horizons, and inactive-pattern exclusion. Frontend fixtures cover
final-candle chart cutoffs, future pivot exclusion, disabled behavior, mocked historical intelligence
interactions, cancellation on snapshot switch/exit, and stale outcome response isolation.

No tests, builds, lint/type checks, migrations, runtime acceptance, or deployment were run, per user
instruction. Formatting edits are not verification. Phase 1 and Phase 2 remain unverified and must
not be called production-ready. When explicitly authorized, use a **local disposable** PostgreSQL
URL with a database name containing `test`; the research integration fixture rejects remote targets:

```sh
cd apps/api
.venv/bin/pytest app/tests/unit/test_market_research.py
TEST_DATABASE_URL=postgresql://user:password@localhost:5432/quantrift_test .venv/bin/pytest app/tests/test_market_research_integration.py app/tests/test_disposable_db_validation_integration.py
```

The integration fixture migrates only its disposable target. Never use production Neon. Repository
checks are `make api-check`, `make web-check`, and Go `go test ./...`; run them only after authorization.
Frontend checks can run through `npm run test:e2e -- tests/e2e/market-research.spec.ts` in `apps/web`
with the existing mocked Playwright setup. See `integration-tests.md` for environment preparation.

Manual acceptance, also pending: validate migration on disposable Postgres; enable the feature;
prepare same-source 5m/1h history; construct a 10:35 snapshot and confirm no 10:00-hour candle appears;
inspect all pivot/confirmation references; repeat creation/replay and confirm stable IDs; introduce a
missing interval and verify withholding; evaluate a mature future horizon and confirm the original
snapshot is unchanged; inspect the terminal's timestamp/cutoff and uncertainty; confirm manual scans
and Phase 1 ingestion remain unaffected. Existing historical case matching, probability estimation,
and realistic simulation remain separate future work.

### Phase 2 changed-file inventory

New backend files (paths relative to `apps/api`):

- `app/modules/market_research/`: `__init__.py`, `configuration.py`, `schemas.py`, `series.py`,
  `evidence.py`, `fingerprint.py`, `quality.py`, `structure.py`, `lifecycle.py`, `divergences.py`,
  `patterns.py`, `momentum.py`, `measurements.py`, `volume.py`, `hypotheses.py`, `engine.py`,
  `models.py`, `repository.py`, `service.py`, `outcomes.py`, `routes.py`.
- `app/modules/indicators/ppo.py`, `app/modules/indicators/statistics.py`,
  `app/modules/market_regimes/research.py`, `app/modules/outcomes/research.py`.
- `alembic/versions/202612061600_add_market_research.py`,
  `app/tests/unit/test_market_research.py`, `app/tests/test_market_research_integration.py`.

Modified backend files: `.env.example`, `app/config.py`, `app/main.py`, `app/db/models.py`,
`app/modules/indicators/macd.py`, `app/modules/advanced_features/swing_structure.py`, and
`app/tests/test_disposable_db_validation_integration.py`.

New web files (relative to `apps/web`): `src/lib/market-research/{types,chart,presentation}.ts`,
`src/components/terminal/{ResearchIntelligencePanel,ResearchFramePanel,ResearchEvidenceList}.tsx`,
`src/components/terminal/useResearchIntelligence.ts`, `tests/e2e/market-research.spec.ts`, and
`tests/e2e/fixtures/researchFixtures.ts`.

Modified web files: `src/components/terminal/{AnalysisPanel,TerminalChart,TerminalWorkspace}.tsx`,
`src/components/terminal/useTerminalWorkspace.ts`, `src/lib/terminal/types.ts`, and
`app/terminal/terminal.css`.

Documentation: this document, `indicator-engine.md`, `pattern-engine.md`, `market-regimes.md`,
`timeframe-aggregation.md`, `outcome-evaluation.md`, `apps/web/docs/research-terminal.md`,
`docs/project-state.md`, and `docs/_local/current-session.md`. Prior local notes are preserved.

## Phase 3 asynchronous historical research

Larger snapshot-based historical replay now uses the existing persistent queue and experiment
lifecycle under `backtest_experiments/research`. The Phase 2 bounded synchronous replay API remains
available and unchanged. Batch-scoped frame caching reuses identical inputs without changing snapshot
values or availability rules; it is never a latest-state historical reconstruction. Versioned outcome
definitions extend the existing immutable outcome table, and separate membership records make every
aggregate traceable. See [Backtest Experiments](backtest-experiments.md#phase-3-snapshot-based-historical-experiments)
for dataset identity, checkpoints, cancellation/recovery, statistical assumptions, worker configuration,
API/export contracts, migration `202612062000_historical_research`, and unexecuted acceptance checks.

## Historical AI research assessment lifecycle

Phase 4 `ai_research` reads a saved immutable Phase 2 snapshot after deterministic research exists.
It does not change analysis-run state, deterministic classifications, scheduled scans or monitoring.
An explicit authenticated request creates/reuses a workspace-scoped assessment, then the existing
job worker executes `research.assess` on `research_assessments`. Compact/detailed specialist
interpretations, consolidation, contrarian review, independent review and deterministic evidence
checks precede publication. Cancelled/failed/blocked/incomplete runs expose no reviewed conclusion.
Role checkpoints resume only when inputs match; unknown provider completion requires explicit
reassessment. Modes/cutoffs/context and all usage/version metadata remain inspectable.

See [the Phase 4 runbook](llm-reasoning.md#phase-4-historical-ai-research-assessments) for configuration,
API contracts, temporal rules, quota accounting and pending acceptance checks. This capability is
disabled by default and remains unverified alongside Phases 1–3.


Phase 5 adds an explicitly requested historical conversational interface over existing snapshots,
completed experiments and saved assessments. It cannot mutate these artifacts or start replay,
specialist generation or execution. Context versions, temporal memory, scoped read-only tools,
validated citations, worker operations and unverified acceptance are documented in
[the AI runbook](llm-reasoning.md#phase-5-conversational-historical-research-copilot).

## Phase 6 historical simulation references

The opt-in Paper Lab consumes existing source-scoped finalized candles and immutable research
artifacts. It does not alter analysis runs, signals, research observations, statistical experiments
or reviewed AI assessments. A manually authored decision can reference an eligible snapshot,
completed historical experiment, completed as-of assessment and observational paper plan. Each
reference is checked at the explicit historical decision clock; reviewed analysis does not authorize
any transaction. Optional links remain separate from deterministic virtual accounting events.

The trace is snapshot / experiment / assessment → original user decision → simulated transaction
and ledger → historical valuation → separate retrospective review and existing journal review.
Completed findings remain immutable. No live candle hook creates simulation decisions or model
calls. The native decision interface filters candles to the replay clock and omits the terminal's
live market panel. Missing or changed pinned history suspends accounting instead of substituting
later prices. Details, APIs, worker lifecycle, formulas and deferred verification are in
[Historical Paper Lab](backtest-experiments.md#phase-6-historical-paper-lab).



## Phase 7 release verification record

The latest instruction reserves testing/builds for the owner. This source hardening pass did not
execute migrations, application tests, lint/type checks, builds, providers or acceptance workflows.
Earlier implementation statements remain unverified. Shared candidate changes address disposable
DB/env isolation and queue lease/terminal persistence; they do not establish numerical, temporal,
security or end-to-end correctness. See the authoritative
[release runbook and verification matrix](../../../docs/deployment.md#phase-7-release-runbook-and-readiness-record)
for source defect references, environment observations, pending commands and controlled staging gates.

## Native chart observations

The opt-in [native Indicator Studio](native-indicator-studio.md) reuses confirmation-aware Phase 2
detectors and immutable snapshots. Optional versioned native evidence records calculation settings,
selected readings and exact input manifests without changing original Phase 2 formulas. UI preferences
remain editable private resources; saved research stays immutable. Runtime acceptance is pending.

## Scheduled historical discovery

The disabled [historical research scanner](scheduled-research-scanner.md) reads canonical native
indicator evidence through bounded durable checkpoints. It creates no live signal/action-plan run;
selected findings can explicitly become existing immutable native research snapshots. Discovery and
notification delivery have independent queue identities and ownership fencing. Runtime is unverified.
