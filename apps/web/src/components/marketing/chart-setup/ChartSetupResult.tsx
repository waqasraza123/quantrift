"use client";

import { useEffect, useRef, useState } from "react";
import {
  formatChartPrice,
  type ChartSetupPreview,
} from "@/lib/chart-setup/types";

export function ChartSetupResult({ result }: { result: ChartSetupPreview }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const { setup } = result;
  const directional =
    setup.decision !== "WAIT" && result.status === "completed";

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [result]);

  async function copySetup() {
    try {
      await navigator.clipboard.writeText(
        [
          `QuantRift · ${setup.decision} conditional paper setup`,
          setup.summary,
          `Entry zone: ${setup.entryLower} – ${setup.entryUpper}`,
          `Stop: ${setup.stopLoss}`,
          `Projected targets: ${setup.targets.join(" / ")}`,
          `Reward/risk: ${setup.rewardRisk}:1`,
          setup.entryCondition,
          setup.invalidation,
          ...result.limitations,
        ]
          .filter(Boolean)
          .join("\n"),
      );
      setCopied(true);
      setCopyError(false);
    } catch {
      setCopyError(true);
    }
  }

  return (
    <section
      className="chart-setup-result"
      aria-labelledby="chart-setup-result-title"
    >
      <div className="chart-result-heading">
        <p className="marketing-eyebrow">Your chart assessment</p>
        <span className="chart-result-badge">
          {directional ? `${setup.decision} setup` : "WAIT"}
        </span>
      </div>
      <h3 ref={heading} tabIndex={-1} id="chart-setup-result-title">
        {setup.summary}
      </h3>
      {result.candles.length > 0 && <ExtractedChart result={result} />}
      {directional && (
        <>
          <dl className="chart-result-levels">
            <div>
              <dt>Entry zone</dt>
              <dd>
                {formatChartPrice(setup.entryLower!)} –{" "}
                {formatChartPrice(setup.entryUpper!)}
              </dd>
            </div>
            <div>
              <dt>Stop loss</dt>
              <dd>{formatChartPrice(setup.stopLoss!)}</dd>
            </div>
            {setup.targets.map((target, index) => (
              <div key={index}>
                <dt>Projected target {index + 1}</dt>
                <dd>{formatChartPrice(target)}</dd>
              </div>
            ))}
          </dl>
          <p className="chart-result-condition">
            <strong>{setup.rewardRisk}:1 reward/risk to first target.</strong>{" "}
            {setup.entryCondition}
          </p>
          <p className="chart-result-condition">{setup.invalidation}</p>
          <button
            type="button"
            className="chart-copy-button"
            onClick={() => void copySetup()}
          >
            {copied ? "Setup copied ✓" : "Copy setup"}
          </button>
          {copyError && (
            <p role="status">
              Copy is unavailable. You can select and copy the levels above.
            </p>
          )}
        </>
      )}
      {setup.evidence.length > 0 && (
        <details className="chart-result-evidence">
          <summary>Why this result?</summary>
          <ul>
            {setup.evidence.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </details>
      )}
      <p className="chart-result-quality">
        {result.detectedCandleCount} candles read ·{" "}
        {Math.round(Number(result.extractionConfidence) * 100)}% extraction
        confidence
      </p>
      <details className="chart-result-evidence">
        <summary>Chart quality & limitations</summary>
        <ul>
          {[...result.warnings, ...result.limitations].map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </details>
      <p className="chart-result-footnote">
        Conditional paper research. Verify the extracted candles and current
        prices before making a decision.
      </p>
    </section>
  );
}

function ExtractedChart({ result }: { result: ChartSetupPreview }) {
  const candles = result.candles.slice(-60);
  const minimum = Math.min(...candles.map((row) => Number(row.low)));
  const maximum = Math.max(...candles.map((row) => Number(row.high)));
  const range = maximum - minimum || 1;
  const y = (value: string) => 16 + ((maximum - Number(value)) / range) * 120;
  const step = 440 / Math.max(1, candles.length);
  return (
    <figure className="chart-extracted-preview">
      <svg
        viewBox="0 0 472 152"
        role="img"
        aria-label="Candles extracted from your screenshot. The rightmost candle is excluded from setup calculations."
      >
        {candles.map((row, index) => {
          const x = 16 + step * (index + 0.5);
          return (
            <g
              key={index}
              className={
                Number(row.close) >= Number(row.open)
                  ? "chart-candle-up"
                  : "chart-candle-down"
              }
              opacity={index === candles.length - 1 ? 0.3 : 1}
            >
              <line
                x1={x}
                x2={x}
                y1={y(row.high)}
                y2={y(row.low)}
                stroke="currentColor"
              />
              <rect
                x={x - step * 0.3}
                y={Math.min(y(row.open), y(row.close))}
                width={step * 0.6}
                height={Math.max(1, Math.abs(y(row.open) - y(row.close)))}
                fill="currentColor"
              />
            </g>
          );
        })}
      </svg>
      <figcaption>Extracted candles · compare with your screenshot</figcaption>
    </figure>
  );
}
