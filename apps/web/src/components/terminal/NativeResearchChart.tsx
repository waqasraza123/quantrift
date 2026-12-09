"use client";

import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import {
  NativeChartController,
  type NativeChartTool,
} from "@/lib/indicator-studio/chart-controller";
import type {
  TerminalChartHandle,
  TerminalChartProps,
} from "@/lib/terminal/types";

export const NativeResearchChart = forwardRef<
  TerminalChartHandle,
  TerminalChartProps
>(function NativeResearchChart(props, ref) {
  const host = useRef<HTMLDivElement>(null);
  const controller = useRef<NativeChartController | null>(null);
  const latest = useRef(props);
  latest.current = props;
  const [hover, setHover] = useState<string | null>(null);
  const [warning, setWarning] = useState("");
  useImperativeHandle(
    ref,
    () => ({
      fit: () => controller.current?.fit(),
      screenshot: () =>
        controller.current?.screenshot().toBlob((blob) => {
          if (!blob) return;
          const url = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = url;
          link.download = "quantrift-historical-research.png";
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        }),
    }),
    [],
  );
  useEffect(() => {
    if (!host.current) return;
    const chart = new NativeChartController(host.current, {
      hover: setHover,
      inspect: (id) => latest.current.nativeStudio?.onInspect(id),
      create: (tool, points) =>
        latest.current.nativeStudio?.onCreate(tool, points),
      move: (drawing, points) =>
        latest.current.nativeStudio?.onMove(drawing, points),
      paneHeights: (heights) =>
        latest.current.nativeStudio?.onPaneHeights(heights),
      range: (start, end) => latest.current.onRange(start, end),
      older: () => latest.current.onOlder(),
      warning: setWarning,
    });
    controller.current = chart;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") chart.cancelDrag();
    };
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("keydown", escape);
      chart.destroy();
      controller.current = null;
    };
  }, []);
  useEffect(() => {
    const native = props.nativeStudio;
    if (!native?.configuration) return;
    controller.current?.sync({
      configuration: { ...native.configuration, theme: props.theme },
      definitions: native.definitions,
      response: native.response,
      drawings: native.drawings,
      chartType: props.chartType,
      precision: props.precision,
      sampleData: props.sampleData,
      tool: props.tool as NativeChartTool,
    });
    if (host.current && controller.current)
      host.current.dataset.chartObjects = JSON.stringify(
        controller.current.objectCounts(),
      );
  }, [
    props.nativeStudio,
    props.theme,
    props.chartType,
    props.precision,
    props.tool,
    props.sampleData,
  ]);
  const native = props.nativeStudio;
  const candle =
    native?.response?.candles.find((item) => item.timestamp === hover) ||
    native?.response?.candles.at(-1);
  return (
    <div
      className="qt-chart qt-native-chart"
      aria-label="Historical native indicator chart"
    >
      <div className="qt-ohlc" aria-live="off">
        {candle &&
          (["open", "high", "low", "close"] as const).map((key) => (
            <span key={key}>
              {key[0].toUpperCase()}{" "}
              <b>
                {Number(candle[key]).toLocaleString(undefined, {
                  maximumFractionDigits: props.precision,
                })}
              </b>
            </span>
          ))}
      </div>
      <div ref={host} className="qt-native-chart-host" />
      {warning && (
        <p className="qt-native-chart-warning" role="status">
          {warning}
        </p>
      )}
      {!native?.response && (
        <div className="qt-native-chart-pending" role="status">
          {native?.loading
            ? "Calculating eligible historical observations…"
            : "Select an available historical observation to display native indicators."}
        </div>
      )}
      <span className="qt-native-chart-footnote">
        * Pivot and comparison backplots identify historical event prices;
        confirmation availability is shown in Evidence.
      </span>
    </div>
  );
});
