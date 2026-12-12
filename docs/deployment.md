# Deployment

This project now has production-oriented Docker images for the FastAPI API and Next.js web app.
Production secrets must be injected by the deployment platform, never baked into images.

## Production domain

The canonical web origin is `https://www.quantrift.live`. The apex domain
`https://quantrift.live` redirects to it. Set these Production variables in the corresponding
Vercel projects and use the same API settings for the billing worker:

| Project | Variable | Value |
| --- | --- | --- |
| Web | `NEXT_PUBLIC_SITE_URL` | `https://www.quantrift.live` |
| Web | `NEXT_PUBLIC_AUTH_MODE` | `session` |
| Web | `NEXT_PUBLIC_API_BASE_URL` | `https://ai-trading-agent-api.vercel.app` |
| Web | `WEB_API_PROXY_BASE_URL` | `https://ai-trading-agent-api.vercel.app` |
| API and billing worker | `AUTH_PUBLIC_WEB_BASE_URL` | `https://www.quantrift.live` |
| API | `CORS_ALLOWED_ORIGINS` | `https://www.quantrift.live,https://quantrift.live` |

Redeploy the web and API projects after saving environment changes, and restart the billing
worker. `NEXT_PUBLIC_SITE_URL` is used for canonical metadata, social previews, robots, and
sitemap URLs. `AUTH_PUBLIC_WEB_BASE_URL` controls verification/invitation links and Stripe
checkout/portal return URLs. Keep `NEXT_PUBLIC_API_BASE_URL` and `WEB_API_PROXY_BASE_URL` pointed
at the deployed API origin. Local environment examples retain localhost URLs.

Set `NEXT_PUBLIC_AUTH_MODE=session` before building the web deployment. If it is absent at
build time, browser code falls back to dev mode and sends GET requests directly to the API
without the first-party session. Changing runtime settings alone does not update that bundle.
In session mode, browser requests use `/api/backend/...` on the web origin, where the server
forwards the HttpOnly cookie as a bearer token to the API. Sign in again on the canonical
`www` hostname after changing domains; session cookies are scoped to the hostname that set them.

For sandbox billing on the production domain, keep `STRIPE_LIVE_MODE=false` and use sandbox
keys, prices, and portal configurations. Register the snapshot webhook destination directly at
`https://www.quantrift.live/api/stripe/webhook` and store that destination's signing secret in
`STRIPE_WEBHOOK_SECRET`. See [the billing runbook](billing.md) for events and worker setup.

## Database readiness and December 10, 2026 findings

- `/health/live` measures the HTTP process. `/health/db` checks database connectivity via the
  application pool. `/health/ready` also checks the market-session and data-quality columns used by
  historical research. A reachable database with an incompatible schema returns HTTP 503 with
  `reason: schema_incompatible`. This is a targeted readiness check, not a full schema audit.
- The configured Neon database was inspected in explicit read-only transactions. Its Alembic head
  was `202612081200_futures_scanner`. The pre-existing pending revisions were
  `202612081600_indicator_studio` (three native Studio tables) and
  `202612082000_research_discovery` (three discovery tables and queue/notification constraints).
  Draft fixes add `202612101200_market_sessions` and `202612101230_data_quality`. None were applied.
- Cold pooled Neon checkout was 4.23–4.61 seconds and direct checkout was 4.52 seconds. Warm
  independent checkout with pre-ping took 0.74–1.03 seconds without pool contention. Once checked
  out, warm repeated statements in the same transaction took 0.24–0.28 seconds. PostgreSQL reported
  0.014–0.022 ms on `SELECT 1` and 0.026–0.029 ms on a bounded active-symbol sample.
  This measures client round trips from the development machine, not production endpoint p95.
- The original Futures storage phase has a 15-second budget. It acquires a workspace advisory lock,
  issues at least two SQL statements per symbol, then writes candle windows and commits. At the
  measured latency a large scan can exhaust the storage budget before candle persistence.
  The specific 108-second request has no stage trace, so lock wait, acquisition, cancellation
  cleanup, and proxy timing cannot be apportioned. Keep the scanner disabled during this work.
- Starter setup runs a sequence of 22 checkpoints, with builder operations that can commit before
  the checkpoint. Retries now include an expected step, poll leased work through GET, and pause on
  failures. A full follow-up should unify durable step ownership with writes or move the operation
  onto the existing job queue. An interrupted step can leave committed artifacts to reconcile.

