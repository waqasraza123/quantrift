"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  LineSeries,
  createChart,
  type UTCTimestamp,
} from "lightweight-charts";
import type { CurvePoint, HistoricalContext } from "@/lib/paper-lab/types";

export function PaperLabHistoryChart({
  context,
}: {
  context: HistoricalContext | null;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current || !context) return;
    const chart = createChart(host.current, {
      autoSize: true,
      height: 260,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#aaa",
      },
      timeScale: { timeVisible: true },
    });
    const series = chart.addSeries(CandlestickSeries);
    series.setData(
      context.candles
        .filter(
          (row) =>
            row.isFinal &&
            Date.parse(row.availableAt) <= Date.parse(context.clock),
        )
        .map((row) => ({
          time: Math.floor(Date.parse(row.timestamp) / 1000) as UTCTimestamp,
          open: Number(row.open),
          high: Number(row.high),
          low: Number(row.low),
          close: Number(row.close),
        })),
    );
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [context]);
  return (
    <section aria-label="Historical decision chart">
      <p aria-label="Eligible historical candle count">
        {context?.candles.length ?? 0} eligible finalized candles
      </p>
      <p>
        Stored finalized candles only · available by{" "}
        {context?.clock || "the selected replay boundary"}. Numbers on charts
        are display approximations; accounting values remain exact strings.
      </p>
      <div ref={host} style={{ height: 260 }} />
      {!context && (
        <p role="status">
          Historical chart is unavailable until the stored context is
          synchronized.
        </p>
      )}
    </section>
  );
}

export function PaperLabCurve({
  points,
  drawdown = false,
}: {
  points: CurvePoint[];
  drawdown?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, {
      autoSize: true,
      height: 200,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#aaa",
      },
      timeScale: { timeVisible: true },
    });
    const series = chart.addSeries(LineSeries, {
      color: drawdown ? "#e68079" : "#70c8b9",
    });
    series.setData(
      points.map((point) => {
        const raw = drawdown ? point.drawdownPercent : point.equity;
        const time = Math.floor(Date.parse(point.at) / 1000) as UTCTimestamp;
        return raw !== null && point.complete && Number.isFinite(Number(raw))
          ? { time, value: Number(raw) }
          : { time };
      }),
    );
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points, drawdown]);
  return (
    <section
      aria-label={
        drawdown ? "Historical drawdown chart" : "Simulated equity curve"
      }
    >
      <h4>
        {drawdown ? "Historical drawdown (%)" : "Historical virtual equity"}
      </h4>
      <div ref={host} style={{ height: 200 }} />
      <p>
        Historical educational simulation; gaps are not interpolated accounting
        facts.
      </p>
    </section>
  );
}
