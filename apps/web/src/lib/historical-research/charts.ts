import type { HistoricalCaseCharts, HistoricalChartCandle } from "./types";
import type { ChartCandle } from "@/lib/charts/types";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import { researchChartCandles } from "@/lib/market-research/chart";

export function historicalChartCandles(
  rows: HistoricalChartCandle[],
): ChartCandle[] {
  return rows
    .map((row) => ({
      id: row.id,
      timestamp: row.timestamp,
      open: Number(row.open),
      high: Number(row.high),
      low: Number(row.low),
      close: Number(row.close),
      volume: row.volume === null ? null : Number(row.volume),
      isFinal: row.is_final,
      qualityScore: null,
    }))
    .filter(
      (row) =>
        row.isFinal &&
        [row.open, row.high, row.low, row.close].every(Number.isFinite),
    );
}

export function separateHistoricalChartData(charts: HistoricalCaseCharts): {
  original: ChartCandle[];
  future: ChartCandle[];
} {
  const duration = timeframeToMilliseconds(charts.timeframe) || 0;
  const boundary = Date.parse(charts.observation_at);
  const firstFutureOpen =
    duration > 0 ? Math.ceil(boundary / duration) * duration : Number.NaN;
  return {
    original: researchChartCandles(
      historicalChartCandles(charts.original_candles),
      charts.observation_at,
      duration,
    ),
    future: researchChartCandles(
      historicalChartCandles(charts.future_candles),
      charts.outcome_end_at,
      duration,
    ).filter((row) => Date.parse(row.timestamp) >= firstFutureOpen),
  };
}
