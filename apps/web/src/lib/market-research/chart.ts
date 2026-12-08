import type { Drawing, Timeframe } from "@/lib/terminal/types";
import type { ChartCandle } from "@/lib/charts/types";
import type { ResearchSnapshot } from "./types";

export function researchChartCandles(
  candles: ChartCandle[],
  cutoff?: string,
  candleDurationMs = 0,
): ChartCandle[] {
  if (!cutoff) return candles;
  const boundary = Date.parse(cutoff);
  if (!Number.isFinite(boundary) || candleDurationMs <= 0) return [];
  return candles.filter(
    (candle) =>
      candle.isFinal &&
      Date.parse(candle.timestamp) + candleDurationMs <= boundary,
  );
}

export function researchDrawings(
  record: ResearchSnapshot | null,
  timeframe: Timeframe,
): Drawing[] {
  if (!record) return [];
  const body = record.snapshot;
  const frame =
    body.lower.timeframe === timeframe
      ? body.lower
      : body.higher.timeframe === timeframe
        ? body.higher
        : null;
  if (!frame || frame.quality.status !== "READY") return [];
  return frame.patterns
    .filter(
      (pattern) =>
        Date.parse(pattern.first_observable_at) <=
          Date.parse(body.observation_at) &&
        pattern.pivots.every(
          (pivot) =>
            Date.parse(pivot.available_at) <= Date.parse(body.observation_at),
        ) &&
        pattern.oscillator !== null &&
        pattern.pivots.length === 2 &&
        ["confirmed", "provisional"].includes(pattern.status),
    )
    .map((pattern) => ({
      id: `research:${pattern.id}`,
      tool: "trendline" as const,
      points: pattern.pivots.map((pivot) => ({
        time: Date.parse(pivot.occurred_at) / 1000,
        price: Number(pivot.price),
      })),
    }))
    .filter((drawing) =>
      drawing.points.every(
        (point) => Number.isFinite(point.time) && Number.isFinite(point.price),
      ),
    );
}
