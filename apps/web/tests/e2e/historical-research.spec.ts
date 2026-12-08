import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import { historicalExperimentFixture } from "./fixtures/historicalResearchFixtures";
import { researchFixture } from "./fixtures/researchFixtures";
import { historicalChartCandles } from "../../src/lib/historical-research/charts";
import { researchChartCandles } from "../../src/lib/market-research/chart";

test("historical experiment controls remain disabled until configured", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let writes = 0;
  await page.route("**/backtest-experiments/research/**", async (route) => {
    if (route.request().method() !== "GET") writes++;
    await route.fulfill({
      json: route.request().url().includes("configuration")
        ? { enabled: false }
        : [],
    });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Experiments", exact: true }).click();
  await expect(
    page.getByText(/Historical experiments are disabled/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Queue historical experiment" }),
  ).toHaveCount(0);
  expect(writes).toBe(0);
});

test("queued research shows progress, denominators, uncertainty, and completed results", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let workspace = "";
  let polls = 0;
  await page.route("**/backtest-experiments/research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/configuration")) {
      await route.fulfill({
        json: {
          enabled: true,
          max_days: 366,
          max_symbols: 5,
          max_observations: 5000,
          max_cohorts: 64,
          batch_size: 5,
        },
      });
    } else if (url.pathname.endsWith("/observations")) {
      await route.fulfill({
        json: {
          experiment_status: "completed_with_warnings",
          offset: 0,
          limit: 25,
          next_offset: null,
          observations: [],
        },
      });
    } else if (route.request().method() === "POST") {
      workspace = route.request().postDataJSON().workspace_id;
      await route.fulfill({
        status: 202,
        json: historicalExperimentFixture(workspace),
      });
    } else if (url.pathname.endsWith("/historical-experiment")) {
      polls++;
      await route.fulfill({
        json: historicalExperimentFixture(
          workspace,
          polls >= 2 ? "completed_with_warnings" : "running",
        ),
      });
    } else await route.fulfill({ json: [] });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Experiments", exact: true }).click();
  await page
    .getByRole("button", { name: "Queue historical experiment" })
    .click();
  await expect(page.getByText(/5\/40 observations processed/)).toBeVisible();
  await expect(
    page.getByText(/Partial replay records are shown only as progress/),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Historical descriptive statistics" }),
  ).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/60% · 6\/10/)).toBeVisible();
  await expect(
    page.getByText(/INSUFFICIENT|insufficient evidence/).first(),
  ).toBeVisible();
  await expect(page.getByText(/Raw 40 · deduplicated 20/)).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Compatible baseline comparisons" }),
  ).toBeVisible();
});

test("historical submission errors remain visible without fabricated results", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  await page.route("**/backtest-experiments/research/**", async (route) => {
    if (route.request().method() === "POST")
      await route.fulfill({
        status: 422,
        json: {
          error: {
            code: "research_dataset_limit",
            message: "Dataset exceeds configured observation limit",
          },
        },
      });
    else
      await route.fulfill({
        json: route.request().url().includes("configuration")
          ? {
              enabled: true,
              max_days: 366,
              max_symbols: 5,
              max_observations: 5000,
              max_cohorts: 64,
              batch_size: 5,
            }
          : [],
      });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Experiments", exact: true }).click();
  await page
    .getByRole("button", { name: "Queue historical experiment" })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "Dataset exceeds configured observation limit",
  );
  await expect(
    page.getByRole("heading", { name: "Historical descriptive statistics" }),
  ).toHaveCount(0);
});

test("original and subsequent chart windows cannot be mixed", () => {
  const original = researchFixture();
  const rows = historicalChartCandles([
    {
      id: "past",
      timestamp: "2026-05-10T10:30:00Z",
      open: "100",
      high: "101",
      low: "99",
      close: "100",
      volume: "10",
      is_final: true,
    },
    {
      id: "future",
      timestamp: "2026-05-10T10:35:00Z",
      open: "100",
      high: "201",
      low: "99",
      close: "200",
      volume: "10",
      is_final: true,
    },
  ]);
  expect(
    researchChartCandles(rows, original.snapshot.observation_at, 300000).map(
      (row) => row.id,
    ),
  ).toEqual(["past"]);
  expect(
    rows
      .filter(
        (row) =>
          Date.parse(row.timestamp) >=
          Date.parse(original.snapshot.observation_at),
      )
      .map((row) => row.id),
  ).toEqual(["future"]);
});

test("research exports preserve the server artifact without normalizing immutable keys", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const artifact = {
    exportVersion: "research_export_v1",
    datasetIdentity: "frozen-dataset",
    membershipPage: { nextOffset: 25, observedSymbols: { ETHUSDT: 10 } },
    exactOriginalConfiguration: { researchEngineVersion: "market_research_v1" },
  };
  await page.route("**/backtest-experiments/research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/configuration"))
      await route.fulfill({
        json: {
          enabled: true,
          max_days: 366,
          max_symbols: 5,
          max_observations: 5000,
          max_cohorts: 64,
          batch_size: 5,
        },
      });
    else if (url.pathname.endsWith("/export"))
      await route.fulfill({ json: artifact });
    else if (url.pathname.endsWith("/observations"))
      await route.fulfill({
        json: { observations: [], offset: 0, limit: 25, next_offset: null },
      });
    else
      await route.fulfill({
        json: [
          historicalExperimentFixture(
            url.searchParams.get("workspace_id") || "workspace",
            "completed_with_warnings",
          ),
        ],
      });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Experiments", exact: true }).click();
  await page
    .getByLabel("Saved historical experiments")
    .selectOption("historical-experiment");
  const downloaded = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export results and this observation page" })
    .click();
  const stream = await (await downloaded).createReadStream();
  if (!stream) throw new Error("Research export stream is unavailable");
  let content = "";
  for await (const chunk of stream) content += chunk.toString();
  expect(JSON.parse(content)).toEqual(artifact);
});
