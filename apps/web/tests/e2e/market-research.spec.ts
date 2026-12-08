import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import { researchFixture } from "./fixtures/researchFixtures";
import {
  researchChartCandles,
  researchDrawings,
} from "../../src/lib/market-research/chart";
import {
  researchObservationInput,
  researchUtcTimestamp,
} from "../../src/lib/market-research/presentation";
import type { ChartCandle } from "../../src/lib/charts/types";
import type { ResearchSnapshot } from "../../src/lib/market-research/types";

test("historical chart cutoff requires final, fully closed candles", () => {
  const record = researchFixture();
  const candles: ChartCandle[] = [
    "2026-05-10T10:25:00Z",
    "2026-05-10T10:30:00Z",
    "2026-05-10T10:35:00Z",
  ].map((timestamp, index) => ({
    id: String(index),
    timestamp,
    open: 100,
    high: 102,
    low: 99,
    close: 101,
    volume: 1,
    isFinal: true,
    qualityScore: null,
  }));
  expect(
    researchChartCandles(candles, record.snapshot.observation_at, 300000),
  ).toHaveLength(2);
  candles[1].isFinal = false;
  expect(
    researchChartCandles(candles, record.snapshot.observation_at, 300000),
  ).toHaveLength(1);
  expect(researchDrawings(record, "5m")).toHaveLength(1);
  record.snapshot.lower.patterns[0].pivots[1].available_at =
    "2026-05-10T11:00:00Z";
  expect(researchDrawings(record, "5m")).toHaveLength(0);
});

