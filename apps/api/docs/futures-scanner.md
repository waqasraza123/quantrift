# Binance Futures shortlist screener

The Scanner page and terminal **Futures** tab accept:

> Find me top 10 coins on Binance Futures for long and 10 for short candidates

The user's original “can i now ask this codebase to …?” wording is also accepted. This is a bounded
question interface, not general conversational trading research. Counts from 1 through 25 must match
on both sides. Unsupported requests return a validation error. A question may end with `intraday`,
`swing`, or `both`; an explicit suffix overrides the horizon control. Otherwise the selected control
applies. The one-click UI defaults to Intraday. Selecting Both returns two independent rankings:

| Horizon | Context | Setup | Maximum output |
| --- | --- | --- | --- |
| Intraday | 1h | 5m | 5 longs + 5 shorts per horizon |
| Swing | 4h | 1h | 5 longs + 5 shorts per horizon |

The historical Research Copilot links to this screener. Its historical tools, memory and as-of
boundaries remain unchanged; it does not generate live rankings. Scans require an explicit action,
use no LLM or AI credits, and place no orders.

## Universe and provenance

Only `TRADING`, `PERPETUAL`, `COIN` contracts with both quote and margin asset `USDT` are eligible.
This excludes Spot, delivery contracts, COIN-M, other settlement assets and non-crypto underlyings.
Default filters are 10 million USDT rolling 24h quote volume, at least 7 listing days, at most 10 bps
quoted spread, and an absolute reported funding-rate fraction of at most 0.001 (0.1%). Funding
intervals are not inferred or annualized. These controls are editable.

Eligible quotes must include fresh ticker, mark/funding and bid/ask observations. Missing, stale,
malformed, non-finite or crossed observations are excluded. Ranking covers the most liquid 100
passing contracts by default, with an editable cap from 20 to 100; ties use the contract symbol.
Counts, selected symbols and all exclusions are returned. This is not a claim to rank every Binance
contract. No Spot substitution, synthetic candles or padded candidate lists are used.

Public endpoints are `/fapi/v1/time`, `/fapi/v1/exchangeInfo`, `/fapi/v1/ticker/24hr`,
`/fapi/v1/premiumIndex`, `/fapi/v1/ticker/bookTicker` and `/fapi/v1/klines`. The server clock must agree
with Binance within five seconds. Each scan pins its finalized candle cutoff to Binance server time;
1h windows are reused across horizons. Each timeframe requires 160 consecutive, correctly aligned
closed candles by default, including the latest expected close. Gaps, duplicates, unordered data,
partial bars and stale windows cannot qualify. Live quotes are separately timestamped and may be
observed after the candle cutoff; this is a live scan, not an as-of historical backtest.

Protocol reference: [Binance USDⓈ-M market data](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data).

## Deterministic policy

`futures-trend-v1` reuses the repository EMA, RSI and ATR implementations. In particular RSI uses
the existing arithmetic average of gains/losses over the selected period, and ATR uses a simple mean
of recent true ranges; these are not claims of Wilder-smoothed calculations.

The context close, EMA21/EMA50 order and three-bar EMA21 slope must agree. Long setups require RSI14
between 52 and 75, a close above EMA21 within three ATR14, and ATR between 0.05% and 5% of price.
Short thresholds are symmetric (RSI25–48, close below EMA21). A positive preceding 20-bar volume
baseline and positive final-bar volume are required. No reversal strategy is included.

Score is 0–100, with the following capped contributions:

| Component | Maximum points | Full-scale reading |
| --- | --- | --- |
| Context trend | 30 | Directional EMA21–EMA50 gap / context ATR = 2 |
| Context slope | 20 | Directional three-bar EMA21 change / context ATR = 0.5 |
| Setup momentum | 20 | Directional RSI distance from 50 = 25 |
| Setup relative volume | 20 | Final volume / preceding 20-bar mean = 2 |
| Setup breakout | 10 | Close beyond the preceding 20-bar high/low range |
| Adverse funding penalty | −10 | Reported rate reaches the configured absolute funding cap |
| Spread penalty | −10 | Spread reaches the configured spread cap |

Directional RSI is RSI for longs and 100−RSI for shorts. Component points round to four decimals
before summation; the total is clamped to 0–100. Default minimum score is 40. Ties use quote volume
descending, then symbol ascending. Policy parameters are server-configurable using validated JSON,
versioned, returned and saved with each scan. Scores are research heuristics, with no calibration,
win-rate guarantee or expected-return interpretation. A horizon may return fewer candidates or none.

## Shared ingestion and saved evidence

Futures use a workspace-specific `api_polling` source with provider `binance_futures_public_rest`.
Canonical symbols have the `.P` suffix, e.g. `BTCUSDT.P`. Spot sources, symbols, subscriptions and
historical research are not repurposed. Finalized input windows pass through the existing candle
normalizer, validator, precision checks and `CandleBulkRepository`, with standard ingestion progress
and conflict handling. A workspace advisory transaction lock serializes this persistence. Conflicting
final candles abort publication and roll back the scan's writes.

