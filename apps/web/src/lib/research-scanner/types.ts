import type { JsonRecord } from "@/lib/api/types";
import type {
  NativeCalculation,
  StudioConfiguration,
} from "@/lib/indicator-studio/types";

export const researchCategories = [
  "regime_transition",
  "volatility_compression",
  "volatility_expansion",
  "unusual_volume",
  "statistical_price_extreme",
  "momentum_disagreement",
  "confirmed_structure_change",
  "timeframe_disagreement",
  "directional_strength_change",
  "unusual_candle_range",
] as const;
export type ResearchCategory = (typeof researchCategories)[number];
export type ResearchFrame = "4h" | "1h" | "5m";
export type DeliveryPreferences = {
  enabled: boolean;
  muted: boolean;
  quiet_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  email_channel_id: string | null;
  email_opt_in: boolean;
  daily_digest: boolean;
};
export type DiscoveryConfiguration = {
  version: "historical_discovery_v1";
  calculation_version: "native_indicators_v1";
  universe: "available" | "watchlist" | "collection";
  watchlist_id: string | null;
  datasets: { source_id: string; symbol_id: string }[];
  max_datasets: number;
  timeframes: ResearchFrame[];
  history_candles: number;
  relative_volume_threshold: number;
  zscore_threshold: number;
  adx_change_threshold: number;
  bandwidth_growth_threshold: number;
  range_atr_threshold: number;
};
export type ScheduleSettings = {
  enabled: boolean;
  delivery_time: string;
  timezone: string;
  configuration: DiscoveryConfiguration;
  notifications: DeliveryPreferences;
  expected_revision: number | null;
};
export type ResearchSchedule = {
  id: string | null;
  revision: number | null;
  settings: ScheduleSettings;
  next_run_at: string | null;
  email_available: boolean;
  last_error_code?: string | null;
  configuration_available?: boolean;
};
export type ResearchAvailability = {
  enabled: boolean;
  notifications_enabled: boolean;
  email_available: boolean;
  earliest_excluded_at: string;
  max_datasets: number;
  can_write: boolean;
  history_limit: number;
};
export type ResearchCoverage = {
  examined?: number;
  markets_examined?: number;
  truncated?: boolean;
  skipped?: {
    symbol: string;
    source_id: string;
    timeframe?: string;
    reason: string;
  }[];
  problems?: {
    symbol: string;
    source_id: string;
    timeframe: string;
    quality: string;
    unavailable_indicators: string[];
  }[];
  cache_hits?: number;
  calculations?: number;
};
export type ResearchDigest = {
  observation_count?: number | null;
  distribution?: Record<string, number>;
  categories?: Record<
    string,
    {
      id: string;
      symbol: string;
      timeframe: string;
      observation_at: string;
      explanation: string;
      supporting_evidence: string[];
      contradictory_evidence: string[];
      url: string;
    }[]
  >;
  limitations?: string[];
  duration_seconds?: number;
};
export type ResearchRun = {
  id: string;
  status:
    "pending" | "running" | "completed" | "partial" | "failed" | "cancelled";
  observation_at: string;
  scheduled_for: string;
  timezone: string;
  configuration_json: DiscoveryConfiguration;
  coverage_json: ResearchCoverage;
  digest_json: ResearchDigest;
  cursor: number;
  dataset_count: number;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
};
export type ResearchEvidence = {
  native_observation_at: string;
  discovery_version: string;
  calculation_version: string;
  calculation_identity: string;
  configuration: DiscoveryConfiguration;
  dataset: NativeCalculation["dataset"];
  comparison_datasets: NativeCalculation["comparison_datasets"];
  quality: NativeCalculation["quality"];
  readings: Omit<NativeCalculation["indicators"][number], "series">[];
  regimes: NativeCalculation["regimes"];
  zones: NativeCalculation["zones"];
  swings: NativeCalculation["swings"];
  supporting_evidence: string[];
  contradictory_evidence: string[];
  limitations: string[];
};
export type ResearchObservation = {
  id: string;
  run_id: string;
  symbol_id: string;
  source_id: string;
  symbol: string;
  timeframe: ResearchFrame;
  observation_at: string;
  category: ResearchCategory;
  explanation: string;
  evidence_json: ResearchEvidence;
  quality: string;
  snapshot_id: string | null;
  notes: string;
  saved: boolean;
};
export type ResearchObservationDetail = {
  observation: ResearchObservation;
  configuration: StudioConfiguration;
  chart_url: string;
};
export type ResearchInbox = {
  unread_count: number;
  messages: {
    id: string;
    event_type: string;
    channel: string;
    title: string;
    body: string;
    payload_json: JsonRecord;
    status: string;
    read_at: string | null;
    created_at: string;
    attempts: number;
    error_message: string | null;
    result_json: JsonRecord | null;
  }[];
};
export type ObservationFilters = {
  symbol: string;
  timeframe: string;
  category: string;
  quality: string;
  availability: string;
  observation_date: string;
  saved?: boolean;
  offset: number;
};
export const categoryLabel = (value: string) =>
  value
    .replaceAll("_", " ")
    .replace(/^./, (character) => character.toUpperCase());

export type ResearchFrameRecord = {
  dataset: NativeCalculation["dataset"];
  quality: NativeCalculation["quality"];
  indicators: Pick<
    NativeCalculation["indicators"][number],
    | "indicator_id"
    | "instance_id"
    | "calculation_version"
    | "parameters"
    | "status"
    | "readings"
  >[];
};

export type CompatibleResearchExperiments = {
  status: string;
  candidates: { id: string; label: string; status: string }[];
  limitations: string[];
};
