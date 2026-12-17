# Live Runtime Operations

The Python live runtime consumes non-Binance subscriptions and writes provider messages through the same
`LiveService.ingest_provider_message` boundary used by the API.

## Processes

Run the subscription worker:

```sh
cd apps/api
python -m app.workers.live_feed_worker
```

Run the stale monitor:

```sh
cd apps/api
python -m app.workers.live_stale_monitor
```

Both require `DATABASE_URL`.

## Runtime Settings

```txt
LIVE_FEED_PROVIDER=
LIVE_FEED_API_KEY=
LIVE_FEED_RECONNECT_INITIAL_SECONDS=1
LIVE_FEED_RECONNECT_MAX_SECONDS=60
LIVE_FEED_RECONNECT_MULTIPLIER=2
LIVE_FEED_STALE_MESSAGE_SECONDS=180
LIVE_FEED_STALE_FINAL_CANDLE_SECONDS=300
LIVE_FEED_WORKER_POLL_SECONDS=10
```

`LIVE_FEED_API_KEY` is optional unless the selected provider requires a key.

## Worker Behavior

- The live worker generates a worker id on startup.
- Subscription leases are refreshed while a stream is active.
- Provider disconnects use bounded exponential reconnect delays.
- Poll loop failures are logged and the worker keeps polling.
- Subscription stream failures mark the subscription failed without logging secrets.
- `SIGINT` and `SIGTERM` trigger graceful shutdown.
- Startup and shutdown emit `worker_started`, `worker_stopped`, `live_worker_started`, and
  `live_worker_stopped`.

## Stale Monitor Behavior

The stale monitor periodically calls the existing stale status service. It emits
`stale_monitor_started`, `stale_monitor_stopped`, and `live_subscription_stale` events.

## Health

```txt
GET /health/workers
```

The endpoint reports database state, live worker status, stale monitor availability, and Redis
configuration state. The API readiness endpoint does not require the live worker to be running.

## Still Not Implemented

This runtime does not add broker execution, auto-trading, alerts, news correlation, UI, copy/social
trading, or LLM calls.

## Continuous Binance monitoring (Phase 1)

Binance streaming belongs to the Go worker. The Python live worker excludes Binance candidates
and leases; it remains available for mock and other Python providers. There is no second Python
Binance WebSocket client. Market monitoring uses the existing Python market-scan worker as its
coordinator, including when users are offline. Monitoring is disabled by default.

Apply Alembic revision `202612061200_market_monitoring` before starting the updated API/workers.
It adds `market_monitoring_configs` (one configuration per workspace) and a nullable unique
`scheduled_scan_runs.candle_key`. Existing manual scans and research artifacts retain their contracts.
No migration was applied during implementation.

From the repository root, on a development database:

```sh
docker compose up -d postgres redis
docker compose --profile workers build api web go-market-worker market-scan-worker
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m app.cli seed
BINANCE_MONITORING_ENABLED=true docker compose --profile workers up -d api web go-market-worker market-scan-worker
```

Development Compose explicitly scopes both `DATABASE_URL` and `DIRECT_URL` to its local Postgres,
so migration commands cannot inherit a remote direct URL from an API environment file.
The seed command prepares existing engine/strategy defaults; it does not configure monitoring.
The `market-scan-worker` service is the sole scanner in Compose. The general supervisor no longer
also starts `market_scans`. Production operators should supply their normal database/auth settings
and apply migrations through their deployment process. The development override remains compatible:
add `-f docker-compose.yml -f docker-compose.dev.yml` to Compose commands when needed.

Compose reads `BINANCE_MONITORING_ENABLED` from the shell or root `.env` for both API and workers.
Putting it only in `apps/api/.env` does not override Compose's explicit environment entries.
For native processes, set it in `apps/api/.env` or the worker environment. Required processes are:

```sh
cd apps/api
BINANCE_MONITORING_ENABLED=true MARKET_SCAN_WORKER_ENABLED=true \
MARKET_SCAN_WORKER_POLL_SECONDS=10 .venv/bin/python -m app.workers.market_scan_worker
```

In another shell:

```sh
cd apps/go/market-worker
MARKET_WORKER_ENABLE_LIVE_STREAM=true MARKET_WORKER_MODE=jobs \
MARKET_WORKER_LIVE_STREAM_CLAIM_BATCH_SIZE=60 go run ./cmd/market-worker
```

Both need the same `DATABASE_URL`. The API uses its existing auth/workspace permissions; these
examples do not disable authentication. No Binance credentials or trading permissions are needed.

### Select markets

Using an authenticated session with `scans.write` in the selected workspace, send:

