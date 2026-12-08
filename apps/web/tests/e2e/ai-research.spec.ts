import { expect, test, type Page } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import { researchFixture } from "./fixtures/researchFixtures";
import type { Assessment } from "../../src/lib/ai-research/types";

function assessmentFixture(
  snapshotId: string,
  status: Assessment["status"] = "completed",
): Assessment {
  const claim = {
    kind: "observation",
    text: "Momentum deteriorated without a proportional price decline.",
    uncertainty: "observed",
    evidenceIds: ["snapshot:lower"],
    contradictoryEvidenceIds: [],
    numericClaims: [
      { evidenceId: "snapshot:lower", path: ["rsi"], value: "25" },
    ],
  };
  const review = {
    verdict: "APPROVED",
    findings: [
      {
        severity: "information",
        challengedClaim: "Potential absorption remains unconfirmed.",
        explanation: "Candle observations support competing explanations.",
        evidenceIds: ["snapshot:lower"],
        requiredCorrection: "",
      },
    ],
    limitations: ["Review approval is not a forecast."],
  };
  return {
    id: "assessment-one",
    workspaceId: "workspace",
    snapshotId,
    status,
    stage: status === "running" ? "independent_review" : "finished",
    context: {
      symbol: "ETHUSDT",
      snapshotId,
      observationAt: "2026-05-10T10:35:00Z",
      evidenceCutoff: "2026-05-10T10:35:00Z",
      mode: "as_of",
      higherTimeframe: "1h",
      lowerTimeframe: "5m",
      quality: { higher: "READY", lower: "READY" },
      evidence: [
        {
          id: "snapshot:lower",
          artifactType: "snapshot",
          artifactId: snapshotId,
          path: "lower",
          label: "Stored lower timeframe momentum",
          availableAt: "2026-05-10T10:35:00Z",
          phase: "contemporaneous",
          payload: { rsi: "25" },
        },
      ],
      historicalFindings: [
        {
          experimentId: null,
          status: "RESEARCH_NOT_FOUND",
          evidenceIds: [],
          limitations: ["Compatible historical results are unavailable."],
        },
      ],
      limitations: [
        "Historical frequencies are not calibrated future probabilities.",
        "Serial dependence and selection bias remain possible.",
      ],
    },
    configuration: {
      executionMode: "compact",
      model: "mock-model",
      version: "research_agents_v1",
      graphVersion: "research_graph_v1",
      promptVersion: "research_prompts_v1",
      maxCalls: 10,
      maxTotalTokens: 500000,
    },
    specialists: [
      "structure",
      "momentum",
      "volume_volatility",
      "statistics",
    ].map((role) => ({
      role,
      observations: [claim],
      disagreements: [],
      unresolvedQuestions: [],
      limitations: ["The interpretation remains uncertain."],
    })),
    assessment:
      status === "completed"
        ? {
            summary: "The observations support competing explanations.",
            higherTimeframe: [],
            lowerTimeframe: [],
            confirmedObservations: [claim],
            keyRelationships: [],
            hypotheses: [
              {
                description: {
                  ...claim,
                  kind: "hypothesis",
                  uncertainty: "possible",
                  text: "Potential absorption remains possible.",
                },
                alternatives: ["Repeated pressure may weaken the floor."],
                missingEvidence: ["Later observations."],
                limitations: ["Unconfirmed hypothesis."],
              },
            ],
            unresolvedQuestions: ["Is the structure maintained?"],
            limitations: ["Historical evidence is insufficient."],
          }
        : null,
    contrarian: status === "completed" ? review : null,
    reviewer: status === "completed" ? review : null,
    validation:
      status === "completed"
        ? { valid: true, errors: [], checks: ["numeric_references"] }
        : null,
    usage: [],
    errorCode: null,
    errorMessage: null,
    createdAt: "2026-12-07T10:00:00Z",
  };
}

