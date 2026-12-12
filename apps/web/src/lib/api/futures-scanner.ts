import { apiGet, apiPost } from "./client";
import type {
  FuturesRunSummary,
  FuturesScanRequest,
  FuturesScanResult,
} from "@/lib/futures-scanner/types";

type Configuration = {
  enabled: boolean;
  defaults: FuturesScanRequest;
};

export function getFuturesConfiguration(
  workspaceId: string,
  signal: AbortSignal,
) {
  return apiGet<Configuration>(
    `/workspaces/${encodeURIComponent(workspaceId)}/futures-scanner/configuration`,
    {
      signal,
      normalize: false,
    },
  );
}

export function scanFutures(
  workspaceId: string,
  request: FuturesScanRequest,
  signal: AbortSignal,
) {
  return apiPost<FuturesScanResult>(
    `/workspaces/${encodeURIComponent(workspaceId)}/futures-scanner/scan`,
    request,
    {
      signal,
      timeoutMs: 62_000,
      normalize: false,
    },
  );
}

export function listFuturesRuns(workspaceId: string, signal: AbortSignal) {
  return apiGet<FuturesRunSummary[]>(
    `/workspaces/${encodeURIComponent(workspaceId)}/futures-scanner/runs`,
    {
      signal,
      normalize: false,
    },
  );
}

export function getFuturesRun(
  workspaceId: string,
  runId: string,
  signal?: AbortSignal,
) {
  return apiGet<FuturesScanResult>(
    `/workspaces/${encodeURIComponent(workspaceId)}/futures-scanner/runs/${encodeURIComponent(runId)}`,
    {
      signal,
      normalize: false,
    },
  );
}
