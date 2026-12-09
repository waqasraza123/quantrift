"use client";

import { forwardRef } from "react";
import type {
  TerminalChartHandle,
  TerminalChartProps,
} from "@/lib/terminal/types";
import { TerminalChart } from "./TerminalChart";
import { NativeResearchChart } from "./NativeResearchChart";

export const ResearchTerminalChart = forwardRef<
  TerminalChartHandle,
  TerminalChartProps
>(function ResearchTerminalChart(props, ref) {
  return props.nativeStudio ? (
    <NativeResearchChart {...props} ref={ref} />
  ) : (
    <TerminalChart {...props} ref={ref} />
  );
});
