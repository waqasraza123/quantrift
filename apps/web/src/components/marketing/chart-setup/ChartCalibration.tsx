"use client";

import Image from "next/image";
import { useState } from "react";
import type {
  ChartSetupPreview,
  PriceCalibration,
} from "@/lib/chart-setup/types";

type Props = {
  result: ChartSetupPreview;
  busy: boolean;
  onConfirm: (value: PriceCalibration) => void;
};

export function ChartCalibration({ result, busy, onConfirm }: Props) {
  const [upperPosition, setUpperPosition] = useState<number | null>(
    result.calibration ? Number(result.calibration.upper.position) : null,
  );
  const [lowerPosition, setLowerPosition] = useState<number | null>(
    result.calibration ? Number(result.calibration.lower.position) : null,
  );
  const [upperPrice, setUpperPrice] = useState(
    result.calibration?.upper.price || "",
  );
  const [lowerPrice, setLowerPrice] = useState(
    result.calibration?.lower.price || "",
  );
  const [active, setActive] = useState<"upper" | "lower">("upper");
  const [linear, setLinear] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function confirm() {
    const upper = Number(upperPrice.replaceAll(",", ""));
    const lower = Number(lowerPrice.replaceAll(",", ""));
    if (
      upperPosition === null ||
      lowerPosition === null ||
      lowerPosition - upperPosition < 0.1
    ) {
      setError("Mark two axis ticks at least 10% of the image height apart.");
      return;
    }
    if (
      !Number.isFinite(upper) ||
      !Number.isFinite(lower) ||
      lower <= 0 ||
      upper <= lower
    ) {
      setError(
        "Enter the two prices shown on the axis. The upper price must be greater than the lower price.",
      );
      return;
    }
    if (!linear) {
      setError(
        "Confirm that the chart uses a linear price scale. Log charts are unsupported.",
      );
      return;
    }
    setError(null);
    onConfirm({
      upper: {
        position: String(upperPosition),
        price: upperPrice.replaceAll(",", "").trim(),
      },
      lower: {
        position: String(lowerPosition),
        price: lowerPrice.replaceAll(",", "").trim(),
      },
    });
  }

  return (
    <section
      className="chart-calibration"
      aria-labelledby="chart-calibration-title"
    >
      <h3 id="chart-calibration-title">One quick price check.</h3>
      <p>
        Mark two price ticks on the right axis and enter their prices. This
        keeps your setup levels accurate.
      </p>
      <div
        className="chart-anchor-select"
        aria-label="Choose the price tick to mark"
      >
        <button
          type="button"
          aria-pressed={active === "upper"}
          disabled={busy}
          onClick={() => setActive("upper")}
        >
          1. Upper tick {upperPosition !== null && "✓"}
        </button>
        <button
          type="button"
          aria-pressed={active === "lower"}
          disabled={busy}
          onClick={() => setActive("lower")}
        >
          2. Lower tick {lowerPosition !== null && "✓"}
        </button>
      </div>
      <button
        type="button"
        className="chart-calibration-image"
        disabled={busy}
        aria-label={`Mark the ${active} price tick on your screenshot. Keyboard users can use the position sliders below.`}
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          const position = Math.max(
            0,
            Math.min(1, (event.clientY - box.top) / box.height),
          );
          if (event.detail === 0) return;
          if (active === "upper") {
            setUpperPosition(position);
            setActive("lower");
          } else setLowerPosition(position);
        }}
      >
        <Image
          src={result.imagePreview}
          alt="Your chart screenshot with selected price ticks"
          width={result.imageWidth}
          height={result.imageHeight}
          unoptimized
        />
        {upperPosition !== null && (
          <span
            className="chart-price-marker"
            style={{ top: `${upperPosition * 100}%` }}
          >
            <span>1</span>
          </span>
        )}
        {lowerPosition !== null && (
          <span
            className="chart-price-marker"
            style={{ top: `${lowerPosition * 100}%` }}
          >
            <span>2</span>
          </span>
        )}
      </button>
      <div className="chart-anchor-fields">
        <label>
          1. Upper tick price
          <input
            inputMode="decimal"
            autoComplete="off"
            placeholder="e.g. 68,000"
            value={upperPrice}
            disabled={busy}
            onChange={(event) => setUpperPrice(event.target.value)}
          />
        </label>
        <label>
          2. Lower tick price
          <input
            inputMode="decimal"
            autoComplete="off"
            placeholder="e.g. 64,000"
            value={lowerPrice}
            disabled={busy}
            onChange={(event) => setLowerPrice(event.target.value)}
          />
        </label>
      </div>
      <details className="chart-position-controls">
        <summary>Adjust tick positions with your keyboard</summary>
        <label>
          Upper tick position
          <input
            type="range"
            min="0"
            max="100"
            step="0.1"
            value={(upperPosition ?? 0.25) * 100}
            disabled={busy}
            onChange={(event) =>
              setUpperPosition(Number(event.target.value) / 100)
            }
          />
        </label>
        <label>
          Lower tick position
          <input
            type="range"
            min="0"
            max="100"
            step="0.1"
            value={(lowerPosition ?? 0.75) * 100}
            disabled={busy}
            onChange={(event) =>
              setLowerPosition(Number(event.target.value) / 100)
            }
          />
        </label>
      </details>
      <label className="chart-linear-check">
        <input
          type="checkbox"
          checked={linear}
          disabled={busy}
          onChange={(event) => setLinear(event.target.checked)}
        />
        This chart uses a linear price scale.
      </label>
      {error && (
        <p role="alert" className="chart-setup-error">
          {error}
        </p>
      )}
      <button
        type="button"
        className="marketing-button chart-setup-submit"
        disabled={busy}
        onClick={confirm}
      >
        {busy ? "Checking your chart…" : "Confirm prices & get setup"}
      </button>
    </section>
  );
}
