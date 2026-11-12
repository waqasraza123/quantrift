"use client";

import { useEffect, useRef, useState } from "react";
import {
  isChartSetupPreview,
  isRecord,
  type ChartSetupPreview,
  type PriceCalibration,
} from "./types";

export const maximumChartBytes = 3_000_000;

export function useChartSetup() {
  const [file, setFile] = useState<File | null>(null);
  const [chartUrl, setChartUrl] = useState("");
  const [result, setResult] = useState<ChartSetupPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);

  useEffect(() => () => controller.current?.abort(), []);

  function reset() {
    generation.current += 1;
    controller.current?.abort();
    setBusy(false);
    setResult(null);
    setError(null);
  }

  async function analyze(
    input: { file?: File; url?: string },
    calibration?: PriceCalibration,
  ) {
    controller.current?.abort();
    const currentGeneration = ++generation.current;
    const requestController = new AbortController();
    controller.current = requestController;
    setBusy(true);
    setError(null);
    if (!calibration) setResult(null);
    const body = new FormData();
    if (input.file) body.set("file", input.file);
    else body.set("chart_url", input.url?.trim() || "");
    if (calibration && result) {
      body.set("calibration_json", JSON.stringify(calibration));
      body.set("image_digest", result.imageDigest);
    }
    try {
      const response = await fetch("/api/chart-setup", {
        method: "POST",
        body,
        cache: "no-store",
        signal: AbortSignal.any([
          requestController.signal,
          AbortSignal.timeout(40_000),
        ]),
      });
      const payload: unknown = await response.json();
      if (generation.current !== currentGeneration) return;
      if (!response.ok) {
        const detail =
          isRecord(payload) &&
          isRecord(payload.error) &&
          typeof payload.error.message === "string"
            ? payload.error.message
            : "We could not read this chart. Try a clearer screenshot.";
        throw new Error(detail);
      }
      if (!isChartSetupPreview(payload))
        throw new Error("The chart response was incomplete. Please try again.");
      setResult(payload);
    } catch (failure) {
      if (
        generation.current !== currentGeneration ||
        requestController.signal.aborted
      )
        return;
      setError(
        failure instanceof Error && failure.name !== "TimeoutError"
          ? failure.message
          : "Chart analysis took too long. Try a smaller screenshot.",
      );
    } finally {
      if (generation.current === currentGeneration) setBusy(false);
    }
  }

  function selectFile(selected: File) {
    reset();
    setFile(null);
    setChartUrl("");
    if (!["image/png", "image/jpeg"].includes(selected.type)) {
      setError("Choose a PNG or JPEG chart screenshot.");
      return;
    }
    if (selected.size === 0 || selected.size > maximumChartBytes) {
      setError("Choose a chart screenshot smaller than 3 MB.");
      return;
    }
    setFile(selected);
    setChartUrl("");
    void analyze({ file: selected });
  }

  function updateUrl(value: string) {
    reset();
    setFile(null);
    setChartUrl(value);
  }

  function submit(calibration?: PriceCalibration) {
    if (!file && !chartUrl.trim()) {
      setError("Upload a screenshot or paste a chart link to begin.");
      return;
    }
    if (!file) {
      try {
        if (new URL(chartUrl.trim()).protocol !== "https:") throw new Error();
      } catch {
        setError("Enter a complete HTTPS chart link or upload a screenshot.");
        return;
      }
    }
    void analyze(file ? { file } : { url: chartUrl }, calibration);
  }

  function clear() {
    reset();
    setFile(null);
    setChartUrl("");
  }

  return {
    file,
    chartUrl,
    result,
    error,
    busy,
    selectFile,
    updateUrl,
    submit,
    clear,
  };
}
