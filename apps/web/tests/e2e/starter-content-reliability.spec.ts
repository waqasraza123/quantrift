import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";

test("workspace pages open without requesting starter content", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const starterRequests: string[] = [];
  await page.route("**/workspaces/*/starter-content", async (route) => {
    starterRequests.push(route.request().method());
    await route.abort();
  });

  await page.goto("/terminal");
  await expect(
    page.getByRole("tab", { name: "Futures", exact: true }),
  ).toBeVisible();
  await page.goto("/scanner");
  await expect(
    page.getByRole("heading", { name: "Binance Futures shortlist" }),
  ).toBeVisible();
  await expect(
    page.getByText("Preparing examples", { exact: false }),
  ).toHaveCount(0);
  expect(starterRequests).toEqual([]);
});