| Table | Observed differences from the runtime model before the fixes |
| --- | --- |
| `market_session_contexts` | The applied 20260502 migration created `reference_time`, `timezone` and `metadata_json`. Missing `context_time`, `timezone_name`, `context_json` and `confidence_score`. Legacy session region, market type, open/weekend, summary and overlap metadata are retained. The draft handles legacy labels, matching analysis-run nullability and signal delete behavior. Existing analysis-run/version uniqueness can still prevent separate run and signal contexts for that version. |
| `data_quality_runs` | Missing `candle_count`, `summary_json`, `quality_version`, `error_message` and `live_subscription_id`. Legacy columns are `checked_candle_count`, `summary` and `metadata_json`. The draft adds the requested contract and preserves legacy values. The database score is `numeric(6,5)` versus model `numeric(5,4)`. |
| `data_quality_findings` | Legacy `expected_value`, `observed_value`, `live_subscription_id`, `source_id`, `symbol_id`, `timeframe` and `timestamp`. Existing widths differ for finding type, severity and message. |
| `intelligence_dataset_exports` | Missing `export_format`, `item_count`, `requested_limit` and `summary_json`. Existing legacy columns are `content_json`, `dataset_type`, `description`, `manifest_json`, `name`, `record_count` and `storage_mode`. |
| `intelligence_dataset_export_items` | Missing `analysis_run_id`, `item_json`, `redaction_json`, `sequence_number` and `signal_id`. Existing legacy columns are `record_json`, `record_key`, `redaction_warnings_json`, `source_id` and `source_type`. |
| `operator_playbooks` | Missing `is_enabled`, `priority` and `rules_json`. Legacy `is_active`, `metadata_json`, `recommended_actions_json`, `severity`, `trigger_rules_json` and `workspace_id`. Key, name and version widths differ. |
| `operator_playbook_evaluations` | Missing `input_json`, `playbook_id`, `rationale`, `recommendation_type`, `result_json`, `subject_id` and `subject_type`. Legacy `evidence_json`, `matched`, `playbook_key`, `playbook_version`, `recommended_actions_json`, `severity`, `source_id`, `source_type`, `summary`, `title` and `updated_at`. Status width differs. |
| `safety_policy_sets`, `safety_policy_evaluations` | Created by an applied migration and present without runtime ORM models. No deletion is proposed. |

The comparison covers public tables, mapped columns, nullability and column types. It is not an
exhaustive trigger, privilege or policy comparison. The expanded [catalog inventory](schema-catalog-drift.json)
also covers defaults, identity/generated columns, primary and foreign keys, unique and CHECK
constraints, standalone indexes, validation state and native enums. It records 220 live public
tables, 226 tables after a local replay to the proposed head, and 223 ORM tables. Neon and local
replay to the live revision had identical catalog definitions in this comparison. There are no
runtime ORM tables or mapped columns missing after the proposed head. Remaining differences are
recorded individually, including preserved legacy fields, server defaults, migration-only
integrity constraints, and equivalent definitions with different names.

The final revision is `202612101300_legacy_contracts`. It preserves export and playbook legacy
fields and backfills confirmed equivalents. Legacy export payloads stay stored outside the JSONL
download path until redaction can be established. Unknown market-session confidence and legacy
evaluation recommendations are SQL NULL. Global and workspace playbooks have separate unique
indexes. Older app versions that write these contracts need a controlled cutover.

The readiness probe covers required shapes in market sessions, data quality, dataset exports and
operator playbooks. Studio and scheduled discovery remain feature-gated. Their unapplied downgrade
paths reject dropping saved data. Starter lease acquisition uses a short transaction. Each of the
22 checkpoints commits its writes and progress together; internal service commits release
savepoints. Browser progress is bounded, a busy lease is polled with GET, and terminal tools
remain mounted while optional samples and evidence load. A durable queue conversion would require
operating the worker in interactive development and migrating existing lease ownership. The
current bounded workflow resumes from the last committed checkpoint after lease expiry.

| Stage | Earlier read-only Neon probe | Current read-only Neon probe |
| --- | ---: | ---: |
| Cold pooled acquisition | 4.23–4.61 s | 5.99 s |
| Warm acquisition including pre-ping | 0.74–1.03 s | 0.73–0.96 s |
| Warm SQL round trip in the transaction | 0.24–0.28 s | 0.240–0.248 s |
| PostgreSQL execution of bounded symbol read | 0.026–0.029 ms | 0.027–0.036 ms |
| Application serialization of returned IDs | Not separately timed | 0.026–0.067 ms |
| Transaction completion (read-only rollback) | Not separately timed | 0.238–0.248 s |

