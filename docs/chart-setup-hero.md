# Homepage chart setups

The homepage accepts screenshot upload/drop/clipboard paste and supported public links. Files
start analysis immediately; links submit with Enter or **Get my trade setup**. Results stay inline
and do not require signup, a workspace, billing credits, an LLM, or a broker connection.

## API and boundaries

- Next.js `POST /api/chart-setup` forwards only to FastAPI `POST /chart-setups/preview`.
- The API is explicitly public and stateless. It does not create candles, signals, analysis runs,
  accounts, jobs, orders, or other database artifacts. Original images and OCR payloads are not
  persisted. Normalized previews remain in browser memory until cleared or the page is closed.
- Files must be single-frame PNG/JPEG. The default limit is 3 MB / 12 million source pixels.
  Images are normalized to at most 1000 × 750, metadata is removed, and a digest binds manual
  calibration to the exact image. Color-only extraction avoids neutral gridlines/axis text.
  Legacy screenshot parsing keeps its existing defaults.
- Links support public `tradingview.com/x/<id>/` snapshots, `s3.tradingview.com` PNG/JPEGs, and
  `i.imgur.com` PNG/JPEGs. Live/private chart pages and other hosts require an uploaded screenshot.
  Snapshot metadata and every redirect are revalidated against the HTTPS host/path allowlist.
  Downloads have bounded sizes/timeouts; no arbitrary URL fetch or HTML rendering occurs.
- The existing rate limiter always applies to this endpoint, even when general limiting is off.
  Defaults: 30 requests/minute per API client IP and 120/minute globally, with two concurrent image
  analyses per application process. When requests pass through the web proxy, the per-IP bucket
  follows the API-visible proxy address; configure limits for the intended deployment topology.
  Redis provides shared limits when configured; its failure closes this endpoint. No new secrets
  or migrations are required.

## Calibration and outputs

Supported inputs are the main price pane with at least 52 distinct red/green candles or OHLC
bars, on a linear price scale. Low extraction confidence and insufficient candle counts return
WAIT/review instructions before asking for price calibration.

When `CHART_OCR_ENABLED=true`, the existing Google Vision provider may supply axis labels. At
least three aligned numeric labels must fit a decreasing linear scale across at least 25% of the
image height; low reported OCR confidence falls back to manual confirmation. Failed/unconfigured
OCR never blocks the manual path and does not trigger an LLM call. Existing OCR credential and
provider setup is unchanged.

Manual confirmation asks users to mark two visible price ticks and enter their values. Keyboard
position sliders are also available. Tick positions are normalized against image height, so
price mapping uses the actual tick coordinates rather than treating labels as chart extremes.
Ticks must be at least 10% of the image apart. Log scales are unsupported.

Responses use `needs_calibration`, `review_required`, `unsupported`, or `completed`. Uncalibrated
responses contain no synthetic price levels. Timestamps used internally by the extraction helper
are sequence placeholders and are never returned or presented as the chart's capture time.
The rightmost candle is always excluded because its completed state cannot be established.

## Deterministic paper setup policy

`chart-paper-setup-v1` reuses the existing EMA, RSI, and ATR calculations. It requires EMA 9/21/50
alignment, qualifying RSI, and a breakout or pullback condition. Entry confirmation is buffered
by ATR, stops use recent five-candle extremes plus an ATR buffer, and targets project 2R/3R from
the least favorable entry. Nearby observed structure that prevents 2:1 reward/risk, invalid prices,
or excessively wide stops produce WAIT. WAIT has no entry, stop, or target prices.

This is an additive paper-research policy, not the persisted deterministic signal engine or the
optional LLM suggestion workflow. It does not override either. The policy is not presented as
backtested, as a probability of success, or as live price data. Extraction confidence describes
image geometry only. The result shows extracted candles, conditions, cancellation criteria,
projected levels, evidence, limitations, and a copy action; no trade execution is available.

Settings: `CHART_SETUP_REQUESTS_PER_MINUTE`, `CHART_SETUP_GLOBAL_REQUESTS_PER_MINUTE`,
`CHART_SETUP_MAX_IMAGE_BYTES`, `CHART_SETUP_MAX_PIXELS`, `CHART_SETUP_MAX_CONCURRENCY`, plus
existing `CHART_OCR_*` and `CHART_IMAGE_MIN_EXTRACTION_CONFIDENCE` settings.

## Verification

Static TypeScript, targeted ESLint, Ruff, and mypy are appropriate for this change. Regression
coverage lives in `apps/api/app/tests/unit/test_chart_setups.py` and the landing E2E assertions.
Tests, builds, browser checks, and live provider requests were not run under the existing
no-tests/no-builds constraint. Runtime behavior and provider connectivity remain unverified.
