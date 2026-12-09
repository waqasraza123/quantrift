# Research terminal

`/terminal` is the primary authenticated chart workspace. Existing overview, market, scanner,
signal detail, and journal routes remain available. The public website retains its existing theme.

## UI and charting

- Scoped dark and light themes, compact navigation, drawing toolbar, central chart, AI Analyst,
  watchlist/details panel, and collapsible analysis tabs.
- Keyboard-accessible panel dividers, fullscreen, symbol search, context menu, screenshots,
  reduced-motion support, and narrow-screen panel drawers.
- Lightweight Charts 5.2.1 uses public series, panes, markers, and series primitives. Its attribution
  link is enabled; the required notice is available through the status bar.
- Candlestick, OHLC bar, line, and area views with a separate volume pane. EMA, SMA, rolling-average
  RSI, MACD, and population-deviation Bollinger Bands are calculated from loaded final candles.
  Browser arithmetic and warmup inputs can differ from persisted backend indicator snapshots.
- Drawing tools create trendlines, horizontal levels, rectangles, and support/resistance zones.
  Drawings can be selected, deleted, undone, and redone. Moving existing anchors is not implemented.

## Existing API integration

- Real candle reads use an explicit workspace/symbol/source/timeframe. Adjacent historical windows
  load on left pan or through History, capped at ten older pages. An empty adjacent window ends
  automatic loading; this does not prove the database contains no older history beyond a gap.
- Recent final candles refresh every 15 seconds while visible. Historical views do not poll.
  This release does not implement browser WebSockets or partial-candle streaming.
- Saved watchlists reuse the scanner APIs. Favorites, layouts, drawings, and private research notes
  are stored in browser localStorage, scoped by user/workspace. Notes contain chart selection links;
  they are not immutable evidence snapshots or synchronized workspace records.
- Saved signals, analysis runs, setup zones, and evidence link back to full setup review. Scanner
  results and setup headers can open the terminal. Symbol/timeframe/source selection clears
  incompatible signal context.
- AI Analyst reads existing saved intelligence runs and generates signal analysis only on request,
  using existing permissions, grounding status, and billing. Free-form chart Q&A and visible-range
  AI analysis require a backend extension and are explicitly identified in the interface.

## Authentication

The terminal authenticates before its server bootstrap and does not mount the legacy shell's
duplicate identity/workspace consumers. Client queries are deduplicated and do not retry failures.
On session 401, the terminal cancels queries, clears the invalid first-party cookie through the
origin-protected `/api/auth/expire` route, and returns to login once. A 403 remains an access error.
This is not a repository-wide session-provider migration.

Production must build with `NEXT_PUBLIC_AUTH_MODE=session`; otherwise existing client behavior
uses direct dev-mode API reads. See `docs/deployment.md` at the repository root.

## Verification status

Tests are provided in `tests/e2e/terminal-calculations.spec.ts` and `tests/e2e/terminal.spec.ts`.
No tests, builds, browser checks, migrations, or deployment commands were run for this task,
following the user's instruction. TypeScript and targeted ESLint checks are static validation only.

Next implementation slices: authenticated streaming service; backend chart indicator series;
range-grounded Q&A; private server-persisted layouts/research with explicit sharing; anchor editing;
broader session bootstrap consolidation. No execution or autonomous trading is included.

## Phase 2 historical intelligence

The **Intelligence** analysis tab extends the existing terminal without replacing Research notes,
Evidence, or saved signals. Snapshot construction is explicit and historical; there is no LLM call,
periodic snapshot generation, directional order proposal, or change to Phase 1 scanner behavior.
`MARKET_RESEARCH_ENABLED` defaults to false on the API. No local environment was modified.

Select the symbol/source, set an observation timestamp in UTC (browser inputs retain seconds and
milliseconds), and choose higher/lower timeframes
(default 1h/5m). Advanced parameters expose the complete versioned JSON configuration. The tab can
construct a snapshot from stored candles or the selected completed analysis timestamp, read the ten
most recent saved scoped snapshots, and inspect measured context, pivots, confirmation timestamps,
divergences, statistical deviations, volume comparisons, hypotheses, and exact candle evidence.
Quality warnings distinguish “no pattern meets the rules” from “history withheld.” Probability stays
unavailable; possible absorption/exhaustion remains unconfirmed with competing explanations.

Adopting a snapshot moves the existing history window to the latest closed chart candle at that UTC
timestamp. Research mode filters chart/indicator inputs to fully closed final candles at/before the
cutoff, suppresses unrelated signal markers/zones, and displays a historical timestamp banner.
Available divergence/disagreement overlays join the **price** pivots on the existing Lightweight
Charts canvas. They are read-only evidence links, not oscillator-pane drawings or saved user drawings.
Exact RSI/MACD/PPO pivot readings remain in evidence. Invalidated, expired, future-available, and
wrong-timeframe patterns are excluded from active overlays. Standard browser indicators remain
illustrative calculations over the loaded chart window; persisted research measurements use the
snapshot's own versioned input window and are authoritative for that artifact.

