# Native Indicator Studio and historical chart terminal

Status: implemented in source, **unverified**. `NATIVE_INDICATOR_STUDIO_ENABLED=false` by default.
Phase 7 remains **NOT READY**. No application tests, integration tests, lint, type checks, builds,
migrations, live provider calls, benchmarks, deployment, commit or push were executed for this work.
Ruff formatting and Prettier formatting were applied to changed source files only.

## Inventory and reuse

The installed package and npm lockfile specify Lightweight Charts **5.2.1**. No dependency upgrade,
iframe, hosted Pine runtime or proprietary Advanced Charts assets are introduced. The controller
uses installed public pane, series, primitive, watermark, screenshot and resize APIs. Existing
TradingView attribution and third-party notices remain; the native chart also enables its logo.

Reused infrastructure includes canonical candle storage/repository, source/workspace identity,
finalized-window quality checks, native timeframe close alignment, existing rolling population
statistics, SMA-seeded EMA, true range, Phase 2 confirmation-aware structure/pattern/divergence
detectors, immutable research snapshots, authenticated RBAC, HTTP clients, React Query, terminal
shell/dialogs/resizable panels, Copilot registry/validation/provider workflow and Paper Lab pins.

Existing historical experiments, case views, assessments, research journal and virtual accounting
remain separate capabilities. Their numerical formulas and execution permissions are unchanged.
Existing Spot/recent charts and the separate Futures screener are preserved. The new Studio is an
explicit historical research mode; it does not produce current order recommendations.

## Architecture and files

| Layer | Authoritative implementation |
| --- | --- |
| Market data and dataset revision | `app/modules/indicator_studio/datasets.py`, existing candle repository and `market_research/quality.py` |
| Native calculations | `app/modules/indicators/native/{context,rolling,trend,oscillators,measurements,squeeze,regime}.py` |
| Registry, schemas and selected explanations | `app/modules/indicator_studio/{contracts,registry,narratives}.py` |
| Historical research adapter and zones | `app/modules/indicator_studio/research.py`, existing Phase 2 engine |
| Bounded request orchestration | `app/modules/indicator_studio/{engine,service,routes}.py` |
| Private profiles, drawings and current layout | `app/modules/indicator_studio/{models,persistence}.py` |
| Saved immutable evidence | `indicators/native/evidence.py`, existing `market_research` snapshot schema/service |
| Native chart lifecycle | `apps/web/src/lib/indicator-studio/{chart-controller,series,panes,overlays}.ts` |
| Studio and research UI | `apps/web/src/components/terminal/{IndicatorStudioDialog,IndicatorSettings,NativePaneSettings,NativeProfileControls,NativeObservationToolbar,NativeIndicatorLegend,NativeIntelligenceDashboard,NativeDrawingInspector,NativeSavedObservations,NativeResearchChart}.tsx` |
| Requests, cancellation and private drawing history | `useNativeIndicatorStudio.ts`, `useNativeDrawings.ts`, `apps/web/src/lib/indicator-studio/{api,identity,presentation,restore,types}.ts` |
| Terminal integration | Existing `TerminalWorkspace`, `useTerminalWorkspace`, new `ResearchTerminalChart` wrapper over unchanged legacy `TerminalChart`, `AnalysisPanel`, `ResearchCopilotPanel`, `useResearchCopilot`, `terminal/types`, `terminal.css` |
| Copilot and replay integration | `indicator_studio/copilot.py`, existing `research_copilot/{schemas,tools,prompts,gateway}`, `PaperLabNativeChart.tsx`, existing `PaperLabPanel` |
| Extension example | `app/modules/indicator_studio/range_position.py` |

Python is the canonical numerical implementation. TypeScript renders supplied numerical arrays and
manages configuration/interaction; it does not reimplement these indicator formulas. Existing legacy
browser indicators remain isolated behind the recent-chart path. No client/Python parity claim is made.

## Registry and calculation contracts

`IndicatorRegistry.register` binds a stable ID to a bounded Pydantic parameter model, numerical
calculator, warmup function, output definitions, category, inputs, compatible pane kinds, version,
quality requirements and compatibility notes. Optional `band_fill` and a selected-reading explanation
callback extend visual/narrative behavior without changing unrelated terminal modules.

