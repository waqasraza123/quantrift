import type {
  FuturesCandidate,
  FuturesExclusion,
  FuturesScanResult,
} from "@/lib/futures-scanner/types";
import styles from "./FuturesScanner.module.css";

export function FuturesScanResults({
  result,
  expired,
  exportUrl,
}: {
  result: FuturesScanResult;
  expired: boolean;
  exportUrl: string | null;
}) {
  return (
    <div aria-label="Futures scan results">
      <p>
        <strong>
          {expired
            ? "Expired snapshot — scan again for current candidates."
            : "Futures research snapshot"}
        </strong>
      </p>
      <p className={styles.muted}>
        Candle cutoff: {date(result.candle_cutoff_at)} · Completed:{" "}
        {date(result.completed_at)} · Expires: {date(result.expires_at)}
      </p>
      <p>
        {result.selected_symbols.length} contracts selected from{" "}
        {result.liquid_contract_count} passing filters;{" "}
        {result.eligible_contract_count} eligible USDT perpetuals. Ranked only
        within this selected universe.
      </p>
      <p className={styles.muted}>
        Policy {result.policy.version}. Heuristic score out of 100. Up to{" "}
        {result.request.limit_per_side} per side, per horizon; fewer when fewer
        qualify.
      </p>
      {exportUrl && (
        <a
          className={styles.export}
          href={exportUrl}
          download={`futures-${result.scan_id}.json`}
        >
          Download scan evidence (JSON)
        </a>
      )}
      {result.results.map((horizon) => (
        <section
          key={horizon.horizon}
          className={styles.horizon}
          aria-label={`${horizon.horizon} candidates`}
        >
          <h3>
            {horizon.horizon === "intraday" ? "Intraday" : "Swing"} ·{" "}
            {horizon.context_timeframe} context / {horizon.setup_timeframe}{" "}
            setups
          </h3>
          <p>
            {horizon.evaluated_count} contracts evaluated ·{" "}
            {horizon.qualified_long_count} long and{" "}
            {horizon.qualified_short_count} short setups qualified.
          </p>
          <div className={styles.columns}>
            <CandidateList title="Long candidates" candidates={horizon.longs} />
            <CandidateList
              title="Short candidates"
              candidates={horizon.shorts}
            />
          </div>
          <Exclusions title="Setup exclusions" rows={horizon.exclusions} />
        </section>
      ))}
      <Exclusions
        title="Universe filters & exclusions"
        rows={result.universe_exclusions}
      />
      <details>
        <summary>Method & limitations</summary>
        <ul>
          {result.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
        <p>
          Trend and slope require aligned context EMAs. Setup RSI, EMA extension
          and volatility must pass policy gates. Score combines trend, slope,
          momentum, relative volume and range breakout, with funding and spread
          penalties.
        </p>
        <pre className={styles.table}>
          {JSON.stringify(result.policy, null, 2)}
        </pre>
      </details>
    </div>
  );
}

function CandidateList({
  title,
  candidates,
}: {
  title: string;
  candidates: FuturesCandidate[];
}) {
  return (
    <section aria-label={title}>
      <h3>{title}</h3>
      {candidates.length === 0 && (
        <p className={styles.muted}>No qualifying candidates for this side.</p>
      )}
      <ol className={styles.list}>
        {candidates.map((candidate, index) => (
          <li key={candidate.symbol} className={styles.candidate}>
            <div className={styles.heading}>
              <strong>
                {index + 1}. {candidate.symbol}
              </strong>
              <span>Score {numeric(candidate.score, 2)} / 100</span>
            </div>
            <div className={styles.metrics}>
              <span>Mark {numeric(candidate.mark_price, 8)}</span>
              <span>
                24h volume {numeric(candidate.quote_volume_usdt, 0)} USDT
              </span>
              <span>Spread {numeric(candidate.spread_bps, 2)} bps</span>
              <span>
                Funding {numeric(Number(candidate.funding_rate) * 100, 4)}%
              </span>
            </div>
            <details>
              <summary>Evidence, score & cautions</summary>
              <ul>
                {candidate.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
              <p className={styles.muted}>
                Quote: {date(candidate.market_data_at)} · Context close:{" "}
                {date(candidate.context_closed_at)} · Setup close:{" "}
                {date(candidate.setup_closed_at)} · Next funding:{" "}
                {date(candidate.next_funding_at)}
              </p>
              <div className={styles.table}>
                <table>
                  <caption>Score components</caption>
                  <thead>
                    <tr>
                      <th>Component</th>
                      <th>Points</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(candidate.score_components).map(
                      ([name, value]) => (
                        <tr key={name}>
                          <td>{name.replaceAll("_", " ")}</td>
                          <td>{numeric(value, 4)}</td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              </div>
              <div className={styles.table}>
                <table>
                  <caption>Indicator readings</caption>
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th>Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(candidate.metrics).map(([name, value]) => (
                      <tr key={name}>
                        <td>{name.replaceAll("_", " ")}</td>
                        <td>{numeric(value, 8)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <ul>
                {candidate.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Exclusions({
  title,
  rows,
}: {
  title: string;
  rows: FuturesExclusion[];
}) {
  return (
    <details>
      <summary>
        {title} ({rows.length})
      </summary>
      <div className={styles.table}>
        <table>
          <thead>
            <tr>
              <th>Contract</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.symbol}>
                <td>{row.symbol}</td>
                <td>{row.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function date(value: string) {
  return new Date(value).toLocaleString();
}
function numeric(value: string | number, decimals: number) {
  return Number(value).toLocaleString(undefined, {
    maximumFractionDigits: decimals,
  });
}