Exit restores the previous chart window. The overlay toggle can disable research chart filtering,
so the immutable observation timestamp remains visible in the tab. Changing workspace/symbol/source
clears incompatible research; pending scoped requests are aborted. Adopting another snapshot or
exiting historical research also cancels pending construction/evaluation/read work. Responses must
still own the active request and match the selected snapshot before they can update the interface;
a delayed outcome list cannot overwrite a newly evaluated outcome. Existing signal/AI tabs retain
their original behavior. Do not interpret other tabs' independently loaded artifacts as historical
research evidence.

Subsequent outcome evaluation requires a separate explicit evaluation timestamp and complete future
horizon. Results display separately and never rewrite the snapshot. Patterns already invalidated or
expired at the original observation are explicitly excluded from fresh outcome labels. No historical match probabilities
or execution returns are generated. The UI has no batch replay controls; bounded replay is available
through the existing API described in
[Analysis Run Lifecycle](../../api/docs/analysis-run-lifecycle.md#phase-2-deterministic-historical-market-research).

Added `tests/e2e/market-research.spec.ts` and deterministic fixtures cover cutoff behavior, future
pivot exclusion, disabled behavior, and mocked interactions. They have **not been executed**. No
build, lint, type check, migration, browser acceptance, or deployment was performed for Phase 2.

## Phase 3 historical experiments

The **Experiments** tab adds explicit historical research within the terminal. Both research flags
must be enabled for submission/processing; defaults remain off. The form selects a bounded UTC
historical range, native timeframe pair, symbols sharing an explicit source, observation cadence,
pattern types, horizons, and chronological boundaries. Advanced versioned JSON configures filters,
sampling, sessions, sample thresholds, and original research/outcome parameters. The API additionally
supports a different explicit source for each symbol; the current form uses one shared source.

Submissions queue background jobs. Visible progress polls only the selected active experiment while
the page is visible; worker processing continues offline. Progress distinguishes processed/remaining
observations, quality exclusions, missing outcomes, and partition crossings. Cancel takes effect at a
bounded transaction boundary; failed runs can retry their durable checkpoint. Partial records never
render as completed statistics. Request ownership prevents delayed polls from replacing a selected
experiment or a newer control result.

Completed results show raw/deduplicated/sample/eligible counts, actual successes and denominators,
nominal Wilson intervals, sample-quality labels, return dispersion/percentiles, matched controls,
chronological stability, and regime/weekday/session breakdowns. Missing statistics are unavailable.
Retained overlap suppresses interval bounds and marks evidence insufficient. Confidence intervals
remain separate from deterministic confidence; historical frequency is not a future guarantee.
Large sample labels do not establish predictive accuracy.

Observation pages link immutable snapshots and separate outcome horizons. Case inspection renders
original and future windows in distinct existing Lightweight Charts canvases. Source fingerprints
must match stored artifacts; changed history withholds the affected chart. Client filtering also
prevents future candles entering the original chart and past candles entering the outcome chart.
Original supporting/contradictory evidence and hypotheses remain inspectable separately. Prior-case
retrieval compares historical features without outcome-based ranking; similarity is not probability.

Export downloads the complete configuration/statistical results plus the explicitly labeled current
observation-reference page. Additional pages are available through the API's bounded pagination.
Exports bypass response-key normalization so original artifact keys and fingerprints remain intact.
There are no new AI agents, live opportunity rankings, recommendations, or execution controls.

UI cases: `tests/e2e/historical-research.spec.ts` and
`tests/e2e/fixtures/historicalResearchFixtures.ts`. These cover disabled behavior, progress/results,
error reporting, original/future boundaries, and raw export preservation. **Not executed**: no tests,
builds, lint, type checks, browser acceptance, migrations, or deployment were run. Backend operations
and limitations: [Backtest Experiments](../../api/docs/backtest-experiments.md#phase-3-snapshot-based-historical-experiments).

## Phase 4 AI Research

Intelligence and selected historical experiment cases now include AI Research without adding a
conversational interface. Controls explicitly request compact/detailed interpretation of a saved
snapshot, choose as-of/retrospective mode and evidence cutoff, optionally select a completed
experiment, cancel work or request a new reassessment. No LLM request runs when a candle closes.
Saved history remains readable while AI generation is disabled. Requests require backend workspace
access and analysis permissions; UI state never decides authorization.

The panel shows historical quality, stage/progress, role findings, competing explanations,
contradictions, historical availability, contrarian review, independent verdict and deterministic
validation. Only completed assessments expose final conclusions. Numeric claims render authoritative
values from saved evidence paths. Evidence links expand original/subsequent record inspection;
existing snapshot overlays and separate historical outcome charts remain in use. There are no
probability scores, live calls, order controls or additional chart libraries.

API responses for this panel deliberately bypass recursive key normalization because evidence
payload keys and numeric paths must remain identical. Runtime shape/scope guards, abort ownership,
selected-history identity and response-version guards reject malformed/stale/cross-snapshot results,
including delayed responses following cancellation. Provider-unavailable and review/budget failures
remain explicit. Source formatting was applied; browser/type/build checks were not run.

Backend settings, API and worker commands: [Phase 4 runbook](../../api/docs/llm-reasoning.md#phase-4-historical-ai-research-assessments).

## Phase 5 historical Copilot

The Copilot tab adds persistent user-owned research conversations, explicit snapshot/mode/cutoff
context versions, saved history, safe Markdown, progress-only SSE with status fallback, cancellation,
explicit retries, editable educational preferences and bounded JSON history exports. Follow-ups
inherit the selected historical context. Context changes never silently select live data; switching
back from retrospective to as-of excludes prior-mode messages, summaries and tool receipts from
model input. Earlier context messages are available only through an explicitly labeled history toggle.

Responses expose validated citations, authoritative numerical paths, cohort success/denominator
counts, interval eligibility, baseline/chronological evidence, competing explanations and saved
Phase 4 critical findings. General education is labeled separately. Prior AI text is not research
truth. Critical statistical warnings remain visible regardless of preferences.

A citation first opens an inspector identifying the stored historical target. Explicit confirmation
navigates to the authorized symbol/source/native timeframe and highlights the actual stored candle
or existing pattern overlay, preserving the conversation context and existing future-candle filtering.
The model cannot supply arbitrary coordinates. Chart history unavailable from the current source
remains missing. No additional chart library, model HTML execution or real-money controls are added.

Generation and external integration are disabled by default. Saved conversations remain readable
when AI is disabled. No new seven-role analysis is launched by chat. Full settings, typed tool/API
contracts, leases/accounting/retention/security limits and deferred acceptance instructions are in
[the existing AI runbook](../../api/docs/llm-reasoning.md#phase-5-conversational-historical-research-copilot).
Mocked browser regressions are in `tests/e2e/research-copilot.spec.ts`; they have not been run.

## Historical Paper Lab

The Paper Lab terminal tab opens a dedicated historical simulation workspace. It replaces the live
market header, scanner and current-price panel while active. Existing Lightweight Charts displays
only finalized native candles closed by the selected replay clock; equity/drawdown charts use saved
completed simulation measurements. Numeric accounting remains exact decimal strings; chart-only
Number conversion is approximate and labeled. Future candles are filtered on the backend and again
in the client. Existing source/symbol metadata remains available for explicit dataset selection.

Users create virtual USDT portfolios, choose historical boundaries and source-scoped symbols, enter
hypothetical costs, wait for bounded preparation, then explicitly step replay. Manual quantities and
original reasoning are required; the interface does not prefill AI transaction proposals. It exposes
virtual cash/holdings/equity, original evidence, transactions/fees/ledger, completeness warnings,
pause/cancel, independent reset versions, compatible completed baselines and paginated JSON exports.
Historical review and user assertions are separate from original notes. Completed simulations can
open an explicitly retrospective Copilot conversation, using existing accounting/usage limits.
Simulation citations identify their target before navigation; they never select arbitrary prices.

Polling and mutations use abort controllers, request identities, clock checks and workspace/run
response epochs. Switching versions/workspaces discards stale responses. Browser disconnects do
not cancel an already requested bounded server job; saved clock/accounting resumes on reopening.
The displayed histories are bounded to 100 records and recent portfolio/run pages; complete data is
available through paginated APIs/exports. No auto-play, real funds or order execution is provided.

Backend details and feature/default configuration are in
[the Paper Lab runbook](../../api/docs/backtest-experiments.md#phase-6-historical-paper-lab).
`tests/e2e/paper-lab.spec.ts` adds mocked regression scenarios; tests/builds/type checks and browser
acceptance remain unexecuted. Implementation is not a production-readiness claim.

## Native Indicator Studio (source implementation, unverified)

The existing terminal now has an opt-in historical native mode with registry-driven indicators,
Indicator Studio, multi-pane rendering, persistent private profiles/drawings, deterministic intelligence
and explicit Copilot/Paper Lab integration. Lightweight Charts remains at 5.2.1; no Pine runtime or iframe
is introduced. `NATIVE_INDICATOR_STUDIO_ENABLED=false` remains the default. The new migration is unapplied.

The [native Studio guide](../../api/docs/native-indicator-studio.md) is authoritative for architecture,
formula compatibility, extension registration, API/persistence/resource limits, known limitations and
exact deferred verification/benchmark commands. Existing recent-chart browser formulas remain separate.

## Scheduled historical discovery and inbox

`/terminal/research-scanner` provides disabled-by-default scheduled/manual public spot research,
coverage/frame readings, descriptive observations, native chart/evidence details, saved notes and a
private notification inbox. The existing notification page links its owner-scoped unread count. Full
terminal links preserve `researchDiscovery`, source and historical cutoff; charts verify original
inputs and reuse the same native component/themes. Explicit saved context opens Copilot, compatible
experiments or manual Paper Lab without starting paid research or virtual decisions. See the
[research scanner guide](../../api/docs/scheduled-research-scanner.md) for API/configuration,
limitations and unexecuted browser verification commands.
