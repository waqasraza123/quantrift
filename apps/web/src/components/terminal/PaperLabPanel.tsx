"use client";

import { useEffect, useState } from "react";
import { apiGet } from "@/lib/api/client";
import { activeRun, paperBase } from "@/lib/paper-lab/types";
import { researchTimestamp } from "@/lib/market-research/presentation";
import { PaperLabNativeChart } from "./PaperLabNativeChart";
import { PaperLabCurve } from "./PaperLabCharts";
import { PaperDecisionForm, PaperLabSetup } from "./PaperLabForms";
import { usePaperLab, type PaperLabState } from "./usePaperLab";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

function PaperReview({ lab }: { lab: PaperLabState }) {
  const [decisionId, setDecisionId] = useState(""),
    [reflection, setReflection] = useState(""),
    [hypothesis, setHypothesis] = useState("inconclusive"),
    [observation, setObservation] = useState("not_evaluated"),
    [lessons, setLessons] = useState(""),
    [outcomeId, setOutcomeId] = useState(""),
    [laterSnapshotId, setLaterSnapshotId] = useState("");
  useEffect(() => {
    setDecisionId("");
    setReflection("");
    setLessons("");
    setOutcomeId("");
    setLaterSnapshotId("");
  }, [lab.run?.id]);
  const decision = lab.decisions.find((item) => item.id === decisionId);
  return (
    <section aria-label="Retrospective decision review">
      <h3>Separate retrospective reflection</h3>
      <p>
        These labels are your research assessment. A virtual gain does not
        establish sound reasoning; a virtual loss does not falsify an original
        fact.
      </p>
      <label>
        Processed hypothetical decision
        <select
          value={decisionId}
          onChange={(event) => setDecisionId(event.target.value)}
        >
          <option value="">Choose original decision</option>
          {lab.decisions
            .filter((item) => ["applied", "rejected"].includes(item.status))
            .map((item) => (
              <option key={item.id} value={item.id}>
                {item.decisionAt} · {item.side} · {item.id}
              </option>
            ))}
        </select>
      </label>
      {decision && (
        <article>
          <h4>Original immutable reasoning</h4>
          <p>{decision.reasoning}</p>
          <p>
            Original snapshot: {decision.snapshotId || "unavailable"} ·
            assessment: {decision.assessmentId || "unavailable"} · experiment:{" "}
            {decision.experimentId || "unavailable"}
          </p>
          <p>
            Original contradictory evidence:{" "}
            {JSON.stringify(decision.evidence.contradictory)}
          </p>
          <p>Journal entry: {decision.journalEntryId}</p>
        </article>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void lab.review(decisionId, {
            reflection,
            hypothesisStatus: hypothesis,
            observationStatus: observation,
            lessons: lessons
              .split("\n")
              .map((text) => text.trim())
              .filter(Boolean),
            outcomeId: outcomeId || null,
            laterSnapshotId: laterSnapshotId || null,
          });
        }}
      >
        <label>
          Your assessment of the original observation
          <select
            value={observation}
            onChange={(event) => setObservation(event.target.value)}
          >
            {["not_evaluated", "supported", "disputed"].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          Your hypothesis reflection
          <select
            value={hypothesis}
            onChange={(event) => setHypothesis(event.target.value)}
          >
            {["inconclusive", "consistent", "inconsistent"].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          Retrospective notes
          <textarea
            value={reflection}
            onChange={(event) => setReflection(event.target.value)}
            maxLength={4000}
            required
          />
        </label>
        <label>
          Lessons (one per line)
          <textarea
            value={lessons}
            onChange={(event) => setLessons(event.target.value)}
          />
        </label>
        <label>
          Separate recorded research outcome ID
          <input
            value={outcomeId}
            onChange={(event) => setOutcomeId(event.target.value)}
          />
        </label>
        <label>
          Later research snapshot ID
          <input
            value={laterSnapshotId}
            onChange={(event) => setLaterSnapshotId(event.target.value)}
          />
        </label>
        <button disabled={!decisionId || lab.busy || !lab.canWrite}>
          Save separate journal reflection
        </button>
      </form>
      {lab.reviews.map((review) => (
        <details key={review.id}>
          <summary>
            Saved retrospective review · {researchTimestamp(review.availableAt)}
          </summary>
          <pre>{JSON.stringify(review.result, null, 2)}</pre>
          <p>Existing journal review: {review.journalReviewId}</p>
        </details>
      ))}
    </section>
  );
}

export function PaperLabPanel({ state }: { state: TerminalWorkspaceState }) {
  const lab = usePaperLab(state),
    run = lab.run?.id === state.paperLabRunId ? lab.run : null;
  const [steps, setSteps] = useState("1"),
    [baselineId, setBaselineId] = useState(""),
    [comparison, setComparison] = useState<Record<string, unknown> | null>(
      null,
    ),
    [evidence, setEvidence] = useState<unknown>(null),
    [exportSection, setExportSection] = useState("decisions");
  useEffect(() => {
    setComparison(null);
    setEvidence(null);
  }, [run?.id, state.workspace?.id]);
  const [exportOffset, setExportOffset] = useState("0");
  const [snapshotToInspect, setSnapshotToInspect] = useState<string | null>(
    null,
  );
  useEffect(() => {
    if (!snapshotToInspect || !run || !state.workspace) return;
    const controller = new AbortController();
    void apiGet<unknown>(
      `${paperBase}/runs/${run.id}/snapshot/${snapshotToInspect}`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: state.workspace.id },
      },
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) setEvidence(result.data);
      else lab.setError(result.error.message);
    });
    return () => controller.abort();
  }, [snapshotToInspect, run?.id, run?.replayAt, state.workspace?.id]);
  const [comparisonRequest, setComparisonRequest] = useState(0);
  useEffect(() => {
    setComparison(null);
    if (
      !comparisonRequest ||
      !run ||
      run.status !== "completed" ||
      !state.workspace
    )
      return;
    const controller = new AbortController();
    void apiGet<Record<string, unknown>>(
      `${paperBase}/runs/${run.id}/comparison`,
      {
        normalize: false,
        signal: controller.signal,
        query: {
          workspace_id: state.workspace.id,
          baseline_id: baselineId || undefined,
        },
      },
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) setComparison(result.data);
      else lab.setError(result.error.message);
    });
    return () => controller.abort();
  }, [comparisonRequest, run?.id, baselineId, state.workspace?.id]);
  return (
    <section
      className="qt-paper-lab qt-intelligence"
      aria-label="Historical Paper Lab"
    >
      <header>
        <h2>Paper Lab · historical educational simulation</h2>
        <p>
          All funds, holdings, transactions and performance here are virtual. No
          exchange account, deposits, withdrawals, leverage or real execution
          exists.
        </p>
        <button onClick={() => state.setBottomTab("Intelligence")}>
          Exit historical Paper Lab
        </button>
      </header>
      {lab.error && <p role="alert">{lab.error}</p>}
      {!lab.enabled && (
        <p className="qt-notice">
          Paper Lab is disabled. Existing authorized simulation records remain
          readable; new accounting actions are unavailable.
        </p>
      )}
      <label>
        Owned virtual portfolio
        <select
          value={lab.portfolioId}
          onChange={(event) => {
            lab.setPortfolioId(event.target.value);
            lab.selectRun(null);
          }}
        >
          <option value="">Select virtual portfolio</option>
          {lab.portfolios.map((row) => (
            <option key={row.id} value={row.id}>
              {row.name} · virtual {row.startingBalance} {row.currency}
              {row.archived ? " · archived" : ""}
            </option>
          ))}
        </select>
      </label>
      <label>
        Saved historical simulation
        <select
          value={run?.id || state.paperLabRunId || ""}
          onChange={(event) => lab.selectRun(event.target.value || null)}
        >
          <option value="">Select simulation version</option>
          {lab.runs.map((row) => (
            <option key={row.id} value={row.id}>
              {row.configuration.startAt} → {row.configuration.endAt} ·{" "}
              {row.status}
            </option>
          ))}
        </select>
      </label>
      <button
        disabled={
          !lab.portfolioId || activeRun(run) || lab.busy || !lab.canWrite
        }
        onClick={() => void lab.archive()}
      >
        Archive virtual portfolio
      </button>
      <PaperLabSetup lab={lab} state={state} />
      {run && (
        <>
          <section aria-label="Virtual portfolio overview">
            <h3>Stored virtual portfolio accounting</h3>
            <dl>
              {[
                ["Starting virtual equity", run.configuration.startingBalance],
                ["Virtual cash", run.account.cash],
                [
                  "Historical holdings value",
                  run.valuation?.holdingsValue ?? "Incomplete",
                ],
                [
                  "Total simulated equity",
                  run.valuation?.equity ?? "Incomplete",
                ],
                [
                  "Net hypothetical return (%)",
                  run.performance?.netReturnPercent ?? "Not finalized",
                ],
                ["Recorded simulated transaction costs", run.account.costs],
                [
                  "Maximum historical drawdown (%)",
                  run.performance?.maximumDrawdownPercent ?? "Not finalized",
                ],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>
                    {value} {label.includes("(%)") ? "" : "virtual units"}
                  </dd>
                </div>
              ))}
            </dl>
            <p>
              Historical replay clock:{" "}
              <time>{researchTimestamp(run.replayAt)}</time> · status{" "}
              <strong>{run.status}</strong>
            </p>
            <p role="status">
              Dataset preparation: {run.preparedCount}/{run.observationCount}{" "}
              native boundaries. Target: {run.targetAt || "paused"}
            </p>
            {run.errorMessage && (
              <p role="alert">
                {run.errorCode}: {run.errorMessage}
              </p>
            )}
          </section>
          <section aria-label="Historical replay controls">
            <label>
              Native steps to advance
              <input
                type="number"
                min={1}
                max={10000}
                value={steps}
                onChange={(event) => setSteps(event.target.value)}
              />
            </label>
            {activeRun(run) ? (
              <>
                <button
                  disabled={lab.busy || !lab.canWrite}
                  onClick={() => void lab.command("pause", 1)}
                >
                  Pause replay
                </button>
                <button
                  disabled={lab.busy || !lab.canWrite}
                  onClick={() => void lab.command("cancel", 1)}
                >
                  Cancel simulation
                </button>
              </>
            ) : (
              !["completed", "cancelled", "failed"].includes(run.status) && (
                <>
                  <button
                    disabled={
                      !lab.enabled ||
                      lab.busy ||
                      !lab.canWrite ||
                      run.preparedCount !== run.observationCount
                    }
                    onClick={() => void lab.command("advance", Number(steps))}
                  >
                    Advance historical replay
                  </button>
                  <button
                    disabled={!lab.enabled || lab.busy || !lab.canWrite}
                    onClick={() => void lab.command("prepare", 1)}
                  >
                    Resume dataset preparation
                  </button>
                  <button
                    disabled={lab.busy || !lab.canWrite}
                    onClick={() => void lab.command("cancel", 1)}
                  >
                    Cancel simulation
                  </button>
                </>
              )
            )}
            <button
              disabled={
                activeRun(run) || lab.busy || !lab.enabled || !lab.canWrite
              }
              onClick={() =>
                void lab.createRun({
                  startAt: run.configuration.startAt,
                  endAt: run.configuration.endAt,
                  timeframe: run.configuration.timeframe,
                  series: run.configuration.series,
                  costs: run.configuration.costs,
                  previousRunId: run.id,
                })
              }
            >
              Reset as a new independent simulation version
            </button>
          </section>
          <p>
            Recorded price convention: next finalized close, then configured
            adverse price adjustment. The virtual transaction is booked only
            when that following candle is closed. Its price is not known at the
            decision clock.
          </p>
          <label>
            Historical research symbol
            <select
              value={lab.symbolId}
              onChange={(event) => {
                lab.setSymbolId(event.target.value);
                setSnapshotToInspect(null);
                setEvidence(null);
              }}
            >
              {run.series.map((item) => (
                <option key={item.symbolId} value={item.symbolId}>
                  {item.symbol}
                </option>
              ))}
            </select>
          </label>
          <PaperLabNativeChart
            context={lab.historical}
            run={run}
            symbolId={lab.symbolId}
            workspaceId={state.workspace?.id || ""}
            ownerScope={state.scope}
            theme={state.preferences.theme}
            onTheme={(theme) => state.update({ theme })}
            sampleData={
              state.sources.find(
                (source) =>
                  source.id ===
                  run.configuration.series.find(
                    (series) => series.symbolId === lab.symbolId,
                  )?.sourceId,
              )?.provider === "quantrift_sample"
            }
          />
          {lab.historical?.snapshotIds.map((id) => (
            <button key={id} onClick={() => setSnapshotToInspect(id)}>
              Inspect stored original research · {id}
            </button>
          ))}
          {evidence !== null && (
            <details open>
              <summary>Authorized original historical research</summary>
              <pre>{JSON.stringify(evidence, null, 2)}</pre>
            </details>
          )}
          <PaperDecisionForm lab={lab} />
          <section aria-label="Virtual holdings">
            <h3>Virtual holdings and weighted-average acquisition cost</h3>
            <table>
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Virtual quantity</th>
                  <th>Remaining acquisition cost including costs</th>
                  <th>Realized hypothetical result</th>
                  <th>Eligible valuation</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(run.account.positions).map(([id, position]) => (
                  <tr key={id}>
                    <td>
                      {run.series.find((item) => item.symbolId === id)
                        ?.symbol || id}
                    </td>
                    <td>{position.quantity}</td>
                    <td>{position.basis}</td>
                    <td>{position.realized}</td>
                    <td>
                      {run.valuation?.holdings[id]?.marketValue ||
                        "No open holding / unavailable"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section aria-label="Hypothetical decision history">
            <h3>Immutable original decisions</h3>
            {lab.decisions.map((item) => (
              <article key={item.id}>
                <p>
                  {researchTimestamp(item.decisionAt)} · {item.side} ·{" "}
                  {item.quantity} virtual units · {item.status} {item.errorCode}
                </p>
                <p>{item.reasoning}</p>
                <p>
                  Eligible accounting boundary:{" "}
                  {researchTimestamp(item.eligibleAt)} · original journal{" "}
                  {item.journalEntryId}
                </p>
                {item.snapshotId && (
                  <button onClick={() => setSnapshotToInspect(item.snapshotId)}>
                    Inspect original snapshot
                  </button>
                )}
                <details>
                  <summary>
                    Research references and contradictory evidence
                  </summary>
                  <pre>{JSON.stringify(item, null, 2)}</pre>
                </details>
              </article>
            ))}
          </section>
          <section aria-label="Simulated transactions">
            <h3>Recorded simulated transactions</h3>
            <table>
              <thead>
                <tr>
                  <th>Historical accounting timestamp</th>
                  <th>Virtual quantity</th>
                  <th>Simulated price</th>
                  <th>Gross value</th>
                  <th>Fee / fixed cost</th>
                  <th>Adverse adjustment cost</th>
                  <th>Net cash change</th>
                  <th>Realized hypothetical result</th>
                </tr>
              </thead>
              <tbody>
                {lab.transactions.map((item) => (
                  <tr key={item.id}>
                    <td>{researchTimestamp(item.accountingAt)}</td>
                    <td>{item.quantity}</td>
                    <td>{item.simulatedPrice}</td>
                    <td>{item.grossValue}</td>
                    <td>
                      {item.fee} / {item.fixedCost}
                    </td>
                    <td>{item.priceAdjustment}</td>
                    <td>{item.cashDelta}</td>
                    <td>{item.realized ?? "Not a realized disposal"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <details>
            <summary>Auditable virtual accounting ledger</summary>
            <table>
              <thead>
                <tr>
                  <th>Sequence</th>
                  <th>Event</th>
                  <th>Virtual cash change</th>
                  <th>Virtual quantity change</th>
                  <th>Virtual cash balance</th>
                </tr>
              </thead>
              <tbody>
                {lab.ledger.map((item) => (
                  <tr key={item.id}>
                    <td>{item.ordinal}</td>
                    <td>{item.kind}</td>
                    <td>{item.cashDelta}</td>
                    <td>{item.quantityDelta}</td>
                    <td>{item.balance}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
          <p>
            History views show up to the first hundred rows; bounded paginated
            APIs and section exports preserve the complete history.
          </p>
          {run.performance && (
            <section aria-label="Completed simulation performance">
              <h3>
                Completed historical simulation · deterministic measurements
              </h3>
              <PaperLabCurve points={run.performance.curve} />
              <PaperLabCurve points={run.performance.curve} drawdown />
              <p>
                Positive realized disposals: {run.performance.positiveDisposals}{" "}
                · negative: {run.performance.negativeDisposals} · neutral:{" "}
                {run.performance.neutralDisposals} · incomplete valuation
                attempts: {run.performance.incompleteValuations}
              </p>
              <p>
                Simulated fee and fixed costs:{" "}
                {run.performance.feesAndFixedCosts}; adverse price adjustment
                costs: {run.performance.priceAdjustmentCosts}. Recorded prices
                already include the adjustment; it is not deducted twice.
              </p>
              <p>{run.performance.grossDefinition}</p>
              <p>{run.performance.outcomeCountDefinition}</p>
              <label>
                Compatible completed baseline simulation ID (blank = unchanged
                virtual cash)
                <input
                  value={baselineId}
                  onChange={(event) => setBaselineId(event.target.value)}
                />
              </label>
              <button onClick={() => setComparisonRequest((old) => old + 1)}>
                Compare historical baseline
              </button>
              {comparison && <pre>{JSON.stringify(comparison, null, 2)}</pre>}
              <PaperReview lab={lab} />
              <button
                disabled={lab.busy || !lab.canWrite}
                onClick={() => void lab.reflect()}
              >
                Explicitly open completed simulation reflection in Copilot
              </button>
              <label>
                Completed export section
                <select
                  value={exportSection}
                  onChange={(event) => setExportSection(event.target.value)}
                >
                  {[
                    "decisions",
                    "transactions",
                    "ledger",
                    "valuations",
                    "reviews",
                  ].map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
              <label>
                Export section offset
                <input
                  type="number"
                  min={0}
                  max={100000}
                  step={100}
                  value={exportOffset}
                  onChange={(event) => setExportOffset(event.target.value)}
                />
              </label>
              <button
                onClick={() =>
                  void lab.exportSection(exportSection, Number(exportOffset))
                }
              >
                Export simulation section page
              </button>
            </section>
          )}
          <details>
            <summary>
              Immutable simulation assumptions and dataset identity
            </summary>
            <pre>{JSON.stringify(run.configuration, null, 2)}</pre>
            <p>{run.datasetIdentity}</p>
          </details>
          <ul>
            {run.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
