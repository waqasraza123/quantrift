import type {
  IChartApi,
  Logical,
  IPrimitivePaneRenderer,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesType,
  Time,
  UTCTimestamp,
} from "lightweight-charts";
import type {
  IndicatorDefinition,
  NativeCalculation,
  NativeDrawing,
  StudioConfiguration,
} from "./types";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import { visibleHistoricalZones } from "./presentation";
import { alpha } from "./series";

const timestamp = (value: string) =>
  Math.floor(Date.parse(value) / 1000) as UTCTimestamp;
type Position = { x: number; y: number };

export class NativeOverlayPrimitive implements ISeriesPrimitive<Time> {
  private chart?: IChartApi;
  private series?: ISeriesApi<SeriesType>;
  private requestUpdate?: () => void;
  private response: NativeCalculation | null = null;
  private configuration: StudioConfiguration | null = null;
  private drawings: NativeDrawing[] = [];
  private definitions: IndicatorDefinition[] = [];
  attached(
    parameters: Parameters<NonNullable<ISeriesPrimitive<Time>["attached"]>>[0],
  ) {
    this.chart = parameters.chart;
    this.series = parameters.series;
    this.requestUpdate = parameters.requestUpdate;
  }
  detached() {
    this.chart = undefined;
    this.series = undefined;
    this.requestUpdate = undefined;
    this.response = null;
    this.configuration = null;
    this.drawings = [];
    this.definitions = [];
  }
  update(
    response: NativeCalculation | null,
    configuration: StudioConfiguration,
    definitions: IndicatorDefinition[],
    drawings: NativeDrawing[],
  ) {
    this.response = response
      ? { ...response, zones: visibleHistoricalZones(response, configuration) }
      : null;
    this.configuration = configuration;
    this.definitions = definitions;
    const cutoff = response
      ? Date.parse(response.dataset.observation_at)
      : -Infinity;
    this.drawings = configuration.drawings_visible
      ? drawings.filter(
          (drawing) =>
            drawing.visible &&
            !drawing.deleted &&
            Date.parse(drawing.observation_at) <= cutoff &&
            drawing.points.every((point) => Date.parse(point.time) <= cutoff),
        )
      : [];
    this.requestUpdate?.();
  }
  private point(time: string, price: number): Position | null {
    let x = this.chart?.timeScale().timeToCoordinate(timestamp(time));
    if (x == null && this.response?.candles.length) {
      const first = this.response.candles[0];
      const duration = timeframeToMilliseconds(this.response.dataset.timeframe);
      if (duration)
        x = this.chart
          ?.timeScale()
          .logicalToCoordinate(
            ((Date.parse(time) - Date.parse(first.timestamp)) /
              duration) as Logical,
          );
    }
    const y = this.series?.priceToCoordinate(price);
    return x == null || y == null || !Number.isFinite(x + y) ? null : { x, y };
  }
  hitDrawing(
    x: number,
    y: number,
  ): { drawing: NativeDrawing; anchor: number | null } | null {
    for (const drawing of [...this.drawings].reverse()) {
      const points = drawing.points.map((point) =>
        this.point(point.time, Number(point.price)),
      );
      if (!points[0]) continue;
      for (let index = 0; index < points.length; index++) {
        const point = points[index];
        if (point && Math.hypot(x - point.x, y - point.y) < 8)
          return { drawing, anchor: index };
      }
      const [first, last] = points;
      if (drawing.tool === "horizontal" && Math.abs(y - first!.y) < 7)
        return { drawing, anchor: null };
      if (
        drawing.tool === "text" &&
        Math.abs(y - first!.y) < 16 &&
        x >= first!.x - 4 &&
        x <= first!.x + Math.min(300, drawing.text.length * 7)
      )
        return { drawing, anchor: null };
      if (!last || !first) continue;
      const dx = last.x - first.x,
        dy = last.y - first.y;
      const fraction = Math.max(
        0,
        Math.min(
          1,
          ((x - first.x) * dx + (y - first.y) * dy) / (dx * dx + dy * dy || 1),
        ),
      );
      const near = ["trendline", "ruler"].includes(drawing.tool)
        ? Math.hypot(x - first.x - dx * fraction, y - first.y - dy * fraction) <
          7
        : x >= Math.min(first.x, last.x) - 4 &&
          x <= Math.max(first.x, last.x) + 4 &&
          y >= Math.min(first.y, last.y) - 4 &&
          y <= Math.max(first.y, last.y) + 4;
      if (near) return { drawing, anchor: null };
    }
    return null;
  }
  hitTest(x: number, y: number) {
    const drawing = this.hitDrawing(x, y);
    if (drawing)
      return {
        externalId: drawing.drawing.id,
        zOrder: "top" as const,
        cursorStyle: drawing.drawing.locked ? "pointer" : "move",
      };
    for (const group of this.response?.overlay_instances || []) {
      const instance = this.configuration?.indicators.find(
        (item) => item.id === group.instance_id,
      );
      if (!instance?.visible || !instance.appearance.markers) continue;
      for (const swing of group.swings) {
        const point = this.point(swing.occurred_at, Number(swing.price));
        if (point && Math.hypot(x - point.x, y - point.y) < 8)
          return {
            externalId: swing.id,
            zOrder: "normal" as const,
            cursorStyle: "pointer",
          };
      }
      for (const pattern of group.patterns) {
        const point = this.point(
          pattern.invalidated_at ||
            (pattern.status === "expired" ? pattern.expires_at : null) ||
            pattern.confirmed_at ||
            pattern.first_observable_at,
          Number(pattern.level),
        );
        if (point && Math.hypot(x - point.x, y - point.y) < 8)
          return {
            externalId: pattern.id,
            zOrder: "normal" as const,
            cursorStyle: "pointer",
          };
      }
    }
    for (const zone of this.response?.zones || []) {
      const first = this.series?.priceToCoordinate(Number(zone.upper));
      const last = this.series?.priceToCoordinate(Number(zone.lower));
      if (
        first != null &&
        last != null &&
        y >= Math.min(first, last) &&
        y <= Math.max(first, last)
      )
        return {
          externalId: zone.id,
          zOrder: "normal" as const,
          cursorStyle: "pointer",
        };
    }
    return null;
  }
  paneViews() {
    return [
      {
        zOrder: () => "normal" as const,
        renderer: () => ({
          draw: (target: Parameters<IPrimitivePaneRenderer["draw"]>[0]) => {
            if (
              !this.response ||
              !this.configuration ||
              !this.chart ||
              !this.series
            )
              return;
            target.useBitmapCoordinateSpace(
              ({
                context,
                horizontalPixelRatio,
                verticalPixelRatio,
                bitmapSize,
              }) => {
                context.save();
                context.scale(horizontalPixelRatio, verticalPixelRatio);
                const width = bitmapSize.width / horizontalPixelRatio,
                  height = bitmapSize.height / verticalPixelRatio;
                const last = this.response!.candles.at(-1);
                const boundary = last
                  ? this.point(last.timestamp, Number(last.close))?.x
                  : 0;
                const end = Math.min(
                  width,
                  (boundary ?? 0) +
                    this.chart!.timeScale().options().barSpacing / 2,
                );
                context.beginPath();
                context.rect(0, 0, Math.max(0, end), height);
                context.clip();
                this.drawBands(context);
                this.drawZones(context, end);
                this.drawEvidence(context);
                for (const drawing of this.drawings)
                  this.drawAnnotation(context, drawing, end);
                if (boundary != null) {
                  context.strokeStyle =
                    this.configuration!.theme === "dark"
                      ? "#8392a5"
                      : "#69788a";
                  context.setLineDash([3, 4]);
                  context.beginPath();
                  context.moveTo(boundary + 2, 0);
                  context.lineTo(boundary + 2, height);
                  context.stroke();
                  context.setLineDash([]);
                  context.fillStyle = context.strokeStyle;
                  context.font = "10px Inter, sans-serif";
                  context.fillText(
                    "Historical cutoff",
                    Math.max(4, boundary - 95),
                    16,
                  );
                }
                context.restore();
              },
            );
          },
        }),
      },
    ];
  }
  private drawBands(context: CanvasRenderingContext2D) {
    const response = this.response!;
    for (const instance of this.configuration!.indicators) {
      const definition = this.definitions.find(
        (item) => item.id === instance.indicator_id,
      );
      if (
        !instance.visible ||
        !instance.appearance.shading ||
        instance.pane_id !== "price" ||
        !definition?.band_fill
      )
        continue;
      const result = response.indicators.find(
        (item) => item.instance_id === instance.id,
      );
      const upper = result?.series.find(
        (item) => item.output_id === definition.band_fill![0],
      )?.values;
      const lower = result?.series.find(
        (item) => item.output_id === definition.band_fill![1],
      )?.values;
      if (!upper || !lower) continue;
      const top: Position[] = [],
        bottom: Position[] = [];
      const flush = () => {
        if (top.length < 2) {
          top.length = bottom.length = 0;
          return;
        }
        context.beginPath();
        context.moveTo(top[0].x, top[0].y);
        top.slice(1).forEach((point) => context.lineTo(point.x, point.y));
        [...bottom]
          .reverse()
          .forEach((point) => context.lineTo(point.x, point.y));
        context.closePath();
        context.fillStyle = alpha(
          instance.appearance.color,
          Number(instance.appearance.opacity) * 0.12,
        );
        context.fill();
        top.length = bottom.length = 0;
      };
      response.candles.forEach((candle, index) => {
        const high =
          upper[index] == null
            ? null
            : this.point(candle.timestamp, Number(upper[index]));
        const low =
          lower[index] == null
            ? null
            : this.point(candle.timestamp, Number(lower[index]));
        if (!high || !low) flush();
        else {
          top.push(high);
          bottom.push(low);
        }
      });
      flush();
    }
  }
  private drawZones(context: CanvasRenderingContext2D, end: number) {
    const enabled = this.configuration!.indicators.find(
      (item) => item.indicator_id === "historical_price_zones" && item.visible,
    );
    if (!enabled) return;
    for (const zone of this.response!.zones) {
      const owner = this.response!.overlay_instances.find((group) =>
        group.zones.some((item) => item.id === zone.id),
      );
      const style =
        this.configuration!.indicators.find(
          (instance) => instance.id === owner?.instance_id,
        ) || enabled;
      const upper = this.series!.priceToCoordinate(Number(zone.upper)),
        lower = this.series!.priceToCoordinate(Number(zone.lower));
      if (upper == null || lower == null) continue;
      context.fillStyle = alpha(
        style.appearance.color,
        Number(style.appearance.opacity) * 0.1,
      );
      context.strokeStyle = alpha(
        style.appearance.color,
        Number(style.appearance.opacity),
      );
      context.fillRect(0, Math.min(upper, lower), end, Math.abs(upper - lower));
      context.strokeRect(
        0,
        Math.min(upper, lower),
        end,
        Math.abs(upper - lower),
      );
      if (style.appearance.labels) {
        context.font = "10px Inter, sans-serif";
        context.fillStyle = context.strokeStyle;
        context.fillText(
          `${zone.distinct_tests} confirmed tests · identified at cutoff`,
          8,
          Math.min(upper, lower) - 4,
        );
      }
    }
  }
  private drawEvidence(context: CanvasRenderingContext2D) {
    for (const instance of this.configuration!.indicators.filter(
      (item) => item.visible,
    )) {
      const group = this.response!.overlay_instances.find(
        (item) => item.instance_id === instance.id,
      );
      if (!group) continue;
      if (instance.appearance.markers)
        for (const swing of group.swings) {
          const point = this.point(swing.occurred_at, Number(swing.price));
          if (!point) continue;
          context.fillStyle = alpha(
            instance.appearance.color,
            Number(instance.appearance.opacity),
          );
          context.beginPath();
          context.arc(point.x, point.y, 3, 0, Math.PI * 2);
          context.fill();
          if (instance.appearance.labels) {
            context.font = "10px Inter, sans-serif";
            context.fillText(
              `${swing.relation.replaceAll("_", " ")}*`,
              point.x + 5,
              point.y - 5,
            );
          }
        }
      for (const pattern of group.patterns) {
        const pivots = pattern.pivots
          .map((pivot) => this.point(pivot.occurred_at, Number(pivot.price)))
          .filter((point): point is Position => point !== null);
        const available = this.point(
          pattern.invalidated_at ||
            (pattern.status === "expired" ? pattern.expires_at : null) ||
            pattern.confirmed_at ||
            pattern.first_observable_at,
          Number(pattern.level),
        );
        context.strokeStyle = alpha(
          instance.appearance.color,
          Number(instance.appearance.opacity),
        );
        context.fillStyle = context.strokeStyle;
        if (pivots.length >= 2) {
          context.setLineDash([4, 3]);
          context.beginPath();
          context.moveTo(pivots[0].x, pivots[0].y);
          pivots.slice(1).forEach((point) => context.lineTo(point.x, point.y));
          context.stroke();
          context.setLineDash([]);
        }
        if (available && instance.appearance.markers) {
          context.fillRect(available.x - 3, available.y - 3, 6, 6);
        }
        const labelAt = available || pivots[0];
        if (labelAt && instance.appearance.labels) {
          context.font = "10px Inter, sans-serif";
          context.fillText(
            `${pattern.oscillator || pattern.kind} · ${pattern.status}*`,
            labelAt.x + 5,
            labelAt.y - 10,
          );
        }
      }
    }
  }
  private drawAnnotation(
    context: CanvasRenderingContext2D,
    drawing: NativeDrawing,
    end: number,
  ) {
    const [first, second] = drawing.points.map((point) =>
      this.point(point.time, Number(point.price)),
    );
    if (!first) return;
    context.strokeStyle = alpha(
      drawing.appearance.color,
      Number(drawing.appearance.opacity),
    );
    context.fillStyle = context.strokeStyle;
    context.lineWidth = drawing.appearance.line_width;
    context.setLineDash(
      drawing.appearance.line_style === "solid"
        ? []
        : drawing.appearance.line_style === "dashed"
          ? [6, 4]
          : [2, 3],
    );
    if (drawing.tool === "text") {
      context.font = "12px Inter, sans-serif";
      context.fillText(drawing.text, first.x, first.y);
    } else if (drawing.tool === "horizontal") {
      context.beginPath();
      context.moveTo(0, first.y);
      context.lineTo(end, first.y);
      context.stroke();
    } else if (second && ["rectangle", "zone"].includes(drawing.tool)) {
      context.strokeRect(
        first.x,
        first.y,
        second.x - first.x,
        second.y - first.y,
      );
      if (drawing.appearance.shading) {
        context.fillStyle = alpha(
          drawing.appearance.color,
          Number(drawing.appearance.opacity) * 0.1,
        );
        context.fillRect(
          first.x,
          first.y,
          second.x - first.x,
          second.y - first.y,
        );
      }
    } else if (second) {
      context.beginPath();
      context.moveTo(first.x, first.y);
      context.lineTo(second.x, second.y);
      context.stroke();
      if (drawing.tool === "ruler") {
        const delta =
          Number(drawing.points[1].price) - Number(drawing.points[0].price);
        const percent = (delta / Number(drawing.points[0].price)) * 100;
        const minutes =
          (Date.parse(drawing.points[1].time) -
            Date.parse(drawing.points[0].time)) /
          60_000;
        context.font = "11px Inter, sans-serif";
        context.fillText(
          `${delta.toPrecision(6)} (${percent.toFixed(2)}%) · ${minutes} min`,
          first.x + 5,
          first.y - 8,
        );
      }
    }
    context.setLineDash([]);
  }
}
