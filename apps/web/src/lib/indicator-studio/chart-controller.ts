import {
  AreaSeries,
  BarSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineSeries,
  PriceScaleMode,
  createChart,
  createTextWatermark,
  type IChartApi,
  type ITextWatermarkPluginApi,
  type Time,
  type ISeriesApi,
  type SeriesType,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ChartType } from "@/lib/terminal/types";
import { NativePaneManager } from "./panes";
import { NativeSeriesRegistry } from "./series";
import { visibleHistoricalZones } from "./presentation";
import { NativeOverlayPrimitive } from "./overlays";
import type {
  IndicatorDefinition,
  NativeCalculation,
  NativeDrawing,
  StudioConfiguration,
} from "./types";

export type NativeChartTool = "cursor" | NativeDrawing["tool"];
export type NativeChartState = {
  configuration: StudioConfiguration;
  definitions: IndicatorDefinition[];
  response: NativeCalculation | null;
  drawings: NativeDrawing[];
  tool: NativeChartTool;
  chartType: ChartType;
  precision: number;
  sampleData?: boolean;
};
export type NativeChartCallbacks = {
  hover: (time: string | null) => void;
  inspect: (id: string) => void;
  create: (
    tool: NativeDrawing["tool"],
    points: { time: string; price: string }[],
  ) => void;
  move: (drawing: NativeDrawing, points: NativeDrawing["points"]) => void;
  paneHeights: (heights: Map<string, number>) => void;
  range: (start: number, end: number) => void;
  older: () => void;
  warning: (message: string) => void;
};

export class NativeChartController {
  readonly chart: IChartApi;
  private main: ISeriesApi<SeriesType>;
  private panes: NativePaneManager;
  private series: NativeSeriesRegistry;
  private overlays = new NativeOverlayPrimitive();
  private state: NativeChartState | null = null;
  private mainIdentity = "";
  private viewportIdentity = "";
  private watermark: ITextWatermarkPluginApi<Time>;
  private chartType: ChartType = "candles";
  private pending: { time: string; price: string } | null = null;
  private disposeHandlers: (() => void)[] = [];
  private drag: {
    drawing: NativeDrawing;
    originTime: number;
    originPrice: number;
    points: NativeDrawing["points"];
    anchor: number | null;
    pointer: number;
  } | null = null;
  private dragging = false;

