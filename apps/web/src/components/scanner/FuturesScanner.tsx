"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  getFuturesConfiguration,
  getFuturesRun,
  listFuturesRuns,
  scanFutures,
} from "@/lib/api/futures-scanner";
import type {
  FuturesHorizon,
  FuturesRunSummary,
  FuturesScanRequest,
  FuturesScanResult,
} from "@/lib/futures-scanner/types";
import { FuturesScanResults } from "./FuturesScanResults";
import styles from "./FuturesScanner.module.css";

const shortlistSize = 5;

type FuturesScannerProps = {
  workspaceId: string;
  initialResult?: FuturesScanResult;
  initialError?: string;
};

export function FuturesScanner(props: FuturesScannerProps) {
  return (
    <WorkspaceFuturesScanner
      key={`${props.workspaceId}:${props.initialResult?.scan_id || props.initialError || ""}`}
      {...props}
    />
  );
}

function WorkspaceFuturesScanner({
  workspaceId,
  initialResult,
  initialError,
}: FuturesScannerProps) {
  const [configuration, setConfiguration] = useState<FuturesScanRequest | null>(
    null,
  );
  const [question, setQuestion] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(initialError ?? null);
  const [result, setResult] = useState<FuturesScanResult | null>(
    initialResult ?? null,
  );
  const [now, setNow] = useState(0);
  const [exportUrl, setExportUrl] = useState<string | null>(null);
  const [history, setHistory] = useState<FuturesRunSummary[]>([]);
  const [historyPending, setHistoryPending] = useState(false);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => {
    const request = new AbortController();
    void getFuturesConfiguration(workspaceId, request.signal).then(
      (response) => {
        if (request.signal.aborted) return;
        if (!response.ok) {
          setError(response.error.message);
          return;
        }
        setConfiguration({
          ...response.data.defaults,
          horizon: "intraday",
          limit_per_side: shortlistSize,
        });
        setEnabled(response.data.enabled);
      },
    );
    void listFuturesRuns(workspaceId, request.signal).then((response) => {
      if (!request.signal.aborted && response.ok) {
        setHistory((current) => {
          const merged = new Map(
            response.data.map((run) => [run.scan_id, run]),
          );
          current.forEach((run) => merged.set(run.scan_id, run));
          return [...merged.values()]
            .sort((left, right) =>
              right.completed_at.localeCompare(left.completed_at),
            )
            .slice(0, 10);
        });
      }
    });
    return () => {
      request.abort();
      controller.current?.abort();
    };
  }, [workspaceId]);

  useEffect(() => {
    if (!result) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }),
    );
    setExportUrl(url);
    return () => {
      window.clearInterval(timer);
      URL.revokeObjectURL(url);
    };
  }, [result]);

  function update<K extends keyof FuturesScanRequest>(
    key: K,
    value: FuturesScanRequest[K],
  ) {
    setConfiguration((current) =>
      current ? { ...current, [key]: value } : current,
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!configuration || pending || historyPending || controller.current)
      return;
    const request = new AbortController();
    controller.current = request;
    setPending(true);
    setError(null);
    const response = await scanFutures(
      workspaceId,
      {
        ...configuration,
        question: question.trim() || null,
      },
      request.signal,
    );
    if (request.signal.aborted || controller.current !== request) return;
    controller.current = null;
    setPending(false);
    if (!response.ok) {
      setError(response.error.message);
      return;
    }
    setNow(Date.now());
    setResult(response.data);
    setHistory((current) =>
      [
        {
          scan_id: response.data.scan_id,
          created_at: response.data.completed_at,
          completed_at: response.data.completed_at,
          expires_at: response.data.expires_at,
          horizon: response.data.request.horizon,
        },
        ...current.filter((run) => run.scan_id !== response.data.scan_id),
      ].slice(0, 10),
    );
  }

  async function loadSaved(runId: string) {
    if (!runId || pending || historyPending || controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setHistoryPending(true);
    setError(null);
    setExportUrl(null);
    setResult(null);
    const response = await getFuturesRun(workspaceId, runId, request.signal);
    if (request.signal.aborted || controller.current !== request) return;
    controller.current = null;
    setHistoryPending(false);
    if (!response.ok) {
      setError(response.error.message);
      return;
    }
    setNow(Date.now());
    setResult(response.data);
  }

  function cancel() {
    controller.current?.abort();
    controller.current = null;
    setPending(false);
    setError(
      "Scan cancelled. Please allow a minute before starting another scan.",
    );
  }

  const expired = result !== null && now >= Date.parse(result.expires_at);

  return (
    <section
      id="binance-futures"
      className={styles.panel}
      aria-label="Binance Futures screener"
    >
      <h2>Binance Futures shortlist</h2>
      <p className={styles.muted}>
        Scan Binance USDT perpetuals for up to five long and five short
        candidates using 1h trend and 5m setups.
      </p>
      {error && (
        <p role="alert" className={styles.alert}>
          {error}
        </p>
      )}
      {!configuration && !error && (
        <p role="status">Loading Futures scan settings…</p>
      )}
      {configuration && !enabled && (
        <p role="status">
          The Futures screener is disabled in this environment.
        </p>
      )}
      {configuration && enabled && (
        <form className={styles.form} onSubmit={submit}>
          <div className={styles.controls}>
            <button type="submit" disabled={pending || historyPending}>
              {pending ? "Scanning Futures…" : "Scan Futures"}
            </button>
            {pending && (
              <button type="button" onClick={cancel}>
                Cancel
              </button>
            )}
          </div>
          {pending && (
            <p role="status">
              Checking Futures quotes and finalized candles. This can take up to
              a minute.
            </p>
          )}
          <details>
            <summary>Advanced scan settings</summary>
            <label>
              Custom scan question (optional)
              <input
                aria-label="Futures question"
                placeholder="Find me top 5 coins on Binance Futures for long and 5 for short candidates"
                value={question}
                maxLength={600}
                disabled={pending}
                onChange={(event) => setQuestion(event.target.value)}
              />
            </label>
            <div className={styles.controls}>
              <label>
                Horizon
                <select
                  value={configuration.horizon}
                  disabled={pending}
                  onChange={(event) =>
                    update("horizon", event.target.value as FuturesHorizon)
                  }
                >
                  <option value="both">Both horizons</option>
                  <option value="intraday">Intraday · 1h / 5m</option>
                  <option value="swing">Swing · 4h / 1h</option>
                </select>
              </label>
              <label>
                Candidates per side
                <input
                  type="number"
                  min={1}
                  max={25}
                  required
                  value={configuration.limit_per_side}
                  disabled={pending}
                  onChange={(event) =>
                    update("limit_per_side", Number(event.target.value))
                  }
                />
              </label>
              <label>
                Most liquid contracts
                <input
                  type="number"
                  min={20}
                  max={100}
                  required
                  value={configuration.universe_limit}
                  disabled={pending}
                  onChange={(event) =>
                    update("universe_limit", Number(event.target.value))
                  }
                />
              </label>
              <label>
                Min. 24h volume (USDT)
                <input
                  type="number"
                  min={0}
                  max={1e15}
                  required
                  value={configuration.min_quote_volume_usdt}
                  disabled={pending}
                  onChange={(event) =>
                    update("min_quote_volume_usdt", event.target.value)
                  }
                />
              </label>
              <label>
                Max. spread (bps)
                <input
                  type="number"
                  min={0.01}
                  max={100}
                  step="0.01"
                  required
                  value={configuration.max_spread_bps}
                  disabled={pending}
                  onChange={(event) =>
                    update("max_spread_bps", event.target.value)
                  }
                />
              </label>
              <label>
                Min. score / 100
                <input
                  type="number"
                  min={0}
                  max={100}
                  required
                  value={configuration.min_score}
                  disabled={pending}
                  onChange={(event) => update("min_score", event.target.value)}
                />
              </label>
            </div>
            <div className={styles.controls}>
              <label>
                Max. absolute funding rate (fraction)
                <input
                  type="number"
                  min={0.000001}
                  max={0.01}
                  step="0.000001"
                  required
                  value={configuration.max_abs_funding_rate}
                  disabled={pending}
                  onChange={(event) =>
                    update("max_abs_funding_rate", event.target.value)
                  }
                />
              </label>
              <label>
                Min. listing age (days)
                <input
                  type="number"
                  min={0}
                  max={365}
                  required
                  value={configuration.min_listing_days}
                  disabled={pending}
                  onChange={(event) =>
                    update("min_listing_days", Number(event.target.value))
                  }
                />
              </label>
            </div>
          </details>
        </form>
      )}
      {history.length > 0 && (
        <label>
          Saved Futures scans
          <select
            aria-label="Saved Futures scans"
            value={result?.scan_id || ""}
            disabled={pending || historyPending}
            onChange={(event) => void loadSaved(event.target.value)}
          >
            <option value="">Choose a saved scan</option>
            {history.map((run) => (
              <option key={run.scan_id} value={run.scan_id}>
                {date(run.completed_at)} · {run.horizon}
              </option>
            ))}
          </select>
        </label>
      )}
      {historyPending && <p role="status">Loading saved Futures scan…</p>}
      {result && (
        <FuturesScanResults
          result={result}
          expired={expired}
          exportUrl={exportUrl}
        />
      )}
    </section>
  );
}

function date(value: string) {
  return new Date(value).toLocaleString();
}
