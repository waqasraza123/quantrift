import { expect, test, type Page } from "@playwright/test";
import { setMockApiScenario } from "./fixtures/apiMocks";
import { researchFixture } from "./fixtures/researchFixtures";
import {
  defaultPreferences,
  type Citation,
  type ContextVersion,
  type Conversation,
  type CopilotResponse,
  type Message,
  type Selection,
} from "../../src/lib/research-copilot/types";

const observation = "2026-05-10T10:35:00Z";

function responseFixture(
  message: Message,
  context: ContextVersion,
): CopilotResponse {
  const citation: Citation = {
    snapshotId: "research-snapshot",
    evidence: {
      id: "snapshot:research-snapshot:lower",
      artifactType: "snapshot",
      artifactId: "research-snapshot",
      path: "lower",
      label: "Stored lower timeframe evidence",
      availableAt: observation,
      phase: "contemporaneous",
      payload: { rsi: { value: "25" }, macd: { histogram: "-0.3" } },
    },
    chartReferences: [
      {
        snapshotId: "research-snapshot",
        timeframe: "5m",
        candleId: "pivot-low",
        timestamp: "2026-05-10T10:20:00Z",
        availableAt: "2026-05-10T10:25:00Z",
        patternId: "equal-low-disagreement",
      },
    ],
  };
  const cohort: Citation = {
    snapshotId: "research-snapshot",
    evidence: {
      ...citation.evidence,
      id: "experiment:sample:cohort:0",
      artifactId: "sample",
      artifactType: "experiment",
      label: "Stored historical cohort",
      payload: {
        cohort: {
          eligibleOutcomeCount: 10,
          missingOutcomeCount: 2,
          sampleQuality: "small",
          frequencies: {
            reversal: {
              successes: 6,
              denominator: 10,
              frequency: "0.6",
              interval: {
                lower: null,
                upper: null,
                status: "dependent_observations",
              },
            },
          },
        },
        baselineComparisons: [{ comparable: true, frequency: "0.7" }],
      },
    },
    chartReferences: [],
  };
  const review: Citation = {
    snapshotId: "research-snapshot",
    evidence: {
      ...citation.evidence,
      id: "review:saved",
      artifactId: "saved",
      artifactType: "review",
      label: "Saved contrarian findings",
      payload: {
        finding: "OHLCV cannot establish hidden participant activity.",
      },
    },
    chartReferences: [],
  };
  const claim = {
    kind: "interpretation",
    text: "The stored momentum observations support competing explanations.",
    uncertainty: "possible",
    evidenceIds: [citation.evidence.id],
    contradictoryEvidenceIds: [review.evidence.id],
    numericClaims: [
      { evidenceId: citation.evidence.id, path: ["rsi", "value"], value: "25" },
    ],
  };
  return {
    id: message.id,
    conversationId: message.conversationId,
    contextId: message.contextId,
    intent: "indicator_explanation",
    answer: {
      summary: claim.text,
      observations: [claim],
      contradictions: [],
      education: [
        {
          kind: "general_education",
          concept: "momentum",
          text: "RSI and MACD use different calculations.",
        },
      ],
      limitations: ["The interpretation is not a forecast."],
      unresolvedQuestions: [
        "Which explanation remains consistent with the stored evidence?",
      ],
      visualizations: [
        { kind: "sample_summary", evidenceIds: [cohort.evidence.id] },
        { kind: "reviewer_findings", evidenceIds: [review.evidence.id] },
      ],
    },
    citations: [citation, cohort, review],
    snapshotIds: ["research-snapshot"],
    experimentIds: ["sample"],
    assessmentIds: ["saved"],
    numericReferences: claim.numericClaims,
    mode: context.context.selection.mode,
    evidenceCutoff: context.context.evidenceCutoff,
    researchLimitations: [
      "Serial dependence and selection bias remain possible.",
      "Intervals are suppressed for retained overlapping observations.",
    ],
    promptVersion: "copilot_prompts_v1",
    completionStatus: "validated",
    validation: { valid: true, errors: [] },
  };
}

