"use client";

import type { TerminalWorkspaceState } from "./useTerminalWorkspace";
import type { useHistoricalExperiments } from "./useHistoricalExperiments";
import { patternChoices } from "@/lib/historical-research/types";
import { researchLabel } from "@/lib/market-research/presentation";
import { timeframes } from "@/lib/terminal/types";

type Controller = ReturnType<typeof useHistoricalExperiments>;
export function HistoricalExperimentForm({
  state,
  controller,
}: {
  state: TerminalWorkspaceState;
  controller: Controller;
}) {
  const { form, setForm, availability, busy, submit } = controller;
  return (
    <details open={!controller.selected}>
      <summary>Historical dataset and cohort configuration</summary>
      <p>
        Select one explicit source for the chosen symbols. Both native
        timeframes must exist in that source. Advanced JSON supports per-study
        thresholds, cohort filters, session definitions, and full research
        configuration.
      </p>
      <div className="qt-intelligence-controls">
        <label>
          Experiment name
          <input
            value={form.name}
            maxLength={160}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
          />
        </label>
        {(
          [
            ["start", "Dataset start (UTC)"],
            ["end", "Dataset end, exclusive (UTC)"],
            ["cutoff", "Data cutoff (UTC)"],
            ["development", "Validation begins (UTC)"],
            ["validation", "Reserved evaluation begins (UTC)"],
          ] as const
        ).map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              type="datetime-local"
              step="1"
              value={form[key]}
              onChange={(event) =>
                setForm({ ...form, [key]: event.target.value })
              }
            />
          </label>
        ))}
        <label>
          Research symbols
          <select
            multiple
            aria-label="Research symbols"
            value={form.symbols}
            onChange={(event) =>
              setForm({
                ...form,
                symbols: Array.from(
                  event.target.selectedOptions,
                  (item) => item.value,
                ),
              })
            }
          >
            {state.symbols.map((symbol) => (
              <option key={symbol.id} value={symbol.id}>
                {symbol.symbol}
              </option>
            ))}
          </select>
        </label>
        <label>
          Dataset source
          <select
            value={form.source}
            onChange={(event) =>
              setForm({ ...form, source: event.target.value })
            }
          >
            <option value="">Select source</option>
            {state.sources.map((source) => (
              <option key={source.id} value={source.id}>
                {source.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Research higher timeframe
          <select
            value={form.higher}
            onChange={(event) =>
              setForm({ ...form, higher: event.target.value })
            }
          >
            {timeframes.map((timeframe) => (
              <option key={timeframe}>{timeframe}</option>
            ))}
          </select>
        </label>
        <label>
          Research lower timeframe
          <select
            value={form.lower}
            onChange={(event) =>
              setForm({ ...form, lower: event.target.value })
            }
          >
            {timeframes.map((timeframe) => (
              <option key={timeframe}>{timeframe}</option>
            ))}
          </select>
        </label>
        <label>
          Observation cadence (lower candles)
          <input
            type="number"
            min={1}
            max={288}
            value={form.cadence}
            onChange={(event) =>
              setForm({ ...form, cadence: Number(event.target.value) })
            }
          />
        </label>
        <label>
          Outcome horizons (minutes, comma separated)
          <input
            value={form.horizons}
            onChange={(event) =>
              setForm({ ...form, horizons: event.target.value })
            }
          />
        </label>
        <label>
          Selected observation types
          <select
            multiple
            value={form.patterns}
            onChange={(event) =>
              setForm({
                ...form,
                patterns: Array.from(
                  event.target.selectedOptions,
                  (item) => item.value,
                ),
              })
            }
          >
            {patternChoices.map((pattern) => (
              <option key={pattern} value={pattern}>
                {researchLabel(pattern)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p>
        No observation types selected means all eligible historical contexts.
        Repeated active patterns are deduplicated; non-overlapping horizons are
        the default sampling policy.
      </p>
      <details>
        <summary>Advanced versioned research parameters</summary>
        <textarea
          aria-label="Historical experiment configuration JSON"
          rows={12}
          value={form.advanced}
          onChange={(event) =>
            setForm({ ...form, advanced: event.target.value })
          }
        />
      </details>
      <p>
        Limits: {availability?.max_symbols} symbols · {availability?.max_days}{" "}
        days · {availability?.max_observations} observations. Missing history
        and future horizons are reported explicitly.
      </p>
      <button
        type="button"
        disabled={
          busy || !form.source || !form.symbols.length || !state.workspace
        }
        onClick={() => void submit()}
      >
        {busy ? "Submitting…" : "Queue historical experiment"}
      </button>
    </details>
  );
}
