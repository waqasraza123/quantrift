import { expect, test, type Page } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import type {
  Decision,
  HistoricalContext,
  Ledger,
  Portfolio,
  Run,
  Transaction,
} from "../../src/lib/paper-lab/types";

const start = "2026-05-10T10:00:00Z";
function runFixture(id = "simulation-one"): Run {
  return {
    id,
    portfolioId: "virtual-one",
    previousRunId: null,
    status: "paused",
    replayAt: start,
    targetAt: null,
    preparedCount: 4,
    observationCount: 4,
    datasetIdentity: "synthetic-dataset-fingerprint",
    configuration: {
      startAt: start,
      endAt: "2026-05-10T10:15:00Z",
      timeframe: "5m",
      startingBalance: "1000",
      currency: "USDT",
      engineVersion: "historical_paper_v1",
      costs: { feePercent: "0", fixedCost: "0", adjustmentBps: "0" },
      series: [{ symbolId: "spot-symbol", sourceId: "spot-source" }],
      fillConvention: "next_finalized_close",
      costBasis: "weighted_average_including_costs",
    },
    series: [
      {
        symbolId: "spot-symbol",
        sourceId: "spot-source",
        symbol: "SYNTHETICUSDT",
      },
    ],
    account: {
      cash: "1000",
      positions: {},
      costs: "0",
      fees: "0",
      adjustments: "0",
      realized: "0",
      transactions: 0,
      positive: 0,
      negative: 0,
      neutral: 0,
    },
    valuation: {
      at: start,
      complete: true,
      cash: "1000",
      holdingsValue: "0",
      equity: "1000",
      unrealized: "0",
      holdings: {},
      warnings: [],
    },
    performance: null,
    errorCode: null,
    errorMessage: null,
    warnings: [
      "Synthetic fixture records represent virtual historical simulation only.",
      "Historical outcomes do not establish future performance or sound reasoning.",
    ],
    simulated: true,
  };
}