Each instance has a UUID, normalized calculation parameters and separate appearance/visibility/pane
settings. EMA 20/50/100 and multiple RSI instances use the same registered modules. JSON import accepts
registered instances only. Unknown keys, versions, IDs, incompatible panes, invalid ranges, duplicate
instance/pane IDs and invalid comparison bindings are rejected. Arbitrary executable source is absent.

Calculation version is `native_indicators_v1`; profile format is `indicator_studio_v1`; saved evidence
format is `native_observation_v1`. A separate selected-zone evidence identity distinguishes immutable evidence selections without putting appearance into numerical cache keys. Numerical changes require an explicit version/compatibility decision.
There are no earlier native profile versions to migrate. Existing browser preference version 1 is
preserved separately; imports with unknown native versions are refused rather than guessed.

Numerical series share the response's ordered candle axis. Each output has one nullable Decimal per
displayed candle. Requests separately specify display and warmup ranges. Responses include dataset
identity/fingerprint, cutoff, comparison datasets, quality, calculation identity/version, required and
available history, readiness, selected/previous readings, explanation, evidence IDs and bounded overlays.

## Formula compatibility inventory

No complete QuantRift Intelligence V1–V5 Pine source or same-candle exported TradingView values was
found in the repository. The supplied formula specification is the reference for this phase. Exported
comparison evidence and original initialization details are still required before claiming Pine parity.

Native calculations run with Decimal precision 50; reused rolling statistics and the existing Phase 2
research-frame adapter retain their established precision 60. The adapter shares compatible frames
within a request while preserving its original formulas/precision rather than substituting native
variants. Chart coordinates convert to JavaScript numbers for display. Deterministic fixtures assert exact
values where appropriate and documented approximate comparisons for square roots. No measured
TradingView comparison tolerance or parity result exists.

| Indicator | Existing implementation and explicit native decision | Warmup / undefined behavior |
| --- | --- | --- |
| EMA | Existing EMA is SMA-seeded. Native default seeds the first valid source; selectable `sma_seed` reuses existing EMA. Sources include OHLC and composites. | Readiness requires period candles even though first-value recursion emits earlier values. Missing source resets state. |
| SMA | Reuses canonical rolling mean. | Full consecutive period; missing values restart the window. |
| Bollinger Bands | Reuses population rolling statistics. SMA basis, multiplier 2, period 20, upper/lower, `100*(upper-lower)/basis`, Percent B. | Period candles. Zero basis withholds bandwidth; zero width withholds Percent B; flat bandwidth is zero. |
| Trend Magic | New stateful supplied formula. CCI on HLC3, default CCI 20, SMA true range 5, multiplier 1.5; optional RMA. Nonnegative CCI takes max(up candidate, previous valid line); negative CCI takes min(down candidate, previous). | Max(CCI, ATR periods). Initialize from the applicable price candidate, never zero. Zero CCI mean deviation is explicitly assigned CCI zero. Missing prerequisites reset state. |
| MACD | Existing MACD uses SMA-seeded EMA. Native 12/26/9 supports first-value or explicit SMA seed. Line sign and histogram sign remain separate. | Readiness slow+signal−1; missing signal remains null. |
| PPO | Same shared EMA dependencies as compatible MACD; `100*(fast-slow)/slow`, signal and histogram. | Same warmup; zero slow EMA withholds output. |
| RSI | Existing Phase 2 arithmetic RSI is unchanged. Native RSI is an explicit Wilder/RMA variant, default 14. | Period+1. Flat gains/losses -> 50, no losses -> 100, no gains -> 0; missing source resets smoothing. |
| ATR | Existing ATR uses SMA true range. Native default RMA 14; SMA alternative shares compatible true-range/smoothing nodes. First TR is high−low. | Period; gaps/invalid candles are withheld by dataset quality. |
| ADX/DMI | New Wilder DM, DI, DX and ADX implementation; DI 14 / ADX 14 and historical ADX change. First directional movement is unavailable. | DI+ADX candles. Flat TR/DI sums yield zero; missing prerequisites remain null. |
| TTM Squeeze | New strict two-band BB/KC containment, SMA close center and SMA/RMA true-range KC width. Inner/middle/outer 1/1.5/2, exclusive levels 3/2/1/0. Duration counts consecutive compressed observations, including changes between compression levels. Release is separate from direction. | Full compression period; momentum requires 2*period−1. Missing prerequisites reset duration/release. Exact channel contact does not meet strict containment. |
| TTM momentum | `close - (((highest_high+lowest_low)/2 + SMA(close))/2)`, followed by rolling regression evaluated at its final position. | Endpoint regression needs a full consecutive detrended window. |
| Relative volume | Current recorded volume / mean of the **preceding** 20 completed candles, excluding current. Shared baseline with volume Z-score. | Period+1. Missing/zero baseline -> null. |
| Volume Z-score | Population Z-score against preceding completed volume observations; current is excluded. | Period+1; missing or zero deviation -> null. |
| Price Z-score | Reuses population rolling statistics with the measured observation included. | Period; constant variance -> null. |
| EMA / normalized deviation | Percentage distance from first-value EMA and `(source-EMA)/RMA_ATR`; selected periods explicit. | Max(statistics, EMA, ATR periods); zero denominator -> null. |
| ATR percentage | `100*ATR/close`, using selected ATR smoothing. | Eligible positive OHLCV and ATR warmup required. |
| Volatility percentiles | Current ATR or BB bandwidth ranked against preceding N valid measurements, current excluded. Default N=100; templates use ATR 14 / BB 20. Midrank ties count half equals; weak ties count all equals. | Period+lookback; exact consecutive baseline required, missing values reset membership. Constant baseline -> 50 midrank / 100 weak. |
| Candle anatomy | Range, absolute body, body/range, upper/lower wick/range percentages. | One candle. Zero range -> zero fractions; no participant-intention inference. |
| Recorded volume | Provider-recorded units, no directional assertion. | One eligible candle; missing volume stays null. |
| Historical structure / oscillator disagreement | Reuses Phase 2 confirmed swings, equality tolerances, structural breaks/failures and independent RSI/MACD/PPO comparisons. **These retain Phase 2 arithmetic RSI and SMA-seeded oscillator semantics.** | Configured lookback/confirmation; event and availability timestamps remain separate. Bounded overlays can omit older annotations. |
| Historical market regime | Versioned EMA 20/50/100, middle slope, Wilder DMI/ADX. Up/down require ordered EMAs, slope and matching DI with ADX threshold; low ADX -> sideways; conflicting evidence -> transition. | Max(slow+slope bars, DI+ADX), otherwise insufficient history. Actual native timeframe candles only. |
| Historical price zones | Existing confirmed pivots, fixed-anchor clustering and existing Phase 2 SMA ATR width; no change to legacy pattern formulas. | Confirmed pivots only; fewer than four zones are valid. |
| Historical range position | Registered extension example: close location in the current-and-preceding rolling high/low range. | Full period; zero range -> null. |