```http
PUT /workspaces/{workspace_id}/market-monitoring
Content-Type: application/json

{
  "enabled": true,
  "mode": "manual",
  "symbols": ["BTCUSDT", "ETHUSDT"],
  "timeframes": ["5m", "1h"],
  "historyCandles": 250
}
```

For automatic selection, use the same route:

```json
{
  "enabled": true,
  "mode": "automatic",
  "maxSymbols": 30,
  "minQuoteVolume": "10000000",
  "includeSymbols": ["BTCUSDT"],
  "excludeSymbols": [],
  "refreshSeconds": 3600,
  "timeframes": ["5m", "1h"],
  "historyCandles": 250,
  "graceSeconds": 20,
  "persistPartialCandles": false
}
```

Only active Binance Spot USDT pairs are eligible. Inclusion prioritizes eligible symbols and can
bypass the volume minimum; it cannot bypass exchange eligibility, exclusions, or the symbol cap.
Stable bases and leveraged products are excluded. `stableAssets` and `leveragedSuffixes` can be
supplied to update those filters. Manual mode ignores volume thresholds but retains eligibility
checks. Unavailable manual symbols appear in `lastUniverseError` rather than receiving invented data.

This is a full configuration replacement. To pause, PUT `{"enabled": false}`. Resume by resubmitting
the desired enabled configuration. Existing candles, scans, and personal watchlists are preserved.
A separate managed watchlist stores resolved symbols, quote volumes, refresh time, and active items.
Retained members keep source IDs and subscriptions across refreshes; removed members are paused.
Managed scan configurations are visible through existing scanner APIs and execute only through
monitoring. Configure monitoring through this endpoint rather than editing its managed artifacts.

### Backfill, recovery, and analysis

REST candles first pass through `ProviderPollingService` into the managed `api_polling` source.
A second validated ingestion records a `live_feed_events` snapshot with REST source/candle IDs and
copies finalized rows into the managed `websocket_live` history. Candle rows link to that snapshot.
Analysis always specifies this live source ID. Separate sources are never implicitly merged.
Decimal values exceeding the existing numeric column precision are rejected instead of rounded.

Backfill requests cover only missing closed timestamps, with at most one bounded contiguous page
per subscription per tick. Partial REST candles do not satisfy history. Successful synchronized
checkpoints survive restarts; longer outages recover forward from the checkpoint in bounded pages.
Polling request/error rows retain recovery attempts. Retry delays grow exponentially and respect
Binance `Retry-After`, with a persisted per-workspace provider cooldown. Never synthesize candles.

The Go worker groups leased streams on one public Binance socket per worker, routes by symbol and
interval, and bounds subscription count and consumer buffers. Control messages are paced. It handles
server ping/pong, read deadlines, reconnect backoff/jitter, shared connection cooldown, expired leases,
new subscriptions during operation, pause/stop, and graceful shutdown. Buffer overflow reconnects
rather than silently discarding a finalized candle. The coordinator reconciles history after outages.
Legacy Go gap-request creation requires an explicit `pollingSourceId` pointing at an `api_polling`
source. Managed monitoring uses the coordinator's recovery path instead.

By default, monitored streams heartbeat on partial messages without storing every partial event.
Set `persistPartialCandles=true` to retain provisional candles through the existing write path.
The terminal prefers an active WebSocket source subscribed to the selected symbol and timeframe
over sample data when no source is explicitly selected. It refreshes the live chart every three
seconds and displays the forming candle when the worker persists it. Chart indicators continue to
use finalized candles. The Futures scanner and the Spot chart feed have independent configurations.
Candle writes also verify the current unexpired subscription lease inside the write transaction.
Final candles cannot be overwritten by partial data; identical finals are idempotent. Conflicts
preserve the stored final, record diagnostics, and block monitoring analysis while they affect the
required window. Inspect conflicts before taking corrective action; do not overwrite candle truth.

A fresh, gap-free 5m window of at least `historyCandles` and valid configured timeframe context is
required for automatic deterministic scanning. Analysis is pinned to that persisted closed candle.
The database-unique workspace/symbol/source/timeframe/candle key prevents duplicate scans, including
replay/restart. The coordinator holds a transaction-scoped advisory lock and an outer transaction;
existing service commits are savepoints, so scan identity, analysis, and result links commit together.
A crash rolls back unfinished work and releases locks. No LLM/news/reasoning/action-plan flags are
allowed for automatic monitoring scans. Existing explicit manual workflows retain their options.
After recovery the coordinator analyzes the latest valid window; it does not replay stale signals
for every old candle missed during an outage. 1h candles supply stored context for later strategies.

### Inspect and troubleshoot

```http
GET /workspaces/{workspace_id}/market-monitoring
GET /provider-health/snapshots?workspace_id={workspace_id}
GET /live/subscriptions?workspace_id={workspace_id}
GET /scheduled-scan-runs/{run_id}
GET /scheduled-scan-runs/{run_id}/items
GET /provider-polling/requests/{request_id}
GET /provider-polling/requests/{request_id}/errors
```