async function mount(
  page: Page,
  options: { disabled?: boolean; slowFirst?: boolean } = {},
) {
  const portfolios: Portfolio[] = [
    {
      id: "virtual-one",
      name: "Synthetic virtual research",
      startingBalance: "1000",
      currency: "USDT",
      archived: false,
      simulated: true,
    },
  ];
  const runs = [runFixture(), runFixture("simulation-two")],
    decisions: Decision[] = [],
    transactions: Transaction[] = [],
    ledger: Ledger[] = [
      {
        id: "opening",
        transactionId: null,
        ordinal: 0,
        accountingAt: start,
        kind: "starting_funds",
        cashDelta: "1000",
        quantityDelta: "0",
        balance: "1000",
      } as Ledger,
    ];
  let serial = 0,
    release: (() => void) | undefined,
    unblockStarted: (() => void) | undefined;
  const blocked = new Promise<void>((resolve) => {
    unblockStarted = resolve;
  });
  const submissions: Record<string, unknown>[] = [];
  await page.route("**/paper-lab/**", async (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname,
      method = route.request().method();
    if (path.endsWith("/availability"))
      return route.fulfill({
        json: {
          enabled: !options.disabled,
          canWrite: true,
          simulated: true,
          fillConvention: "next_finalized_close",
        },
      });
    if (path.endsWith("/portfolios")) {
      if (method === "POST") {
        const body = route.request().postDataJSON();
        portfolios.push({
          id: `virtual-${++serial}`,
          name: body.name,
          startingBalance: body.startingBalance,
          currency: "USDT",
          archived: false,
          simulated: true,
        });
        return route.fulfill({ json: portfolios.at(-1) });
      }
      return route.fulfill({ json: portfolios });
    }
    if (path.endsWith("/runs") && path.includes("/portfolios/")) {
      if (method === "POST") {
        const body = route.request().postDataJSON();
        const next = {
          ...runFixture(`reset-${++serial}`),
          status: "preparing",
          previousRunId: body.previousRunId,
          preparedCount: 0,
        };
        runs.push(next);
        return route.fulfill({ json: next });
      }
      return route.fulfill({ json: runs });
    }
    const run = runs.find((item) => path.includes(`/${item.id}`)) || runs[0];
    if (path.endsWith("/commands")) {
      const body = route.request().postDataJSON();
      submissions.push(body);
      if (body.action === "pause") run.status = "paused";
      else if (body.action === "cancel") run.status = "cancelled";
      else if (body.action === "advance") {
        if (body.steps >= 3) {
          run.status = "completed";
          run.replayAt = run.configuration.endAt;
          run.performance = {
            startingEquity: "1000",
            endingEquity: "1000",
            netReturnPercent: "0",
            grossReturnPercent: "0",
            realized: "0",
            unrealized: "0",
            totalCosts: "0",
            feesAndFixedCosts: "0",
            priceAdjustmentCosts: "0",
            transactionCount: transactions.length,
            positiveDisposals: 0,
            negativeDisposals: 0,
            neutralDisposals: 0,
            maximumDrawdownPercent: "0",
            incompleteValuations: 0,
            curve: [
              {
                at: start,
                equity: "1000",
                drawdownPercent: "0",
                complete: true,
              },
              {
                at: run.replayAt,
                equity: "1000",
                drawdownPercent: "0",
                complete: true,
              },
            ],
            warnings: [],
            grossDefinition:
              "Recorded cost add-back over the same manual quantities.",
            outcomeCountDefinition:
              "Counts refer to realized disposals, not independent episodes.",
          };
        } else {
          run.replayAt = "2026-05-10T10:05:00Z";
          run.status = "paused";
        }
        if (decisions.length && !transactions.length) {
          decisions[0].status = "applied";
          transactions.push({
            id: "transaction-one",
            decisionId: decisions[0].id,
            accountingAt: run.replayAt,
            quantity: decisions[0].quantity,
            simulatedPrice: "110",
            grossValue: "110",
            fee: "0",
            fixedCost: "0",
            priceAdjustment: "0",
            totalCost: "0",
            cashDelta: "-110",
            realized: null,
            details: { simulated: true },
          });
        }
      }
      return route.fulfill({
        json: { runId: run.id, status: run.status, clock: run.replayAt },
      });
    }
    if (path.endsWith("/decisions")) {
      if (method === "POST") {
        const body = route.request().postDataJSON();
        submissions.push(body);
        const row: Decision = {
          id: `decision-${++serial}`,
          runId: run.id,
          symbolId: body.symbolId,
          ordinal: decisions.length,
          decisionAt: run.replayAt,
          eligibleAt: "2026-05-10T10:05:00Z",
          side: body.side,
          quantity: body.quantity,
          reasoning: body.reasoning,
          status: "pending",
          snapshotId: body.snapshotId,
          assessmentId: body.assessmentId,
          experimentId: body.experimentId,
          journalEntryId: "original-journal",
          errorCode: null,
          evidence: { contradictory: body.contradictoryEvidence },
        };
        decisions.push(row);
        return route.fulfill({ json: row });
      }
      return route.fulfill({ json: decisions });
    }
    if (path.endsWith("/transactions"))
      return route.fulfill({ json: transactions });
    if (path.endsWith("/ledger")) return route.fulfill({ json: ledger });
    if (path.endsWith("/valuations"))
      return route.fulfill({ json: [run.valuation] });
    if (path.endsWith("/reviews")) {
      if (method === "POST")
        return route.fulfill({
          json: {
            id: "review-one",
            decisionId: decisions[0]?.id,
            availableAt: run.replayAt,
            result: route.request().postDataJSON(),
            journalReviewId: "separate-journal-review",
          },
        });
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/comparison"))
      return route.fulfill({
        json: {
          baseline: "unchanged_virtual_cash",
          differencePercentagePoints: "0",
          limitations: ["Descriptive only; not a recommendation."],
        },
      });
    if (path.endsWith("/context")) {
      const context: HistoricalContext = {
        clock: run.replayAt,
        sourceId: "spot-source",
        snapshotIds: ["original-snapshot"],
        candles: [
          {
            id: "known",
            timestamp: "2026-05-10T09:55:00Z",
            availableAt: start,
            open: "100",
            high: "101",
            low: "99",
            close: "100",
            isFinal: true,
          },
          {
            id: "future",
            timestamp: "2026-05-10T10:00:00Z",
            availableAt: "2026-05-10T10:05:00Z",
            open: "110",
            high: "111",
            low: "109",
            close: "110",
            isFinal: true,
          },
        ],
      };
      return route.fulfill({ json: context });
    }
    if (path.includes("/snapshot/"))
      return route.fulfill({
        json: {
          observationAt: start,
          structure: "Stored original synthetic observation",
          futureOutcome: null,
        },
      });
    if (path.endsWith("/export"))
      return route.fulfill({
        json: {
          contract: "paper_simulation_export_v1",
          datasetIdentity: run.datasetIdentity,
          configuration: run.configuration,
          performance: run.performance,
          items: transactions,
          nextOffset: null,
        },
      });
    if (path.endsWith("/archive")) {
      portfolios[0].archived = true;
      return route.fulfill({ json: portfolios[0] });
    }
    if (options.slowFirst && path.endsWith("/simulation-one")) {
      await new Promise<void>((resolve) => {
        release = resolve;
        unblockStarted?.();
      });
    }
    return route.fulfill({ json: run });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Paper Lab", exact: true }).click();
  const panel = page.getByRole("region", {
    name: "Historical Paper Lab",
    exact: true,
  });
  await panel
    .getByLabel("Owned virtual portfolio", { exact: true })
    .selectOption("virtual-one");
  await expect(
    panel
      .getByLabel("Saved historical simulation", { exact: true })
      .getByRole("option", { name: /2026-05/ })
      .first(),
  ).toBeAttached();
  await panel
    .getByLabel("Saved historical simulation", { exact: true })
    .selectOption("simulation-one");
  return {
    panel,
    runs,
    decisions,
    transactions,
    submissions,
    blocked,
    release: () => release?.(),
  };
}

test.beforeEach(async ({ request }) => {
  await setMockApiScenario(request, "ready-overview");
});

test("virtual accounting and replay clock replace unrelated live terminal quotes", async ({
  page,
}) => {
  const state = await mount(page);
  await expect(
    state.panel.getByLabel("Virtual portfolio overview", { exact: true }),
  ).toContainText("1000");
  await expect(
    state.panel.getByText(
      "All funds, holdings, transactions and performance here are virtual.",
      { exact: false },
    ),
  ).toBeVisible();
  await expect(page.locator(".qt-market-price")).toHaveCount(0);
  await expect(
    state.panel.getByLabel("Eligible historical candle count"),
  ).toContainText("1 eligible");
  await expect(
    state.panel.getByLabel("Virtual asset quantity", { exact: true }),
  ).toHaveValue("");
});

test("user composes a manual decision, then historical replay makes the simulated transaction visible", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByLabel("Virtual asset quantity", { exact: true })
    .fill("1");
  await state.panel
    .getByLabel("Original reasoning and uncertainty", { exact: true })
    .fill("A manually authored hypothesis; future observations are unknown.");
  await state.panel
    .getByRole("button", { name: "Record hypothetical decision", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Hypothetical decision history", { exact: true }),
  ).toContainText("pending");
  expect(state.transactions).toHaveLength(0);
  await state.panel
    .getByRole("button", { name: "Advance historical replay", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Simulated transactions", { exact: true }),
  ).toContainText("110");
  expect(state.submissions.find((item) => item.reasoning)?.quantity).toBe("1");
  expect(state.submissions.find((item) => item.reasoning)?.expectedClock).toBe(
    start,
  );
});

test("completed simulation renders equity, drawdown, costs and compatible baseline descriptions", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByLabel("Native steps to advance", { exact: true })
    .fill("3");
  await state.panel
    .getByRole("button", { name: "Advance historical replay", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Completed simulation performance", { exact: true }),
  ).toBeVisible();
  await expect(
    state.panel.getByLabel("Simulated equity curve", { exact: true }),
  ).toBeVisible();
  await expect(
    state.panel.getByLabel("Historical drawdown chart", { exact: true }),
  ).toBeVisible();
  await expect(
    state.panel.getByText(/Recorded prices already include the adjustment/),
  ).toBeVisible();
  await state.panel
    .getByRole("button", { name: "Compare historical baseline", exact: true })
    .click();
  await expect(state.panel.getByText(/unchanged_virtual_cash/)).toBeVisible();
});

test("saved original research is separate from subsequent journal reflection", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByRole("button", { name: /Inspect stored original research/ })
    .click();
  await expect(
    state.panel.getByText(/Stored original synthetic observation/),
  ).toBeVisible();
  await expect(
    state.panel.getByLabel("Retrospective decision review", { exact: true }),
  ).toHaveCount(0);
  await state.panel
    .getByLabel("Native steps to advance", { exact: true })
    .fill("3");
  await state.panel
    .getByRole("button", { name: "Advance historical replay", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Retrospective decision review", { exact: true }),
  ).toContainText("These labels are your research assessment");
});

test("cancelled historical replay cannot accept another virtual decision", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByRole("button", { name: "Cancel simulation", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Virtual portfolio overview", { exact: true }),
  ).toContainText("cancelled");
  await expect(
    state.panel.getByLabel("Virtual asset quantity", { exact: true }),
  ).toBeDisabled();
  expect(state.transactions).toHaveLength(0);
});

test("reset creates a new version and retains earlier historical records", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByRole("button", {
      name: "Reset as a new independent simulation version",
      exact: true,
    })
    .click();
  await expect(
    state.panel.getByLabel("Virtual portfolio overview", { exact: true }),
  ).toContainText("preparing");
  expect(state.runs.at(-1)?.previousRunId).toBe("simulation-one");
  expect(state.runs[0].status).toBe("paused");
});

test("conversation-independent stale simulation responses are discarded after switching versions", async ({
  page,
}) => {
  const state = await mount(page, { slowFirst: true });
  await state.blocked;
  state.runs[1].replayAt = "2026-05-10T10:05:00Z";
  await state.panel
    .getByLabel("Saved historical simulation", { exact: true })
    .selectOption("simulation-two");
  await expect(
    state.panel.getByLabel("Virtual portfolio overview", { exact: true }),
  ).toContainText("10:05:00 UTC");
  state.release();
  await expect(
    state.panel.getByLabel("Virtual portfolio overview", { exact: true }),
  ).not.toContainText("10:00:00 UTC");
});

test("feature disabled state preserves reads and existing terminal compatibility", async ({
  page,
}) => {
  const state = await mount(page, { disabled: true });
  await expect(state.panel.getByText(/Paper Lab is disabled/)).toBeVisible();
  await expect(
    state.panel.getByLabel("Virtual asset quantity", { exact: true }),
  ).toBeDisabled();
  await state.panel
    .getByRole("button", { name: "Exit historical Paper Lab", exact: true })
    .click();
  await expect(
    page.getByRole("tab", { name: "Intelligence", exact: true }),
  ).toBeVisible();
});

test("completed export downloads reproducible recorded simulation data", async ({
  page,
}) => {
  const state = await mount(page);
  await state.panel
    .getByLabel("Native steps to advance", { exact: true })
    .fill("3");
  await state.panel
    .getByRole("button", { name: "Advance historical replay", exact: true })
    .click();
  const pending = page.waitForEvent("download");
  await state.panel
    .getByRole("button", {
      name: "Export simulation section page",
      exact: true,
    })
    .click();
  expect((await pending).suggestedFilename()).toContain("quantrift-simulated-");
});