## Temporal integrity and price zones

Historical Studio requires an explicit UTC observation. Finalized candles must close by that cutoff;
the most recent eligible 4h close is recorded independently from the selected observation timestamp.
Four-hour values use actual 4h datasets. Missing 4h history is not synthesized from faster periods.

Comparison windows default to 4h/1h/5m. Configurable regime instances can explicitly supply broader
comparison settings through `comparison_regime_instance_id`; otherwise defaults apply. Complete
Intelligence binds its regime instance. Comparison readings also expose default native RSI/MACD,
independent timestamps, quality and disagreement; no combined predictive confidence is computed.

Gapped, stale, conflicted or invalid input windows withhold the affected chart calculations. A missing
leading warmup range can still expose individually ready calculations; readiness is explicit. Browser
response fences check scope, cutoff, finalized availability, ordering, array alignment and overlay
confirmation timing. Recent candles/signals are masked immediately when a native cutoff is requested,
including while availability/configuration is loading. Unavailable explicitly selected historical workspaces, symbols or sources fail without fallback to another dataset. Changing symbol/source/timeframe retains the
explicit cutoff; stale numerical responses are discarded. Panning never fetches beyond the cutoff.

Zone defaults: left 5, confirmation 5, lookback 300, max 4, min distinct tests 2, min separation 5,
half-width 0.35 ATR, recency half-life 75, touch/recency weights 2/2. Newest-first clustering keeps its
initial anchor fixed; membership never shifts that anchor. Closely spaced tests do not count twice.
Rank is `2*sqrt(tests) + 2*2^(-age/75)` under defaults; selected zones cannot overlap. Counts retain
high/low tests, pivot IDs, first/latest event times, boundaries and observation cutoff.

