"use client";

import type { ResearchFrame } from "@/lib/market-research/types";
import {
  researchLabel as label,
  researchNumber as number,
  researchTimestamp as utc,
} from "@/lib/market-research/presentation";

export function ResearchFramePanel({
  frame,
  title,
  selected,
}: {
  frame: ResearchFrame;
  title: string;
  selected: string;
}) {
  return (
    <section>
      <h3>
        {title} · {frame.timeframe}
      </h3>
      <p>
        <strong>{frame.quality.status}</strong> ·{" "}
        {frame.quality.available_candles}/{frame.quality.expected_candles}{" "}
        candles · {frame.quality.missing_candles} missing
      </p>
      <p>Latest closed candle opens {utc(frame.quality.last_closed_candle)}.</p>
      <details>
        <summary>Finalized window quality and freshness</summary>
        <p>
          Expected latest candle opens{" "}
          {utc(frame.quality.expected_last_closed_candle)}.
        </p>
        <p>
          {frame.quality.duplicate_candles} duplicate intervals ·{" "}
          {frame.quality.conflict_ids.length} finalized conflicts ·{" "}
          {frame.quality.invalid_candle_ids.length} invalid candles
        </p>
        {frame.quality.missing_timestamps.length > 0 && (
          <p>
            Missing interval opens:{" "}
            {frame.quality.missing_timestamps.map(utc).join(", ")}
          </p>
        )}
        {(frame.quality.conflict_ids.length > 0 ||
          frame.quality.invalid_candle_ids.length > 0) && (
          <pre>
            {JSON.stringify(
              {
                conflicts: frame.quality.conflict_ids,
                invalidCandles: frame.quality.invalid_candle_ids,
              },
              null,
              2,
            )}
          </pre>
        )}
      </details>
      <dl>
        <dt>Structure / trend / volatility</dt>
        <dd>
          {label(frame.structure.label)} / {label(frame.trend)} /{" "}
          {label(frame.volatility)}
        </dd>
        <dt>Range boundaries</dt>
        <dd>
          {number(frame.structure.range_low)} —{" "}
          {number(frame.structure.range_high)}
        </dd>
        <dt>RSI ({frame.rsi.period ?? "unavailable"})</dt>
        <dd>
          {number(frame.rsi.values.value)} ·{" "}
          {frame.rsi.conditions.map(label).join(", ")}
        </dd>
        <dt>MACD line / signal / histogram</dt>
        <dd>
          {number(frame.macd.values.line)} / {number(frame.macd.values.signal)}{" "}
          / {number(frame.macd.values.histogram)} ·{" "}
          {frame.macd.conditions.map(label).join(", ")}
        </dd>
        <dt>PPO line / signal / histogram (percentage points)</dt>
        <dd>
          {number(frame.ppo.values.line)} / {number(frame.ppo.values.signal)} /{" "}
          {number(frame.ppo.values.histogram)}
        </dd>
        <dt>Relative volume / volume Z-score</dt>
        <dd>
          {number(frame.volume.relative_volume)} /{" "}
          {number(frame.volume.z_score)} · {label(frame.volume.condition)}
        </dd>
        <dt>Taker-buy base volume · aggressive trade-side proxy</dt>
        <dd>
          {frame.volume.trade_side_proxy_available
            ? number(frame.volume.taker_buy_volume)
            : "Unavailable in this source"}
        </dd>
        <dt>Price Z-scores</dt>
        <dd>
          {Object.entries(frame.deviations.price_z_scores)
            .map(([period, value]) => `${period}: ${number(value)}`)
            .join(" · ") || "Unavailable"}
        </dd>
        <dt>EMA deviation (%)</dt>
        <dd>
          {Object.entries(frame.deviations.moving_average_deviation_pct)
            .map(([period, value]) => `${period}: ${number(value)}`)
            .join(" · ") || "Unavailable"}
        </dd>
        <dt>Distance from rolling mean (ATR units)</dt>
        <dd>
          {number(frame.deviations.atr_normalized_deviation)} ·{" "}
          {label(frame.deviations.deviation_condition)}
        </dd>
        <dt>Bollinger lower / mean / upper</dt>
        <dd>
          {number(frame.deviations.bollinger_lower)} /{" "}
          {number(frame.deviations.bollinger_middle)} /{" "}
          {number(frame.deviations.bollinger_upper)}
        </dd>
        <dt>Bollinger bandwidth / percent B (fractions)</dt>
        <dd>
          {number(frame.deviations.bollinger_bandwidth)} /{" "}
          {number(frame.deviations.bollinger_percent_b)}
        </dd>
      </dl>
      <details>
        <summary>
          Confirmed, provisional, and invalidated swing points (
          {frame.structure.swings.length})
        </summary>
        {frame.structure.swings.map((swing) => (
          <p key={swing.id}>
            {label(swing.relation)} · {number(swing.price)} · occurred{" "}
            {utc(swing.occurred_at)} · {swing.status} · confirmed{" "}
            {utc(swing.confirmed_at)}
          </p>
        ))}
      </details>
      <h4>Pattern observations</h4>
      {frame.patterns.length ? (
        frame.patterns.map((pattern) => (
          <article
            id={`research-${pattern.id}`}
            key={pattern.id}
            className={selected === `research:${pattern.id}` ? "qt-notice" : ""}
          >
            <strong>
              {label(pattern.kind)}{" "}
              {pattern.oscillator && `· ${label(pattern.oscillator)}`}
            </strong>
            <p>
              {pattern.status} · first observable{" "}
              {utc(pattern.first_observable_at)} · confirmed{" "}
              {utc(pattern.confirmed_at)} · expires {utc(pattern.expires_at)}
            </p>
            <details>
              <summary>Measurements and evidence references</summary>
              <pre>
                {JSON.stringify(
                  {
                    measurements: pattern.measurements,
                    pivots: pattern.pivots,
                    evidence: pattern.evidence_ids,
                  },
                  null,
                  2,
                )}
              </pre>
            </details>
          </article>
        ))
      ) : (
        <p>
          {frame.quality.status === "READY"
            ? "No pattern meets the available evidence and configured tolerances."
            : "Patterns were withheld because the required finalized history is incomplete or conflicted."}
        </p>
      )}
    </section>
  );
}