async function mountCopilot(
  page: Page,
  options: { disabled?: boolean; malformed?: boolean; slow?: boolean } = {},
) {
  const conversations: Conversation[] = [];
  const contexts: ContextVersion[] = [];
  const messages: Message[] = [];
  let workspaceId = "workspace";
  let snapshot = researchFixture();
  let preferences = { ...defaultPreferences };
  let serial = 0;
  const submitted: Record<string, unknown>[] = [];
  let release: (() => void) | undefined;
  await page.route("**/market-research/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.includes("/assessments")) {
      await route.fulfill({
        json: path.endsWith("/availability")
          ? { available: false, reason: "Saved assessments only." }
          : [],
      });
    } else if (path.endsWith("/configuration"))
      await route.fulfill({
        json: {
          enabled: true,
          configuration: { higher_timeframe: "1h", lower_timeframe: "5m" },
        },
      });
    else if (path.endsWith("/outcomes")) await route.fulfill({ json: [] });
    else if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      snapshot = researchFixture(
        body.workspaceId,
        body.symbolId,
        body.sourceId,
      );
      await route.fulfill({ json: snapshot });
    } else await route.fulfill({ json: snapshot });
  });
  await page.route("**/research-copilot/**", async (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname,
      method = route.request().method();
    if (path.endsWith("/availability"))
      return route.fulfill({
        json: {
          available: !options.disabled,
          canGenerate: true,
          reason: options.disabled
            ? "Historical research copilot is disabled."
            : null,
          maxMessageChars: 4000,
          tools: [],
        },
      });
    if (path.endsWith("/preferences")) {
      if (method === "PUT") preferences = route.request().postDataJSON();
      if (method === "DELETE") preferences = { ...defaultPreferences };
      return route.fulfill({ json: preferences });
    }
    if (path.endsWith("/conversations")) {
      if (method === "POST") {
        const body = route.request().postDataJSON();
        workspaceId = body.workspaceId;
        const id = `conversation-${++serial}`,
          currentContextId = `context-${serial}`;
        const row: Conversation = {
          id,
          workspaceId,
          userId: "researcher",
          title: body.title,
          currentContextId,
          createdAt: observation,
          updatedAt: observation,
        };
        conversations.push(row);
        contexts.push({
          id: currentContextId,
          conversationId: id,
          ordinal: 0,
          createdAt: observation,
          context: {
            selection: {
              snapshotId: body.context.snapshotId,
              mode: "as_of",
              evidenceCutoff: observation,
              experimentId: null,
              assessmentId: null,
              patternId: null,
            },
            workspaceId,
            symbolId: snapshot.snapshot.symbol_id,
            sourceId: snapshot.snapshot.source_id,
            symbol: "ETHUSDT",
            exchange: "binance",
            marketType: "crypto",
            observationAt: observation,
            evidenceCutoff: observation,
            higherTimeframe: "1h",
            lowerTimeframe: "5m",
            configurationVersion: "research_config_v1:1",
          },
        });
        return route.fulfill({ json: row });
      }
      return route.fulfill({ json: conversations });
    }
    const conversation = conversations.find((row) =>
      path.includes(`/${row.id}`),
    );
    if (!conversation)
      return route.fulfill({
        status: 404,
        json: { error: { message: "Unknown conversation" } },
      });
    if (path.endsWith("/contexts")) {
      if (method === "POST") {
        const selection: Selection = route.request().postDataJSON().selection;
        const prior = contexts.find(
          (row) => row.id === conversation.currentContextId,
        )!;
        const next: ContextVersion = {
          ...prior,
          id: `context-${++serial}`,
          ordinal: prior.ordinal + 1,
          context: {
            ...prior.context,
            selection,
            evidenceCutoff: selection.evidenceCutoff || observation,
          },
        };
        contexts.push(next);
        conversation.currentContextId = next.id;
        return route.fulfill({ json: next });
      }
      return route.fulfill({
        json: contexts
          .filter((row) => row.conversationId === conversation.id)
          .slice()
          .reverse(),
      });
    }
    if (path.endsWith("/messages") && method === "POST") {
      const body = route.request().postDataJSON();
      submitted.push(body);
      const id = `message-${++serial}`;
      const user: Message = {
        id: `${id}-user`,
        conversationId: conversation.id,
        contextId: body.contextId,
        ordinal: messages.length,
        replyToId: null,
        retryOfId: null,
        role: "user",
        text: body.text,
        status: "completed",
        stage: "recorded",
        response: null,
        errorCode: null,
        errorMessage: null,
        createdAt: observation,
        deadlineAt: null,
        usage: [],
      };
      const assistant: Message = {
        ...user,
        id,
        ordinal: user.ordinal + 1,
        replyToId: user.id,
        role: "assistant",
        text: null,
        status: "running",
        stage: "retrieval_started",
        deadlineAt: "2026-12-07T10:00:00Z",
      };
      messages.push(user, assistant);
      return route.fulfill({ json: assistant });
    }
    const message = messages.find(
      (row) => path.includes(`/${row.id}`) && row.role === "assistant",
    );
    if (path.endsWith("/events")) {
      if (url.searchParams.get("stream") === "true")
        return route.fulfill({
          contentType: "text/event-stream",
          body: ": heartbeat\n\n",
        });
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/cancel") && message) {
      message.status = "cancelled";
      message.stage = "cancelled";
      return route.fulfill({ json: message });
    }
    if (path.endsWith("/retry") && message) {
      const next: Message = {
        ...message,
        id: `retry-${++serial}`,
        status: "running",
        ordinal: messages.length,
        retryOfId: message.id,
      };
      messages.push(next);
      return route.fulfill({ json: next });
    }
    if (message) {
      if (options.slow)
        await new Promise<void>((resolve) => {
          release = resolve;
        });
      return route.fulfill({
        json: options.malformed
          ? {
              ...message,
              status: "completed",
              response: { validation: { valid: false } },
            }
          : message,
      });
    }
    if (path.endsWith("/messages")) {
      const contextId = url.searchParams.get("context_id");
      return route.fulfill({
        json: messages.filter(
          (row) =>
            row.conversationId === conversation.id &&
            (!contextId || row.contextId === contextId),
        ),
      });
    }
    if (path.endsWith("/export"))
      return route.fulfill({
        json: {
          contract: "research_conversation_export_v1",
          messages,
          contextVersions: contexts,
          nextOrdinal: null,
        },
      });
    if (method === "DELETE") {
      conversations.splice(conversations.indexOf(conversation), 1);
      return route.fulfill({ json: { deleted: true } });
    }
    if (method === "PATCH") {
      conversation.title = route.request().postDataJSON().title;
      return route.fulfill({ json: conversation });
    }
    return route.fulfill({ json: conversation });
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
  await page.getByRole("tab", { name: "Copilot", exact: true }).click();
  const panel = page.getByLabel("QuantRift research copilot", { exact: true });
  if (!options.disabled) {
    await panel
      .getByRole("button", { name: "New research conversation", exact: true })
      .click();
    await expect(
      panel.getByLabel("Active research context", { exact: true }),
    ).toContainText("ETHUSDT");
  }
  return {
    panel,
    submitted,
    messages,
    contexts,
    conversations,
    complete: () => {
      const message = messages
        .filter((row) => row.role === "assistant")
        .at(-1)!;
      message.status = "completed";
      message.stage = "completed";
      message.response = responseFixture(
        message,
        contexts.find((row) => row.id === message.contextId)!,
      );
    },
    release: () => release?.(),
  };
}

async function send(
  page: Page,
  text = "Why did momentum indicators disagree?",
) {
  await page.getByLabel("Research question", { exact: true }).fill(text);
  await page
    .getByRole("button", { name: "Send research question", exact: true })
    .click();
  await expect(
    page.getByLabel("Research progress", { exact: true }),
  ).toBeVisible();
}

test.beforeEach(async ({ request }) => {
  await setMockApiScenario(request, "ready-overview");
});

test("snapshot selection, progress, evidence, reviewer findings and actual statistical denominators", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await send(page);
  await expect(
    state.panel.getByLabel("Research progress", { exact: true }),
  ).toBeVisible();
  expect(state.submitted[0].contextId).toBe(state.contexts[0].id);
  state.complete();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toBeVisible();
  await expect(state.panel.getByText("6 / 10", { exact: true })).toBeVisible();
  await expect(state.panel.getByText(/dependent_observations/)).toBeVisible();
  await expect(
    state.panel.getByText(
      "Serial dependence and selection bias remain possible.",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(
    state.panel.getByText(/reviewer findings · Saved contrarian findings/),
  ).toBeVisible();
  await expect(
    state.panel.getByText("25", { exact: false }).first(),
  ).toBeVisible();
});

test("follow-up questions inherit context and saved conversations can be reopened", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await send(page);
  state.complete();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toBeVisible();
  await send(page, "What about MACD?");
  expect(state.submitted[1].contextId).toBe(state.submitted[0].contextId);
  await state.panel
    .getByRole("button", { name: "Cancel response", exact: true })
    .click();
  await state.panel
    .getByLabel("Research conversations", { exact: true })
    .selectOption("");
  await state.panel
    .getByLabel("Research conversations", { exact: true })
    .selectOption(state.conversations[0].id);
  await expect(
    state.panel.getByText("What about MACD?", { exact: true }),
  ).toBeVisible();
});

test("mode changes are explicit and historical answers remain separately labeled", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await state.panel
    .getByText("Explicitly change historical context", { exact: true })
    .click();
  await state.panel
    .getByLabel("Research mode", { exact: true })
    .selectOption("retrospective");
  await state.panel
    .getByLabel("Evidence cutoff (UTC)", { exact: true })
    .fill("2026-05-11T10:35");
  await state.panel
    .getByRole("button", {
      name: "Apply research context explicitly",
      exact: true,
    })
    .click();
  await send(page, "What happened afterward?");
  state.complete();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toContainText("retrospective");
  await state.panel
    .getByLabel("Research mode", { exact: true })
    .selectOption("as_of");
  await state.panel
    .getByRole("button", {
      name: "Apply research context explicitly",
      exact: true,
    })
    .click();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toHaveCount(0);
  await send(page, "What was observable then?");
  expect(state.submitted.at(-1)?.contextId).not.toBe(
    state.submitted[0].contextId,
  );
});