Zone widths/ranking describe the selected cutoff, so retrospective regions are explicitly identified
at that cutoff. Pivot/comparison backplots carry availability notices; failed-break markers use the
invalidation time. Per-instance overlay groups preserve configuration/appearance isolation. The canvas
shows at most four active non-overlapping zones and bounds other annotations by the configured object
budget. The saved summary contains the bounded research selection, rather than unlimited old pivots.

## Chart terminal and Studio workflow

Enable only in an authorized verification environment after schema preparation. Open the existing
terminal, retain the intended data source/market, choose an explicit historical UTC observation and
apply QuantRift Complete Intelligence in Indicators or Layout templates. The other editable templates
are Clean Price Structure, Momentum Research, Volatility Research, Statistical Research and Historical
Structure. They configure registered modules rather than duplicate calculations. Complete Intelligence
calculates auxiliary volume/ATR/percentile readings for the dashboard while initially hiding their
chart lines to keep the shared statistical pane readable; these remain configurable.

`NativeChartController` owns one multi-pane chart. Candles, volume and compatible oscillators share
time axis/crosshair. The series registry updates only affected series; theme/color/visibility/pane
changes update appearance without a numerical request. Chart type replacement only replaces the main
series. Native canvases support resize, zoom/pan, OHLC inspection, fit/reset, fullscreen, screenshot,
custom candle body/wick/border colors and linear/log/percentage scales. Non-positive price overlays
cause an explicit linear fallback for logarithmic mode. Percentage mode is restricted to main-series
views; price line overlays use independent reference values in the library, so visible price lines
cause an explicit linear fallback. Primitives use the main series conversion. Sample datasets retain
a synthetic watermark.

Pane controls add/remove/reorder/collapse/expand/resize panes and move compatible instances. Dragging
chart separators updates saved heights. Removing a pane removes its instances explicitly. Removing a
bound regime clears the comparison binding. Oscillators have separate price scales.

Canvas primitives render BB fill, historical zones, confirmed pivots, break/failure annotations,
oscillator price comparisons, cutoff and user drawings with clipping, coordinate conversion, DPR,
theme/resize handling and cleanup. Text stays on a bounded canvas. Indicators have compact legends,
current selected values, visibility/settings/remove actions, dynamic bounded parameter controls,
appearance controls, duplicate/reorder/reset and compatible pane selectors.

The resizable research sidebar offers compact/detailed deterministic explanations, per-timeframe
regimes, evidence values/settings/timestamps, zone tests, structure, disagreements and limitations.
Ordinary explanations never call an LLM. The bottom workspace reuses existing experiments, notes,
Copilot and Paper Lab navigation. Current Futures selection stays outside historical Studio.

Profiles support create/rename/update/duplicate/delete, validated JSON import/export, editable
templates and defaults. Save current layout persists private owner/workspace preferences. Profiles
capture instance settings, chart type/appearance, panes, dashboard, theme, toolbar, comparison settings, display/warmup history and
optional historical context. Restoring a saved historical context is an explicit action; it does not
silently move an active conversation or alter the chosen dataset. URL cutoffs survive reloads.

Drawing tools: crosshair, horizontal reference, trend line, rectangle/zone, measurement ruler and
text. The inspector edits text/color/coordinates, hides, locks, deletes and restores annotations.
Pointer drag moves drawings or endpoints. Escape cancels a pending interaction. Ctrl/Cmd Z and Shift Z
undo/redo session operations using current server revisions. Coordinates persist as UTC time/price,
with symbol/source/exchange/market, original research cutoff and user ownership. Points cannot exceed
their original cutoff. Deleted records are bounded tombstones; undo history is session-local and capped
at 100 operations. Older pruned tombstones cannot be restored.

## Copilot, experiments and Paper Lab

Explain in Copilot explicitly saves an immutable existing research snapshot with native manifest,
calculation versions/configuration, selected numerical evidence, regimes, zones and input revisions.
Saved observations are also browsable under the existing Research tab, with a server-side as-of cutoff and native-only filter. Restoring them applies original calculation parameters and display/warmup windows while retaining editable appearance. Original input revisions, symbol/source/market identity and the complete originally requested window
(including previously missing leading history) are checked before the chart is recomputed. Leaving a saved observation for
the current dataset revision at the same cutoff is a separate explicit toolbar action; it cannot
rewrite the saved artifact. The Copilot panel offers a separate conversation and prepares the question; sending remains explicit.
Chart changes do not switch an answer's context. Later conversation content is withheld while inspecting
an earlier chart cutoff. Citation navigation restores the native historical timeframe where applicable.

