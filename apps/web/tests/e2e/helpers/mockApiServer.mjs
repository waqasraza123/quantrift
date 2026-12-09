import { createServer } from "node:http";
import { pricingCatalog } from "../fixtures/billingFixtures.mjs";

const port = Number(process.env.E2E_MOCK_API_PORT || 4010);
const demoWorkspaceId = "11111111-1111-4111-8111-111111111111";
const demoUserId = "22222222-2222-4222-8222-222222222222";
const overviewSignalId = "33333333-3333-4333-8333-333333333333";
const demoAnalysisRunId = "66666666-6666-4666-8666-666666666666";
const demoSetupContextId = "77777777-7777-4777-8777-777777777777";
const demoSourceId = "88888888-8888-4888-8888-888888888888";
let scenario = "ready-overview";

const demoWorkspace = {
  id: demoWorkspaceId,
  name: "Demo Analysis Workspace",
  createdAt: "2026-05-06T08:00:00.000Z",
  updatedAt: "2026-05-06T08:00:00.000Z",
};

const demoSymbol = {
  id: "55555555-5555-4555-8555-555555555555",
  symbol: "EURUSD",
  displayName: "EUR/USD",
  marketType: "forex",
  baseAsset: "EUR",
  quoteAsset: "USD",
  pipSize: "0.0001",
  tickSize: null,
  pricePrecision: 5,
  quantityPrecision: 0,
  isActive: true,
  createdAt: "2026-05-06T08:00:00.000Z",
  updatedAt: "2026-05-06T08:00:00.000Z",
};

const server = createServer(async (request, response) => {
  try {
    await handleRequest(request, response);
  } catch (error) {
    sendJson(response, 500, {
      error: {
        code: "mock_api_error",
        message: error instanceof Error ? error.message : "Mock API error",
      },
    });
  }
});

server.listen(port, "127.0.0.1", () => {
  process.stdout.write(`Mock API listening on ${port}\n`);
});

process.on("SIGTERM", () => server.close());
process.on("SIGINT", () => server.close());

