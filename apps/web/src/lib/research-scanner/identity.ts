import type {
  NativeCalculation,
  NativeCalculationRequest,
} from "@/lib/indicator-studio/types";
import { eligibleCalculation } from "@/lib/indicator-studio/identity";
import type { ResearchObservationDetail } from "./types";

export function observationChartRequest(
  workspaceId: string,
  detail: ResearchObservationDetail,
): NativeCalculationRequest {
  return {
    workspace_id: workspaceId,
    source_id: detail.observation.source_id,
    symbol_id: detail.observation.symbol_id,
    timeframe: detail.observation.timeframe,
    observation_at: detail.observation.evidence_json.dataset.observation_at,
    configuration: detail.configuration,
    candle_limit: detail.configuration.history_candles,
    warmup_candles: 0,
  };
}

export function eligibleObservationChart(
  workspaceId: string,
  detail: ResearchObservationDetail,
  response: NativeCalculation,
): boolean {
  return (
    eligibleCalculation(
      response,
      observationChartRequest(workspaceId, detail),
    ) &&
    response.dataset.fingerprint ===
      detail.observation.evidence_json.dataset.fingerprint &&
    response.calculation_identity ===
      detail.observation.evidence_json.calculation_identity
  );
}

export function changesHistoricalContext(
  current: URLSearchParams,
  changes: Record<string, string | null>,
): boolean {
  return [
    "workspaceId",
    "sourceId",
    "symbolId",
    "timeframe",
    "nativeObservation",
  ].some((key) => {
    if (!(key in changes)) return false;
    const previous = current.get(key),
      next = changes[key];
    if (key === "nativeObservation" && previous && next)
      return Date.parse(previous) !== Date.parse(next);
    return previous !== next;
  });
}
