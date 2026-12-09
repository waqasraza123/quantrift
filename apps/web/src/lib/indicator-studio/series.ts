import {
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
  type UTCTimestamp,
} from "lightweight-charts";
import { NativePaneManager } from "./panes";
import type {
  IndicatorDefinition,
  NativeCalculation,
  StudioConfiguration,
} from "./types";

export function alpha(hex: string, opacity: number) {
  const value = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(value >> 16) & 255},${(value >> 8) & 255},${value & 255},${Math.min(1, Math.max(0, opacity))})`;
}

export class NativeSeriesRegistry {
  private series = new Map<string, ISeriesApi<SeriesType>>();
  private identities = new Map<string, string>();
  private paneIds = new Map<string, string>();
  constructor(
    private chart: IChartApi,
    private panes: NativePaneManager,
  ) {}

  sync(
    configuration: StudioConfiguration,
    definitions: IndicatorDefinition[],
    response: NativeCalculation | null,
  ) {
    const supported = new Map(
      definitions.map((definition) => [definition.id, definition]),
    );
    const wanted = new Set(
      configuration.indicators.flatMap((instance) =>
        (supported.get(instance.indicator_id)?.outputs || [])
          .filter((output) => output.visualization !== "state")
          .map((output) => `${instance.id}:${output.id}`),
      ),
    );
    for (const [key, series] of this.series) {
      if (!wanted.has(key)) {
        this.chart.removeSeries(series);
        this.series.delete(key);
        this.identities.delete(key);
        this.paneIds.delete(key);
      } else if (
        !configuration.panes.some((pane) => pane.id === this.paneIds.get(key))
      )
        series.moveToPane(0);
    }
    this.panes.sync(configuration.panes);
    for (const instance of configuration.indicators) {
      const definition = supported.get(instance.indicator_id);
      const result = response?.indicators.find(
        (item) => item.instance_id === instance.id,
      );
      const pane = configuration.panes.find(
        (item) => item.id === instance.pane_id,
      );
      definition?.outputs
        .filter((output) => output.visualization !== "state")
        .forEach((output, index) => {
          const key = `${instance.id}:${output.id}`;
          let series = this.series.get(key);
          const color =
            index === 0
              ? instance.appearance.color
              : instance.appearance.secondary_color;
          const appearance = {
            visible: instance.visible && !pane?.collapsed,
            priceLineVisible: false,
            lastValueVisible: instance.appearance.labels,
            title: instance.appearance.labels
              ? `${definition.name} · ${output.name}`
              : "",
            priceFormat:
              output.unit === "volume"
                ? { type: "volume" as const }
                : {
                    type: "price" as const,
                    precision: output.unit === "price" ? 8 : 4,
                    minMove: output.unit === "price" ? 0.00000001 : 0.0001,
                  },
          };
          if (!series) {
            series =
              output.visualization === "histogram"
                ? this.chart.addSeries(
                    HistogramSeries,
                    appearance,
                    this.panes.index(instance.pane_id),
                  )
                : this.chart.addSeries(
                    LineSeries,
                    appearance,
                    this.panes.index(instance.pane_id),
                  );
            this.series.set(key, series);
          }
          if (
            series.getPane().paneIndex() !== this.panes.index(instance.pane_id)
          )
            series.moveToPane(this.panes.index(instance.pane_id));
          this.paneIds.set(key, instance.pane_id);
          if (output.visualization === "line")
            series.applyOptions({
              ...appearance,
              color: alpha(color, Number(instance.appearance.opacity)),
              lineWidth: instance.appearance.line_width as 1 | 2 | 3 | 4,
              lineStyle: {
                solid: LineStyle.Solid,
                dashed: LineStyle.Dashed,
                dotted: LineStyle.Dotted,
              }[instance.appearance.line_style],
            });
          else series.applyOptions(appearance);
          const styleIdentity =
            output.visualization === "histogram"
              ? JSON.stringify(instance.appearance)
              : "";
          const dataIdentity = `${result?.calculation_identity || "empty"}:${response?.candles[0]?.timestamp}:${response?.candles.at(-1)?.timestamp}:${response?.candles.length}:${styleIdentity}`;
          if (this.identities.get(key) !== dataIdentity) {
            const values =
              result?.series.find((item) => item.output_id === output.id)
                ?.values || [];
            series.setData(
              (response?.candles || []).map((candle, position) => {
                const time = Math.floor(
                  Date.parse(candle.timestamp) / 1000,
                ) as UTCTimestamp;
                const raw = values[position];
                if (raw == null || !Number.isFinite(Number(raw)))
                  return { time };
                const value = Number(raw);
                return {
                  time,
                  value,
                  color: alpha(
                    output.unit === "volume"
                      ? Number(candle.close) >= Number(candle.open)
                        ? instance.appearance.color
                        : instance.appearance.negative_color
                      : value >= 0
                        ? color
                        : instance.appearance.negative_color,
                    Number(instance.appearance.opacity),
                  ),
                };
              }),
            );
            this.identities.set(key, dataIdentity);
          }
        });
    }
  }
  clear() {
    this.series.clear();
    this.identities.clear();
    this.paneIds.clear();
  }
  objectCount() {
    return this.series.size;
  }
}