async function mountResearch(page: Page, available = true) {
  let latest: Assessment | null = null;
  let submitted: Record<string, unknown> | null = null;
  await page.route("**/market-research/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("/assessments")) {
      if (url.pathname.endsWith("/availability"))
        await route.fulfill({
          json: {
            available,
            reason: available ? null : "AI historical research is disabled.",
          },
        });
      else if (url.pathname.endsWith("/cancel")) {
        latest = { ...latest!, status: "cancelled", assessment: null };
        await route.fulfill({ json: latest });
      } else if (route.request().method() === "POST") {
        submitted = route.request().postDataJSON();
        latest = {
          ...assessmentFixture(String(submitted!.snapshotId), "running"),
          workspaceId: String(submitted!.workspaceId),
        };
        await route.fulfill({ json: latest });
      } else if (url.pathname.endsWith("/assessment-one"))
        await route.fulfill({ json: latest });
      else await route.fulfill({ json: latest ? [latest] : [] });
    } else if (url.pathname.endsWith("/configuration"))
      await route.fulfill({
        json: {
          enabled: true,
          configuration: { higher_timeframe: "1h", lower_timeframe: "5m" },
        },
      });
    else if (url.pathname.endsWith("/outcomes"))
      await route.fulfill({ json: [] });
    else if (route.request().method() === "POST") {
      const payload = route.request().postDataJSON();
      const record = researchFixture(
        payload.workspaceId,
        payload.symbolId,
        payload.sourceId,
      );
      record.snapshot.observation_at = payload.observationAt;
      await route.fulfill({ json: record });
    } else await route.fulfill({ json: [] });
  });
  await page.goto("/terminal");
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  await page.getByLabel("Observation timestamp (UTC)").fill("2026-05-10T10:35");
  await page
    .getByRole("button", { name: "Construct historical snapshot", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "AI historical research" }),
  ).toBeVisible();
  return {
    complete: () => {
      latest = {
        ...assessmentFixture(latest!.snapshotId),
        workspaceId: latest!.workspaceId,
      };
    },
    submitted: () => submitted,
  };
}

test("assessment progress, specialists, reviews and numeric evidence remain traceable", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const state = await mountResearch(page);
  const panel = page.getByRole("region", { name: "AI historical research" });
  await panel
    .getByRole("button", { name: "Request research assessment", exact: true })
    .click();
  await expect(panel.getByRole("status")).toContainText("independent review");
  expect(state.submitted()?.mode).toBe("as_of");
  expect(state.submitted()?.executionMode).toBe("compact");
  state.complete();
  await expect(
    panel.getByRole("region", { name: "Reviewed research conclusions" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: /Contrarian findings/ }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: /Independent evidence review/ }),
  ).toBeVisible();
  await expect(
    panel.getByText("Serial dependence and selection bias remain possible."),
  ).toBeVisible();
  await panel.getByRole("link", { name: "rsi", exact: true }).first().click();
  await expect(panel.locator(":target")).toContainText(
    "Stored lower timeframe momentum",
  );
  await expect(panel.getByLabel("Saved AI assessments")).toBeVisible();
});

test("cancellation suppresses final conclusions and preserves historical chart context", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  await mountResearch(page);
  const panel = page.getByRole("region", { name: "AI historical research" });
  await panel
    .getByRole("button", { name: "Request research assessment", exact: true })
    .click();
  await panel
    .getByRole("button", { name: "Cancel assessment", exact: true })
    .click();
  await expect(panel.getByRole("status")).toContainText("cancelled");
  await expect(
    panel.getByRole("region", { name: "Reviewed research conclusions" }),
  ).toHaveCount(0);
  await expect(page.getByText(/Historical replay timestamp:/)).toBeVisible();
});

test("AI unavailable preserves deterministic intelligence and saved-history controls", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  await mountResearch(page, false);
  const panel = page.getByRole("region", { name: "AI historical research" });
  await expect(
    panel.getByRole("button", {
      name: "Request research assessment",
      exact: true,
    }),
  ).toBeDisabled();
  await expect(
    panel.getByText(/AI historical research is disabled/),
  ).toBeVisible();
  await expect(
    page.getByRole("tab", { name: "Experiments", exact: true }),
  ).toBeVisible();
});

test("a delayed running response cannot replace successful cancellation", async ({
  page,
  request,
}) => {
  await setMockApiScenario(request, "ready-overview");
  const state = await mountResearch(page);
  let release: (() => void) | undefined;
  let started: (() => void) | undefined;
  const polled = new Promise<void>((resolve) => {
    started = resolve;
  });
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) =>
      url.pathname.endsWith("/market-research/assessments/assessment-one"),
    async (route) => {
      started?.();
      await held;
      await route
        .fulfill({
          json: {
            ...assessmentFixture("research-snapshot", "running"),
            workspaceId: String(state.submitted()?.workspaceId),
          },
        })
        .catch(() => undefined);
    },
  );
  const panel = page.getByRole("region", { name: "AI historical research" });
  await panel
    .getByRole("button", { name: "Request research assessment", exact: true })
    .click();
  await polled;
  await panel
    .getByRole("button", { name: "Cancel assessment", exact: true })
    .click();
  await expect(panel.getByRole("status")).toContainText("cancelled");
  release?.();
  await expect(panel.getByRole("status")).toContainText("cancelled");
  await expect(
    panel.getByRole("region", { name: "Reviewed research conclusions" }),
  ).toHaveCount(0);
});
