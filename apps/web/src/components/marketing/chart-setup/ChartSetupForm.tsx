"use client";

import { useEffect, useRef, useState } from "react";
import { ProductIcon } from "@/components/ui/ProductIcon";
import { useChartSetup } from "@/lib/chart-setup/useChartSetup";
import type { ChartSetupPreview } from "@/lib/chart-setup/types";
import { ChartCalibration } from "./ChartCalibration";
import { ChartSetupResult } from "./ChartSetupResult";

export function ChartSetupForm() {
  const analysis = useChartSetup();
  const picker = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [correctionTarget, setCorrectionTarget] =
    useState<ChartSetupPreview | null>(null);
  const dragDepth = useRef(0);
  const selectFile = useRef(analysis.selectFile);
  selectFile.current = analysis.selectFile;

  useEffect(() => {
    function paste(event: ClipboardEvent) {
      const image = Array.from(event.clipboardData?.files || []).find((file) =>
        file.type.startsWith("image/"),
      );
      if (!image) return;
      event.preventDefault();
      setCorrectionTarget(null);
      selectFile.current(image);
    }
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, []);

  const result = analysis.result;
  const correcting = result !== null && correctionTarget === result;
  const needsCalibration = result?.status === "needs_calibration" || correcting;

  return (
    <div className="chart-setup-card" id="chart-analysis">
      <div className="chart-setup-card-heading">
        <span>
          <ProductIcon name="chart" />
          Start with your chart
        </span>
        <span className="chart-setup-free">No signup needed</span>
      </div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setCorrectionTarget(null);
          analysis.submit();
        }}
        aria-label="Analyze your chart"
        aria-busy={analysis.busy}
      >
        <div
          className={`chart-setup-dropzone${dragging ? " is-dragging" : ""}`}
          onDragEnter={(event) => {
            event.preventDefault();
            dragDepth.current += 1;
            setDragging(true);
          }}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "copy";
          }}
          onDragLeave={(event) => {
            event.preventDefault();
            dragDepth.current -= 1;
            if (dragDepth.current <= 0) setDragging(false);
          }}
          onDrop={(event) => {
            event.preventDefault();
            dragDepth.current = 0;
            setDragging(false);
            setCorrectionTarget(null);
            const file = event.dataTransfer.files[0];
            if (file) analysis.selectFile(file);
          }}
        >
          <ProductIcon
            name={analysis.file ? "check" : "chart"}
            className="chart-drop-icon"
          />
          <h2>
            {analysis.file ? analysis.file.name : "Drop your chart here."}
          </h2>
          <p>Or paste a screenshot with ⌘V / Ctrl+V.</p>
          <input
            ref={picker}
            id="hero-chart-file"
            className="sr-only"
            type="file"
            accept="image/png,image/jpeg"
            aria-label="Upload a chart screenshot"
            disabled={analysis.busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) {
                setCorrectionTarget(null);
                analysis.selectFile(file);
              }
            }}
          />
          <button
            type="button"
            className="chart-upload-button"
            disabled={analysis.busy}
            onClick={() => picker.current?.click()}
          >
            {analysis.file ? "Choose another screenshot" : "Upload screenshot"}
            <ProductIcon name="arrow" className="h-4 w-4" />
          </button>
          <span className="chart-upload-hint">
            PNG or JPG · up to 3 MB · 52+ red/green candles
          </span>
        </div>
        <div className="chart-input-divider">
          <span />
          or paste a chart link
          <span />
        </div>
        <label className="chart-url-label" htmlFor="hero-chart-url">
          Public chart link
        </label>
        <div className="chart-url-input">
          <ProductIcon name="layers" className="h-4 w-4" />
          <input
            id="hero-chart-url"
            type="url"
            inputMode="url"
            autoComplete="off"
            placeholder="https://www.tradingview.com/x/…"
            value={analysis.chartUrl}
            disabled={analysis.busy}
            aria-describedby="chart-link-help"
            onChange={(event) => {
              setCorrectionTarget(null);
              analysis.updateUrl(event.target.value);
            }}
          />
        </div>
        <p id="chart-link-help" className="chart-link-help">
          TradingView snapshots or TradingView / Imgur image links.
        </p>
        {(!result || analysis.error) && !correcting && (
          <button
            type="submit"
            className="marketing-button chart-setup-submit"
            disabled={
              analysis.busy || (!analysis.file && !analysis.chartUrl.trim())
            }
          >
            {analysis.busy ? "Reading your chart…" : "Get my trade setup"}
            <ProductIcon name="arrow" className="h-4 w-4" />
          </button>
        )}
        <p className="chart-setup-privacy">
          Your image isn’t saved. Results appear right here.
        </p>
      </form>
      {analysis.busy && (
        <div role="status" className="chart-setup-progress">
          <span className="chart-progress-indicator" />
          Reading candles, checking the trend, and validating price levels…
        </div>
      )}
      {analysis.error && (
        <p role="alert" className="chart-setup-error">
          {analysis.error}
        </p>
      )}
      {result && needsCalibration && (
        <ChartCalibration
          key={result.imageDigest}
          result={result}
          busy={analysis.busy}
          onConfirm={(calibration) => analysis.submit(calibration)}
        />
      )}
      {result && !needsCalibration && !analysis.busy && !analysis.error && (
        <>
          <ChartSetupResult
            key={result.imageDigest + result.status + result.calibrationSource}
            result={result}
          />
          {result.calibration && (
            <button
              type="button"
              className="chart-correct-scale"
              onClick={() => setCorrectionTarget(result)}
            >
              Correct the price scale
            </button>
          )}
        </>
      )}
      {result && !analysis.busy && (
        <button
          type="button"
          className="chart-start-again"
          onClick={() => {
            setCorrectionTarget(null);
            analysis.clear();
          }}
        >
          Analyze another chart
        </button>
      )}
    </div>
  );
}
