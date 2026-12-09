"use client";

import { visibleHistoricalZones } from "@/lib/indicator-studio/presentation";
import type { NativeStudioState } from "./useNativeIndicatorStudio";

export function NativeIntelligenceDashboard({
  studio,
  evidenceId,
  onEvidence,
  onExplain,
  onSave,
  onClose,
}: {
  studio: NativeStudioState;
  evidenceId: string;
  onEvidence: (id: string) => void;
  onExplain: (question: string) => void;
  onSave: () => void;
  onClose: () => void;
}) {
  const data =
    studio.response && studio.configuration
      ? {
          ...studio.response,
          zones: visibleHistoricalZones(studio.response, studio.configuration),
        }
      : studio.response;
  const detailed = studio.configuration?.dashboard_mode === "detailed";
  return (
    <aside
      className="qt-native-intelligence"
      aria-label="Historical intelligence"
    >
      <header>
        <strong>Historical intelligence</strong>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close historical intelligence"
        >
          ×
        </button>
      </header>
      <div className="qt-native-actions">
        <button
          type="button"
          disabled={
            !data || studio.saving || !studio.availability?.can_save_observation
          }
          onClick={onSave}
        >
          Save historical observation
        </button>
        <button
          type="button"
          onClick={() =>
            studio.modify((current) => ({
              ...current,
              dashboard_mode: detailed ? "compact" : "detailed",
            }))
          }
        >
          {detailed ? "Compact view" : "Detailed view"}
        </button>
        <button
          type="button"
          disabled={
            !data || studio.saving || !studio.availability?.can_save_observation
          }
          onClick={() =>
            onExplain(
              "Explain the selected historical indicator readings and contradictory observations.",
            )
          }
        >
          Explain in Copilot
        </button>
      </div>
      {studio.error && <p role="alert">{studio.error}</p>}
      {!data ? (
        <p role="status">
          {studio.loading
            ? "Calculating historical evidence…"
            : "Select a historical observation with eligible candle history."}
        </p>
      ) : (
        <>
          <p>
            <strong>
              {data.dataset.symbol} · {data.dataset.timeframe}
            </strong>
            <br />
            {data.dataset.exchange} · {data.dataset.market}
            <br />
            <time>{data.dataset.observation_at}</time>
          </p>
          <section>
            <h3>Broader & local context</h3>
            {data.regimes.map((frame) => (
              <details
                key={frame.timeframe}
                open={frame.timeframe === "4h" || detailed}
              >
                <summary>
                  {frame.timeframe} ·{" "}
                  {frame.classification.replaceAll("_", " ")}
                </summary>
                <p>{frame.explanation}</p>
                <small>
                  Latest eligible close: {frame.available_at || "Unavailable"} ·{" "}
                  {frame.quality.status}
                </small>
                {detailed && (
                  <small>
                    {Object.entries(frame.parameters)
                      .map(([key, value]) => `${key}: ${value}`)
                      .join(" · ")}
                  </small>
                )}
                {detailed && (
                  <dl>
                    {frame.values.map((reading) => (
                      <div key={reading.output_id}>
                        <dt>{reading.output_id.replaceAll("_", " ")}</dt>
                        <dd>{reading.value ?? "Unavailable"}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </details>
            ))}
          </section>
          <section>
            <h3>Selected observation</h3>
            {(
              [
                "structure",
                "momentum",
                "agreement",
                "volume",
                "volatility",
                "deviation",
              ] as const
            ).map((key) => (
              <p key={key}>
                <strong>{key[0].toUpperCase() + key.slice(1)}.</strong>{" "}
                {data.intelligence[key]}
              </p>
            ))}
          </section>
          <section>
            <h3>Historical price zones</h3>
            {!data.zones.length && (
              <p>
                No visible historical zones are selected, or distinct confirmed
                tests are insufficient.
              </p>
            )}
            {data.zones.map((zone) => (
              <details key={zone.id} open={evidenceId === zone.id || undefined}>
                <summary onClick={() => onEvidence(zone.id)}>
                  {Number(zone.lower).toPrecision(6)}–
                  {Number(zone.upper).toPrecision(6)} · {zone.distinct_tests}{" "}
                  tests
                </summary>
                <p>{zone.explanation}</p>
                <dl>
                  <dt>High / low tests</dt>
                  <dd>
                    {zone.high_tests} / {zone.low_tests}
                  </dd>
                  <dt>First / most recent</dt>
                  <dd>
                    {zone.first_observation}
                    <br />
                    {zone.most_recent_observation}
                  </dd>
                  <dt>Available at cutoff</dt>
                  <dd>{zone.available_at}</dd>
                </dl>
                <button
                  type="button"
                  onClick={() =>
                    onExplain(
                      `How was historical zone ${zone.id} identified, and which confirmed pivot observations support it?`,
                    )
                  }
                >
                  Explain zone evidence
                </button>
              </details>
            ))}
          </section>
          <section>
            <h3>Missing or conflicting evidence</h3>
            {[
              ...data.intelligence.contradictions,
              ...data.intelligence.limitations,
              ...data.warnings,
            ].map((text, index) => (
              <p key={index}>{text}</p>
            ))}
          </section>
          {detailed && (
            <>
              <section>
                <h3>Indicator evidence</h3>
                {data.indicators.map((indicator) => (
                  <details
                    key={indicator.instance_id}
                    open={evidenceId === indicator.evidence_id || undefined}
                  >
                    <summary onClick={() => onEvidence(indicator.evidence_id)}>
                      {studio.definitions.find(
                        (item) => item.id === indicator.indicator_id,
                      )?.name || indicator.indicator_id}{" "}
                      · {indicator.status}
                    </summary>
                    <p>{indicator.explanation}</p>
                    <dl>
                      {indicator.readings.map((reading) => (
                        <div key={reading.output_id}>
                          <dt>{reading.output_id.replaceAll("_", " ")}</dt>
                          <dd>{reading.value ?? "Unavailable"}</dd>
                        </div>
                      ))}
                    </dl>
                    <small>
                      {data.dataset.timeframe} · {data.dataset.observation_at}
                      <br />
                      {indicator.calculation_version}
                      <br />
                      {Object.entries(indicator.parameters)
                        .map(([key, value]) => `${key}: ${value}`)
                        .join(" · ")}
                    </small>
                    {indicator.warnings.map((warning) => (
                      <p key={warning}>{warning}</p>
                    ))}
                    <button
                      type="button"
                      onClick={() =>
                        onExplain(
                          `Explain ${indicator.indicator_id} instance ${indicator.instance_id} at the selected historical observation using its numerical readings.`,
                        )
                      }
                    >
                      Explain reading
                    </button>
                  </details>
                ))}
              </section>
              <section>
                <h3>Confirmed structure & comparisons</h3>
                {data.swings.map((swing) => (
                  <p key={swing.id}>
                    {swing.kind} · {swing.relation} at {swing.price}
                    <br />
                    <small>
                      Event {swing.occurred_at}
                      <br />
                      Available {swing.available_at}
                    </small>
                  </p>
                ))}
                {data.patterns.map((pattern) => (
                  <p key={pattern.id}>
                    {pattern.kind} · {pattern.status}
                    <br />
                    <small>
                      First observable {pattern.first_observable_at}; confirmed{" "}
                      {pattern.confirmed_at || "not confirmed"}; invalidated{" "}
                      {pattern.invalidated_at || "not invalidated"}; expiry{" "}
                      {pattern.expires_at}
                    </small>
                  </p>
                ))}
              </section>
              <section>
                <h3>Calculation & data quality</h3>
                <p>
                  {data.quality.status} · {data.dataset.candle_count} input
                  candles · {data.quality.missing_candles} missing
                </p>
                <p>
                  Dataset revision {data.dataset.fingerprint.slice(0, 16)}
                  <br />
                  {data.version}
                </p>
                <p>
                  Reused dependencies: {data.numerical_cache_hits}; calculated
                  dependencies: {data.dependency_calculations}
                </p>
              </section>
            </>
          )}
        </>
      )}
    </aside>
  );
}