The monitoring response recalculates window freshness, even if the coordinator is down. It reports
symbol/timeframe, expected/latest stored final, last WebSocket final, last received event, missing
count, subscription status, lease, connectivity, and runtime metadata. Runtime metadata includes
recovery attempts/errors, next retry, synchronized checkpoint, last scan ID, success, and failure.
Health reads are bounded by `limit` (maximum 400) and `offset`; use `include_disabled=true`
to inspect retired subscriptions while monitoring is enabled. Existing provider-health snapshots carry monitoring state and missing counts on state/candle changes.
The existing scanner APIs expose persisted deterministic analysis and signals.

States are `READY`, `SYNCING`, `STALE`, `GAP_DETECTED`, `RECOVERING`, `ERROR`, and `DISABLED`.
Freshness follows closed boundaries per timeframe with a bounded grace period. A healthy 1h window
is not stale after five minutes. `READY` describes data availability; inspect `connected` and scan
fields separately. No scan plus `SYNCING`/`STALE`/missing counts means data is unavailable, rather than
an analyzed market with no opportunity. A failed scan is exposed independently of healthy data.

For stale subscriptions, inspect lease expiry, worker logs, Go `/readyz` and `/metrics.json` on port
8091, and `/health/workers`. Expired leases and stale Binance subscriptions can be reclaimed.
Managed failed subscriptions are retried by the coordinator. Network errors retain existing history;
scan suppression ends only when the required history is complete and fresh again.

Additional environment settings (all optional defaults):

```txt
BINANCE_MONITORING_ENABLED=false
BINANCE_MONITORING_BATCH_SIZE=60
BINANCE_MONITORING_REST_INTERVAL_SECONDS=0.25
BINANCE_MONITORING_RETRY_SECONDS=30
BINANCE_MONITORING_RETRY_MAX_SECONDS=3600
MARKET_WORKER_LIVE_STREAM_MAX_SUBSCRIPTIONS=400
```

Keep the existing `BINANCE_PUBLIC_REST_BASE_URL`, provider timeout/request-size settings, Go lease,
read-timeout, reconnect, buffer, and database-pool limits. The 400-subscription worker limit is
configurable from 1 to 1024. It is a per-worker capacity; size it to the configured workspace scope.
No retention cleanup or distributed fan-out platform is introduced in this phase.

### Automated and manual verification

Tests are implemented but were not executed, per the user's latest instruction. No builds, lint,
type checks, migration execution, database tests, or live-data smoke tests were run. An earlier
`go test ./...` attempt could not start because this environment has no `go` executable.

When verification is authorized:

```sh
make api-check
make web-check
cd apps/go/market-worker && go test ./...
cd apps/api && .venv/bin/pytest app/tests/unit/test_market_monitoring.py
```

Use a freshly created local PostgreSQL database whose name contains `test`, such as
`quantrift_monitoring_test`, for integration tests. Never point tests at production/Neon. The new
integration suites reject non-local database targets. Python fixtures migrate the disposable DB:

```sh
cd apps/api
TEST_DATABASE_URL=postgresql://trading:trading@127.0.0.1:5432/quantrift_monitoring_test \
.venv/bin/pytest app/tests/test_market_monitoring_integration.py -m integration
```

Against that migrated disposable database, the optional Go lease/restart integration test uses the
same `TEST_DATABASE_URL`; it creates and removes only its own isolated temporary schema and also
exercises finalized candle writes, conflicts, duplicates, and lease fencing. Other Go
transport tests use a local mock WebSocket server, and Python tests mock Binance responses.

Manual acceptance: configure BTC/ETH with both timeframes, inspect four synchronized markets,
wait for a new 5m close, open its scan and item IDs through the existing scanner APIs, replay its
fixture and confirm the same scan identity, stop/restart the Go worker long enough to miss candles,
and inspect recovery attempts and return to `READY`. Pause/resume monitoring and verify personal
watchlists remain intact. Public-data smoke testing is optional and requires no Binance account.
No real-money order execution, account authentication, or trading permissions are introduced.


## Phase 7 release verification record

The latest instruction reserves testing/builds for the owner. This source hardening pass did not
execute migrations, application tests, lint/type checks, builds, providers or acceptance workflows.
Earlier implementation statements remain unverified. Shared candidate changes address disposable
DB/env isolation and queue lease/terminal persistence; they do not establish numerical, temporal,
security or end-to-end correctness. See the authoritative
[release runbook and verification matrix](../../../docs/deployment.md#phase-7-release-runbook-and-readiness-record)
for source defect references, environment observations, pending commands and controlled staging gates.