test("disabled intelligence does not generate research or affect existing terminal tabs", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let mutations = 0;
  await page.route("**/market-research/**", async (route) => {
    if (route.request().method() !== "GET") mutations++;
    await route.fulfill({ json: { enabled: false, configuration: {} } });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  await expect(
    page.getByText(/Historical intelligence is disabled or unavailable/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Construct historical snapshot" }),
  ).toHaveCount(0);
  expect(mutations).toBe(0);
  await page.getByRole("tab", { name: "Overview", exact: true }).click();
  await expect(
    page.getByRole("tab", { name: "Overview", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
});

test("historical intelligence shows separate measurements, uncertainty, and confirmation", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const saved: ResearchSnapshot[] = [];
  await page.route("**/market-research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("/assessments")) {
      await route.fulfill({
        json: url.pathname.endsWith("/availability")
          ? {
              available: false,
              reason: "AI research is disabled in deterministic fixtures.",
            }
          : [],
      });
      return;
    }
    if (url.pathname.endsWith("/configuration")) {
      await route.fulfill({
        json: {
          enabled: true,
          configuration: { higher_timeframe: "1h", lower_timeframe: "5m" },
        },
      });
    } else if (url.pathname.endsWith("/outcomes")) {
      await route.fulfill({ json: [] });
    } else if (route.request().method() === "POST") {
      const payload = route.request().postDataJSON();
      const record = researchFixture(
        payload.workspaceId,
        payload.symbolId,
        payload.sourceId,
      );
      record.snapshot.observation_at = payload.observationAt;
      saved.push(record);
      await route.fulfill({ json: record });
    } else {
      await route.fulfill({ json: saved });
    }
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  await page.getByLabel("Observation timestamp (UTC)").fill("2026-05-10T10:35");
  await page
    .getByRole("button", { name: "Construct historical snapshot", exact: true })
    .click();
  await expect(page.getByText(/Historical replay timestamp:/)).toContainText(
    "2026-05-10 10:35:00 UTC",
  );
  await expect(
    page.getByRole("heading", { name: /Competing explanations/ }),
  ).toBeVisible();
  await expect(
    page.getByText(/Repeated pressure may be weakening/),
  ).toBeVisible();
  await expect(
    page.getByText("MACD line / signal / histogram", { exact: true }),
  ).toHaveCount(2);
  await expect(page.getByText(/equal low momentum disagreement/)).toBeVisible();
  await expect(page.getByText(/Probability unavailable/)).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /Subsequent outcomes/ }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Exit historical research snapshot" })
    .click();
  await expect(page.getByText(/Historical replay timestamp:/)).toHaveCount(0);
});

function responseGate() {
  let release: (() => void) | null = null;
  const promise = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { promise, release: () => release?.() };
}

test("switching research snapshots cancels an outcome belonging to the previous snapshot", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const releaseOutcome = responseGate();
  const outcomeStarted = responseGate();
  const outcomeFinished = responseGate();
  const saved: ResearchSnapshot[] = [];
  await page.route("**/market-research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("/assessments")) {
      await route.fulfill({
        json: url.pathname.endsWith("/availability")
          ? {
              available: false,
              reason: "AI research is disabled in deterministic fixtures.",
            }
          : [],
      });
      return;
    }
    if (url.pathname.endsWith("/configuration")) {
      await route.fulfill({ json: { enabled: true, configuration: {} } });
    } else if (
      url.pathname.endsWith("/outcomes") &&
      route.request().method() === "POST"
    ) {
      outcomeStarted.release();
      await releaseOutcome.promise;
      try {
        await route.fulfill({
          json: {
            id: "old-outcome",
            snapshot_id: "snapshot-1035",
            horizon_candles: 12,
            evaluated_at: "2026-05-10T12:00:00Z",
            result: {
              reference_close: "100",
              final_close: "999",
              close_change_pct: "899",
              observations: [],
              probability: null,
            },
          },
        });
      } finally {
        outcomeFinished.release();
      }
    } else if (url.pathname.endsWith("/outcomes")) {
      await route.fulfill({ json: [] });
    } else if (route.request().method() === "POST") {
      const payload = route.request().postDataJSON();
      const record = researchFixture(
        payload.workspaceId,
        payload.symbolId,
        payload.sourceId,
      );
      record.id = payload.observationAt.includes("10:35")
        ? "snapshot-1035"
        : "snapshot-1040";
      record.snapshot.observation_at = payload.observationAt;
      saved.push(record);
      await route.fulfill({ json: record });
    } else {
      await route.fulfill({ json: saved });
    }
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  for (const timestamp of ["2026-05-10T10:35", "2026-05-10T10:40"]) {
    await page.getByLabel("Observation timestamp (UTC)").fill(timestamp);
    await page
      .getByRole("button", {
        name: "Construct historical snapshot",
        exact: true,
      })
      .click();
    await expect(page.getByText(/Historical replay timestamp:/)).toContainText(
      timestamp.endsWith("35") ? "10:35:00" : "10:40:00",
    );
  }
  await page
    .getByLabel("Saved historical snapshots")
    .selectOption("snapshot-1035");
  await page.getByLabel("Evaluate as of (UTC)").fill("2026-05-10T12:00");
  await page
    .getByRole("button", { name: "Evaluate stored future candles" })
    .click();
  await outcomeStarted.promise;
  const aborted = page.waitForEvent("requestfailed", {
    predicate: (event) =>
      event.method() === "POST" &&
      event.url().includes("snapshot-1035/outcomes"),
  });
  try {
    await page
      .getByLabel("Saved historical snapshots")
      .selectOption("snapshot-1040");
    await aborted;
    await expect(page.getByText(/Historical replay timestamp:/)).toContainText(
      "10:40:00",
    );
    await expect(
      page.getByRole("button", {
        name: "Construct historical snapshot",
        exact: true,
      }),
    ).toBeEnabled();
  } finally {
    releaseOutcome.release();
  }
  await outcomeFinished.promise;
  await expect(page.getByText(/later close 999/)).toHaveCount(0);
});

test("exiting historical research cancels a pending replacement snapshot", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const releaseReplacement = responseGate();
  const replacementStarted = responseGate();
  const replacementFinished = responseGate();
  const saved: ResearchSnapshot[] = [];
  await page.route("**/market-research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("/assessments")) {
      await route.fulfill({
        json: url.pathname.endsWith("/availability")
          ? {
              available: false,
              reason: "AI research is disabled in deterministic fixtures.",
            }
          : [],
      });
      return;
    }
    if (url.pathname.endsWith("/configuration")) {
      await route.fulfill({ json: { enabled: true, configuration: {} } });
    } else if (url.pathname.endsWith("/outcomes")) {
      await route.fulfill({ json: [] });
    } else if (route.request().method() === "POST") {
      const payload = route.request().postDataJSON();
      const record = researchFixture(
        payload.workspaceId,
        payload.symbolId,
        payload.sourceId,
      );
      record.snapshot.observation_at = payload.observationAt;
      const replacement = payload.observationAt.includes("10:40");
      if (replacement) {
        replacementStarted.release();
        await releaseReplacement.promise;
      }
      try {
        saved.push(record);
        await route.fulfill({ json: record });
      } finally {
        if (replacement) replacementFinished.release();
      }
    } else {
      await route.fulfill({ json: saved });
    }
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  await page.getByLabel("Observation timestamp (UTC)").fill("2026-05-10T10:35");
  await page
    .getByRole("button", { name: "Construct historical snapshot", exact: true })
    .click();
  await expect(page.getByText(/Historical replay timestamp:/)).toContainText(
    "10:35:00",
  );
  await page.getByLabel("Observation timestamp (UTC)").fill("2026-05-10T10:40");
  await page
    .getByRole("button", { name: "Construct historical snapshot", exact: true })
    .click();
  await replacementStarted.promise;
  const aborted = page.waitForEvent("requestfailed", {
    predicate: (event) =>
      event.method() === "POST" &&
      event.url().endsWith("/market-research/snapshots"),
  });
  try {
    await page
      .getByRole("button", { name: "Exit historical research snapshot" })
      .click();
    await aborted;
    await expect(
      page.getByRole("button", {
        name: "Construct historical snapshot",
        exact: true,
      }),
    ).toBeEnabled();
  } finally {
    releaseReplacement.release();
  }
  await replacementFinished.promise;
  await expect(page.getByText(/Historical replay timestamp:/)).toHaveCount(0);
});

test("research timestamps preserve seconds and explicitly interpret inputs as UTC", () => {
  const input = researchObservationInput("2026-05-10T12:35:27.125+02:00");
  expect(input).toBe("2026-05-10T10:35:27.125");
  expect(researchUtcTimestamp(input)).toBe("2026-05-10T10:35:27.125Z");
  expect(researchUtcTimestamp("2026-05-10T10:35")).toBe(
    "2026-05-10T10:35:00.000Z",
  );
  expect(() => researchUtcTimestamp("2026-02-30T10:35")).toThrow(
    "valid observation timestamp",
  );
  expect(() => researchUtcTimestamp("2026-05-10T10:35Z")).toThrow(
    "valid observation timestamp",
  );
});
