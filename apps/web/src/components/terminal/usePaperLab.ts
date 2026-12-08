"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";
import {
  activeRun,
  paperBase,
  validRun,
  type Decision,
  type HistoricalContext,
  type Ledger,
  type Portfolio,
  type Review,
  type Run,
  type Transaction,
  type Valuation,
} from "@/lib/paper-lab/types";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function usePaperLab(state: TerminalWorkspaceState) {
  const workspace = state.workspace?.id;
  const [enabled, setEnabled] = useState(false),
    [canWrite, setCanWrite] = useState(false);
  const [portfolios, setPortfolios] = useState<Portfolio[]>([]),
    [portfolioId, setPortfolioId] = useState("");
  const [runs, setRuns] = useState<Run[]>([]),
    [run, setRun] = useState<Run | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]),
    [transactions, setTransactions] = useState<Transaction[]>([]),
    [ledger, setLedger] = useState<Ledger[]>([]),
    [valuations, setValuations] = useState<Valuation[]>([]),
    [reviews, setReviews] = useState<Review[]>([]);
  const [historical, setHistorical] = useState<HistoricalContext | null>(null),
    [symbolId, setSymbolId] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const epoch = useRef(0),
    revision = useRef(0),
    busyRef = useRef(false),
    pending = useRef(new Map<string, string>()),
    reflectionCutoffs = useRef(new Map<string, string>()),
    controllers = useRef(new Set<AbortController>());
  const selected = useRef(state.paperLabRunId);
  selected.current = state.paperLabRunId;
  const scope = useRef(workspace);
  scope.current = workspace;
  const options = { normalize: false, query: { workspace_id: workspace } };

  const loadPortfolios = useCallback(
    async (signal?: AbortSignal) => {
      if (!workspace) return;
      const result = await apiGet<Portfolio[]>(`${paperBase}/portfolios`, {
        normalize: false,
        signal,
        query: { workspace_id: workspace, limit: 50 },
      });
      if (!signal?.aborted && scope.current === workspace) {
        if (result.ok && Array.isArray(result.data)) setPortfolios(result.data);
        else
          setError(
            result.ok
              ? "Virtual portfolio response is invalid."
              : result.error.message,
          );
      }
    },
    [workspace],
  );
  useEffect(() => {
    epoch.current += 1;
    controllers.current.forEach((item) => item.abort());
    controllers.current.clear();
    pending.current.clear();
    reflectionCutoffs.current.clear();
    busyRef.current = false;
    setRun(null);
    setRuns([]);
    setPortfolios([]);
    setPortfolioId("");
    setHistorical(null);
    setError("");
    setEnabled(false);
    setBusy(false);
    if (!workspace) return;
    const controller = new AbortController();
    void apiGet<{ enabled: boolean; canWrite: boolean }>(
      `${paperBase}/availability`,
      { normalize: false, signal: controller.signal },
    ).then((result) => {
      if (
        !controller.signal.aborted &&
        scope.current === workspace &&
        result.ok
      ) {
        setEnabled(result.data.enabled);
        setCanWrite(result.data.canWrite);
      }
    });
    void loadPortfolios(controller.signal);
    return () => {
      controller.abort();
      controllers.current.forEach((item) => item.abort());
      epoch.current += 1;
    };
  }, [workspace, loadPortfolios]);
  useEffect(() => {
    if (!portfolioId || !workspace) {
      setRuns([]);
      return;
    }
    const controller = new AbortController();
    void apiGet<Run[]>(`${paperBase}/portfolios/${portfolioId}/runs`, {
      normalize: false,
      signal: controller.signal,
      query: { workspace_id: workspace, limit: 20 },
    }).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok && Array.isArray(result.data))
        setRuns(result.data.filter(validRun));
      else
        setError(
          result.ok
            ? "Simulation history response is invalid."
            : result.error.message,
        );
    });
    return () => controller.abort();
  }, [portfolioId, workspace]);

  const loadRun = useCallback(
    async (id: string, signal?: AbortSignal) => {
      if (!workspace) return;
      const owner = epoch.current,
        version = revision.current;
      const result = await apiGet<Run>(`${paperBase}/runs/${id}`, {
        normalize: false,
        signal,
        query: { workspace_id: workspace },
      });
      if (
        signal?.aborted ||
        owner !== epoch.current ||
        selected.current !== id ||
        version !== revision.current
      )
        return;
      if (!result.ok || !validRun(result.data) || result.data.id !== id) {
        setError(
          result.ok
            ? "Simulation response failed its contract."
            : result.error.message,
        );
        return;
      }
      const record = result.data;
      setRun((old) =>
        old?.id === id && Date.parse(old.replayAt) > Date.parse(record.replayAt)
          ? old
          : record,
      );
      setPortfolioId(record.portfolioId);
      setSymbolId((old) =>
        record.configuration.series.some((item) => item.symbolId === old)
          ? old
          : record.configuration.series[0].symbolId,
      );
      const [d, t, l, v, r] = await Promise.all([
        apiGet<Decision[]>(`${paperBase}/runs/${id}/decisions`, {
          normalize: false,
          signal,
          query: { workspace_id: workspace, limit: 100 },
        }),
        apiGet<Transaction[]>(`${paperBase}/runs/${id}/transactions`, {
          normalize: false,
          signal,
          query: { workspace_id: workspace, limit: 100 },
        }),
        apiGet<Ledger[]>(`${paperBase}/runs/${id}/ledger`, {
          normalize: false,
          signal,
          query: { workspace_id: workspace, limit: 100 },
        }),
        apiGet<Valuation[]>(`${paperBase}/runs/${id}/valuations`, {
          normalize: false,
          signal,
          query: { workspace_id: workspace, limit: 100 },
        }),
        record.status === "completed"
          ? apiGet<Review[]>(`${paperBase}/runs/${id}/reviews`, {
              normalize: false,
              signal,
              query: { workspace_id: workspace, limit: 100 },
            })
          : Promise.resolve(null),
      ]);
      if (
        signal?.aborted ||
        owner !== epoch.current ||
        selected.current !== id ||
        version !== revision.current
      )
        return;
      if (d.ok && Array.isArray(d.data)) setDecisions(d.data);
      if (t.ok && Array.isArray(t.data))
        setTransactions(
          t.data.filter(
            (item) =>
              Date.parse(item.accountingAt) <= Date.parse(record.replayAt),
          ),
        );
      if (l.ok && Array.isArray(l.data))
        setLedger(
          l.data.filter(
            (item) =>
              Date.parse(item.accountingAt) <= Date.parse(record.replayAt),
          ),
        );
      if (v.ok && Array.isArray(v.data))
        setValuations(
          v.data.filter(
            (item) => Date.parse(item.at) <= Date.parse(record.replayAt),
          ),
        );
      if (r?.ok && Array.isArray(r.data)) setReviews(r.data);
      for (const response of [d, t, l, v, r])
        if (response && !response.ok) setError(response.error.message);
    },
    [workspace],
  );
  useEffect(() => {
    epoch.current += 1;
    revision.current += 1;
    controllers.current.forEach((item) => item.abort());
    controllers.current.clear();
    busyRef.current = false;
    setRun(null);
    setDecisions([]);
    setTransactions([]);
    setLedger([]);
    setValuations([]);
    setReviews([]);
    setHistorical(null);
    setError("");
    setBusy(false);
    const controller = new AbortController();
    if (state.paperLabRunId)
      void loadRun(state.paperLabRunId, controller.signal);
    return () => controller.abort();
  }, [state.paperLabRunId, workspace, loadRun]);
  useEffect(() => {
    if (!run || !activeRun(run)) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await loadRun(run.id, controller.signal);
      if (!controller.signal.aborted)
        timer = setTimeout(() => void poll(), 1500);
    };
    timer = setTimeout(() => void poll(), 1500);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [run?.id, run?.status, loadRun]);
  useEffect(() => {
    setHistorical(null);
    if (!run || !symbolId || run.preparedCount !== run.observationCount) return;
    const controller = new AbortController(),
      owner = epoch.current;
    void apiGet<HistoricalContext>(`${paperBase}/runs/${run.id}/context`, {
      normalize: false,
      signal: controller.signal,
      query: { workspace_id: workspace, symbol_id: symbolId },
    }).then((result) => {
      if (controller.signal.aborted || owner !== epoch.current) return;
      if (result.ok && result.data.clock === run.replayAt)
        setHistorical({
          ...result.data,
          candles: result.data.candles.filter(
            (item) =>
              item.isFinal &&
              Date.parse(item.availableAt) <= Date.parse(run.replayAt),
          ),
        });
      else if (!result.ok) setError(result.error.message);
    });
    return () => controller.abort();
  }, [run?.id, run?.replayAt, run?.preparedCount, symbolId, workspace]);

  async function mutate<T>(
    path: string,
    body: Record<string, unknown>,
  ): Promise<T | undefined> {
    if (!workspace || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError("");
    revision.current += 1;
    const owner = epoch.current,
      controller = new AbortController();
    controllers.current.add(controller);
    const key = JSON.stringify({ workspace, path, body });
    let id = pending.current.get(key);
    if (!id) {
      id = crypto.randomUUID();
      pending.current.set(key, id);
    }
    const result = await apiPost<T>(
      path,
      { ...body, requestId: id },
      { ...options, signal: controller.signal },
    );
    controllers.current.delete(controller);
    if (controller.signal.aborted || owner !== epoch.current) return;
    revision.current += 1;
    busyRef.current = false;
    setBusy(false);
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    pending.current.delete(key);
    return result.data;
  }
  const selectRun = (id: string | null) => {
    selected.current = id;
    state.setPaperLabRunId(id);
  };
  const createPortfolio = async (name: string, startingBalance: string) => {
    const value = await mutate<Portfolio>(`${paperBase}/portfolios`, {
      name,
      startingBalance,
      currency: "USDT",
    });
    if (value) {
      setPortfolioId(value.id);
      await loadPortfolios();
    }
  };
  const archive = async () => {
    if (!portfolioId) return;
    if (await mutate(`${paperBase}/portfolios/${portfolioId}/archive`, {}))
      await loadPortfolios();
  };
  const createRun = async (body: Record<string, unknown>) => {
    const value = await mutate<Run>(
      `${paperBase}/portfolios/${portfolioId}/runs`,
      body,
    );
    if (value && validRun(value)) {
      setRuns((old) => [value, ...old]);
      selectRun(value.id);
    }
  };
  const command = async (action: string, steps: number) => {
    if (!run) return;
    if (
      await mutate(`${paperBase}/runs/${run.id}/commands`, {
        action,
        steps,
        expectedClock: run.replayAt,
      })
    )
      await loadRun(run.id);
  };
  const decide = async (body: Record<string, unknown>) => {
    if (!run) return false;
    const value = await mutate(`${paperBase}/runs/${run.id}/decisions`, {
      ...body,
      expectedClock: run.replayAt,
    });
    if (value) await loadRun(run.id);
    return !!value;
  };
  const review = async (decisionId: string, body: Record<string, unknown>) => {
    if (!run) return;
    if (
      await mutate(
        `${paperBase}/runs/${run.id}/decisions/${decisionId}/reviews`,
        body,
      )
    )
      await loadRun(run.id);
  };
  const reflect = async () => {
    if (!run || run.status !== "completed") return;
    const key = `${workspace}:${run.id}`;
    const cutoff =
      reflectionCutoffs.current.get(key) || new Date().toISOString();
    reflectionCutoffs.current.set(key, cutoff);
    const value = await mutate<{ id: string }>(
      "/research-copilot/conversations",
      {
        workspaceId: workspace,
        title: "Completed virtual simulation reflection",
        context: {
          snapshotId:
            decisions.find((item) => item.snapshotId)?.snapshotId || null,
          assessmentId:
            decisions.find((item) => item.snapshotId)?.assessmentId || null,
          experimentId:
            decisions.find((item) => item.snapshotId)?.experimentId || null,
          simulationId: run.id,
          mode: "retrospective",
          evidenceCutoff: cutoff,
        },
      },
    );
    if (value) {
      reflectionCutoffs.current.delete(key);
      state.setCopilotConversationId(value.id);
      state.setBottomTab("Copilot");
    }
  };
  const exportSection = async (section: string, offset = 0) => {
    if (!run || !workspace) return;
    const owner = epoch.current,
      controller = new AbortController();
    controllers.current.add(controller);
    const result = await apiGet<unknown>(`${paperBase}/runs/${run.id}/export`, {
      ...options,
      signal: controller.signal,
      query: { workspace_id: workspace, section, offset, limit: 100 },
    });
    controllers.current.delete(controller);
    if (controller.signal.aborted || owner !== epoch.current) return;
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(result.data, null, 2)], {
        type: "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = `quantrift-simulated-${run.id}-${section}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };
  return {
    enabled,
    canWrite,
    portfolios,
    portfolioId,
    setPortfolioId,
    runs,
    run,
    decisions,
    transactions,
    ledger,
    valuations,
    reviews,
    historical,
    symbolId,
    setSymbolId,
    error,
    setError,
    busy,
    selectRun,
    createPortfolio,
    createRun,
    command,
    decide,
    review,
    reflect,
    exportSection,
    archive,
    mutate,
  };
}
export type PaperLabState = ReturnType<typeof usePaperLab>;
