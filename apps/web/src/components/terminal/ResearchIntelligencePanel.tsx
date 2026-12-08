"use client";

import { AiResearchPanel } from "./AiResearchPanel";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";
import { useResearchIntelligence } from "./useResearchIntelligence";
import { ResearchFramePanel as Frame } from "./ResearchFramePanel";
import { ResearchEvidenceList as Evidence } from "./ResearchEvidenceList";
import {
  researchLabel as label,
  researchNumber as number,
  researchTimestamp as utc,
} from "@/lib/market-research/presentation";
import { timeframes, type Timeframe } from "@/lib/terminal/types";

export function ResearchIntelligencePanel({
  state,
}: {
  state: TerminalWorkspaceState;
}) {
  const {
    source,
    selectedSymbol,
    selectedRun,
    researchSnapshot,
    selectedDrawing,
    enabled,
    asOf,
    setAsOf,
    higher,
    setHigher,
    lower,
    setLower,
    advanced,
    setAdvanced,
    saved,
    busy,
    message,
    outcomes,
    horizon,
    setHorizon,
    evaluationAt,
    setEvaluationAt,
    showOverlays,
    setShowOverlays,
    adopt,
    generate,
    evaluate,
    exitSnapshot,
  } = useResearchIntelligence(state);
  return (
    <div className="qt-intelligence">
      <div className="qt-section-label">
        HISTORICAL MARKET INTELLIGENCE<span>Deterministic research</span>
      </div>
      <p>
        Closed-candle observations at an explicit UTC timestamp. Explanations
        remain hypotheses; no market probabilities or order recommendations are
        generated.
      </p>
      {message && (
        <p role="alert" className="qt-notice">
          {message}
        </p>
      )}
      {enabled === null && <p role="status">Loading research availability…</p>}
      {enabled === false && (
        <p>
          Historical intelligence is disabled or unavailable. Your administrator
          can enable this research feature.
        </p>
      )}
      {enabled && (
        <>
          <div className="qt-intelligence-controls">
            <label>
              Observation timestamp (UTC)
              <input
                type="datetime-local"
                step="0.001"
                value={asOf}
                onChange={(event) => setAsOf(event.target.value)}
              />
            </label>
            <label>
              Higher timeframe
              <select
                value={higher}
                onChange={(event) => setHigher(event.target.value as Timeframe)}
              >
                {timeframes.map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>
              Lower timeframe
              <select
                value={lower}
                onChange={(event) => setLower(event.target.value as Timeframe)}
              >
                {timeframes.map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={busy || !asOf || !source || !selectedSymbol}
              onClick={() => void generate(false)}
            >
              {busy ? "Working…" : "Construct historical snapshot"}
            </button>
            {selectedRun && (
              <button
                type="button"
                disabled={busy || !source}
                onClick={() => void generate(true)}
              >
                Use selected analysis timestamp
              </button>
            )}
          </div>
          <details>
            <summary>Research parameters</summary>
            <p>
              Periods, tolerances, confirmation rules, and revision are saved
              with each snapshot. Corrected input history requires a new
              revision.
            </p>
            <textarea
              aria-label="Research configuration JSON"
              rows={12}
              value={advanced}
              onChange={(event) => setAdvanced(event.target.value)}
            />
          </details>
          {saved.length > 0 && (
            <label>
              Saved historical snapshots
              <select
                value={researchSnapshot?.id || ""}
                onChange={(event) => {
                  const record = saved.find(
                    (item) => item.id === event.target.value,
                  );
                  if (record) adopt(record);
                }}
              >
                <option value="">Select saved research</option>
                {saved.map((record) => (
                  <option key={record.id} value={record.id}>
                    {utc(record.snapshot.observation_at)} ·{" "}
                    {record.snapshot.higher_timeframe}/
                    {record.snapshot.lower_timeframe}
                  </option>
                ))}
              </select>
            </label>
          )}
        </>
      )}
      {researchSnapshot && (
        <>
          <p className="qt-notice">
            <strong>
              Historical replay timestamp:{" "}
              {utc(researchSnapshot.snapshot.observation_at)}
            </strong>
            <br />
            {researchSnapshot.snapshot.symbol} ·{" "}
            {researchSnapshot.snapshot.engine_version} ·{" "}
            {researchSnapshot.snapshot.configuration_version}
          </p>
          <button type="button" onClick={exitSnapshot}>
            Exit historical research snapshot
          </button>
          <label>
            <input
              type="checkbox"
              checked={showOverlays}
              onChange={(event) => {
                setShowOverlays(event.target.checked);
                state.setResearchOverlaysEnabled(event.target.checked);
              }}
            />{" "}
            Show research pivot relationships on this chart
          </label>
          <p>
            Lines join the price pivots used by each oscillator observation.
            Exact oscillator readings and confirmation status are recorded
            below.
          </p>
          <div className="qt-intelligence-grid">
            <Frame
              frame={researchSnapshot.snapshot.higher}
              title="Higher-timeframe context"
              selected={selectedDrawing}
            />
            <Frame
              frame={researchSnapshot.snapshot.lower}
              title="Lower-timeframe observations"
              selected={selectedDrawing}
            />
          </div>
          <section>
            <h3>Competing explanations · unconfirmed</h3>
            {researchSnapshot.snapshot.hypotheses.length ? (
              researchSnapshot.snapshot.hypotheses.map((hypothesis) => (
                <article key={hypothesis.id}>
                  <strong>{label(hypothesis.classification)}</strong>
                  <ul>
                    {hypothesis.explanations.map((text) => (
                      <li key={text}>{text}</li>
                    ))}
                  </ul>
                  <small>
                    Probability unavailable.{" "}
                    {hypothesis.contradictory_evidence_ids.length} contradictory
                    evidence references.
                  </small>
                </article>
              ))
            ) : (
              <p>
                No absorption or exhaustion hypothesis meets the configured
                evidence requirements.
              </p>
            )}
          </section>
          <Evidence
            title="Supporting observations and calculations"
            items={researchSnapshot.snapshot.supporting_evidence}
          />
          <Evidence
            title="Contradictory evidence"
            items={researchSnapshot.snapshot.contradictory_evidence}
          />
          <section>
            <h3>Data quality and interpretation limits</h3>
            <ul>
              {researchSnapshot.snapshot.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </section>
          <AiResearchPanel
            key={researchSnapshot.id}
            snapshot={researchSnapshot}
          />
          <section>
            <h3>Subsequent outcomes · separate from the snapshot</h3>
            <p>
              Evaluation reads only the requested completed future horizon. It
              never changes the original research or supplies a probability.
            </p>
            <div className="qt-intelligence-controls">
              <label>
                Future candles
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={horizon}
                  onChange={(event) => setHorizon(Number(event.target.value))}
                />
              </label>
              <label>
                Evaluate as of (UTC)
                <input
                  type="datetime-local"
                  step="0.001"
                  value={evaluationAt}
                  onChange={(event) => setEvaluationAt(event.target.value)}
                />
              </label>
              <button
                type="button"
                disabled={busy || !evaluationAt || !enabled}
                onClick={() => void evaluate()}
              >
                Evaluate stored future candles
              </button>
            </div>
            {outcomes.map((outcome) => (
              <article key={outcome.id}>
                <strong>
                  {outcome.horizon_candles} candles · evaluated{" "}
                  {utc(outcome.evaluated_at)}
                  {outcome.evaluation_version &&
                    ` · ${outcome.evaluation_version}`}
                </strong>
                <p>
                  Reference close {number(outcome.result.reference_close)};
                  later close {number(outcome.result.final_close)}; observed
                  change {number(outcome.result.close_change_pct)}%.
                </p>
                {(outcome.result.excluded_pattern_ids?.length || 0) > 0 && (
                  <p>
                    {outcome.result.excluded_pattern_ids?.length} patterns were
                    already inactive at the observation timestamp and received
                    no new outcome label.
                  </p>
                )}
                <ul>
                  {outcome.result.observations.map((item) => (
                    <li key={item.pattern_id}>
                      {label(item.label)} · level {number(item.level)}
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </section>
        </>
      )}
    </div>
  );
}
