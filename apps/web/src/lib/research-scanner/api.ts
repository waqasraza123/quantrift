import { apiGet, apiPatch, apiPost, apiPut } from "@/lib/api/client";
import type { NativeCalculation } from "@/lib/indicator-studio/types";
import type {
  CompatibleResearchExperiments,
  ResearchFrameRecord,
  ObservationFilters,
  ResearchAvailability,
  ResearchInbox,
  ResearchObservation,
  ResearchObservationDetail,
  ResearchRun,
  ResearchSchedule,
  ScheduleSettings,
} from "./types";

const base = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/research-scanner`;
const options = (signal?: AbortSignal) => ({ signal, normalize: false });
export const researchAvailability = (
  workspaceId: string,
  signal?: AbortSignal,
) =>
  apiGet<ResearchAvailability>(
    `${base(workspaceId)}/availability`,
    options(signal),
  );
export const researchSchedule = (workspaceId: string, signal?: AbortSignal) =>
  apiGet<ResearchSchedule>(`${base(workspaceId)}/schedule`, options(signal));
export const saveResearchSchedule = (
  workspaceId: string,
  settings: ScheduleSettings,
  signal?: AbortSignal,
) =>
  apiPut<ResearchSchedule>(
    `${base(workspaceId)}/schedule`,
    settings,
    options(signal),
  );
export const researchRuns = (workspaceId: string, signal?: AbortSignal) =>
  apiGet<ResearchRun[]>(`${base(workspaceId)}/runs`, options(signal));
export const researchRun = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiGet<ResearchRun>(
    `${base(workspaceId)}/runs/${encodeURIComponent(id)}`,
    options(signal),
  );
export const runResearch = (
  workspaceId: string,
  idempotencyKey: string,
  signal?: AbortSignal,
) =>
  apiPost<ResearchRun>(
    `${base(workspaceId)}/runs`,
    { idempotency_key: idempotencyKey },
    options(signal),
  );
export const cancelResearch = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiPost<ResearchRun>(
    `${base(workspaceId)}/runs/${encodeURIComponent(id)}/cancel`,
    undefined,
    options(signal),
  );
export const researchObservations = (
  workspaceId: string,
  filters: ObservationFilters,
  signal?: AbortSignal,
) =>
  apiGet<ResearchObservation[]>(`${base(workspaceId)}/observations`, {
    ...options(signal),
    query: {
      ...filters,
      symbol: filters.symbol || undefined,
      timeframe: filters.timeframe || undefined,
      category: filters.category || undefined,
      quality: filters.quality || undefined,
      availability: filters.availability || undefined,
      observation_date: filters.observation_date || undefined,
      limit: 50,
    },
  });
export const researchObservation = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiGet<ResearchObservationDetail>(
    `${base(workspaceId)}/observations/${encodeURIComponent(id)}`,
    options(signal),
  );
export const updateResearchObservation = (
  workspaceId: string,
  id: string,
  saved: boolean,
  notes: string,
  signal?: AbortSignal,
) =>
  apiPatch<ResearchObservation>(
    `${base(workspaceId)}/observations/${encodeURIComponent(id)}`,
    { saved, notes },
    options(signal),
  );
export const saveResearchSnapshot = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiPost<{ snapshot_id: string }>(
    `${base(workspaceId)}/observations/${encodeURIComponent(id)}/snapshot`,
    undefined,
    { ...options(signal), timeoutMs: 40_000 },
  );
export const calculateResearchObservation = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiPost<NativeCalculation>(
    `${base(workspaceId)}/observations/${encodeURIComponent(id)}/calculate`,
    undefined,
    { ...options(signal), timeoutMs: 35_000 },
  );
export const researchInbox = (
  workspaceId: string,
  offset = 0,
  signal?: AbortSignal,
) =>
  apiGet<ResearchInbox>(`${base(workspaceId)}/inbox`, {
    ...options(signal),
    query: { offset },
  });
export const readResearchNotification = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiPost<{ read: boolean }>(
    `${base(workspaceId)}/inbox/${encodeURIComponent(id)}/read`,
    undefined,
    options(signal),
  );
export const readAllResearchNotifications = (
  workspaceId: string,
  signal?: AbortSignal,
) =>
  apiPost<{ read: boolean }>(
    `${base(workspaceId)}/inbox/read-all`,
    undefined,
    options(signal),
  );

export const researchFrameRecords = (
  workspaceId: string,
  id: string,
  offset: number,
  signal?: AbortSignal,
) =>
  apiGet<ResearchFrameRecord[]>(
    `${base(workspaceId)}/runs/${encodeURIComponent(id)}/datasets`,
    { ...options(signal), query: { offset, limit: 10 } },
  );

export const compatibleResearchExperiments = (
  workspaceId: string,
  id: string,
  signal?: AbortSignal,
) =>
  apiGet<CompatibleResearchExperiments>(
    `${base(workspaceId)}/observations/${encodeURIComponent(id)}/experiments`,
    options(signal),
  );
