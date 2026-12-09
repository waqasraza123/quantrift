"use client";

import { useState } from "react";
import type { HistoricalContext, Run } from "@/lib/paper-lab/types";
import type { NativeTimeframe } from "@/lib/indicator-studio/types";
import { defaultIndicators } from "@/lib/terminal/types";
import { NativeResearchChart } from "./NativeResearchChart";
import { IndicatorStudioDialog } from "./IndicatorStudioDialog";
import { PaperLabHistoryChart } from "./PaperLabCharts";
import { useNativeIndicatorStudio } from "./useNativeIndicatorStudio";

export function PaperLabNativeChart({
  context,
  run,
  symbolId,
  workspaceId,
  ownerScope,
  theme,
  onTheme,
  sampleData,
}: {
  context: HistoricalContext | null;
  run: Run;
  symbolId: string;
  workspaceId: string;
  ownerScope: string;
  theme: "light" | "dark";
  onTheme: (theme: "light" | "dark") => void;
  sampleData: boolean;
}) {
  const [active, setActive] = useState(false);
  const [settings, setSettings] = useState(false);
  const series = run.configuration.series.find(
    (item) => item.symbolId === symbolId,
  );
  const eligible =
    context?.clock === run.replayAt && context.sourceId === series?.sourceId;
  const studio = useNativeIndicatorStudio({
    workspaceId,
    symbolId,
    sourceId: series?.sourceId || "",
    timeframe: run.configuration.timeframe as NativeTimeframe,
    observationAt: active && eligible ? run.replayAt : null,
    ownerScope,
    simulationId: run.id,
  });
  return (
    <section aria-label="Historical replay indicators">
      {studio.enabled && (
        <div className="qt-native-actions">
          <label>
            <input
              type="checkbox"
              checked={active}
              onChange={(event) => setActive(event.target.checked)}
            />
            Native replay overlays
          </label>
          <button
            type="button"
            disabled={!active}
            onClick={() => setSettings(true)}
          >
            Replay Indicator Studio
          </button>
        </div>
      )}
      {studio.enabled && active ? (
        <>
          <p>
            Replay clock {run.replayAt}. Only pinned native-timeframe candles
            are eligible. Broader unpinned contexts are withheld.
          </p>
          {studio.error && <p role="alert">{studio.error}</p>}
          <div className="qt-native-replay-chart">
            {studio.configuration && (
              <NativeResearchChart
                candles={[]}
                chartType={studio.configuration.chart_type}
                theme={theme}
                indicators={defaultIndicators}
                drawings={[]}
                tool="cursor"
                zones={[]}
                precision={6}
                sampleData={sampleData}
                onDraw={() => undefined}
                onEvidence={() => undefined}
                onRange={() => undefined}
                onOlder={() => undefined}
                nativeStudio={{
                  configuration: studio.configuration,
                  definitions: studio.definitions,
                  response: eligible ? studio.response : null,
                  loading: studio.loading,
                  drawings: [],
                  onInspect: () => undefined,
                  onCreate: () => undefined,
                  onMove: () => undefined,
                  onPaneHeights: (heights) => {
                    if (
                      studio.configuration?.panes.some(
                        (pane) =>
                          !pane.collapsed &&
                          Math.abs(
                            (heights.get(pane.id) || pane.height) - pane.height,
                          ) > 1,
                      )
                    )
                      studio.modify((current) => ({
                        ...current,
                        panes: current.panes.map((pane) => ({
                          ...pane,
                          height: pane.collapsed
                            ? pane.height
                            : Math.max(
                                30,
                                Math.min(
                                  1000,
                                  heights.get(pane.id) || pane.height,
                                ),
                              ),
                        })),
                      }));
                  },
                }}
              />
            )}
          </div>
          <div className="qt-native-replay-readings">
            {studio.response?.indicators.map((indicator) => (
              <details key={indicator.instance_id}>
                <summary>
                  {indicator.indicator_id} · {indicator.status}
                </summary>
                <p>{indicator.explanation}</p>
              </details>
            ))}
          </div>
        </>
      ) : (
        <PaperLabHistoryChart context={context} />
      )}
      {settings && (
        <IndicatorStudioDialog
          studio={studio}
          onClose={() => setSettings(false)}
          onTheme={onTheme}
        />
      )}
    </section>
  );
}