test("citation chart navigation requires explicit confirmation", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await send(page);
  state.complete();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toBeVisible();
  await state.panel
    .getByText("Evidence and historical chart references", { exact: true })
    .scrollIntoViewIfNeeded();
  await state.panel
    .locator("details")
    .filter({
      has: page.locator("summary", {
        hasText: "Stored lower timeframe evidence",
      }),
    })
    .first()
    .locator("summary")
    .click();
  await state.panel
    .getByRole("button", { name: "Inspect chart reference", exact: true })
    .first()
    .click();
  await expect(
    state.panel.getByLabel("Chart citation target", { exact: true }),
  ).toContainText("ETHUSDT");
  const context = state.conversations[0].currentContextId;
  await state.panel
    .getByRole("button", {
      name: "Open cited historical snapshot and highlight evidence",
      exact: true,
    })
    .click();
  await expect(page).toHaveURL(/endTime=/);
  expect(state.conversations[0].currentContextId).toBe(context);
});

test("cancelled generation has no published answer and explicit retry preserves history", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await send(page);
  await state.panel
    .getByRole("button", { name: "Cancel response", exact: true })
    .click();
  await expect(
    state.panel.getByText(
      "No validated conversational answer is available for this request.",
      { exact: true },
    ),
  ).toBeVisible();
  await state.panel
    .getByRole("button", { name: "Retry response", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Research progress", { exact: true }),
  ).toBeVisible();
  expect(state.messages.at(-1)?.retryOfId).toBe(state.messages[1].id);
});

