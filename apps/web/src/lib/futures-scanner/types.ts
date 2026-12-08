export type FuturesHorizon = "intraday" | "swing" | "both";

export type FuturesScanRequest = {
  question: string | null;
  horizon: FuturesHorizon;
  limit_per_side: number;
  universe_limit: number;
  min_quote_volume_usdt: string;
  max_spread_bps: string;
  max_abs_funding_rate: string;
  min_listing_days: number;
  min_score: string;
};

export type FuturesCandidate = {
  symbol: string;
  base_asset: string;
  direction: "long" | "short";
  score: string;
  last_closed_price: string;
  mark_price: string;
  quote_volume_usdt: string;
  change_24h_percent: string;
  funding_rate: string;
  next_funding_at: string;
  spread_bps: string;
  market_data_at: string;
  context_closed_at: string;
  setup_closed_at: string;
  metrics: Record<string, string>;
  score_components: Record<string, string>;
  reasons: string[];
  warnings: string[];
};

export type FuturesExclusion = { symbol: string; reason: string };

export type FuturesHorizonResult = {
  horizon: "intraday" | "swing";
  context_timeframe: string;
  setup_timeframe: string;
  evaluated_count: number;
  qualified_long_count: number;
  qualified_short_count: number;
  longs: FuturesCandidate[];
  shorts: FuturesCandidate[];
  exclusions: FuturesExclusion[];
};

export type FuturesScanResult = {
  market: "binance_usdt_perpetual_futures";
  scan_id: string;
  source_id: string | null;
  input_series: {
    symbol: string;
    symbol_id: string;
    timeframe: string;
    start_time: string;
    end_time: string;
    candle_count: number;
    fingerprint: string;
  }[];
  started_at: string;
  completed_at: string;
  candle_cutoff_at: string;
  expires_at: string;
  request: FuturesScanRequest;
  policy: Record<string, string | number> & { version: string };
  eligible_contract_count: number;
  liquid_contract_count: number;
  selected_symbols: string[];
  universe_exclusions: FuturesExclusion[];
  results: FuturesHorizonResult[];
  warnings: string[];
};

export type FuturesRunSummary = {
  scan_id: string;
  created_at: string;
  horizon: FuturesHorizon;
  completed_at: string;
  expires_at: string;
};
