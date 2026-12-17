import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import type {
  FuturesCandidate,
  FuturesScanRequest,
  FuturesScanResult,
} from "../../src/lib/futures-scanner/types";

const defaults: FuturesScanRequest = {
  question: null,
  horizon: "both",
  limit_per_side: 5,
  universe_limit: 100,
  min_quote_volume_usdt: "10000000",
  max_spread_bps: "10",
  max_abs_funding_rate: "0.001",
  min_listing_days: 7,
  min_score: "40",
};

function fixture(): FuturesScanResult {
  const observed = new Date().toISOString();
  const candidate: FuturesCandidate = {
    symbol: "BTCUSDT",
    base_asset: "BTC",
    direction: "long",
    score: "64.2",
    last_closed_price: "100",
    mark_price: "101",
    quote_volume_usdt: "20000000",
    change_24h_percent: "2",
    funding_rate: "0.0001",
    next_funding_at: observed,
    spread_bps: "1",
    market_data_at: observed,
    context_closed_at: observed,
    setup_closed_at: observed,
    metrics: { setup_rsi: "60" },
    score_components: { trend: "30", momentum: "20", volume: "14.2" },
    reasons: ["Finalized setup momentum agrees with the context trend."],
    warnings: ["Heuristic score, not a win probability."],
  };
  return {
    market: "binance_usdt_perpetual_futures",
    scan_id: "futures-test-run",
    source_id: "futures-source",
    input_series: [],
    started_at: observed,
    completed_at: observed,
    candle_cutoff_at: observed,
    expires_at: new Date(Date.now() + 60_000).toISOString(),
    request: defaults,
    policy: { version: "futures-trend-v1" },
    eligible_contract_count: 200,
    liquid_contract_count: 100,
    selected_symbols: ["BTCUSDT", "ETHUSDT"],
    universe_exclusions: [],
    warnings: ["Ranked within the selected universe."],
    results: (["intraday", "swing"] as const).map((horizon) => ({
      horizon,
      context_timeframe: horizon === "intraday" ? "1h" : "4h",
      setup_timeframe: horizon === "intraday" ? "5m" : "1h",
      evaluated_count: 2,
      qualified_long_count: 1,
      qualified_short_count: 1,
      longs: [candidate],
      shorts: [
        {
          ...candidate,
          symbol: "ETHUSDT",
          base_asset: "ETH",
          direction: "short",
        },
      ],
      exclusions: [],
    })),
  };
}

test("Futures question returns separate long and short evidence for both horizons", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let submitted: FuturesScanRequest | null = null;
  await page.route("**/workspaces/*/futures-scanner/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/configuration")) {
      await route.fulfill({ json: { enabled: true, defaults } });
    } else if (path.endsWith("/runs")) {
      await route.fulfill({ json: [] });
    } else {
      submitted = route.request().postDataJSON() as FuturesScanRequest;
      await route.fulfill({ json: fixture() });
    }
  });
  await page.goto("/scanner");
  await page.getByText("Advanced scan settings", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "Horizon", exact: true })
    .selectOption("both");
  await page.getByRole("button", { name: "Scan Futures", exact: true }).click();
  const intraday = page.getByRole("region", {
    name: "intraday candidates",
    exact: true,
  });
  const swing = page.getByRole("region", {
    name: "swing candidates",
    exact: true,
  });
  await expect(intraday).toContainText("1h context / 5m setups");
  await expect(swing).toContainText("4h context / 1h setups");
  for (const section of [intraday, swing]) {
    await expect(
      section.getByRole("region", { name: "Long candidates", exact: true }),
    ).toContainText("BTCUSDT");
    await expect(
      section.getByRole("region", { name: "Short candidates", exact: true }),
    ).toContainText("ETHUSDT");
  }
  expect(submitted).toMatchObject({
    horizon: "both",
    limit_per_side: 5,
    question: null,
  });
  await intraday.getByText("Evidence, score & cautions").first().click();
  await expect(
    intraday
      .getByText("Finalized setup momentum agrees with the context trend.")
      .first(),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Download scan evidence (JSON)" }),
  ).toBeVisible();
});

test("unsupported questions show the API error without fabricated candidates", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  await page.route("**/workspaces/*/futures-scanner/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/configuration"))
      await route.fulfill({ json: { enabled: true, defaults } });
    else if (path.endsWith("/runs")) await route.fulfill({ json: [] });
    else
      await route.fulfill({
        status: 422,
        json: {
          error: {
            code: "unsupported_futures_question",
            message: "Use the supported Futures shortlist question.",
          },
        },
      });
  });
  await page.goto("/scanner");
  await page.getByText("Advanced scan settings", { exact: true }).click();
  await page
    .getByLabel("Futures question")
    .fill("Guarantee my next winning trade");
  await page.getByRole("button", { name: "Scan Futures", exact: true }).click();
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "supported Futures shortlist question" }),
  ).toBeVisible();
  await expect(page.getByLabel("Futures scan results")).toHaveCount(0);
});

test("one click scans five candidates per side without a question", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let submitted: FuturesScanRequest | null = null;
  await page.route("**/workspaces/*/futures-scanner/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/configuration"))
      return route.fulfill({ json: { enabled: true, defaults } });
    if (path.endsWith("/runs")) return route.fulfill({ json: [] });
    const payload = route.request().postDataJSON() as FuturesScanRequest;
    submitted = payload;
    const response = fixture();
    return route.fulfill({
      json: {
        ...response,
        request: payload,
        results: response.results.slice(0, 1),
      },
    });
  });

  await page.goto("/scanner");
  await expect(page.getByLabel("Futures question")).toBeHidden();
  await page.getByRole("button", { name: "Scan Futures", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "intraday candidates" }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "swing candidates" }),
  ).toHaveCount(0);
  expect(submitted).toMatchObject({
    horizon: "intraday",
    limit_per_side: 5,
    question: null,
  });
});
