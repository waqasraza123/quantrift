"use client";

import Link from "next/link";
import { getPublicEnv } from "@/config/env";
import { switchWorkspace } from "@/lib/api/billing";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { Workspace, ApiResult } from "@/lib/api/types";
import { apiGet } from "@/lib/api/client";
import { listScannerWatchlists } from "@/lib/api/scanner";
import { ResearchQueryProvider } from "./ResearchQueryProvider";
import { unwrap } from "@/lib/terminal/api";
import * as api from "@/lib/research-scanner/api";
import {
  categoryLabel,
  researchCategories,
  type ObservationFilters,
} from "@/lib/research-scanner/types";
import { ResearchObservationPanel } from "./ResearchObservationPanel";
import { ResearchRunSummary } from "./ResearchRunSummary";
import { ResearchNotificationInbox } from "./ResearchNotificationInbox";
import { ResearchSettings } from "./ResearchSettings";
import "./research-scanner.css";

type ScannerProps = {
  workspaces: Workspace[];
  userId: string;
  initialError: string | null;
  initialWorkspaceId?: string;
};

export function ResearchScanner(props: ScannerProps) {
  return (
    <ResearchQueryProvider>
      <ResearchScannerContent {...props} />
    </ResearchQueryProvider>
  );
}

function ResearchScannerContent({
  workspaces,
  userId,
  initialError,
  initialWorkspaceId,
}: ScannerProps) {
  const params = useSearchParams();
  const explicit = params.get("workspaceId");
  const workspaceId = explicit || initialWorkspaceId || workspaces[0]?.id || "";
  const [selectionError, setSelectionError] = useState("");
  const workspace = workspaces.find((item) => item.id === workspaceId);
  return (
    <div className="qr-research">
      <header>
        <div>
          <p className="qr-research-eyebrow">QuantRift historical research</p>
          <h1>Market discovery & research inbox</h1>
          <p>
            Completed public spot history, descriptive evidence and scheduled
            digests.
          </p>
        </div>
        <nav>
          <Link href="/terminal">Chart terminal</Link>
          <label>
            Workspace
            <select
              value={workspaceId}
              onChange={async (event) => {
                const id = event.target.value;
                if (getPublicEnv().authMode === "session") {
                  const result = await switchWorkspace(id);
                  if (!result.ok) {
                    setSelectionError(result.error.message);
                    return;
                  }
                }
                window.location.assign(
                  `/terminal/research-scanner?${new URLSearchParams({ workspaceId: id })}`,
                );
              }}
            >
              {workspaces.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </nav>
      </header>
      {initialError && <p role="alert">{initialError}</p>}
      {selectionError && <p role="alert">{selectionError}</p>}
      {workspace ? (
        <ScannerWorkspace
          key={`${userId}:${workspace.id}`}
          workspaceId={workspace.id}
          scope={`${userId}:${workspace.id}`}
          initialObservation={params.get("observationId") || ""}
          initialRun={params.get("runId") || ""}
        />
      ) : (
        <p role="alert">
          Select an available workspace to view private historical research.
        </p>
      )}
    </div>
  );
}

function ScannerWorkspace({
  workspaceId,
  scope,
  initialObservation,
  initialRun,
}: {
  workspaceId: string;
  scope: string;
  initialObservation: string;
  initialRun: string;
}) {
  const client = useQueryClient();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState(initialObservation);
  const [selectedRun, setSelectedRun] = useState(initialRun);
  const [inboxOffset, setInboxOffset] = useState(0);
  const [filters, setFilters] = useState<ObservationFilters>({
    symbol: "",
    timeframe: "",
    category: "",
    quality: "",
    availability: "",
    observation_date: "",
    offset: 0,
  });
  const [queryFilters, setQueryFilters] = useState(filters);
  const operation = useRef<AbortController | null>(null);
  const manualKey = useRef<string | null>(null);
  useEffect(() => () => operation.current?.abort(), []);
  useEffect(() => {
    const timer = setTimeout(() => setQueryFilters(filters), 250);
    return () => clearTimeout(timer);
  }, [filters]);
  const availability = useQuery({
    queryKey: ["research", scope, "availability"],
    queryFn: async ({ signal }) =>
      unwrap(await api.researchAvailability(workspaceId, signal)),
    retry: false,
  });
  const enabled = availability.data?.enabled === true;
  const schedule = useQuery({
    queryKey: ["research", scope, "schedule"],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.researchSchedule(workspaceId, signal)),
    retry: false,
  });
  const runs = useQuery({
    queryKey: ["research", scope, "runs"],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.researchRuns(workspaceId, signal)),
    refetchInterval: enabled ? 15_000 : false,
  });
  const requestedRun = useQuery({
    queryKey: ["research", scope, "run", selectedRun],
    enabled: enabled && !!selectedRun,
    queryFn: async ({ signal }) =>
      unwrap(await api.researchRun(workspaceId, selectedRun, signal)),
    refetchInterval: enabled ? 15_000 : false,
    retry: false,
  });
  const observations = useQuery({
    queryKey: ["research", scope, "observations", queryFilters],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.researchObservations(workspaceId, queryFilters, signal)),
    retry: false,
  });
  const inbox = useQuery({
    queryKey: ["research", scope, "inbox", inboxOffset],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.researchInbox(workspaceId, inboxOffset, signal)),
    refetchInterval: enabled ? 30_000 : false,
    retry: false,
  });
  const watchlists = useQuery({
    queryKey: ["research", scope, "watchlists"],
    enabled,
    queryFn: async ({ signal }) => {
      if (signal.aborted) throw new Error("Request cancelled");
      return unwrap(await listScannerWatchlists(workspaceId, signal));
    },
  });
  const datasets = useQuery({
    queryKey: ["research", scope, "datasets"],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(
        await apiGet<
          {
            source_id: string;
            symbol_id: string;
            symbol: string;
            exchange: string;
          }[]
        >(`/workspaces/${workspaceId}/research-scanner/datasets`, {
          signal,
          normalize: false,
        }),
      ),
  });
  const emailChannels = useQuery({
    queryKey: ["research", scope, "email-channels"],
    enabled: enabled && availability.data?.email_available === true,
    queryFn: async ({ signal }) =>
      unwrap(
        await apiGet<{ id: string; name: string }[]>(
          `/workspaces/${workspaceId}/research-scanner/email-channels`,
          { signal, normalize: false },
        ),
      ),
  });
  const refresh = () => {
    void client.invalidateQueries({
      queryKey: ["research", scope],
      predicate: (query) => query.queryKey[2] !== "schedule",
    });
  };
  const latest = runs.data?.[0];
  const run = selectedRun ? requestedRun.data : latest;
  const active = runs.data?.find(
    (item) => item.status === "pending" || item.status === "running",
  );
  async function perform<T>(
    action: (signal: AbortSignal) => Promise<ApiResult<T>>,
  ) {
    operation.current?.abort();
    const controller = new AbortController();
    operation.current = controller;
    setBusy(true);
    setError("");
    try {
      const result = unwrap(await action(controller.signal));
      if (!controller.signal.aborted) {
        refresh();
        return result;
      }
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(
          failure instanceof Error
            ? failure.message
            : "Historical research request failed.",
        );
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  if (availability.isPending)
    return <p role="status">Checking historical research availability…</p>;
  if (availability.error)
    return <p role="alert">{availability.error.message}</p>;
  if (!enabled || !availability.data)
    return (
      <section>
        <h2>Scheduled historical research is disabled</h2>
        <p>
          The source implementation requires owner verification and server
          enablement. Phase 7 remains NOT READY.
        </p>
      </section>
    );
  const filter = (change: Partial<ObservationFilters>) =>
    setFilters((current) => ({ ...current, ...change, offset: 0 }));
  return (
    <>
      <p className="qr-research-boundary">
        Research excludes candles closing after{" "}
        {availability.data.earliest_excluded_at}. No live trade rankings or
        execution instructions are generated.
      </p>
      <div className="qr-research-actions">
        <button
          type="button"
          disabled={
            busy ||
            !!active ||
            !schedule.data?.id ||
            !availability.data.can_write ||
            schedule.data?.configuration_available === false
          }
          onClick={() => {
            manualKey.current ||= crypto.randomUUID();
            void perform((signal) =>
              api.runResearch(workspaceId, manualKey.current!, signal),
            ).then((created) => {
              if (created) {
                manualKey.current = null;
                setSelectedRun(created.id);
              }
            });
          }}
        >
          Run historical research now
        </button>
        <button type="button" disabled={busy} onClick={refresh}>
          Refresh evidence
        </button>
        {active && (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void perform((signal) =>
                api.cancelResearch(workspaceId, active.id, signal),
              )
            }
          >
            Cancel active research
          </button>
        )}
        <a href="#research-inbox">
          Inbox · {inbox.data?.unread_count || 0} unread
        </a>
      </div>
      {error && <p role="alert">{error}</p>}
      {[
        schedule.error,
        runs.error,
        requestedRun.error,
        observations.error,
        inbox.error,
        datasets.error,
        watchlists.error,
      ]
        .filter(Boolean)
        .map((failure, index) => (
          <p key={index} role="alert">
            {failure?.message}
          </p>
        ))}
      {schedule.data && (
        <ResearchSettings
          schedule={schedule.data}
          availability={availability.data}
          watchlists={watchlists.data || []}
          datasets={datasets.data || []}
          emailChannels={emailChannels.data || []}
          busy={busy}
          onSave={(settings) =>
            void perform((signal) =>
              api.saveResearchSchedule(workspaceId, settings, signal),
            ).then((saved) => {
              if (saved)
                client.setQueryData(["research", scope, "schedule"], saved);
            })
          }
        />
      )}
      <section aria-label="Research run history">
        <h2>Research runs</h2>
        <label>
          Run
          <select
            value={selectedRun}
            onChange={(event) => setSelectedRun(event.target.value)}
          >
            <option value="">Latest research</option>
            {selectedRun &&
              !runs.data?.some((item) => item.id === selectedRun) && (
                <option value={selectedRun}>
                  Selected historical research run
                </option>
              )}
            {runs.data?.map((item) => (
              <option value={item.id} key={item.id}>
                {item.created_at} · {item.status}
              </option>
            ))}
          </select>
        </label>
        {run ? (
          <ResearchRunSummary
            run={run}
            workspaceId={workspaceId}
            scope={scope}
          />
        ) : (
          <p>
            No historical research runs yet. Save a research universe, then run
            it manually or enable the daily schedule.
          </p>
        )}
      </section>
      <section aria-label="Historical observations">
        <h2>Historical observations</h2>
        <div className="qr-research-fields">
          <label>
            Symbol
            <input
              value={filters.symbol}
              maxLength={32}
              onChange={(event) => filter({ symbol: event.target.value })}
            />
          </label>
          <label>
            Native timeframe
            <select
              value={filters.timeframe}
              onChange={(event) => filter({ timeframe: event.target.value })}
            >
              <option value="">All timeframes</option>
              {["4h", "1h", "5m"].map((frame) => (
                <option key={frame}>{frame}</option>
              ))}
            </select>
          </label>
          <label>
            Category
            <select
              value={filters.category}
              onChange={(event) => filter({ category: event.target.value })}
            >
              <option value="">All categories</option>
              {researchCategories.map((category) => (
                <option key={category} value={category}>
                  {categoryLabel(category)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Observation date (UTC)
            <input
              type="date"
              value={filters.observation_date}
              onChange={(event) =>
                filter({ observation_date: event.target.value })
              }
            />
          </label>
          <label>
            Availability at research cutoff
            <select
              value={filters.availability}
              onChange={(event) => filter({ availability: event.target.value })}
            >
              <option value="">All availability</option>
              <option value="eligible">Eligible native history</option>
              <option value="limited">Limited warm-up</option>
              <option value="unavailable">Unavailable history</option>
            </select>
          </label>
          <label>
            Data quality
            <select
              value={filters.quality}
              onChange={(event) => filter({ quality: event.target.value })}
            >
              <option value="">All recorded quality</option>
              <option>READY</option>
              <option>INSUFFICIENT_DATA</option>
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={!!filters.saved}
              onChange={(event) =>
                filter({ saved: event.target.checked ? true : undefined })
              }
            />{" "}
            Saved only
          </label>
        </div>
        <div className="qr-research-workspace">
          <div>
            <ul className="qr-research-list">
              {observations.data?.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-pressed={selected === item.id}
                    onClick={() => setSelected(item.id)}
                  >
                    <strong>
                      {item.symbol} · {item.timeframe}
                    </strong>
                    <span>{categoryLabel(item.category)}</span>
                    <time>{item.observation_at}</time>
                    <span>
                      {item.quality}
                      {item.saved ? " · Saved" : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {observations.isPending ? (
              <p role="status">Loading historical findings…</p>
            ) : (
              !observations.data?.length && (
                <p>
                  No matching historical observations. An empty result is valid;
                  missing data is listed in run coverage.
                </p>
              )
            )}
            <div className="qr-research-actions">
              <button
                type="button"
                disabled={!filters.offset}
                onClick={() =>
                  setFilters({
                    ...filters,
                    offset: Math.max(0, filters.offset - 50),
                  })
                }
              >
                Previous observations
              </button>
              <button
                type="button"
                disabled={observations.data?.length !== 50}
                onClick={() =>
                  setFilters({ ...filters, offset: filters.offset + 50 })
                }
              >
                Next observations
              </button>
            </div>
          </div>
          {selected ? (
            <ResearchObservationPanel
              key={`${scope}:${selected}`}
              workspaceId={workspaceId}
              observationId={selected}
              scope={scope}
              refresh={refresh}
            />
          ) : (
            <p>
              Select a historical observation to inspect the existing native
              chart, actual evidence and research context.
            </p>
          )}
        </div>
      </section>
      <ResearchNotificationInbox
        workspaceId={workspaceId}
        inbox={inbox.data}
        busy={busy}
        inboxOffset={inboxOffset}
        setInboxOffset={setInboxOffset}
        setSelectedRun={setSelectedRun}
        perform={perform}
      />
    </>
  );
}