  constructor(
    private host: HTMLElement,
    private callbacks: NativeChartCallbacks,
  ) {
    this.chart = createChart(host, {
      autoSize: true,
      layout: {
        attributionLogo: true,
        fontFamily: "Inter, sans-serif",
        fontSize: 11,
        panes: {
          enableResize: true,
          separatorColor: "#25303d",
          separatorHoverColor: "#536479",
        },
      },
      crosshair: { mode: CrosshairMode.Normal },
      timeScale: { timeVisible: true, rightOffset: 5 },
      rightPriceScale: { minimumWidth: 72 },
    });
    this.main = this.chart.addSeries(CandlestickSeries);
    this.watermark = createTextWatermark(this.chart.panes()[0], {
      visible: false,
      lines: [],
    });
    this.main.attachPrimitive(this.overlays);
    this.panes = new NativePaneManager(this.chart);
    this.series = new NativeSeriesRegistry(this.chart, this.panes);
    this.chart.subscribeCrosshairMove((event) => {
      this.callbacks.hover(
        typeof event.time === "number"
          ? new Date(event.time * 1000).toISOString()
          : null,
      );
    });
    this.chart.subscribeClick((event) => {
      if (this.dragging) {
        this.dragging = false;
        return;
      }
      if (!this.state || !this.state.response) return;
      if (this.state.tool === "cursor") {
        if (event.hoveredObjectId)
          this.callbacks.inspect(String(event.hoveredObjectId));
        return;
      }
      if (event.paneIndex !== 0 && event.paneIndex !== undefined) return;
      if (!event.point || typeof event.time !== "number") return;
      const price = this.main.coordinateToPrice(event.point.y);
      if (
        price == null ||
        price <= 0 ||
        event.time * 1000 >
          Date.parse(this.state.response.dataset.observation_at)
      )
        return;
      const point = {
        time: new Date(event.time * 1000).toISOString(),
        price: String(price),
      };
      if (["horizontal", "text"].includes(this.state.tool))
        this.callbacks.create(this.state.tool as NativeDrawing["tool"], [
          point,
        ]);
      else if (!this.pending) this.pending = point;
      else {
        this.callbacks.create(this.state.tool, [this.pending, point]);
        this.pending = null;
      }
    });
    this.chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (range && range.from < 5 && this.state?.response?.candles.length)
        this.callbacks.older();
      const visible = this.chart.timeScale().getVisibleRange();
      if (typeof visible?.from === "number" && typeof visible.to === "number")
        this.callbacks.range(visible.from, visible.to);
    });
    const down = (event: PointerEvent) => this.pointerDown(event);
    const move = (event: PointerEvent) => this.pointerMove(event);
    const up = (event: PointerEvent) => this.pointerUp(event);
    const cancel = () => this.cancelDrag();
    const heights = () => {
      if (this.state) this.callbacks.paneHeights(this.panes.heights());
    };
    host.addEventListener("pointerdown", down, true);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("pointerup", heights);
    this.disposeHandlers.push(
      () => host.removeEventListener("pointerdown", down, true),
      () => window.removeEventListener("pointermove", move),
      () => window.removeEventListener("pointerup", up),
      () => window.removeEventListener("pointercancel", cancel),
      () => window.removeEventListener("pointerup", heights),
    );
  }

  sync(state: NativeChartState) {
    if (
      this.state?.tool !== state.tool ||
      this.state?.response?.dataset.observation_at !==
        state.response?.dataset.observation_at
    ) {
      this.pending = null;
      this.cancelDrag();
    }
    this.state = state;
    const dark = state.configuration.theme === "dark";
    const palette = state.configuration.chart;
    this.watermark.applyOptions({
      visible: state.sampleData === true,
      horzAlign: "center",
      vertAlign: "center",
      lines: [
        {
          text: "SAMPLE DATA",
          fontSize: 30,
          color: dark ? "#a4b8c52b" : "#52647530",
        },
        {
          text: "Synthetic historical research",
          fontSize: 12,
          color: dark ? "#a4b8c550" : "#52647560",
        },
      ],
    });
    const grid = dark ? "#1b2632" : "#edf0f4";
    this.chart.applyOptions({
      layout: {
        background: {
          type: ColorType.Solid,
          color: dark ? "#101720" : "#ffffff",
        },
        textColor: dark ? "#dce5ef" : "#233247",
        panes: {
          separatorColor: grid,
          separatorHoverColor: dark ? "#536479" : "#9aa5b3",
        },
      },
      grid: {
        vertLines: { visible: palette.grid_visible, color: grid },
        horzLines: { visible: palette.grid_visible, color: grid },
      },
      rightPriceScale: { borderColor: grid },
      timeScale: { borderColor: grid },
      handleScroll: state.tool === "cursor",
      handleScale: state.tool === "cursor",
    });
    if (state.chartType !== this.chartType) {
      this.main.detachPrimitive(this.overlays);
      this.chart.removeSeries(this.main);
      this.main =
        state.chartType === "bars"
          ? this.chart.addSeries(BarSeries, {}, 0)
          : state.chartType === "line"
            ? this.chart.addSeries(LineSeries, {}, 0)
            : state.chartType === "area"
              ? this.chart.addSeries(AreaSeries, {}, 0)
              : this.chart.addSeries(CandlestickSeries, {}, 0);
      this.main.attachPrimitive(this.overlays);
      this.chartType = state.chartType;
      this.mainIdentity = "";
    }
    this.main.applyOptions({
      priceFormat: {
        type: "price",
        precision: state.precision,
        minMove: 10 ** -state.precision,
      },
    });
    if (state.chartType === "candles")
      this.main.applyOptions({
        upColor: palette.up_body,
        downColor: palette.down_body,
        wickUpColor: palette.up_wick,
        wickDownColor: palette.down_wick,
        borderUpColor: palette.up_border,
        borderDownColor: palette.down_border,
        borderVisible: palette.border_visible,
      });
    if (state.chartType === "bars")
      this.main.applyOptions({
        upColor: palette.up_body,
        downColor: palette.down_body,
      });
    const identity = state.response
      ? `${state.response.dataset.fingerprint}:${state.response.candles[0]?.timestamp}:${state.response.candles.at(-1)?.timestamp}:${state.response.candles.length}`
      : "empty";
    if (this.mainIdentity !== identity) {
      this.main.setData(
        (state.response?.candles || []).map((candle) => ({
          time: Math.floor(Date.parse(candle.timestamp) / 1000) as UTCTimestamp,
          open: Number(candle.open),
          high: Number(candle.high),
          low: Number(candle.low),
          close: Number(candle.close),
          value: Number(candle.close),
        })),
      );
      this.mainIdentity = identity;
    }
    this.series.sync(state.configuration, state.definitions, state.response);
    this.overlays.update(
      state.response,
      state.configuration,
      state.definitions,
      state.drawings,
    );
    const hasNonpositiveZones = state.response
      ? visibleHistoricalZones(state.response, state.configuration).some(
          (zone) => Number(zone.lower) <= 0,
        )
      : false;
    const incompatibleLog =
      hasNonpositiveZones ||
      state.response?.indicators.some((indicator) => {
        const instance = state.configuration.indicators.find(
          (item) => item.id === indicator.instance_id,
        );
        return (
          instance?.visible &&
          instance.pane_id === "price" &&
          indicator.series.some(
            (output) =>
              state.definitions
                .find((definition) => definition.id === indicator.indicator_id)
                ?.outputs.some(
                  (definition) =>
                    definition.id === output.output_id &&
                    definition.visualization !== "state",
                ) &&
              output.values.some(
                (value) => value !== null && Number(value) <= 0,
              ),
          )
        );
      });
    const incompatiblePercentage = state.configuration.indicators.some(
      (instance) =>
        instance.visible &&
        instance.pane_id === "price" &&
        state.definitions
          .find((definition) => definition.id === instance.indicator_id)
          ?.outputs.some((output) => output.visualization !== "state"),
    );
    const mode =
      palette.price_scale === "logarithmic" && !incompatibleLog
        ? PriceScaleMode.Logarithmic
        : palette.price_scale === "percentage" && !incompatiblePercentage
          ? PriceScaleMode.Percentage
          : PriceScaleMode.Normal;
    this.chart
      .priceScale("right", 0)
      .applyOptions({ mode, autoScale: palette.auto_scale });
    this.callbacks.warning(
      palette.price_scale === "logarithmic" && incompatibleLog
        ? "Logarithmic scale is incompatible with a selected non-positive overlay. Linear scale is shown."
        : palette.price_scale === "percentage" && incompatiblePercentage
          ? "Percentage scale requires a price-only series view. Hide price line overlays to enable it; linear scale is shown."
          : "",
    );
    const dataset = state.response?.dataset;
    const viewport = dataset
      ? `${dataset.workspace_id}:${dataset.source_id}:${dataset.symbol_id}:${dataset.timeframe}:${dataset.observation_at}`
      : "";
    if (viewport && viewport !== this.viewportIdentity) {
      this.chart.timeScale().setVisibleLogicalRange({
        from: Math.max(0, (state.response?.candles.length || 0) - 100),
        to: state.response?.candles.length || 0,
      });
      this.viewportIdentity = viewport;
    }
  }

  private coordinate(event: PointerEvent) {
    const bounds = this.host.getBoundingClientRect();
    const x = event.clientX - bounds.left,
      y = event.clientY - bounds.top;
    if (y < 0 || y > this.chart.paneSize(0).height) return null;
    const time = this.chart.timeScale().coordinateToTime(x),
      price = this.main.coordinateToPrice(y);
    return typeof time === "number" && price !== null
      ? { x, y, time, price }
      : null;
  }
  private pointerDown(event: PointerEvent) {
    if (event.button !== 0 || this.state?.tool !== "cursor") return;
    const point = this.coordinate(event);
    if (!point) return;
    const hit = this.overlays.hitDrawing(point.x, point.y);
    if (!hit) return;
    this.callbacks.inspect(hit.drawing.id);
    if (hit.drawing.locked) return;
    event.preventDefault();
    event.stopPropagation();
    this.drag = {
      drawing: hit.drawing,
      originTime: point.time,
      originPrice: point.price,
      points: hit.drawing.points,
      anchor: hit.anchor,
      pointer: event.pointerId,
    };
    this.chart.applyOptions({ handleScroll: false, handleScale: false });
  }
  private pointerMove(event: PointerEvent) {
    if (
      !this.drag ||
      !this.state?.response ||
      this.drag.pointer !== event.pointerId
    )
      return;
    const point = this.coordinate(event);
    if (!point) return;
    const drag = this.drag;
    const moved = drag.drawing.points.map((original, index) => {
      if (drag.anchor !== null && drag.anchor !== index) return original;
      return {
        time: new Date(
          Date.parse(original.time) + (point.time - drag.originTime) * 1000,
        ).toISOString(),
        price: String(Number(original.price) + point.price - drag.originPrice),
      };
    });
    if (
      moved.some(
        (item) =>
          Number(item.price) <= 0 ||
          Date.parse(item.time) > Date.parse(drag.drawing.observation_at),
      )
    )
      return;
    drag.points = moved;
    this.dragging = true;
    this.overlays.update(
      this.state.response,
      this.state.configuration,
      this.state.definitions,
      this.state.drawings.map((drawing) =>
        drawing.id === drag.drawing.id
          ? { ...drawing, points: moved }
          : drawing,
      ),
    );
  }
  private pointerUp(event: PointerEvent) {
    if (!this.drag || this.drag.pointer !== event.pointerId) return;
    const completed = this.drag;
    this.drag = null;
    if (this.dragging) this.callbacks.move(completed.drawing, completed.points);
    this.chart.applyOptions({
      handleScroll: this.state?.tool === "cursor",
      handleScale: this.state?.tool === "cursor",
    });
  }
  cancelDrag() {
    this.chart.applyOptions({
      handleScroll: this.state?.tool === "cursor",
      handleScale: this.state?.tool === "cursor",
    });
    this.drag = null;
    this.dragging = false;
    this.pending = null;
    if (this.state)
      this.overlays.update(
        this.state.response,
        this.state.configuration,
        this.state.definitions,
        this.state.drawings,
      );
  }
  fit() {
    this.chart.timeScale().fitContent();
    this.chart.priceScale("right", 0).applyOptions({ autoScale: true });
  }
  screenshot() {
    return this.chart.takeScreenshot(true);
  }
  objectCounts() {
    return {
      charts: 1,
      series: this.series.objectCount() + 1,
      panes: this.chart.panes().length,
      drawings: this.state?.configuration.drawings_visible
        ? this.state.drawings.filter(
            (drawing) =>
              drawing.visible &&
              !drawing.deleted &&
              Date.parse(drawing.observation_at) <=
                Date.parse(this.state?.response?.dataset.observation_at || ""),
          ).length
        : 0,
      drawing_records: this.state?.drawings.length || 0,
    };
  }
  destroy() {
    this.disposeHandlers.forEach((dispose) => dispose());
    this.disposeHandlers = [];
    this.watermark.detach();
    this.main.detachPrimitive(this.overlays);
    this.series.clear();
    this.panes.clear();
    this.chart.remove();
    this.state = null;
  }
}
