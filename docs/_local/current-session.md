# Current Session

## 2026-11-13 — Frictionless chart setup hero

- Replaced the hero preview with upload/drop/clipboard paste and supported public chart-link
  intake. Uploads auto-submit; links submit with Enter/button. Results remain inline without signup.
- Added public stateless `/chart-setups/preview` and bounded `/api/chart-setup` web proxy.
- Existing image/indicator code feeds a separate versioned deterministic paper policy, producing
  conditional BUY/SELL/WAIT with entry/stop/projected targets, evidence, and copyable results.
- Added color-only parser mode without changing legacy defaults, size/dimension/concurrency/rate
  limits, exact URL/redirect allowlists, image-bound calibration, and optional existing Google OCR.
- Unclear/short charts return WAIT before calibration. Otherwise two tick clicks/prices are asked
  only when needed; keyboard sliders and price-scale correction are available. No LLM, DB writes,
  broker orders, migrations, signup gate, or AI-credit charges are introduced.
- New regression tests cover level ordering/reward-risk, partial-candle exclusion, calibration,
  image readiness, remote bounds, and disallowed/redirected URLs; not run per prior constraint.
- Verification: frontend TypeScript, targeted ESLint, backend Ruff, targeted strict mypy, and
  `git diff --check` passed. No tests/builds/browser/live OCR/provider checks run.
- Handoff: `docs/chart-setup-hero.md`. User requested commit and push to `main`.
- Publication commit: `feat: add frictionless chart setup analysis to homepage`.
  No manual deployment, tests, or builds requested during publication.

## 2026-11-13 — Chart analysis hero and capability review

- Updated the homepage headline to “Your chart. Your next trade.” with prominent screenshot/chart
  URL copy; marked workspace uploads and URL analysis coming soon because that intake UI is absent.
- Existing backend: calibrated candlestick/OHLC PNG/JPEG extraction, optional OCR, human review,
  deterministic signals/confidence/evidence, and deterministic paper plans with context zones.
- Missing for the full promise: chart URL intake, screenshot upload UI, and deterministic
  BUY/SELL/WAIT proposals with concrete entry/stop/targets. Existing AI suggestions use an LLM.
- Files: `LandingPage.tsx`, `marketing.css`, existing landing E2E headline assertion, project memory.
- Verification: frontend TypeScript, targeted ESLint, and `git diff --check` passed.
  No tests/builds run per prior constraint; existing landing headline assertion updated.
- No commit, push, or deployment requested.

## 2026-11-01 — Default starter research

- User requested useful demo defaults for all accounts, editable later. Optional scope question
  received no answer; implemented across research pages, preserving existing populated workspaces
  and leaving identity, billing, credentials, and secrets untouched.
- Added default-enabled `starter_content` API/model and bounded resumable template preparation.
- New and existing empty workspaces initialize on their next product visit, with workspace-write
  permission required; read-only members use the owner's prepared examples.
- Template: BTC/ETH candles for seven timeframes, deterministic hourly signals/context/outcomes,
  historical vectors/read models, watchlist, paused scan, preferences, journal, daily brief.
- Added shared first-visit progress gate, clear sample notice, screenshot watermark, default
  browser research example/favorites, remembered source selection, and sample polling suppression.
- Initialization skips existing market data; completion/opt-out persists and preserves later edits.
- New migration: `202611011600_starter_content`, parent `202611010900_workspace_billing`.
  Applied to the configured Neon database on 2026-11-01; Alembic current confirmed head.
  No sample records were generated and no manual deployment was performed.
- User's no-tests/no-builds constraint remains active. Tests were added but not executed.
- Static checks: frontend TypeScript/targeted ESLint passed; new backend Ruff/mypy passed.
- Files: `apps/api/app/modules/starter_content`, new migration/test, model/router/config registry;
  shared onboarding gate/styles; terminal data/analyst/chart integration; `docs/starter-content.md`.
- Next: API/frontend rollout can use the migrated schema; runtime/browser validation only when allowed.
- Publication: user requested applying migrations, then pushing the starter-content changes to main.
- Migration upgrade and revision verification succeeded; no tests/builds run during publication.
- Publishing commit: `feat: add editable starter research for empty workspaces`.
