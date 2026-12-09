import { apiDelete, apiGet, apiPost, apiPut } from "@/lib/api/client";
import type { ApiResult } from "@/lib/api/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import type {
  IndicatorDefinition,
  NativeCalculation,
  NativeCalculationRequest,
  NativeDrawing,
  NativeDrawingWrite,
  StudioAvailability,
  StudioConfiguration,
  StudioProfile,
  StudioTemplate,
} from "./types";

const base = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/indicator-studio`;
const options = (signal?: AbortSignal) => ({ signal, normalize: false });
export function studioAvailability(workspaceId: string, signal?: AbortSignal) {
  return apiGet<StudioAvailability>(
    `${base(workspaceId)}/availability`,
    options(signal),
  );
}
export function indicatorDefinitions(
  workspaceId: string,
  signal?: AbortSignal,
) {
  return apiGet<IndicatorDefinition[]>(
    `${base(workspaceId)}/definitions`,
    options(signal),
  );
}
export function studioTemplates(workspaceId: string, signal?: AbortSignal) {
  return apiGet<StudioTemplate[]>(
    `${base(workspaceId)}/templates`,
    options(signal),
  );
}
export function calculateNative(
  request: NativeCalculationRequest,
  signal?: AbortSignal,
) {
  return apiPost<NativeCalculation>(
    `${base(request.workspace_id)}/calculate`,
    request,
    { ...options(signal), timeoutMs: 35_000 },
  );
}
export async function saveNativeObservation(
  request: NativeCalculationRequest,
  signal?: AbortSignal,
): Promise<ApiResult<ResearchSnapshot>> {
  return apiPost<ResearchSnapshot>(
    `${base(request.workspace_id)}/observations`,
    request,
    { signal, timeoutMs: 40_000 },
  );
}
export function studioPreferences(workspaceId: string, signal?: AbortSignal) {
  return apiGet<{
    configuration: StudioConfiguration;
    revision: number | null;
  }>(`${base(workspaceId)}/preferences`, options(signal));
}
export function saveStudioPreferences(
  workspaceId: string,
  configuration: StudioConfiguration,
  revision: number | null,
  signal?: AbortSignal,
) {
  return apiPut<{ configuration: StudioConfiguration; revision: number }>(
    `${base(workspaceId)}/preferences`,
    { configuration, expected_revision: revision },
    options(signal),
  );
}
export function studioProfiles(workspaceId: string, signal?: AbortSignal) {
  return apiGet<StudioProfile[]>(
    `${base(workspaceId)}/profiles`,
    options(signal),
  );
}
export function writeStudioProfile(
  workspaceId: string,
  name: string,
  configuration: StudioConfiguration,
  profile?: StudioProfile,
  signal?: AbortSignal,
) {
  return profile
    ? apiPut<StudioProfile>(
        `${base(workspaceId)}/profiles/${profile.id}`,
        { name, configuration, expected_revision: profile.revision },
        options(signal),
      )
    : apiPost<StudioProfile>(
        `${base(workspaceId)}/profiles`,
        { name, configuration },
        options(signal),
      );
}
export function deleteStudioProfile(
  workspaceId: string,
  profile: StudioProfile,
  signal?: AbortSignal,
) {
  return apiDelete<{ deleted: boolean }>(
    `${base(workspaceId)}/profiles/${profile.id}`,
    { ...options(signal), query: { revision: profile.revision } },
  );
}
export function duplicateStudioProfile(
  workspaceId: string,
  profile: StudioProfile,
  name: string,
  signal?: AbortSignal,
) {
  return apiPost<StudioProfile>(
    `${base(workspaceId)}/profiles/${profile.id}/duplicate`,
    { name },
    options(signal),
  );
}
export function importStudioProfile(
  workspaceId: string,
  name: string,
  configuration: StudioConfiguration,
  signal?: AbortSignal,
) {
  return apiPost<StudioProfile>(
    `${base(workspaceId)}/profiles/import`,
    { name, configuration },
    options(signal),
  );
}
export function studioDrawings(
  workspaceId: string,
  context: {
    symbol_id: string;
    source_id: string;
    timeframe: string;
    observation_at: string;
  },
  signal?: AbortSignal,
) {
  return apiGet<NativeDrawing[]>(`${base(workspaceId)}/drawings`, {
    ...options(signal),
    query: { ...context, include_deleted: true },
  });
}
export function writeStudioDrawing(
  workspaceId: string,
  drawing: NativeDrawingWrite,
  signal?: AbortSignal,
) {
  return apiPut<NativeDrawing>(
    `${base(workspaceId)}/drawings/${drawing.id}`,
    drawing,
    options(signal),
  );
}