`futures_scan_runs` stores workspace-scoped immutable results and manifests referencing canonical
source/symbol/timeframe windows with content fingerprints. The input-candle endpoint verifies the
original fingerprint and count; missing or changed inputs return 409. Full candle data is not duplicated
in scan JSON. The UI can reopen recent saved scans and download result/manifest JSON. Historical scans
remain explicitly expired when their live validity window ends. Run updates are blocked in PostgreSQL;
canonical data retention can make old input evidence unavailable and must not be presented as replayable.
New scans archive only the candle windows used by displayed candidates. Evaluated counts and
exclusions still cover the selected universe. The Scanner page accepts
`?workspaceId=<workspace-id>&futuresRunId=<scan-id>#binance-futures` to reopen an archived scan.

Migration `202612081200_futures_scanner` follows `202612072000_paper_lab`. It must be applied before
using scans or saved history. It adds one table, an index and an update-protection trigger; no queue
or AI role is introduced. On 2026-12-08 the owner-authorized migration chain was applied to the
configured Neon database; a separate revision read confirmed `202612081200_futures_scanner`.

## API and runtime

All routes live under `/workspaces/{workspace_id}/futures-scanner` and retain existing authenticated
workspace scope. `POST /scan` additionally requires `scans.write`:

- `GET /configuration`: availability, default controls, policy and horizon mapping.
- `POST /scan`: `{ "question": "Find me top 10 coins on Binance Futures for long and 10 for short candidates", "horizon": "both" }`.
- `GET /runs?limit=10&offset=0`: paginated summaries (limit at most 50).
- `GET /runs/{scan_id}`: saved result and input manifests.
- `GET /runs/{scan_id}/candles?symbol=BTCUSDT&timeframe=5m`: fingerprint-checked original input bars.

Responses use `Cache-Control: no-store`. JSON numeric evidence is serialized as Decimal strings.
Read routes perform no market calls. Scans have one admission per workspace per minute and two
globally per minute, enforced independently of the optional general HTTP rate limiter. Configure
`REDIS_URL` for shared admission across API workers; the memory fallback only coordinates one process.
Provider pacing is at least 100 ms between request starts per scan, with up to eight evaluation workers.
Response size, connection count and HTTP timeouts are bounded. 418/429 and regional 403/451 abort
the scan without retries; provider cooldown, including Retry-After, is process-local. Other regional
or network failures return explicit errors or per-timeframe exclusions, never Spot results.

Network collection is bounded to 40 seconds and storage/commit to 15 seconds. A collection deadline
can return a partial ranking of completed evaluations, with unevaluated contracts explicitly excluded.
`evaluated_count` counts completed evaluation attempts, including data/qualification exclusions.
An early discovery timeout or storage timeout returns an error. Client cancellation propagates through
the web proxy, cancels outstanding tasks and rolls back uncommitted persistence. Cancellation after
database commit cannot undo the completed saved scan; admission counters remain consumed.

Default settings in `.env.example`:

| Setting | Default |
| --- | --- |
| `FUTURES_SCANNER_ENABLED` | `false` |
| `BINANCE_FUTURES_REST_BASE_URL` | `https://fapi.binance.com` |
| `FUTURES_SCANNER_POLICY_JSON` | `{}` |
| `FUTURES_SCANNER_REQUEST_TIMEOUT_SECONDS` | `8` |
| `FUTURES_SCANNER_REQUEST_INTERVAL_SECONDS` | `0.1` |
| `FUTURES_SCANNER_DEADLINE_SECONDS` | `40` |
| `FUTURES_SCANNER_STORAGE_TIMEOUT_SECONDS` | `15` |
| `FUTURES_SCANNER_QUOTE_MAX_AGE_SECONDS` | `120` |
| `FUTURES_SCANNER_RESULT_TTL_SECONDS` | `60` |

Expiry is the earlier of completion of network collection plus result TTL and oldest selected quote
plus maximum quote age; storage does not extend validity. Expired quotes cannot be published.

## Owner verification pending

The existing no-tests/no-builds hold remains in force. Source has been published and the configured
Neon database migrated. Tests, type/lint checks, Futures provider calls, browser checks and deployment
remain unperformed. Added suites:

- Backend unit: `app/tests/unit/test_futures_scanner.py`.
- Disposable PostgreSQL: `app/tests/test_futures_scanner_integration.py`, plus existing migration-head checks.
- Mocked browser: `tests/e2e/futures-scanner.spec.ts`.

Before release, verify migration upgrade/downgrade/single-head behavior, source/symbol idempotency,
bulk precision and conflict rollback, archived input fingerprints, authenticated cross-workspace
denial, shared Redis admission, provider cooldown/regional errors, deadlines/cancellation and both
horizons in dark/light terminal and Scanner views. Run the repository's existing API/web checks and
authorized Binance read-only smoke acceptance. No runtime or production-readiness claim is made.
