# Development Setup

This repository uses two package managers:

- API: Python packaging from `apps/api/pyproject.toml`.
- Web: npm from `apps/web/package.json` and `apps/web/package-lock.json`.

Do not switch package managers unless the repository metadata changes.

## One-Command Docker Dev

Start PostgreSQL, Redis, the FastAPI reload server, and the Next.js reload server:

```sh
make dev
```

Open:

```txt
http://127.0.0.1:8000/health
http://127.0.0.1:3000
http://127.0.0.1:3000/command-center
```

The dev compose stack uses:

```txt
DATABASE_URL=postgresql://trading:trading@postgres:5432/trading_intelligence
REDIS_URL=redis://redis:6379/0
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

Apply migrations after the database is healthy:

```sh
make migrate
```

Seed deterministic defaults when needed:

```sh
make seed
```

## Local API Without Docker

```sh
./scripts/dev-api.sh
```

The script uses Python 3.12 when creating `apps/api/.venv` if it is on PATH. It can reuse a healthy
environment on Python 3.12 or newer. If the virtual environment is broken or the checkout moved,
the script saves it under `apps/api/.venv-backups/` and builds a new one at the current path.
It installs `.[dev]` on first setup and when `pyproject.toml` changes, and retries installation if
Uvicorn is missing. It copies `.env.example` only when `.env` is missing and starts Uvicorn through
the virtual environment's Python with reload.

Run API checks:

```sh
make api-check
```

Integration tests require an explicit disposable database:

```sh
cd apps/api
TEST_DATABASE_URL=postgresql://user:password@localhost:5432/trading_test .venv/bin/pytest -m integration
```

Do not point `TEST_DATABASE_URL` at production data. Use an independently created local database
with a separate `test` name component. Shared safety guards reject remote hosts and connection-target
query overrides. Root pytest setup ignores implicit operator `.env` files, selects test-mode runtime/
direct URLs, and blocks external socket connections; provider tests must use mocked transports.
The Phase 7 additions remain unverified until the owner runs them.

## Local Web Without Docker

```sh
./scripts/dev-web.sh
```

The script installs with `npm ci` when `package-lock.json` exists and starts the Next.js dev server.

Run web checks:

```sh
make web-check
```

Only `NEXT_PUBLIC_*` values belong in `apps/web/.env.local`. Backend secrets stay in API or
deployment environment configuration.

## Workers

Run the configured supervisor locally:

```sh
./scripts/run-workers.sh
```

Docker worker examples are profile-gated:

```sh
docker compose --profile workers up --build live-worker market-scan-worker job-queue-worker
```

Worker services require a migrated database and only run the existing backend worker entrypoints.
They do not execute broker workflows, auto-trading, or external provider calls unless the relevant
backend settings explicitly enable those behaviors.

## Reproducibility Notes

- The web app has a committed `package-lock.json`; use `npm ci` for clean installs.
- The API currently has no Python lockfile; `pyproject.toml` is the source of truth.
- The production API image installs runtime dependencies only, without `.[dev]`.
- The production web image uses Next.js standalone output.
- `.env.example` files are templates only and must not contain secrets.


## Phase 7 owner-run acceptance

Testing and builds are reserved for the owner under the latest instruction. No application test,
migration, lint/type check or build was executed during this pass. Source hardening and regression
additions are not demonstrated fixes. Use Python 3.12 and Node 22 to match the current images/CI,
refresh declared API dependencies including `tzdata`, and install Go for worker verification.

[The authoritative release runbook](deployment.md#phase-7-release-runbook-and-readiness-record)
records the initial dirty-tree baseline, observed tooling blockers, source patch references, exact
pending commands, per-component verification matrix, local startup and staging/rollback gates.
No production services, database migrations, paid model calls, deployment, commit or push are
authorized by those examples. All new feature flags remain opt-in.

## Native Indicator Studio

The new historical Studio remains disabled and unverified. See the
[native Studio developer guide](../apps/api/docs/native-indicator-studio.md) for module registration,
formula/version decisions, local synthetic fixtures, resource settings and deferred commands.
Current instructions reserve tests, lint/type checks, builds, benchmarks, migrations and deployment
for separate authorization; command examples do not authorize execution.

## Scheduled historical research

The disabled-by-default scanner and private research inbox reuse the existing job queue and native
Studio. See the [scheduled research guide](../apps/api/docs/scheduled-research-scanner.md) for
configuration, the `research_discovery` worker queue, optional Docker profile, unapplied migration,
known limitations and exact owner-run commands. Existing verification restrictions still apply.
