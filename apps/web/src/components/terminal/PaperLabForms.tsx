"use client";

import { useEffect, useState } from "react";
import { researchUtcTimestamp } from "@/lib/market-research/presentation";
import { timeframes } from "@/lib/terminal/types";
import type { PaperLabState } from "./usePaperLab";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function PaperLabSetup({
  lab,
  state,
}: {
  lab: PaperLabState;
  state: TerminalWorkspaceState;
}) {
  const [name, setName] = useState(""),
    [balance, setBalance] = useState("");
  const [start, setStart] = useState(""),
    [end, setEnd] = useState(""),
    [timeframe, setTimeframe] = useState("5m");
  const [fee, setFee] = useState("0.1"),
    [fixed, setFixed] = useState("0"),
    [adjustment, setAdjustment] = useState("5");
  const [symbolId, setSymbolId] = useState(state.selectedSymbol?.id || ""),
    [sourceId, setSourceId] = useState(state.source?.id || "");
  const [series, setSeries] = useState<
    { symbolId: string; sourceId: string }[]
  >([]);
  useEffect(() => {
    const observation = state.scannerObservation?.observation;
    if (!observation) return;
    setSymbolId(observation.symbol_id);
    setSourceId(observation.source_id);
    setTimeframe(
      state.scannerObservation?.configuration.comparison_timeframes.includes(
        "5m",
      )
        ? "5m"
        : observation.timeframe,
    );
    setEnd(new Date(observation.observation_at).toISOString().slice(0, -1));
    setStart(
      new Date(Date.parse(observation.observation_at) - 24 * 60 * 60 * 1000)
        .toISOString()
        .slice(0, -1),
    );
    setSeries([
      { symbolId: observation.symbol_id, sourceId: observation.source_id },
    ]);
  }, [state.scannerObservation]);
  const submit = () => {
    try {
      void lab.createRun({
        startAt: researchUtcTimestamp(start),
        endAt: researchUtcTimestamp(end),
        timeframe,
        series,
        costs: { feePercent: fee, fixedCost: fixed, adjustmentBps: adjustment },
      });
    } catch (error) {
      lab.setError(
        error instanceof Error
          ? error.message
          : "Historical boundaries are invalid.",
      );
    }
  };
  return (
    <details>
      <summary>
        Create virtual portfolio or independent simulation version
      </summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void lab.createPortfolio(name, balance);
        }}
      >
        <label>
          Virtual portfolio name
          <input
            value={name}
            maxLength={120}
            onChange={(event) => setName(event.target.value)}
            required
          />
        </label>
        <label>
          Starting virtual USDT units
          <input
            inputMode="decimal"
            value={balance}
            onChange={(event) => setBalance(event.target.value)}
            required
          />
        </label>
        <button disabled={!lab.enabled || !lab.canWrite || lab.busy}>
          Create virtual portfolio
        </button>
      </form>
      <fieldset
        disabled={!lab.enabled || !lab.canWrite || lab.busy || !lab.portfolioId}
      >
        <legend>Historical simulation configuration</legend>
        <label>
          Historical start (UTC)
          <input
            type="datetime-local"
            step="0.001"
            value={start}
            onChange={(event) => setStart(event.target.value)}
          />
        </label>
        <label>
          Historical end (UTC)
          <input
            type="datetime-local"
            step="0.001"
            value={end}
            onChange={(event) => setEnd(event.target.value)}
          />
        </label>
        <label>
          Valuation timeframe
          <select
            value={timeframe}
            onChange={(event) => setTimeframe(event.target.value)}
          >
            {timeframes.map((frame) => (
              <option key={frame}>{frame}</option>
            ))}
          </select>
        </label>
        <label>
          Stored Spot symbol
          <select
            value={symbolId}
            onChange={(event) => setSymbolId(event.target.value)}
          >
            <option value="">Select stored symbol</option>
            {state.symbols
              .filter((symbol) => symbol.market_type === "crypto")
              .map((symbol) => (
                <option key={symbol.id} value={symbol.id}>
                  {symbol.symbol}
                </option>
              ))}
          </select>
        </label>
        <label>
          Workspace data source
          <select
            value={sourceId}
            onChange={(event) => setSourceId(event.target.value)}
          >
            <option value="">Select explicit source</option>
            {state.sources.map((source) => (
              <option key={source.id} value={source.id}>
                {source.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={!sourceId || !symbolId}
          onClick={() =>
            setSeries((old) => [
              ...old.filter((item) => item.symbolId !== symbolId),
              { symbolId, sourceId },
            ])
          }
        >
          Add historical market
        </button>
        <ul>
          {series.map((item) => (
            <li key={item.symbolId}>
              {state.symbols.find((symbol) => symbol.id === item.symbolId)
                ?.symbol || item.symbolId}{" "}
              · {item.sourceId}
              <button
                onClick={() =>
                  setSeries((old) =>
                    old.filter((row) => row.symbolId !== item.symbolId),
                  )
                }
              >
                Remove market
              </button>
            </li>
          ))}
        </ul>
        <p>
          Hypothetical cost assumptions below are configurable simulation
          inputs, not actual exchange fees.
        </p>
        <label>
          Simulated percentage fee
          <input
            inputMode="decimal"
            value={fee}
            onChange={(event) => setFee(event.target.value)}
          />
        </label>
        <label>
          Fixed virtual cost per transaction
          <input
            inputMode="decimal"
            value={fixed}
            onChange={(event) => setFixed(event.target.value)}
          />
        </label>
        <label>
          Adverse price adjustment (basis points)
          <input
            inputMode="decimal"
            value={adjustment}
            onChange={(event) => setAdjustment(event.target.value)}
          />
        </label>
        <button disabled={!start || !end || !series.length} onClick={submit}>
          Prepare historical simulation
        </button>
      </fieldset>
    </details>
  );
}

export function PaperDecisionForm({ lab }: { lab: PaperLabState }) {
  const [side, setSide] = useState("acquire"),
    [quantity, setQuantity] = useState(""),
    [notes, setNotes] = useState("");
  const [snapshotId, setSnapshotId] = useState(""),
    [assessmentId, setAssessmentId] = useState(""),
    [experimentId, setExperimentId] = useState(""),
    [paperPlanId, setPaperPlanId] = useState(""),
    [journalId, setJournalId] = useState(""),
    [correction, setCorrection] = useState("");
  const [support, setSupport] = useState(""),
    [contrary, setContrary] = useState("");
  useEffect(() => {
    setQuantity("");
    setNotes("");
    setSnapshotId("");
    setAssessmentId("");
    setExperimentId("");
    setSupport("");
    setContrary("");
    setPaperPlanId("");
    setJournalId("");
    setCorrection("");
  }, [lab.run?.id, lab.run?.replayAt, lab.symbolId]);
  return (
    <form
      aria-label="Manual hypothetical decision"
      onSubmit={async (event) => {
        event.preventDefault();
        const saved = await lab.decide({
          symbolId: lab.symbolId,
          side,
          quantity,
          reasoning: notes,
          snapshotId: snapshotId || null,
          assessmentId: assessmentId || null,
          experimentId: experimentId || null,
          paperPlanId: paperPlanId || null,
          journalEntryId: journalId || null,
          correctionOf: correction || null,
          supportingEvidence: support
            .split("\n")
            .map((text) => text.trim())
            .filter(Boolean),
          contradictoryEvidence: contrary
            .split("\n")
            .map((text) => text.trim())
            .filter(Boolean),
        });
        if (saved) {
          setQuantity("");
          setNotes("");
        }
      }}
    >
      <fieldset
        disabled={
          lab.run?.status !== "paused" ||
          lab.busy ||
          !lab.enabled ||
          !lab.canWrite
        }
      >
        <legend>
          Manually defined hypothetical decision · virtual funds only
        </legend>
        <p>
          You choose the action and quantity. AI cannot populate or submit this
          form. The next eligible finalized close is unknown at this clock.
        </p>
        <label>
          Virtual action
          <select
            value={side}
            onChange={(event) => setSide(event.target.value)}
          >
            <option value="acquire">Acquire virtual units</option>
            <option value="dispose">Dispose of held virtual units</option>
          </select>
        </label>
        <label>
          Virtual asset quantity
          <input
            inputMode="decimal"
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
            required
          />
        </label>
        <label>
          Original reasoning and uncertainty
          <textarea
            maxLength={4000}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            required
          />
        </label>
        <details>
          <summary>Original research and audit references</summary>
          <label>
            Available historical snapshot
            <select
              value={snapshotId}
              onChange={(event) => setSnapshotId(event.target.value)}
            >
              <option value="">No selected snapshot</option>
              {lab.historical?.snapshotIds.map((id) => (
                <option key={id}>{id}</option>
              ))}
            </select>
          </label>
          {(
            [
              ["Existing assessment ID", assessmentId, setAssessmentId],
              [
                "Completed historical experiment ID",
                experimentId,
                setExperimentId,
              ],
              ["Observational paper-plan ID", paperPlanId, setPaperPlanId],
              ["Existing journal reference ID", journalId, setJournalId],
              [
                "Applied decision being explicitly offset",
                correction,
                setCorrection,
              ],
            ] as const
          ).map(([label, value, change]) => (
            <label key={String(label)}>
              {String(label)}
              <input
                value={String(value)}
                onChange={(event) => change(event.target.value)}
              />
            </label>
          ))}
          <label>
            Supporting evidence identifiers (one per line)
            <textarea
              value={support}
              onChange={(event) => setSupport(event.target.value)}
            />
          </label>
          <label>
            Contradictory evidence identifiers (one per line)
            <textarea
              value={contrary}
              onChange={(event) => setContrary(event.target.value)}
            />
          </label>
        </details>
        <button type="submit" disabled={!quantity || !notes.trim()}>
          Record hypothetical decision
        </button>
      </fieldset>
    </form>
  );
}