async function handleRequest(request, response) {
  const url = new URL(request.url || "/", `http://${request.headers.host || "127.0.0.1"}`);
  if (request.method === "OPTIONS") {
    sendEmpty(response, 204);
    return;
  }
  if (request.method === "GET" && url.pathname.endsWith("/indicator-studio/availability")) {
    sendJson(response, 200, { enabled: false, version: "indicator_studio_v1", can_persist: false, can_save_observation: false, limits: { history: 3000, instances: 24, panes: 8, drawings: 200 } });
    return;
  }
  if (request.method === "POST" && url.pathname === "/__mock/scenario") {
    const body = await readJsonBody(request);
    scenario = typeof body.scenario === "string" ? body.scenario : "ready-overview";
    sendJson(response, 200, { scenario });
    return;
  }
  if (request.method === "GET" && url.pathname === "/billing/plans") {
    sendJson(response, 200, pricingCatalog);
    return;
  }
  if (request.method === "GET" && url.pathname === "/health") {
    sendJson(response, 200, { status: "ok", service: "mock-api" });
    return;
  }
  if (request.method === "POST" && url.pathname === "/auth/register") {
    if (scenario === "auth-register-failure") {
      sendJson(response, 503, { error: { code: "verification_delivery_failed", message: "Account created, but the verification email could not be delivered. Try resending it." } });
      return;
    }
    sendJson(response, 201, {
      status: "verification_pending",
      email: "analyst@example.test",
      expiresAt: "2026-10-21T13:00:00.000Z",
      message: "Check your inbox to verify your email before signing in.",
    });
    return;
  }
  if (request.method === "POST" && url.pathname === "/auth/login") {
    if (scenario === "auth-login-unverified") {
      sendJson(response, 403, { error: { code: "email_unverified", message: "Verify your email address before signing in" } });
      return;
    }
    if (scenario === "auth-login-failure") {
      sendJson(response, 401, { error: { code: "invalid_credentials", message: "Credentials are invalid" } });
      return;
    }
    sendJson(response, 200, {
      accessToken: "tai_session_mock-secret-never-return-to-browser",
      tokenType: "bearer",
      expiresAt: "2099-10-21T13:00:00.000Z",
      identity: {
        authenticated: true,
        source: "session",
        provider: null,
        providerSubject: null,
        user: { id: demoUserId, workspaceId: demoWorkspaceId, email: "analyst@example.test", name: "Demo Analyst", role: "admin" },
        workspace: { id: demoWorkspaceId, name: "Demo Analysis Workspace" },
        permissions: [],
        scopes: [],
        admin: true,
      },
    });
    return;
  }
  if (request.method === "POST" && url.pathname === "/auth/email/resend") {
    if (scenario === "auth-resend-failure") {
      sendJson(response, 503, { error: { code: "verification_delivery_failed", message: "The verification email could not be delivered." } });
      return;
    }
    sendJson(response, 200, { status: "sent", email: "analyst@example.test", message: "A new verification email has been sent." });
    return;
  }
  if (request.method === "POST" && url.pathname === "/auth/email/verify") {
    const body = await readJsonBody(request);
    if (body.token === "expired-token-value-for-e2e") {
      sendJson(response, 410, { error: { code: "verification_token_expired", message: "Verification link has expired" } });
      return;
    }
    if (body.token === "already-verified-token-e2e") {
      sendJson(response, 200, { status: "already_verified", email: "analyst@example.test", message: "This email address is already verified. You can sign in." });
      return;
    }
    if (body.token !== "valid-verification-token-e2e") {
      sendJson(response, 400, { error: { code: "invalid_verification_token", message: "Verification link is invalid" } });
      return;
    }
    sendJson(response, 200, { status: "verified", email: "analyst@example.test", message: "Email verified successfully. You can now sign in." });
    return;
  }
  if (request.method === "POST" && url.pathname === "/auth/logout") {
    sendEmpty(response, 204);
    return;
  }
  if (scenario === "backend-unavailable" && url.pathname === "/onboarding/status") {
    sendJson(response, 503, { error: { code: "backend_unavailable", message: "Mock backend unavailable." } });
    return;
  }
  if (request.method === "GET" && url.pathname === "/workspaces") {
    sendJson(response, 200, scenario === "empty-onboarding" || scenario === "navigation-empty" ? [] : [demoWorkspace]);
    return;
  }
  if (request.method === "GET" && url.pathname === "/workspaces/default-context") {
    sendJson(
      response,
      200,
      scenario === "empty-onboarding" || scenario === "navigation-empty"
        ? {
            status: "missing_workspace",
            workspace: null,
            user: null,
            availableWorkspaces: [],
          }
        : {
            status: "ready",
            workspace: demoWorkspace,
            user: { id: demoUserId, role: "analyst", name: "Demo Operator" },
            availableWorkspaces: [demoWorkspace],
          },
    );
    return;
  }
  if (request.method === "GET" && url.pathname === "/onboarding/status") {
    sendJson(response, 200, onboardingStatusForScenario());
    return;
  }
  if (request.method === "POST" && url.pathname === "/onboarding/actions") {
    sendJson(response, 200, {
      actionType: "create_workspace",
      status: "completed",
      message: "Workspace created.",
      workspaceId: demoWorkspaceId,
      userId: demoUserId,
      artifactIds: { workspaceId: demoWorkspaceId },
      onboardingStatus: partialOnboardingStatus(),
    });
    return;
  }
  const overviewMatch = url.pathname.match(/^\/workspaces\/([^/]+)\/overview$/);
  if (request.method === "GET" && overviewMatch) {
    if (scenario === "command-incomplete") {
      sendJson(response, 503, { error: { code: "overview_unavailable", message: "Overview unavailable." } });
      return;
    }
    sendJson(response, 200, overviewForScenario());
    return;
  }
  const quickActionMatch = url.pathname.match(/^\/workspaces\/([^/]+)\/quick-actions$/);
  if (request.method === "POST" && quickActionMatch) {
    if (scenario === "quick-action-unsupported") {
      sendJson(response, 400, { error: { code: "unsupported_action", message: "This backend-safe quick action is not available." } });
      return;
    }
    sendJson(response, 200, {
      workspaceId: demoWorkspaceId,
      actionType: "run_daily_workflow",
      status: "completed",
      summary: "Deterministic daily workflow completed.",
      createdArtifactIdsJson: { dailyWorkflowRunId: "44444444-4444-4444-8444-444444444444" },
      resultJson: { status: "completed" },
      warnings: [],
      missingSections: [],
    });
    return;
  }
  if (request.method === "POST" && url.pathname === "/daily-workflows/run") {
    sendJson(response, 200, dailyWorkflowRun());
    return;
  }
  if (request.method === "GET" && url.pathname === "/symbols") {
    sendJson(response, 200, scenario === "navigation-empty" ? [] : [demoSymbol]);
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === "/read-models/signals") {
    sendJson(response, 200, [signalCardReadModel()]);
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}`) {
    sendJson(response, 200, signalClassification());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/analysis-runs/${demoAnalysisRunId}`) {
    sendJson(response, 200, analysisRun());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/analysis-runs/${demoAnalysisRunId}/signal`) {
    sendJson(response, 200, signalClassification());
    return;
  }
  if (
    scenario === "daily-workflow-populated" &&
    request.method === "GET" &&
    (url.pathname === `/signals/${overviewSignalId}/setup-context` || url.pathname === `/analysis-runs/${demoAnalysisRunId}/setup-context`)
  ) {
    sendJson(response, 200, setupContext());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/outcomes`) {
    sendJson(response, 200, [signalOutcome()]);
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/intelligence-reports/signals/${overviewSignalId}`) {
    sendJson(response, 200, intelligenceReport());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/audit-timeline/signals/${overviewSignalId}`) {
    sendJson(response, 200, auditTimeline());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/market-regime`) {
    sendJson(response, 200, {
      id: "99999999-9999-4999-8999-999999999991",
      signalId: overviewSignalId,
      label: "Balanced range context",
      regimeLabel: "range",
      createdAt: "2026-05-06T08:00:00.000Z",
    });
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/market-session`) {
    sendJson(response, 200, {
      id: "99999999-9999-4999-8999-999999999992",
      signalId: overviewSignalId,
      label: "London handoff",
      sessionLabel: "london",
      createdAt: "2026-05-06T08:00:00.000Z",
    });
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/priority-score`) {
    sendJson(response, 200, signalPriorityScore());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/intelligence-quality/signals/${overviewSignalId}/latest`) {
    sendJson(response, 200, intelligenceQuality());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/reasoning/scenarios/latest`) {
    sendJson(response, 200, scenarioReasoning());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === `/signals/${overviewSignalId}/multi-timeframe-context`) {
    sendJson(response, 200, multiTimeframeContext());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === "/candles") {
    sendJson(response, 200, demoCandles());
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === "/candles/latest") {
    sendJson(response, 200, demoCandles().at(-1));
    return;
  }
  if (scenario === "daily-workflow-populated" && request.method === "GET" && url.pathname === "/candles/quality") {
    sendJson(response, 200, {
      expectedCandles: 3,
      availableFinalCandles: 3,
      availablePartialCandles: 0,
      missingCandles: 0,
      duplicateCandles: 0,
      qualityScore: "1",
      hasPartialLatestCandle: false,
    });
    return;
  }
  if (request.method === "GET" && url.pathname === "/health/workers") {
    sendJson(response, 200, { workers: [], staleWorkers: 0 });
    return;
  }
  if (request.method === "GET" && url.pathname === `/provider-health/workspaces/${demoWorkspaceId}/summary`) {
    sendJson(response, 200, {
      workspaceId: demoWorkspaceId,
      generatedAt: "2026-05-06T08:00:00.000Z",
      totalContextCount: 1,
      readyForDeterministicAnalysisCount: scenario === "overview-degraded" ? 0 : 1,
      freshCount: scenario === "overview-degraded" ? 0 : 1,
      staleCount: scenario === "overview-degraded" ? 1 : 0,
      degradedCount: 0,
      missingCandleCount: scenario === "overview-degraded" ? 2 : 0,
      providerFailureCount: 0,
      latestSnapshotAt: "2026-05-06T08:00:00.000Z",
      statusCountsJson: {},
      warningCountsJson: {},
    });
    return;
  }
  if (request.method === "GET" && arrayResponsePaths().some((path) => matchesPath(url.pathname, path))) {
    sendJson(response, 200, []);
    return;
  }
  if (request.method === "GET" && nullableMissingPaths().some((path) => matchesPath(url.pathname, path))) {
    sendJson(response, 404, { detail: "Optional endpoint unavailable." });
    return;
  }
  if (request.method === "POST" && url.pathname.includes("/historical-cases/search")) {
    sendJson(response, 200, { matches: [], warnings: [] });
    return;
  }
  if (["POST", "PATCH", "DELETE"].includes(request.method || "")) {
    sendJson(response, 404, { detail: "Optional endpoint unavailable." });
    return;
  }
  sendJson(response, 404, { detail: "Optional endpoint unavailable." });
}

function onboardingStatusForScenario() {
  if (scenario === "empty-onboarding" || scenario === "navigation-empty") {
    return missingWorkspaceOnboardingStatus();
  }
  if (scenario === "partial-onboarding" || scenario === "command-incomplete") {
    return partialOnboardingStatus();
  }
  if (scenario === "overview-degraded") {
    return {
      ...readyOnboardingStatus(),
      status: { readinessLabel: "degraded", readinessScore: 78, summary: "Readiness degraded." },
      warnings: ["Data stale."],
      missingSections: ["data_freshness"],
    };
  }
  return readyOnboardingStatus();
}

function missingWorkspaceOnboardingStatus() {
  return {
    status: { readinessLabel: "needs_setup", readinessScore: 10, summary: "Setup incomplete." },
    workspace: { exists: false, workspaceId: null, name: null },
    user: { exists: false, userId: null, role: null },
    symbols: { configured: false, count: 0, missing: true },
    dataSources: { configured: false, count: 0, missing: true, providerReady: false },
    dataFreshness: { label: "unknown", summary: "Freshness context unavailable." },
    watchlists: { configured: false, count: 0, missing: true },
    scanConfigs: { configured: false, count: 0, missing: true },
    dailyWorkflow: { available: true, lastRunStatus: null },
    demoMode: { available: true, enabled: true },
    nextStep: {
      key: "create_workspace",
      title: "Create workspace",
      description: "Create a workspace before daily analysis can load.",
      route: "/setup",
      actionType: "create_workspace",
    },
    steps: [
      step("workspace", "Workspace", "Create or select a workspace for deterministic analysis.", "incomplete", "/setup", "create_workspace"),
      step("symbols", "Symbols", "Seed symbols for analysis context.", "blocked", "/setup", "seed_symbols"),
      step("data_sources", "Data sources", "Configure a data source before freshness checks.", "blocked", "/data/onboarding", "seed_default_data_sources"),
      step("watchlist", "Watchlist", "Create a watchlist for deterministic scans.", "blocked", "/scanner", "create_basic_watchlist"),
      step("scan_config", "Scan config", "Create a scan config for the daily workflow.", "blocked", "/scanner", "create_basic_scan_config"),
    ],
    warnings: [],
    missingSections: ["workspace", "symbols", "data_sources", "watchlist", "scan_config"],
  };
}

function partialOnboardingStatus() {
  return {
    ...missingWorkspaceOnboardingStatus(),
    status: { readinessLabel: "needs_setup", readinessScore: 48, summary: "Setup incomplete." },
    workspace: { exists: true, workspaceId: demoWorkspaceId, name: demoWorkspace.name },
    user: { exists: true, userId: demoUserId, role: "analyst" },
    symbols: { configured: true, count: 3, missing: false },
    dataSources: { configured: false, count: 0, missing: true, providerReady: false },
    dataFreshness: { label: "no_data", summary: "No final candles are available." },
    watchlists: { configured: false, count: 0, missing: true },
    scanConfigs: { configured: false, count: 0, missing: true },
    nextStep: {
      key: "configure_data_source",
      title: "Configure data source",
      description: "Review data onboarding before scanner setup.",
      route: "/data/onboarding",
      actionType: "seed_default_data_sources",
    },
    steps: [
      step("workspace", "Workspace", "Create or select a workspace for deterministic analysis.", "complete", "/setup", null),
      step("symbols", "Symbols", "Seed symbols for analysis context.", "complete", "/setup", null),
      step("data_sources", "Data sources", "Configure a data source before freshness checks.", "incomplete", "/data/onboarding", "seed_default_data_sources"),
      step("watchlist", "Watchlist", "Create a watchlist for deterministic scans.", "incomplete", "/scanner", "create_basic_watchlist"),
      step("scan_config", "Scan config", "Create a scan config for the daily workflow.", "incomplete", "/scanner", "create_basic_scan_config"),
    ],
    missingSections: ["data_sources", "watchlist", "scan_config"],
  };
}

function readyOnboardingStatus() {
  return {
    ...partialOnboardingStatus(),
    status: { readinessLabel: "ready", readinessScore: 96, summary: "Command center ready." },
    dataSources: { configured: true, count: 1, missing: false, providerReady: true },
    dataFreshness: { label: "fresh", summary: "Data fresh." },
    watchlists: { configured: true, count: 1, missing: false },
    scanConfigs: { configured: true, count: 1, missing: false },
    nextStep: {
      key: "open_command_center",
      title: "Open command center",
      description: "Workspace is ready for deterministic analysis.",
      route: "/command-center",
      actionType: null,
    },
    steps: [
      step("workspace", "Workspace", "Create or select a workspace for deterministic analysis.", "complete", "/setup", null),
      step("symbols", "Symbols", "Seed symbols for analysis context.", "complete", "/setup", null),
      step("data_sources", "Data sources", "Configure a data source before freshness checks.", "complete", "/data/onboarding", null),
      step("watchlist", "Watchlist", "Create a watchlist for deterministic scans.", "complete", "/scanner", null),
      step("scan_config", "Scan config", "Create a scan config for the daily workflow.", "complete", "/scanner", null),
    ],
    warnings: [],
    missingSections: [],
  };
}

function step(key, title, description, state, route, actionType) {
  return { key, title, description, state, route, actionType, metadata: {} };
}

function overviewForScenario() {
  const overview = readyOverview();
  if (scenario === "overview-missing-sections") {
    return { ...overview, missingSections: ["notifications", "journal"], warnings: ["Optional endpoint unavailable."] };
  }
  if (scenario === "overview-degraded") {
    return {
      ...overview,
      readiness: { status: "degraded", label: "Setup incomplete", summary: "Review setup context.", metadataJson: {} },
      dataFreshness: { status: "stale", label: "Data stale", summary: "Data stale.", metadataJson: { freshCount: 0, staleOrDegradedCount: 2 } },
      warnings: ["Data stale."],
    };
  }
  return overview;
}

function readyOverview() {
  return {
    workspaceId: demoWorkspaceId,
    generatedAt: "2026-05-06T08:00:00.000Z",
    overviewVersion: "e2e-smoke",
    readiness: { status: "ready", label: "Command center ready", summary: "Workspace is ready for deterministic analysis.", metadataJson: {} },
    dataFreshness: { status: "fresh", label: "Data fresh", summary: "Fresh data contexts are available.", metadataJson: { freshCount: 2, staleOrDegradedCount: 0 } },
    providerHealth: { status: "healthy", label: "Provider context healthy", summary: "No provider issues in the smoke fixture.", metadataJson: { missingCandleCount: 0 } },
    dailyBrief: { status: "completed", label: "Brief ready", summary: "Brief context is available.", metadataJson: {} },
    workflow: { status: "completed", label: "Workflow ready", summary: "Daily workflow context is available.", metadataJson: { staleInstanceCount: 0 } },
    reviewFirst: [overviewItem("review-first-1", "Review first context", "Setup context is ready for review.")],
    needsConfirmation: [overviewItem("needs-confirmation-1", "Confirmation context", "Additional confirmation context is pending.", "Needs confirmation.")],
    avoidConditions: [overviewItem("avoid-1", "Avoid condition", "No directional signal.", "No directional signal.")],
    outcomeUpdates: [overviewItem("outcome-1", "Outcome update", "Outcome ready.", "Outcome ready.")],
    pendingActions: [overviewItem("pending-action-1", "Run deterministic scan", "Run deterministic scan.", "Review setup context.", "/scanner")],
    notifications: { unreadCount: 0, acknowledgedCount: 1, latest: [], metadataJson: {} },
    journalPrompts: [overviewItem("journal-1", "Journal prompt", "Review setup context.", "Review setup context.", "/journal")],
    qualityWarnings: [overviewItem("quality-1", "Quality warning", "Review recommended.", "Review recommended.", "/quality")],
    navigationHints: [],
    missingSections: [],
    warnings: [],
  };
}

function signalClassification() {
  return {
    analysisRunId: demoAnalysisRunId,
    signal: {
      id: overviewSignalId,
      analysisRunId: demoAnalysisRunId,
      workspaceId: demoWorkspaceId,
      symbolId: demoSymbol.id,
      timeframe: "1m",
      strategyProfileId: null,
      strategyProfileKey: "demo_context",
      strategyProfileVersion: "2026-05-06",
      strategyProfileSnapshotJson: {},
      bias: "no directional signal",
      patternType: "range_context",
      classificationStatus: "completed",
      confidenceScore: "0.62",
      confidenceLabel: "medium",
      candidateStrength: "review recommended",
      selectedPatternCandidateId: null,
      pipsMoved: null,
      tickMoved: null,
      movementDirection: null,
      movementQuality: "balanced",
      volatilityState: "normal",
      trendState: "range",
      rangeState: "balanced",
      summary: "Demo setup context is available for daily review.",
      noSignalReason: "No directional signal.",
      createdAt: "2026-05-06T08:00:00.000Z",
    },
    confidenceComponents: [
      {
        id: "99999999-9999-4999-8999-999999999981",
        signalId: overviewSignalId,
        componentName: "context_alignment",
        componentScore: "0.62",
        componentWeight: "1",
        weightedScore: "0.62",
        reason: "Multiple daily artifacts agree on review context.",
        createdAt: "2026-05-06T08:00:00.000Z",
      },
    ],
    evidence: [
      {
        id: "99999999-9999-4999-8999-999999999982",
        signalId: overviewSignalId,
        evidenceType: "range_context",
        direction: "neutral",
        message: "Range context remains balanced.",
        numericValue: null,
        weight: "0.6",
        metadataJson: {},
        createdAt: "2026-05-06T08:00:00.000Z",
      },
    ],
    riskNotes: [
      {
        id: "99999999-9999-4999-8999-999999999983",
        signalId: overviewSignalId,
        code: "event_context",
        message: "Review event context before further analysis.",
        severity: "info",
        metadataJson: {},
        createdAt: "2026-05-06T08:00:00.000Z",
      },
    ],
    deterministicExplanation: { summary: "Deterministic smoke fixture." },
    newsCorrelations: [],
    llmExplanation: null,
  };
}

function signalCardReadModel() {
  return {
    id: "99999999-9999-4999-8999-999999999984",
    workspaceId: demoWorkspaceId,
    signalId: overviewSignalId,
    analysisRunId: demoAnalysisRunId,
    symbolId: demoSymbol.id,
    timeframe: "1m",
    readModelVersion: "e2e-smoke",
    classificationStatus: "completed",
    bias: "no directional signal",
    patternType: "range_context",
    confidenceScore: "0.62",
    confidenceLabel: "medium",
    priorityScore: "0.58",
    priorityLabel: "review recommended",
    reviewBucket: "review_first",
    setupQualityLabel: "review recommended",
    freshnessLabel: "data fresh",
    dataQualityLabel: "outcome ready",
    readinessLabel: "ready",
    outcomeSummaryJson: { label: "outcome ready" },
    evidenceSummaryJson: { summary: "Range context remains balanced." },
    riskSummaryJson: { notes: 1 },
    actionSummaryJson: { next: "review setup context" },
    warningSummaryJson: {},
    searchableText: "EURUSD review recommended setup context",
    updatedAt: "2026-05-06T08:00:00.000Z",
    createdAt: "2026-05-06T08:00:00.000Z",
  };
}

function analysisRun() {
  return {
    id: demoAnalysisRunId,
    workspaceId: demoWorkspaceId,
    symbolId: demoSymbol.id,
    sourceId: demoSourceId,
    timeframe: "1m",
    runType: "daily_scan",
    status: "completed",
    lookbackStart: "2026-05-06T07:57:00.000Z",
    lookbackEnd: "2026-05-06T08:00:00.000Z",
    startedAt: "2026-05-06T08:00:00.000Z",
    completedAt: "2026-05-06T08:00:01.000Z",
    createdAt: "2026-05-06T08:00:00.000Z",
    updatedAt: "2026-05-06T08:00:01.000Z",
  };
}

function setupContext() {
  return {
    id: demoSetupContextId,
    workspaceId: demoWorkspaceId,
    signalId: overviewSignalId,
    analysisRunId: demoAnalysisRunId,
    symbolId: demoSymbol.id,
    timeframe: "1m",
    contextVersion: "e2e-smoke",
    status: "completed",
    directionalBias: "no directional signal",
    setupQualityLabel: "review recommended",
    setupQualityScore: "0.64",
    invalidationContextJson: [{ label: "Invalidation context", summary: "Review if range boundaries change." }],
    observationZonesJson: [{ label: "Observation zone", summary: "Monitor range midpoint context." }],
    targetContextZonesJson: [],
    waitConditionsJson: [{ label: "Wait condition", summary: "Wait for clearer context." }],
    avoidReasonsJson: [{ label: "Avoid reason", summary: "No directional signal." }],
    timeframeAgreementJson: { label: "mixed" },
    dataQualityWarningsJson: [],
    riskNotesJson: [{ label: "Event context", summary: "Review scheduled event context." }],
    nextObservationsJson: [{ label: "Next observation", summary: "Review next completed candle." }],
    summary: "Demo setup context is populated for the daily dashboard smoke path.",
    metadataJson: { latestFinalCandleTime: "2026-05-06T08:00:00.000Z" },
    createdAt: "2026-05-06T08:00:00.000Z",
    updatedAt: "2026-05-06T08:00:01.000Z",
  };
}

function signalOutcome() {
  return {
    id: "99999999-9999-4999-8999-999999999985",
    workspaceId: demoWorkspaceId,
    analysisRunId: demoAnalysisRunId,
    signalId: overviewSignalId,
    symbolId: demoSymbol.id,
    timeframe: "1m",
    patternType: "range_context",
    bias: "no directional signal",
    classificationStatus: "completed",
    horizonMinutes: 30,
    evaluationStatus: "completed",
    referenceTime: "2026-05-06T08:00:00.000Z",
    futureWindowStart: "2026-05-06T08:01:00.000Z",
    futureWindowEnd: "2026-05-06T08:30:00.000Z",
    futureCandleCount: 30,
    directionFollowed: null,
    reversalDetected: false,
    outcomeLabel: "outcome ready",
    movementQuality: "balanced",
    metadataJson: {},
    createdAt: "2026-05-06T08:30:00.000Z",
    updatedAt: "2026-05-06T08:30:00.000Z",
  };
}

function signalPriorityScore() {
  return {
    id: "99999999-9999-4999-8999-999999999986",
    workspaceId: demoWorkspaceId,
    signalId: overviewSignalId,
    analysisRunId: demoAnalysisRunId,
    symbolId: demoSymbol.id,
    timeframe: "1m",
    priorityVersion: "e2e-smoke",
    priorityScore: "0.58",
    priorityLabel: "review recommended",
    reviewBucket: "review_first",
    componentScoresJson: {},
    penaltiesJson: [],
    boostersJson: [],
    reasonsJson: [{ summary: "Demo artifact available for review." }],
    warningsJson: [],
    createdAt: "2026-05-06T08:00:00.000Z",
    updatedAt: "2026-05-06T08:00:00.000Z",
  };
}

function intelligenceReport() {
  return {
    reportType: "signal",
    generatedAt: "2026-05-06T08:00:01.000Z",
    workspaceId: demoWorkspaceId,
    subject: { type: "signal", id: overviewSignalId },
    sections: {
      summary: "Daily smoke report is populated.",
      setup_context: "Review setup context.",
    },
    warnings: [],
    missingSections: [],
  };
}

function auditTimeline() {
  return {
    subject: { type: "signal", id: overviewSignalId },
    generatedAt: "2026-05-06T08:00:02.000Z",
    completenessScore: 1,
    events: [{ label: "Signal classified", created_at: "2026-05-06T08:00:00.000Z" }],
    artifactGraph: null,
    warnings: [],
    missingSections: [],
  };
}

function intelligenceQuality() {
  return {
    qualityRun: {
      id: "99999999-9999-4999-8999-999999999987",
      workspaceId: demoWorkspaceId,
      analysisRunId: demoAnalysisRunId,
      signalId: overviewSignalId,
      sourceType: "signal",
      status: "completed",
      qualityScore: "0.91",
      qualityLabel: "ready",
      gateVersion: "e2e-smoke",
      shadowVersion: "e2e-smoke",
      checkedAt: "2026-05-06T08:00:02.000Z",
      summary: "Quality context is available.",
      metadataJson: {},
      createdAt: "2026-05-06T08:00:02.000Z",
      updatedAt: "2026-05-06T08:00:02.000Z",
    },
    findings: [],
    shadowClassifications: [],
  };
}

function scenarioReasoning() {
  return {
    reasoningRun: {
      id: "99999999-9999-4999-8999-999999999988",
      workspaceId: demoWorkspaceId,
      analysisRunId: demoAnalysisRunId,
      signalId: overviewSignalId,
      outcomeId: null,
      sourceType: "signal",
      provider: "mock",
      model: "mock",
      promptVersion: "e2e-smoke",
      reasoningType: "scenario",
      status: "completed",
      inputSnapshotJson: {},
      outputJson: {},
      outputText: "Review setup context.",
      safetyStatus: "passed",
      groundingStatus: "grounded",
      blockedTermsJson: [],
      groundingIssuesJson: [],
      tokensInput: null,
      tokensOutput: null,
      estimatedCost: null,
      latencyMs: null,
      errorMessage: null,
      createdAt: "2026-05-06T08:00:02.000Z",
      updatedAt: "2026-05-06T08:00:02.000Z",
    },
    summary: "Scenario context is available for review.",
    scenarios: [],
    limitations: [],
  };
}

function multiTimeframeContext() {
  return {
    id: "99999999-9999-4999-8999-999999999989",
    workspaceId: demoWorkspaceId,
    analysisRunId: demoAnalysisRunId,
    signalId: overviewSignalId,
    symbolId: demoSymbol.id,
    sourceId: demoSourceId,
    primaryTimeframe: "1m",
    contextTimeframesJson: ["1m", "5m"],
    contextVersion: "e2e-smoke",
    trendAlignment: "mixed",
    volatilityAlignment: "normal",
    rangeAlignment: "balanced",
    agreementScore: "0.57",
    agreementLabel: "mixed",
    contextSummary: "Mixed higher timeframe context.",
    contextJson: {},
    warningsJson: [],
    createdAt: "2026-05-06T08:00:02.000Z",
    updatedAt: "2026-05-06T08:00:02.000Z",
  };
}

function demoCandles() {
  return ["2026-05-06T07:58:00.000Z", "2026-05-06T07:59:00.000Z", "2026-05-06T08:00:00.000Z"].map((timestamp, index) => ({
    id: `99999999-9999-4999-8999-99999999999${index}`,
    workspaceId: demoWorkspaceId,
    symbolId: demoSymbol.id,
    sourceId: demoSourceId,
    importBatchId: null,
    liveFeedEventId: null,
    chartScreenshotRunId: null,
    timeframe: "1m",
    timestamp,
    open: "1.1000",
    high: "1.1010",
    low: "1.0990",
    close: "1.1005",
    volume: null,
    isFinal: true,
    qualityScore: "1",
    createdAt: timestamp,
    updatedAt: timestamp,
  }));
}

function overviewItem(id, title, summary, reason = "Review recommended.", href = `/signals/${overviewSignalId}`) {
  return {
    id,
    title,
    summary,
    reason,
    symbolId: demoSymbol.id,
    symbol: demoSymbol.symbol,
    timeframe: "1m",
    signalId: overviewSignalId,
    analysisRunId: null,
    bias: "no directional signal",
    confidenceLabel: "medium",
    priorityLabel: "review recommended",
    setupQualityLabel: "review recommended",
    freshnessLabel: "data fresh",
    dataQualityLabel: "outcome ready",
    href,
    metadataJson: {},
  };
}

function dailyWorkflowRun() {
  return {
    id: "44444444-4444-4444-8444-444444444444",
    workspaceId: demoWorkspaceId,
    workflowType: "daily_scan",
    status: "completed",
    summary: "Deterministic daily workflow completed.",
    watchlistId: null,
    preferenceProfileId: null,
    requestedByUserId: null,
    startedAt: "2026-05-06T08:00:00.000Z",
    completedAt: "2026-05-06T08:00:01.000Z",
    failedStepKey: null,
    optionsJson: {},
    filtersJson: {},
    createdArtifactIdsJson: {},
    resultJson: {},
    errorJson: null,
    createdAt: "2026-05-06T08:00:00.000Z",
    updatedAt: "2026-05-06T08:00:01.000Z",
  };
}

function arrayResponsePaths() {
  return [
    "/market-memory/snapshots",
    "/read-models/signals",
    "/market-watchlists",
    "/scanner-presets",
    "/scheduled-scan-configs",
    "/scheduled-scan-configs/due",
    "/daily-workflows/runs",
    "/daily-routines/templates",
    "/daily-routines/runs",
    "/journal-entries",
    "/provider-health/snapshots",
    "/provider-polling/requests",
    "/notification-events",
    "/data-sources",
    "/provider-credentials",
    "/preference-profiles",
    "/analysis-runs",
    "/signal-digests",
    "/operator-reviews",
    "/action-items/due",
    "/outcomes/performance/patterns",
    "/profile-diagnostics/strategy-profiles",
    "/profile-diagnostics/patterns",
    "/profile-diagnostics/recommendations",
    "/confidence-calibration/runs",
    "/cohort-drift/results/recent",
    "/pattern-attribution/runs",
    "/backtest-experiments/cohorts",
  ];
}

function nullableMissingPaths() {
  return [
    "/read-models/command-center",
    `/workspaces/${demoWorkspaceId}/daily-brief/latest`,
    `/preference-profiles/default`,
    `/runtime-supervisor/health`,
    `/product-readiness/latest`,
  ];
}

function matchesPath(pathname, pattern) {
  return pathname === pattern || pathname.startsWith(`${pattern}/`);
}

async function readJsonBody(request) {
  const chunks = [];
  for await (const chunk of request) {
    chunks.push(chunk);
  }
  const text = Buffer.concat(chunks).toString("utf8");
  if (!text) {
    return {};
  }
  return JSON.parse(text);
}

function sendJson(response, status, payload) {
  response.writeHead(status, {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
    "access-control-allow-headers": "content-type,authorization,x-user-id,x-workspace-id",
  });
  response.end(JSON.stringify(payload));
}

function sendEmpty(response, status) {
  response.writeHead(status, {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
    "access-control-allow-headers": "content-type,authorization,x-user-id,x-workspace-id",
  });
  response.end();
}