On disposable loopback PostgreSQL, synthetic-account ASGI medians were 1.49 ms for liveness,
3.29 ms for readiness, 5.75 ms for `/auth/me`, 23.03 ms for workspace context and 22.82 ms for
symbols. The latter three ran one, two and two SQL statements respectively, with billing off and
a recent heartbeat. Loopback timings do not establish the remote acceptance target. Terminal
bootstrap uses workspace context and symbols concurrently, and reuses a loaded analysis run
for chart evidence. Dataset writes skip two redundant refreshes, and default playbooks use a
batch upsert and read. The generic notification adapter path still holds its transaction across
delivery. Research delivery already commits its attempt receipt before calling the provider, and
registration commits the account before email delivery.

### Isolated Neon verification

1. In Neon Console, select the QuantRift project, open **Branches → New branch**, choose the
   production parent, name the branch `quantrift-runtime-verification`, and choose **Schema only**.
   Create a dedicated read/write compute. Confirm its direct endpoint differs from every
   production endpoint. [Neon branch instructions](https://neon.com/docs/manage/branches)
2. On the new branch only, create the role `quantrift_test_owner` and a new, empty database
   `quantrift_test` owned by that role. Use the new database for automated tests because the
   test fixtures migrate it and truncate application data. Use the direct compute connection
   string, and set its only query parameter to `ssl=verify-full` for the asyncpg test harness.
   [Neon databases](https://neon.com/docs/manage/databases)
3. With the Console SQL editor pinned to the newly created database and test role, create the
   authorization marker below. Replace `<direct-development-host>` with the exact direct hostname.
   Keep saved credentials in the ignored test env file.

```sql
CREATE SCHEMA quantrift_test_guard;
CREATE TABLE quantrift_test_guard.authorization (
    endpoint text PRIMARY KEY,
    database_name name NOT NULL,
    database_role name NOT NULL
);
INSERT INTO quantrift_test_guard.authorization
VALUES ('<direct-development-host>', current_database(), current_user);
```

From the repository root, copy `apps/api/.env.neon-test.example` to
`apps/api/.env.neon-test`. Set `TEST_NEON_DATABASE_URL` and `TEST_NEON_APPROVED_ENDPOINT` to the
new database connection and direct hostname. Set `TEST_NEON_PROTECTED_ENDPOINTS` to the comma-separated
production endpoint hostnames. The harness also blocks the configured API env file's endpoints and
treats each pooler hostname as an alias for its direct endpoint. It verifies the marker in a
read-only transaction before any migration or test fixture can write.

```sh
cd apps/api
set -a
. ./.env.neon-test
set +a
unset TEST_DATABASE_URL
.venv/bin/python -m pytest -q \
  app/tests/test_historical_artifacts_integration.py \
  app/tests/test_auth_email_verification_integration.py \
  app/tests/test_market_research_integration.py \
  app/tests/test_research_scanner_integration.py \
  app/tests/test_research_copilot_integration.py \
  app/tests/test_paper_lab_integration.py \
  app/tests/unit/test_native_indicators.py
DATABASE_URL="$TEST_NEON_DATABASE_URL" PYTHONPATH=. \
  .venv/bin/python scripts/benchmark_database_reads.py
```

For interactive API verification, start from an empty working directory so the production-linked
API env file is never loaded. Pass only the isolated configuration to the API. Use the mocked
auth/email and research providers from the test suites for account and delivery verification.

```sh
quantrift_api_dir="$PWD"
quantrift_run_dir="$(mktemp -d)"
(
  cd "$quantrift_run_dir"
  DATABASE_URL="$TEST_NEON_DATABASE_URL" DIRECT_URL= AUTH_MODE=session AUTH_ENABLED=true \
  AUTH_EMAIL_PROVIDER=disabled BILLING_ENABLED=false FUTURES_SCANNER_ENABLED=false \
  "$quantrift_api_dir/.venv/bin/python" -m uvicorn --app-dir "$quantrift_api_dir" app.main:app
)
```

In a separate terminal, use the existing local web session/proxy configuration and verify
`/health/live`, `/health/db` and `/health/ready` on port 8000. Exercise historical candles and
chart rendering with synthetic workspace fixtures. Enable Studio and discovery only on the
isolated process when verifying those features. Keep research email delivery and Futures disabled.

### Production migration review

After an isolated Neon run, compare the production revision and catalog to this inventory, create
a protected recovery branch or equivalent restore point, and schedule a maintenance window for the
affected writers. Review row counts and backfill duration on the isolated branch. Have an authorized
operator approve and apply the pinned five-revision chain against the verified direct Neon endpoint.
Keep database DDL out of application startup. Check revision, raw legacy values, feature flags and
readiness before resuming writers. Roll forward if data was written under the newer contract;
guarded downgrades reject loss of new or legacy audit data.

## API Image

Build from the repository root:

```sh
docker build -f apps/api/Dockerfile -t quantrift-api:latest .
```

The API image:

- Uses a multi-stage Python 3.12 build.
- Installs only runtime dependencies from `apps/api/pyproject.toml`.
- Runs as a non-root user.
- Copies only the API package, Alembic migrations, and Alembic config into the final image.
- Exposes port `8000`.
- Uses `/health/live` for a liveness healthcheck.

Required production environment:

```txt
APP_ENV=production
DATABASE_URL=postgresql://...
DIRECT_URL=postgresql://...
CORS_ALLOWED_ORIGINS=https://www.quantrift.live,https://quantrift.live
AUTH_PUBLIC_WEB_BASE_URL=https://www.quantrift.live
AUTH_ENABLED=true
AUTH_MODE=session
AUTH_PASSWORD_ENABLED=true
AUTH_PASSWORD_SIGNUP_ENABLED=true
```

Optional production environment:

```txt
REDIS_URL=redis://...
RATE_LIMIT_ENABLED=true
WORKER_SUPERVISOR_COMPONENTS=reasoning_actions,notifications,market_scans
```

Run migrations before serving traffic:

```sh
docker run --rm --env-file apps/api/.env quantrift-api:latest alembic upgrade head
```

## Web Image

Build from the repository root:

```sh
docker build \
  -f apps/web/Dockerfile \
  --build-arg NEXT_PUBLIC_API_BASE_URL=https://your-api-origin.example \
  --build-arg NEXT_PUBLIC_APP_NAME="QuantRift" \
  --build-arg NEXT_PUBLIC_SITE_URL=https://www.quantrift.live \
  --build-arg NEXT_PUBLIC_REPOSITORY_URL=https://github.com/waqasraza123/quantrift \
  -t quantrift-web:latest .
```

The web image:

- Uses `npm ci` with the committed lockfile.
- Builds Next.js standalone output.
- Runs as the non-root `node` user.
- Exposes port `3000`.

`NEXT_PUBLIC_API_BASE_URL` is public frontend configuration. Do not put secrets in
`NEXT_PUBLIC_*` variables.

Set `NEXT_PUBLIC_AUTH_MODE=session`, `WEB_API_PROXY_BASE_URL` to the API origin, and
`WEB_AUTH_SESSION_COOKIE` to the chosen HTTP-only cookie name at runtime. Leave
`WEB_API_PROXY_ADMIN_API_KEY` unset for production user sessions. The API must receive a pooled
Neon `DATABASE_URL` for runtime traffic. Set `DIRECT_URL` to the direct connection string for the
same Neon branch and database in the migration environment. Alembic prefers `DIRECT_URL`, falling
back to `DATABASE_URL` if it is unset or blank. Migrations must finish before either application
receives traffic.

## Local Production-Like Stack

```sh
make docker-up
```

This starts PostgreSQL, Redis, API, and web with local development-safe credentials. It is not a
production secrets model.

## CI

`.github/workflows/ci.yml` has three jobs:

- `backend`: installs API dev dependencies, runs Ruff, mypy, pytest, and Alembic heads/history.
- `frontend`: installs with `npm ci`, then runs lint, typecheck, and build with mocked public env.
- `docker`: builds API and web production images.

Integration tests are intentionally excluded from default CI. Run them only when
`TEST_DATABASE_URL` points at a disposable database.

## Worker Deployment

The API image can run worker entrypoints by changing the command:

```sh
python -m app.workers.live_feed_worker
python -m app.workers.market_scan_worker
python -m app.workers.supervisor
```

Use separate processes or services for API and workers. Keep worker environment separate from web
public environment. Do not enable provider polling, notification delivery, or LLM providers without
explicit production secrets and operational review.

## Phase 7 release runbook and readiness record

This section is the authoritative Phases 1–6 release gate record. The latest instruction on
2026-12-08 reserves testing for the owner and prohibits builds. Verification was stopped before
any application test suite, migration, build, lint or type check ran. Source changes below are
**unverified candidates**, not demonstrated fixes. Current status: **NOT READY**.

### Recorded baseline and environment

Initial HEAD was `71ee9c34a8739d65ad332ac4f762c003452b60ee`, with 49 modified tracked paths and
62 untracked entries (directory entries can contain multiple files). Existing Phase 1–6 changes
were preserved. Initial status and HEAD were captured outside the repository in
`/var/folders/4v/zrn4fc7s68l7pxtj414smwsc0000gn/T/quantrift-phase7-8b29m3td/`.
No commit, push, reset, stash or deployment occurred. Ignored local environment files were unchanged.

The initial audit observed Python 3.13.5, default Node 26.6.0/npm 11.18.0 and installed Node
22.17.0/20.20.2 alternatives. Docker images/CI target Python 3.12 and Node 22. PostgreSQL 14.18
commands and a PostgreSQL 17 installation are present; no cluster/database was created or modified.
Go was absent from PATH, and no `go.sum` exists in the worker directory. No Go dependencies were
resolved. `pip check` reported no broken installed requirements, but `pip show tzdata` reported it
missing. It is declared in both runtime requirements and constraints; the installed environment
therefore still needs refreshing. No dependency installation was performed.

The initial `docker info --format '{{.ServerVersion}}'` failed because the local daemon socket
was absent. Docker Desktop launch was requested as a local resolution attempt; daemon readiness
was not rechecked after the testing hold. No containers or workers were started by this task.
These observations do not establish application compatibility or runtime readiness.

### Source-level findings and candidate patches

| Reference | Severity / scope | Candidate change | Verification |
| --- | --- | --- | --- |
| P7-DB-01 | Potential P0, destructive test isolation | Shared guard requires local PostgreSQL, a separate `test` database-name component, and no connection-target query overrides; compares endpoint/database across credentials, drivers and SSL options | NOT RUN |
| P7-ENV-01 | Potential P0, operator environment / external calls | Root pytest bootstrap ignores implicit operator `.env`, pins runtime/direct URLs to the validated test target, sets test mode and blocks non-local socket connections by default | NOT RUN |
| P7-LEASE-01 | P1 candidate, expired worker ownership | Queue start/heartbeat reject expired, missing or inactive leases; replay rejects expiry before renewal and after each atomic batch | NOT RUN |
| P7-LEASE-02 | P1 candidate, stale dispatcher writes | Fresh attempt/owner/status/expiry checks cover historical replay, assessments, Copilot and simulations on success and failure; failed SQL transactions roll back before ownership lookup | NOT RUN |
| P7-JOB-01 | P1 candidate, terminal persistence | Terminal completion acknowledgement honors `commit=True` without changing a cancelled/dead-letter result into success | NOT RUN |
| P7-PRIVACY-01 | P2 candidate, diagnostics | Protected research jobs persist bounded generic failure text and diagnostic codes rather than arbitrary exception payloads | NOT RUN |

No item is marked resolved by runtime verification. Regression additions cover the safety guard,
implicit/explicit fixture dotenv behavior, inactive lease renewal, dispatcher replacement/cancel/
expiry handling, terminal commit semantics and replay batch rollback on expiry. No product feature,
new AI agent, migration, provider, financial execution adapter or external protocol was added.

Modified implementation/test paths in this pass:

- `apps/api/app/core/database_safety.py` and new `apps/api/conftest.py`.
- `apps/api/app/modules/job_queue/{service,dispatcher}.py`.
- `apps/api/app/modules/backtest_experiments/research/jobs.py`.
- `apps/api/app/tests/test_database_safety.py`, new `test_test_isolation.py`,
  `test_historical_research_integration.py`, `unit/test_job_queue.py` and new
  `unit/test_phase7_worker_fencing.py`.
- This runbook, development/integration/Phase 1–6 operational notes and repository memory.

### Disposable environment and migration gates

Tests now accept localhost, loopback IPs or the local Compose `postgres` hostname, with database
names such as `quantrift_test_fresh` and `quantrift_test_upgrade`. A name is only an admission
safeguard: the operator must still create a new empty disposable database and verify ownership.
Remote Neon branches are no longer accepted by test/write-smoke guards. Read-only operational
smoke on a separately selected runtime URL retains its existing contract; this task did not run it.

The test bootstrap does not read the operator `.env`. Explicit `_env_file=fixture_path` remains
available to configuration tests. Exported environment settings still apply, so use a clean test
shell, unset real provider credentials, and leave delivery/live integration flags disabled. Socket
isolation allows loopback/Unix sockets and the configured local Compose database endpoint. It is
a test safeguard, not a production firewall or proof against every proxy configuration.

Run the documented package installation only in a chosen local environment, using Python 3.12
and Node 22 to match images/CI. Use `npm ci`; do not switch package managers. Refresh API runtime/
dev dependencies so declared `tzdata` is actually installed. Install a supported Go toolchain and
resolve/check in the appropriate `go.sum` during a separately authorized publication workflow.
No publication is authorized by this runbook.

Migration order to verify, with the exact existing chain preserved:

```txt
202611011600_starter_content
→ 202612061200_market_monitoring
→ 202612061600_market_research
→ 202612062000_historical_research
→ 202612071200_ai_research
→ 202612071600_research_copilot
→ 202612072000_paper_lab
```

Use an explicitly created local database for each scenario and override **both** runtime and direct
URLs. Do not run the production migration example above for acceptance. Required scenarios remain:
fresh upgrade to head; upgrade from the pre-Phase-1 revision with representative legacy accounts/
workspaces/journals/configuration; repeated upgrade; constraint/immutability checks; and supported
new-migration downgrade/upgrade on a separate disposable database. No scenario was executed.
A source-linked chain is not proof of a single executable head or a valid schema. A model/schema
comparison is also required before staging. Do not weaken immutability or accounting constraints.

Example owner-run environment, after independently creating the disposable database:

```sh
export APP_ENV=test
export QUANTRIFT_TEST_DATABASE_URL=postgresql://local_user:local_password@127.0.0.1:55479/quantrift_test_fresh
export DATABASE_URL="$QUANTRIFT_TEST_DATABASE_URL"
export DIRECT_URL="$QUANTRIFT_TEST_DATABASE_URL"
export TEST_DATABASE_URL="$QUANTRIFT_TEST_DATABASE_URL"
export BINANCE_MONITORING_ENABLED=false
export BILLING_ENABLED=false
export AI_RESEARCH_ENABLED=false
export RESEARCH_COPILOT_ENABLED=false
export PAPER_LAB_ENABLED=false
```

Migration/check commands below are **not executed**, provided for the owner:

```sh
cd apps/api
.venv/bin/alembic heads
.venv/bin/alembic history
.venv/bin/alembic upgrade head
.venv/bin/alembic upgrade head
.venv/bin/pytest app/tests/test_database_safety.py app/tests/test_test_isolation.py app/tests/unit/test_job_queue.py app/tests/unit/test_phase7_worker_fencing.py
.venv/bin/pytest app/tests/test_market_monitoring_integration.py app/tests/test_market_research_integration.py app/tests/test_historical_research_integration.py app/tests/test_ai_research_integration.py app/tests/test_research_copilot_integration.py app/tests/test_paper_lab_integration.py -m integration
```

From the repository root, complete repository checks are `make api-check` and `make web-check`.
The API command installs dependencies and runs Ruff/mypy/pytest/Alembic graph commands. The web
command runs `npm ci`, lint, TypeScript and a production build. Do not mistake a script stopping at
its first failure for completion of later gates. Worker commands from `apps/go/market-worker` are
`go test ./...`, `go vet ./...` and `go build ./cmd/market-worker`; set the same disposable test URL
for the Go schema/lease fixture. Browser commands from `apps/web` are `npm run test:e2e`; its
existing harness starts local mocked APIs and web services. Never reuse an unidentified running
server. Isolated loopback ports and mocked Binance/OpenAI are required; no live provider smoke is
part of this acceptance pass. Tests and builds remain reserved for the owner.

### Feature and worker dependencies

All new flags remain conservative defaults; enabling an API flag does not remove schema gates.
Phase 1 needs `BINANCE_MONITORING_ENABLED`, an explicit workspace configuration, the market-scan
coordinator and Go streaming worker. It must remain disabled in the offline acceptance setup.
Phase 2 needs `MARKET_RESEARCH_ENABLED`; Phase 3 additionally needs `HISTORICAL_RESEARCH_ENABLED`.
Phase 4 needs `AI_RESEARCH_ENABLED` plus deterministic research and the existing configured
structured provider. Phase 5 needs `RESEARCH_COPILOT_ENABLED` for generation; individual research
tools need their underlying artifacts. Paper Lab needs `PAPER_LAB_ENABLED` for writes/replay;
optional reflection also needs Copilot. No mock implies verified production provider compatibility.
`RESEARCH_COPILOT_EXTERNAL_ENABLED` stays false; simulations are always excluded from that gateway.

After separately migrating and verifying the local test database, native startup uses the same
explicit local environment. From `apps/api`:

```sh
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/bin/python -m app.workers.job_queue_worker --queue historical_research --concurrency 1
.venv/bin/python -m app.workers.job_queue_worker --queue research_assessments --concurrency 1
.venv/bin/python -m app.workers.job_queue_worker --queue research_copilot --concurrency 1
.venv/bin/python -m app.workers.job_queue_worker --queue paper_simulations --concurrency 1
```

Run only intended consumers with their corresponding explicit flags and test fixtures. In
particular, native AI worker commands are **not** permission to call paid providers: use injected
mocked transports in acceptance tests. Compose profiles `historical-research`, `ai-research`,
`research-copilot` and `paper-lab` are existing alternatives; inspect their effective local URLs
and inherited environment before startup. Do not start provider workers for offline acceptance.

Health routes are `/health/live`, `/health/ready`, `/health/db`, `/health/redis` and
`/health/workers`, with the configured API prefix. Liveness does not prove schema, research,
lease or accounting health. Inspect authorized `/job-queue/jobs` and per-job `/events`, then the
specific experiment/assessment/message/simulation status, stage, deadline and last checkpoint.
Keep diagnostics private; do not log provider bodies, credentials, original private notes or
unredacted exceptions. Failed/incomplete artifacts cannot be presented as successful research.

For recovery: first pause/cancel the affected workflow through its authorized API; inspect owner,
attempt, lease, source fingerprint and deadline; repair missing data/configuration; explicitly
resume supported checkpoints. Preserve original dataset/configuration versions. Unknown AI
provider outcomes require the documented explicit retry/reassessment policy and accounting, not
blind automatic repeats. Cancelled/completed simulation versions remain immutable; reset creates
a new version. Never manually adjust cash or delete ledger entries to repair a discrepancy.

### Verification matrix — 2026-12-08

Counts below are **executed tests only**: all are zero because no suite ran. `NOT RUN` gates
cannot be interpreted as passed, failed or skipped tests. Source findings are not execution results.

| Component | Command / scenario | Environment | Result | Passed | Failed | Skipped | Blocker / reference |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
| Baseline inventory | `git status --short`, initial HEAD capture | Existing local tree | PASS | 0 | 0 | 0 | Inventory only |
| Installed metadata | `.venv/bin/python -m pip check` | Existing Python 3.13 venv | PASS | 0 | 0 | 0 | Does not validate current source requirements |
| Dependency readiness | `pip show` / executable/version audit | Existing local tools | BLOCKED | 0 | 0 | 0 | Missing installed tzdata and Go; Python/Node differ from CI defaults |
| Docker availability | `docker info` | Local Desktop socket | FAIL | 0 | 0 | 0 | Daemon absent at audit; launch requested, not rechecked |
| Migration graph | Alembic heads/history | Disposable PostgreSQL required | NOT RUN | 0 | 0 | 0 | Latest owner instruction |
| Fresh / legacy / repeat / downgrade | Separate disposable migration scenarios | Disposable PostgreSQL required | NOT RUN | 0 | 0 | 0 | No test databases created |
| Backend checks / regression | `make api-check`, full pytest | Local isolated environment | NOT RUN | 0 | 0 | 0 | Owner testing hold; P7 source patches unverified |
| Cross-phase / temporal / statistical | Phase 1–6 focused suites and acceptance | Mocked providers + disposable DB | NOT RUN | 0 | 0 | 0 | Owner testing hold |
| Security / isolation / exports | Two-user/two-workspace authorization scenarios | Mocked providers + disposable DB | NOT RUN | 0 | 0 | 0 | Owner testing hold; P7-DB/ENV/PRIVACY candidates |
| AI / conversation / usage | Compact/detailed, memory, review, quotas | Mocked model + disposable DB | NOT RUN | 0 | 0 | 0 | No paid calls permitted |
| Virtual accounting | Exact ledger/basis/cost/drawdown/rollback suites | Synthetic candles + disposable DB | NOT RUN | 0 | 0 | 0 | Separate critical gate |
| Worker / concurrency | Claim/reclaim, cancellation, stress, recovery | Multiple local workers + disposable DB | NOT RUN | 0 | 0 | 0 | P7-LEASE/JOB candidates unverified |
| Go | test / vet / compile | Local Go required | NOT RUN | 0 | 0 | 0 | Toolchain missing and owner hold |
| Frontend lint / types | Existing npm commands | Node 22 required | NOT RUN | 0 | 0 | 0 | Owner testing hold |
| Browser / legacy E2E | Existing Playwright suites + complete workflow | Local mocked APIs | NOT RUN | 0 | 0 | 0 | Owner testing hold |
| API / workers / health startup | Local startup and readiness checks | Migrated disposable DB | NOT RUN | 0 | 0 | 0 | Database/startup gates unverified |
| Next / Go / Docker builds | Existing production build commands | Local only | NOT RUN | 0 | 0 | 0 | Builds expressly prohibited by latest instruction |

### Staging prerequisites and rollback limits

All release gates in the Phase 7 request remain outstanding except the limited inventory audit.
No complete cross-phase workflow, security boundary, temporal isolation, numerical statistic,
accounting result, worker recovery, browser acceptance or application build has been demonstrated
by this pass. The owner must run the full suite, reproduce failures, verify each candidate patch,
resolve every P0/P1 and record exact commands/counts before declaring a local release candidate.
A controlled bounded concurrency run must separately measure connections, memory, queue growth
and duplicate artifacts; no capacity claim is made here.

Before staging: verified backups/restore procedure, reviewed migration head and schema diff,
explicit feature rollout flags, separate worker ownership, quota/usage checks, authenticated
proxy/SSE/chart acceptance and a rollback rehearsal on disposable data are required. Live provider
compatibility, external billing and controlled staging acceptance remain separate work. Never
apply migrations or deploy from this report. Downgrade support is not claimed; completed immutable
research, conversation and accounting data cannot be undone by reverting application code. Rehearse
any destructive downgrade only against its own disposable database, after preserving exports and
confirming version compatibility. No production rollback or production readiness is established.

### Futures screener addition (2026-12-08; unverified)

The subsequent Futures shortlist feature adds pending migration `202612081200_futures_scanner`
after Phase 6. The expected source head has changed; no database was migrated and no Phase 7 gate
was executed. See `apps/api/docs/futures-scanner.md` for settings, shared ingestion, immutable scan
storage, protocol dependencies and owner acceptance. Include the new backend unit/disposable-DB
and mocked browser suites, source isolation, scoped history/input reads, fingerprints, Redis
admission, cancellation and real regional Futures-data access in the release gates. The feature
defaults to enabled for explicit scans; operators can set `FUTURES_SCANNER_ENABLED=false` during a
staged rollout. Existing Spot monitoring and historical research remain separate.

### Configured Neon migration application (2026-12-08)

The owner subsequently authorized migration execution. The configured Neon database advanced from
`202611011600_starter_content` to `202612081200_futures_scanner` through all seven pending revisions.
Direct and pooled PostgreSQL TCP connections timed out; the corresponding database remained reachable
through Neon's HTTPS SQL endpoint. Exact Alembic-generated statements were applied as one transaction,
with a locked starting-revision guard and bounded lock/statement timeouts. The Paper Lab queue-type
constraint helper was corrected to honor the same Alembic naming convention as prior migrations.
Post-commit revision readback and representative table/trigger reads succeeded.

This completes application to that configured database only. It does not satisfy the disposable
fresh/legacy/repeat/downgrade matrix, application security/accounting/worker acceptance, tests, builds,
live Futures compatibility or deployment gates above. No feature flags or ignored environment files
were changed. Source publication and schema application do not establish runtime readiness.

## Native Indicator Studio: pending schema and verification

`NATIVE_INDICATOR_STUDIO_ENABLED=false` must remain off until owner-run verification. New revision
`202612081600_indicator_studio` follows `202612081200_futures_scanner` and creates only private native
profiles, drawings and layout preferences. It was not applied to the configured database. Source-only
inspection found one leaf across 112 revision files and no missing parent sources; this does not verify
an upgrade or downgrade. Existing configured Neon remains at `202612081200_futures_scanner`.

The [Studio runbook](../apps/api/docs/native-indicator-studio.md) contains compatibility, limits,
upgrade/downgrade implications, tests, benchmark procedure and remaining gates. Phase 7 is still
NOT READY. No tests/builds/lint/type checks/migrations/provider calls/benchmark/deployment or publication
were executed for this feature; source formatting only.

## Scheduled historical research release gate

Source revision `202612082000_research_discovery` follows the still-unapplied Native Studio revision
`202612081600_indicator_studio`; neither was applied during this feature. All research/delivery flags
default false. The [scheduled research runbook](../apps/api/docs/scheduled-research-scanner.md) covers
the existing worker queue/profile, verified opt-in email configuration, private inbox, ownership/lease
recovery, retention, migration compatibility and deferred acceptance commands. Source graph inventory
found one intended leaf among 113 files; this does not establish an executable schema. Phase 7 remains
NOT READY, with no new runtime, provider, migration or deployment evidence.