Five narrow read-only tools retrieve native definitions, readings, regimes, zones and confirmed
observations. Indicator ID or instance UUID filters and bounded paging avoid retrieving all history.
Original input revisions/conflicts are rechecked. Existing deterministic citation/numeric/scope/mode
validation remains authoritative. Missing evidence is withheld, not invented or recalculated. Routine
reads do not launch Phase 4 assessments. New native tools/references are denied by the external gateway.

Saved native observations use existing immutable snapshot/configuration references alongside
experiments and assessments. Phase 3 cohort calculations retain their original Phase 2 formulas;
Studio does not automatically evaluate native parameter grids across a cohort. No new automatic experiment or worker framework is added.
Large studies remain explicitly initiated through the existing persistent historical experiment queue
and its checkpoint/cancellation/recovery controls.

Paper Lab optionally enables the same chart/controller/registry during manual replay. The server
checks portfolio ownership, exact simulation clock, symbol/source and native timeframe, verifies pinned
fingerprints, then checks calculated input identities again. Unpinned broader timeframes are refused;
early replay history may be insufficient. Replay overlays are read-only and do not save new research
snapshots, generate decisions, change accounting, allocate funds or route orders.

## API and persistence

All native endpoints are under `/workspaces/{workspace_id}/indicator-studio`, require analysis read
permission and explicit workspace authorization. Responses are `no-store`. Personal persistence needs
a signed-in user; writes need preferences write. Saving observations needs analysis write. Ordinary
API keys do not gain personal preference/drawing access. Calculation data is authorized workspace
candle data. Profile/drawing queries and mutations always include user and workspace scope.

| Operation | Method and suffix |
| --- | --- |
| Existing saved research history (reused API) | `GET /market-research/snapshots` with `observation_at_lte` and `native_only` |
| Feature availability/resource limits | `GET /availability` |
| Typed registry / definition | `GET /definitions`, `GET /definitions/{indicator_id}` |
| Built-in templates | `GET /templates` |
| Bounded historical calculation + intelligence + overlays | `POST /calculate` |
| Save immutable selected observation/evidence | `POST /observations` |
| Current private layout | `GET/PUT /preferences` |
| Owned profiles | `GET/POST /profiles`, `PUT/DELETE /profiles/{id}` |
| Profile import/export/duplicate | `POST /profiles/import`, `GET /profiles/{id}/export`, `POST /profiles/{id}/duplicate` |
| Historical drawings / tombstones | `GET /drawings`, `PUT /drawings/{id}` |

The numerical contract uses snake_case, including nested quality/pattern records. Existing snapshot
APIs retain their existing aliases. Revision guards refuse lost profile/layout/drawing updates.
User/workspace advisory locks serialize count admission. Locked drawing geometry/deletion is refused
until unlocked; restoration uses the same active-count admission as creation.

Migration **`202612081600_indicator_studio`**, file
`alembic/versions/202612081600_add_native_indicator_studio.py`, follows
`202612081200_futures_scanner`. It adds only `native_indicator_profiles`, `native_chart_drawings` and
`native_studio_preferences`, scoped indexes/foreign keys and revision/owner constraints. There are no
duplicate candle or research snapshot tables. Existing snapshot JSON gains optional native evidence;
old snapshots remain parseable. Source-only inspection found 112 revisions, no missing parent source files, and this single leaf,
**not an executed Alembic verification**. The migration has **not been applied**. Upgrade/downgrade
must be verified against a separate authorized local disposable database before rollout. Keep the flag
off when schema compatibility is unavailable. Downgrade removes native preferences/drawings/profiles.

## Performance, cancellation and configuration

Dependencies use exact data scope, dataset fingerprint/range, cutoff, calculation version, source and
normalized parameters. Workspace/source/symbol/exchange/market/native timeframe are part of the scope.
Compatible EMA, true range, smoothing, rolling population statistics and volume baselines are shared.
Appearance, labels, pane placement and visibility do not enter numerical identities. Data revisions,
cutoffs, ranges and relevant parameter changes invalidate affected nodes; unrelated cached nodes remain.

The request-local graph reuses immutable bundles and the process-local numerical LRU enforces TTL,
entry and accounted-byte limits. It is not an indefinitely persisted configuration cache. TTL eviction
can cause legitimate recomputation. Rolling averages/statistics, extrema and regression use bounded
passes; EMA/RMA/Trend Magic maintain state within a window. No unsafe carry-forward state is reused
when seed/warmup/data scope changes. Percentiles/CCI and Phase 2 clustering remain bounded expensive
operations, admitted by a conservative work budget. Research frames share compatible core settings
within each request; zone clustering never runs on crosshair movement.

