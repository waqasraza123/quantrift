import { expect, test, type Page } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import {
  nativeConfiguration,
  nativeDefinitions,
  nativeResult,
} from "./fixtures/nativeStudioFixtures";
import type {
  StudioConfiguration,
  StudioProfile,
  NativeDrawing,
  NativeCalculationRequest,
} from "../../src/lib/indicator-studio/types";

async function nativeMock(page: Page) {
  let calculations = 0;
  let configuration: StudioConfiguration = structuredClone(nativeConfiguration);
  let revision: number | null = null;
  const profiles: StudioProfile[] = [],
    drawings: NativeDrawing[] = [];
  await page.route("**/data-sources?*", async (route) => {
    const workspaceId = new URL(route.request().url()).searchParams.get(
      "workspace_id",
    );
    await route.fulfill({
      json: [
        {
          id: "native-historical-source",
          workspace_id: workspaceId,
          name: "Synthetic historical source",
          source_type: "json_import",
          provider: "test_fixture",
          status: "active",
          config_json: {},
        },
      ],
    });
  });
  await page.route("**/indicator-studio/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    if (path.endsWith("/availability"))
      return route.fulfill({
        json: {
          enabled: true,
          version: "indicator_studio_v1",
          can_persist: true,
          can_save_observation: true,
          limits: { history: 3000, instances: 24, panes: 8, drawings: 200 },
        },
      });
    if (path.endsWith("/definitions"))
      return route.fulfill({ json: nativeDefinitions });
    if (path.endsWith("/templates"))
      return route.fulfill({
        json: [
          {
            id: "clean_structure",
            name: "Clean Price Structure",
            configuration: nativeConfiguration,
          },
        ],
      });
    if (path.endsWith("/preferences")) {
      if (method === "PUT") {
        configuration = route.request().postDataJSON().configuration;
        revision = (revision || 0) + 1;
      }
      return route.fulfill({ json: { configuration, revision } });
    }
    if (path.endsWith("/calculate")) {
      calculations++;
      return route.fulfill({
        json: nativeResult(
          route.request().postDataJSON() as NativeCalculationRequest,
        ),
      });
    }
    if (path.endsWith("/profiles")) {
      if (method === "POST") {
        const payload = route.request().postDataJSON();
        const profile = {
          id: "saved-profile",
          name: payload.name,
          configuration: payload.configuration,
          revision: 1,
          updated_at: "2026-05-10T10:35:00Z",
        };
        profiles.push(profile);
        return route.fulfill({ json: profile });
      }
      return route.fulfill({ json: profiles });
    }
    if (path.endsWith("/drawings")) return route.fulfill({ json: drawings });
    if (path.includes("/drawings/") && method === "PUT") {
      const payload = route.request().postDataJSON();
      const drawing = {
        ...payload,
        revision:
          (drawings.find((item) => item.id === payload.id)?.revision || 0) + 1,
        exchange: "synthetic",
        market: "historical fixture",
        created_at: "2026-05-10T10:35:00Z",
        updated_at: "2026-05-10T10:35:00Z",
      };
      const index = drawings.findIndex((item) => item.id === drawing.id);
      if (index >= 0) drawings[index] = drawing;
      else drawings.push(drawing);
      return route.fulfill({ json: drawing });
    }
    return route.fulfill({
      status: 404,
      json: { error: { message: "Missing deterministic fixture" } },
    });
  });
  return { calculations: () => calculations, profiles, drawings };
}

test("Studio updates appearance without recalculation, duplicates indicators and restores saved layout", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const mock = await nativeMock(page);
  await page.goto("/terminal?nativeObservation=2026-05-10T10:35:00Z");
  await expect(
    page.getByLabel("Historical native indicator chart"),
  ).toBeVisible();
  await expect.poll(mock.calculations).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Indicators", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Indicator Studio" });
  await dialog
    .getByRole("button", { name: /Exponential moving average 20/ })
    .click();
  const before = mock.calculations();
  await dialog.getByLabel("color", { exact: true }).fill("#ffffff");
  await dialog.getByLabel("Period", { exact: true }).blur();
  expect(mock.calculations()).toBe(before);
  await dialog.getByLabel("Period", { exact: true }).fill("50");
  await expect.poll(mock.calculations).toBeGreaterThan(before);
  await dialog.getByRole("button", { name: "Duplicate", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: "Duplicate", exact: true }),
  ).toHaveCount(2);
  await dialog.getByText("Profiles, import & export", { exact: true }).click();
  await dialog
    .getByRole("button", { name: "Create profile", exact: true })
    .click();
  await expect.poll(() => mock.profiles.length).toBe(1);
  await dialog
    .getByRole("button", { name: "Save current layout", exact: true })
    .click();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.reload();
  await expect(page.locator(".qt-native-legend > span")).toHaveCount(2);
  await expect(
    page.locator(".qt-native-chart-host canvas").first(),
  ).toBeVisible();
});

test("future or mismatched responses are withheld from the historical chart", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  await nativeMock(page);
  await page.route("**/indicator-studio/calculate", async (route) => {
    const response = nativeResult(
      route.request().postDataJSON() as NativeCalculationRequest,
    );
    response.candles.at(-1)!.close = "999999";
    response.candles.at(-1)!.available_at = "2026-06-01T00:00:00Z";
    await route.fulfill({ json: response });
  });
  await page.goto("/terminal?nativeObservation=2026-05-10T10:35:00Z");
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: /Historical response does not match/ })
      .first(),
  ).toBeVisible();
  await expect(page.locator(".qt-native-chart .qt-ohlc")).not.toContainText(
    "999999",
  );
});

test("time-price drawings persist across reload and support hide, lock and undo", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const mock = await nativeMock(page);
  await page.goto("/terminal?nativeObservation=2026-05-10T10:35:00Z");
  await expect.poll(mock.calculations).toBeGreaterThan(0);
  await expect(
    page.getByRole("button", { name: "Hide Exponential moving average" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Horizontal level", exact: true })
    .click();
  const host = page.locator(".qt-native-chart-host");
  const bounds = await host.boundingBox();
  expect(bounds).not.toBeNull();
  await page.mouse.click(
    bounds!.x + bounds!.width * 0.5,
    bounds!.y + bounds!.height * 0.5,
  );
  await expect.poll(() => mock.drawings.length).toBe(1);
  expect(Date.parse(mock.drawings[0].points[0].time)).toBeLessThanOrEqual(
    Date.parse(mock.drawings[0].observation_at),
  );
  await page.reload();
  await page.getByText("Research annotations · 1", { exact: true }).click();
  await page
    .getByLabel("Annotation", { exact: true })
    .selectOption(mock.drawings[0].id);
  await page.getByLabel("Locked", { exact: true }).check();
  await expect.poll(() => mock.drawings[0].locked).toBe(true);
  await expect(
    page.getByRole("button", { name: "Delete annotation", exact: true }),
  ).toBeDisabled();
  await page.getByLabel("Locked", { exact: true }).uncheck();
  await page.getByLabel("Visible", { exact: true }).uncheck();
  await expect.poll(() => mock.drawings[0].visible).toBe(false);
  await page.getByRole("button", { name: "Undo drawing", exact: true }).click();
  await expect.poll(() => mock.drawings[0].visible).toBe(true);
});
