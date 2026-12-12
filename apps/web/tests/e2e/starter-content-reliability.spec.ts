import { expect, test } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";

test("starter preparation polls a held lease and pauses after a schema failure", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  let reads = 0;
  const writes: unknown[] = [];
  await page.route("**/workspaces/*/starter-content", async (route) => {
    if (route.request().method() === "GET") {
      reads++;
      await route.fulfill({
        json: {
          status: "pending",
          can_initialize: true,
          busy: reads === 1,
          step: 4,
          total_steps: 22,
          sample_data: false,
        },
      });
      return;
    }
    writes.push(route.request().postDataJSON());
    await route.fulfill({
      status: 503,
      json: { error: { code: "database_schema_incompatible" } },
    });
  });

  await page.goto("/terminal");
  await expect(page.getByText("Sample setup needs a database schema update.", { exact: false }))
    .toBeVisible();
  expect(reads).toBe(2);
  expect(writes).toEqual([{ action: "prepare", expected_step: 4 }]);

  await page.getByRole("button", { name: "Retry sample setup" }).click();
  await expect.poll(() => writes.length).toBe(2);
  expect(writes[1]).toEqual({ action: "prepare", expected_step: 4 });
});