Frontend calculation changes debounce 300 ms; obsolete requests cancel and mismatched responses are
discarded. Appearance-only updates retain existing numerical data. Controllers/series/panes survive
React renders. Numerical work runs off the event loop with bounded per-process concurrency; cancellation
is checked between dependency/indicator operations. Deadlines/disconnects signal cancellation and drain
the finite worker before releasing its slot. A single dependency is not forcibly interrupted mid-loop.
Multiple API workers multiply CPU/cache budgets; the existing HTTP limiter supports configured shared
admission, while numerical cache/concurrency are intentionally process-local.

`.env.example` adds these defaults; ignored operator environment files were not modified:

```dotenv
NATIVE_INDICATOR_STUDIO_ENABLED=false
NATIVE_INDICATOR_REQUESTS_PER_MINUTE=40
NATIVE_INDICATOR_HISTORY_LIMIT=3000
NATIVE_INDICATOR_MAX_INSTANCES=24
NATIVE_INDICATOR_MAX_PANES=8
NATIVE_INDICATOR_MAX_DRAWINGS=200
NATIVE_INDICATOR_MAX_PROFILES=50
NATIVE_INDICATOR_OVERLAY_LIMIT=150
NATIVE_INDICATOR_WORKLOAD_LIMIT=20000000
NATIVE_INDICATOR_CACHE_ENTRIES=128
NATIVE_INDICATOR_CACHE_BYTES=32000000
NATIVE_INDICATOR_CACHE_TTL_SECONDS=120
NATIVE_INDICATOR_CONCURRENCY=2
NATIVE_INDICATOR_DEADLINE_SECONDS=15
NATIVE_INDICATOR_RESPONSE_BYTES=8000000
```

Request schema additionally caps display candles at 2000, warmup at 2000, periods at 500 or tighter
indicator-specific limits, comparisons at three, zones at four, and imported configurations at 100 KB.
Existing HTTP body limits also apply. Layout/drawing/profile limits are server enforced. Live data
provider access, paid calls, external integration permissions and real-account capabilities are unchanged.

## Adding a native indicator

Use the working `range_position.py` registration/calculator/explanation and its unit regression as
the concrete extension example. No terminal renderer changes were needed for its percent line pane.

1. Add a bounded, frozen Pydantic parameter class in a native module, with defaults and relationship
   validators. Reuse approved source/smoothing types; reject unknown input keys.
2. Write a pure calculator accepting `CalculationContext` and the typed parameters. Return a `Bundle`
   of named nullable Decimal series aligned exactly with input candles. Use `context.compute` with a
   stable node name and complete dependency parameters; reuse `ema`, `atr`, `statistics`, `source` and
   `smooth` when compatible. Define missing-data, seed, warmup and zero-denominator behavior.
3. Provide a registration function accepting `IndicatorRegistry`. Declare metadata, parameter type,
   calculator, warmup, typed outputs (`line`, `histogram`, `state`), units, pane compatibility and
   compatibility notes. An optional explanation consumes **selected** actual readings only; an optional
   band-fill pair uses the existing price primitive. Specialized new visual types need an explicitly
   reviewed renderer extension, not arbitrary imported scripts.
4. Call that trusted module's registration once in `default_registry()`, following the range-position
   example. The existing catalog/settings renderer consumes its definitions dynamically. Templates may
   refer to the new ID without copying formulas. No Python/JavaScript/Pine code is accepted from users.
5. Add deterministic numerical/edge/warmup and dependency-identity tests. Change calculation version
   explicitly for incompatible formula changes, update contracts/migrations if necessary, and preserve
   immutable saved evidence. Run verification only when separately authorized.

## Deferred verification and benchmark

The following commands are documentation only; none was executed for this feature. Use Python 3.12,
Node 22 and the existing local-disposable-DB safety rules. Do not use production or a shared Neon
database for tests. The integration fixture applies migrations to its explicitly authorized local
test target, so even that command requires separate migration/testing authorization.