test("malformed completed responses never render as validated research", async ({
  page,
}) => {
  const state = await mountCopilot(page, { malformed: true });
  await send(page);
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toHaveCount(0);
  await expect(
    state.panel.getByLabel("Research progress", { exact: true }),
  ).toBeVisible();
});

test("conversation switching discards stale asynchronous responses", async ({
  page,
}) => {
  const state = await mountCopilot(page, { slow: true });
  await send(page);
  await state.panel
    .getByLabel("Research conversations", { exact: true })
    .selectOption("");
  state.complete();
  state.release();
  await expect(
    state.panel.getByLabel("Validated copilot response"),
  ).toHaveCount(0);
  await expect(
    state.panel.getByLabel("Conversation messages", { exact: true }),
  ).toHaveCount(0);
});

test("disabled copilot preserves terminal and shows unavailable state", async ({
  page,
}) => {
  const state = await mountCopilot(page, { disabled: true });
  await expect(state.panel).toContainText(
    "Historical research copilot is disabled.",
  );
  await expect(
    state.panel.getByRole("button", {
      name: "New research conversation",
      exact: true,
    }),
  ).toBeDisabled();
  await page.getByRole("tab", { name: "Intelligence", exact: true }).click();
  await expect(
    page.getByRole("button", {
      name: "Construct historical snapshot",
      exact: true,
    }),
  ).toBeVisible();
});

test("preferences and exports preserve explicit research records", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await state.panel
    .getByText("Explicit educational preferences", { exact: true })
    .click();
  await state.panel
    .getByLabel("Explanation depth", { exact: true })
    .selectOption("detailed");
  await expect(
    state.panel.getByLabel("Explanation depth", { exact: true }),
  ).toHaveValue("detailed");
  await state.panel
    .getByRole("button", { name: "Delete saved preferences", exact: true })
    .click();
  await expect(
    state.panel.getByLabel("Explanation depth", { exact: true }),
  ).toHaveValue("standard");
  await state.panel.getByText("Conversation controls", { exact: true }).click();
  const download = page.waitForEvent("download");
  await state.panel
    .getByRole("button", { name: "Export history page", exact: true })
    .click();
  expect((await download).suggestedFilename()).toContain(
    "quantrift-conversation-",
  );
});

test("markdown remains inert and cannot execute model HTML", async ({
  page,
}) => {
  const state = await mountCopilot(page);
  await send(page, '<img src=x onerror="window.__copilotInjected=true">');
  await expect(state.panel.locator('img[src="x"]')).toHaveCount(0);
  expect(
    await page.evaluate(
      () => (window as unknown as Record<string, unknown>).__copilotInjected,
    ),
  ).toBeUndefined();
});
