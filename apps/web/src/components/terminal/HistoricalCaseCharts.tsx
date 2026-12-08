"use client";

import type { HistoricalCaseCharts as Charts } from "@/lib/historical-research/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import { separateHistoricalChartData } from "@/lib/historical-research/charts";
import { researchDrawings } from "@/lib/market-research/chart";
import { researchTimestamp } from "@/lib/market-research/presentation";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import { defaultIndicators } from "@/lib/terminal/types";
import { TerminalChart } from "./TerminalChart";

const ignore = () => undefined;
export function HistoricalCaseCharts({
  charts,
  snapshot,
  theme,
}: {
  charts: Charts;
  snapshot: ResearchSnapshot;
  theme: "dark" | "light";
}) {
  const data = separateHistoricalChartData(charts);
  const common = {
    chartType: "candles" as const,
    theme,
    indicators: {
      ...defaultIndicators,
      ema: false,
      sma: false,
      rsi: false,
      macd: false,
      bollinger: false,
    },
    drawings: [],
    tool: "cursor" as const,
    zones: [],
    precision: 8,
    onDraw: ignore,
    onEvidence: ignore,
    onRange: ignore,
    onOlder: ignore,
    candleDurationMs: timeframeToMilliseconds(charts.timeframe) || undefined,
  };
  return (
    <section aria-label="Separated historical observation and outcome charts">
      <h3>
        Original information boundary ·{" "}
        {researchTimestamp(charts.observation_at)}
      </h3>
      <p>
        Finalized original candles only. The research snapshot and evidence do
        not contain the subsequent outcome window.
      </p>
      <div
        className="qt-research-case-chart"
        data-testid="research-original-chart"
      >
        <TerminalChart
          {...common}
          candles={data.original}
          researchCutoff={charts.observation_at}
          researchDrawings={researchDrawings(snapshot, charts.timeframe)}
        />
      </div>
      <hr />
      <h3>
        Separate subsequent outcome window · ends{" "}
        {researchTimestamp(charts.outcome_end_at)}
      </h3>
      <p>{charts.boundary}</p>
      {charts.future_warning && <p role="status">{charts.future_warning}</p>}
      {charts.future_candles.length ? (
        <div
          className="qt-research-case-chart"
          data-testid="research-future-chart"
        >
          <TerminalChart
            {...common}
            candles={data.future}
            researchCutoff={charts.outcome_end_at}
          />
        </div>
      ) : (
        <p>No validated complete future chart is available for this horizon.</p>
      )}
      <details>
        <summary>
          Separately stored outcome measurements and classifications
        </summary>
        <pre>{JSON.stringify(charts.outcome, null, 2)}</pre>
      </details>
    </section>
  );
}