```sh
cd apps/api
.venv/bin/pytest app/tests/unit/test_native_indicators.py app/tests/unit/test_indicator_studio.py app/tests/unit/test_native_research_boundaries.py
.venv/bin/pytest -m integration app/tests/test_indicator_studio_integration.py app/tests/test_disposable_db_validation_integration.py
.venv/bin/ruff check app/modules/indicator_studio app/modules/indicators/native
.venv/bin/mypy app/modules/indicator_studio app/modules/indicators/native
```

```sh
cd apps/web
npm run typecheck
npm run lint
npm run test:e2e -- tests/e2e/native-indicator-contracts.spec.ts tests/e2e/native-pane-lifecycle.spec.ts tests/e2e/native-indicator-studio.spec.ts
npm run build
```

The synthetic tests cover seed/smoothing/zero/missing/flat/warmup formulas, containment levels,
regression, prior-volume membership, percentile ties, dependency reuse/isolation/admission, native
4h eligibility, gap withholding, pivot timing, fixed anchors/distinct tests/ranking/non-overlap,
registry extension, version/import validation, owner/revision/restoration limits, stored evidence
revision checks, external-tool denial, saved numerical retrieval, replay clock/native/pin fences,
appearance identities, saved-setting/warmup restoration, original-dataset guards, server-side saved-history cutoffs, response fences, pane/series reuse, Studio settings/profiles and drawing flows.
Existing migration tests expect the new intended head/tables. These are added regressions, not results.

Only after explicit benchmark authorization:

```sh
cd apps/api
PYTHONPATH=. .venv/bin/python scripts/benchmark_native_indicators.py --execute --candles 1500
```

This standalone scenario creates deterministic synthetic candles, runs Complete Intelligence on one
native dataset, then repeats a cached request and changes one EMA period. It reports calculation
latency, dependency/cache counters, serialized payload size, accounted cache bytes and peak traced
Python memory; it does not measure network/database latency or establish browser performance.
Record hardware/runtime versions, cold/warm conditions and concurrent workload alongside results.
No benchmark numbers are available yet.

For authorized browser measurement, use the mocked Studio journey and DevTools/Playwright traces:
record initial load, settings-to-paint and candle-request timing, heap before/after repeated settings,
network payloads and duplicate POST counts. `.qt-native-chart-host[data-chart-objects]` exposes bounded
controller object counts for inspection. Exercise all 24 acceptance steps, including second RSI,
pane movement, drawing persistence, explicit Copilot context/citation navigation, replay and future
withholding. Provider-backed acceptance and disposable upgrade/downgrade remain separate release gates.

## Known limitations and remaining blockers

- Original Pine source and identical exported values are missing; initialization, CCI edge choices,
  TTM channel details, seed convergence and exact TradingView floating-point parity remain unverified.
- All runtime acceptance, API/TypeScript/lint/build checks, numerical/security/browser regressions,
  dependency readiness, migration upgrade/downgrade and Phase 7 release gates remain pending.
- This is bounded historical research. Missing datasets, early replay warmup, stale/conflicted data,
  work admission or response limits can withhold values. No substituted timeframe/provider is used.
- Drawing undo/redo is a bounded session history; old tombstones can expire. Panes collapse to their
  minimum height rather than a separate detached chart. Saved research is immutable; presentation
  preferences are editable and cannot rewrite original research evidence.
- No general formula editor, arbitrary custom-code runtime, proprietary TradingView drawings/assets,
  brokerage access, live allocation, automated execution or unlimited historical processing is included.
- No release-readiness or measured performance claim is established by source review/formatting.

Public API references used for source inspection: [Lightweight Charts documentation](https://tradingview.github.io/lightweight-charts/docs),
[panes](https://tradingview.github.io/lightweight-charts/docs/panes),
[plugins](https://tradingview.github.io/lightweight-charts/docs/plugins/intro),
[series primitives](https://tradingview.github.io/lightweight-charts/docs/plugins/series-primitives),
[plugin examples](https://tradingview.github.io/lightweight-charts/plugin-examples/).
The installed 5.2.1 type declarations take precedence over newer documentation APIs.

## Scheduled research integration

The subsequent [scheduled research scanner](scheduled-research-scanner.md) reuses these calculators,
cache, native chart, immutable evidence and read-only tools. It freezes each run's full native
configuration, verifies original input/quality manifests and adds a private delayed spot-research
workflow. Its unapplied `202612082000_research_discovery` revision follows this Studio revision.
Both features and Phase 7 remain unverified and disabled by default; no new runtime evidence is implied.
