import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import {
  scannerCalculation,
  scannerDetail,
  scannerObservationId,
  scannerRun,
  scannerSchedule,
  scannerWorkspaceId,
} from "./fixtures/researchScannerFixtures";
import { nativeDefinitions } from "./fixtures/nativeStudioFixtures";
import {
  changesHistoricalContext,
  eligibleObservationChart,
} from "../../src/lib/research-scanner/identity";

test("historical research chart rejects foreign, revised and future responses", () => {
  expect(
    eligibleObservationChart(
      scannerWorkspaceId,
      scannerDetail,
      scannerCalculation,
    ),
  ).toBe(true);
  const foreign = structuredClone(scannerCalculation);
  foreign.dataset.workspace_id = "other-workspace";
  expect(
    eligibleObservationChart(scannerWorkspaceId, scannerDetail, foreign),
  ).toBe(false);
  const revised = structuredClone(scannerCalculation);
  revised.dataset.fingerprint = "later-backfill";
  expect(
    eligibleObservationChart(scannerWorkspaceId, scannerDetail, revised),
  ).toBe(false);
  const future = structuredClone(scannerCalculation);
  future.candles.at(-1)!.available_at = "2026-05-11T00:00:00Z";
  expect(
    eligibleObservationChart(scannerWorkspaceId, scannerDetail, future),
  ).toBe(false);
});

test("research scanner restores evidence, filters history and uses persisted inbox state", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let unread = 1;
  let runsStarted = 0;
  let savedSchedule = structuredClone(scannerSchedule);
  await page.route("**/indicator-studio/definitions", (route) =>
    route.fulfill({ json: nativeDefinitions }),
  );
  await page.route("**/research-scanner/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith("/availability"))
      return route.fulfill({
        json: {
          enabled: true,
          can_write: true,
          notifications_enabled: true,
          email_available: false,
          max_datasets: 40,
          history_limit: 500,
          earliest_excluded_at: "2026-05-11T00:00:00Z",
        },
      });
    if (path.endsWith("/datasets")) return route.fulfill({ json: [] });
    if (path.endsWith("/schedule")) {
      if (route.request().method() === "PUT")
        savedSchedule = {
          ...savedSchedule,
          revision: 2,
          settings: route.request().postDataJSON(),
        };
      return route.fulfill({ json: savedSchedule });
    }
    if (path.endsWith("/runs")) {
      if (route.request().method() === "POST") runsStarted++;
      return route.fulfill({
        json: route.request().method() === "POST" ? scannerRun : [scannerRun],
      });
    }
    if (path.endsWith("/observations"))
      return route.fulfill({
        json:
          url.searchParams.get("symbol") === "MISSING"
            ? []
            : [scannerDetail.observation],
      });
    if (path.endsWith(`/${scannerObservationId}/calculate`))
      return route.fulfill({ json: scannerCalculation });
    if (path.endsWith(`/${scannerObservationId}`))
      return route.fulfill({ json: scannerDetail });
    if (path.endsWith("/inbox/read-all")) {
      unread = 0;
      return route.fulfill({ json: { read: true } });
    }
    if (path.endsWith("/inbox"))
      return route.fulfill({
        json: {
          unread_count: unread,
          messages: [
            {
              id: "message",
              channel: "in_app",
              event_type: "daily_research_completed",
              title: "Daily historical research completed",
              body: "One descriptive historical event was persisted.",
              payload_json: { run_id: scannerRun.id },
              status: "delivered",
              read_at: unread ? null : "2026-05-18T04:00:00Z",
              created_at: "2026-05-18T03:00:01Z",
              attempts: 1,
              result_json: { history: [] },
              error_message: null,
            },
          ],
        },
      });
    if (path.includes("/runs/")) return route.fulfill({ json: scannerRun });
    return route.fulfill({
      status: 404,
      json: { error: { message: "No deterministic fixture." } },
    });
  });
  await page.goto(
    `/terminal/research-scanner?workspaceId=${scannerWorkspaceId}&observationId=${scannerObservationId}`,
  );
  await expect(
    page.getByRole("heading", { name: "Market discovery & research inbox" }),
  ).toBeVisible();
  await expect(
    page.getByLabel("Historical native indicator chart"),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open full historical terminal" }),
  ).toHaveAttribute("href", /nativeObservation=.*researchDiscovery=/);
  await expect(
    page.getByRole("heading", { name: "Research inbox · 1 unread" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Mark all as read", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Research inbox · 0 unread" }),
  ).toBeVisible();
  await page.getByLabel("Symbol", { exact: true }).fill("MISSING");
  await expect(
    page.getByText("No matching historical observations.", { exact: false }),
  ).toBeVisible();
  expect(runsStarted).toBe(0);
  await page
    .getByText("Schedule, research universe & delivery preferences", {
      exact: true,
    })
    .click();
  await page.getByLabel("Enable daily historical discovery").check();
  await page
    .getByRole("button", { name: "Save research preferences", exact: true })
    .click();
  await expect.poll(() => savedSchedule.settings.enabled).toBe(true);
  expect(runsStarted).toBe(0);
});

test("disabled research does not start work or request historical datasets", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const requests: string[] = [];
  await page.route("**/research-scanner/**", (route) => {
    requests.push(route.request().url());
    return route.fulfill({
      json: {
        enabled: false,
        can_write: false,
        notifications_enabled: false,
        email_available: false,
        max_datasets: 40,
        history_limit: 500,
        earliest_excluded_at: "2026-05-11T00:00:00Z",
      },
    });
  });
  await page.goto("/terminal/research-scanner");
  await expect(
    page.getByRole("heading", {
      name: "Scheduled historical research is disabled",
    }),
  ).toBeVisible();
  expect(requests.every((url) => url.endsWith("/availability"))).toBe(true);
});

test("historical navigation changes context explicitly while panning preserves its cutoff", () => {
  const current = new URLSearchParams({
    workspaceId: scannerWorkspaceId,
    sourceId: scannerCalculation.dataset.source_id,
    symbolId: scannerCalculation.dataset.symbol_id,
    timeframe: "5m",
    nativeObservation: "2026-05-10T10:35:00Z",
  });
  expect(
    changesHistoricalContext(current, { endTime: "2026-05-09T00:00:00Z" }),
  ).toBe(false);
  expect(
    changesHistoricalContext(current, {
      nativeObservation: "2026-05-10T10:35:00+00:00",
    }),
  ).toBe(false);
  expect(
    changesHistoricalContext(current, {
      nativeObservation: "2026-05-10T10:30:00Z",
    }),
  ).toBe(true);
  expect(
    changesHistoricalContext(current, { sourceId: "another-source" }),
  ).toBe(true);
  expect(changesHistoricalContext(current, { nativeObservation: null })).toBe(
    true,
  );
});
