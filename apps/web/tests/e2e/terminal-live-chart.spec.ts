import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";

test("terminal prefers the matching live source and displays a forming candle", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let liveReads = 0;
  await page.route("**/data-sources?*", async (route) => {
    await route.fulfill({
      json: [
        {
          id: "samples",
          name: "Sample market history",
          status: "active",
          provider: "quantrift_sample",
          source_type: "json_import",
        },
        {
          id: "live",
          name: "Binance Spot Live",
          status: "active",
          provider: "binance",
          source_type: "websocket_live",
        },
      ],
    });
  });
  await page.route("**/live/subscriptions?*", async (route) => {
    await route.fulfill({
      json: [{ source_id: "live", timeframe: "1h", status: "active" }],
    });
  });
  await page.route("**/candles?*", async (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (
      params.get("source_id") !== "live" ||
      params.get("include_partial") !== "true"
    )
      return route.fulfill({ json: [] });
    liveReads++;
    const hour = Math.floor(Date.now() / 3_600_000) * 3_600_000;
    await route.fulfill({
      json: [true, false].map((final, index) => ({
        id: `live-${index}`,
        timestamp: new Date(hour - (1 - index) * 3_600_000).toISOString(),
        open: "100",
        high: "115",
        low: "99",
        close: final ? "102" : liveReads === 1 ? "113" : "114",
        volume: "10",
        is_final: final,
        quality_score: null,
      })),
    });
  });
  await page.goto("/terminal");
  await expect(page.getByLabel("Chart data source")).toHaveValue("live");
  await expect(page.getByText("Forming candle", { exact: true })).toBeVisible();
  await expect(
    page.getByText("3s live refresh", { exact: true }),
  ).toBeVisible();
  await expect.poll(() => liveReads).toBeGreaterThan(1);
  await expect(page.getByText("114", { exact: true }).first()).toBeVisible();
});
