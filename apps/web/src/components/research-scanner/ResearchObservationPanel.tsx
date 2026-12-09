"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import * as api from "@/lib/research-scanner/api";
import type { CompatibleResearchExperiments } from "@/lib/research-scanner/types";
import { categoryLabel } from "@/lib/research-scanner/types";
import { indicatorDefinitions } from "@/lib/indicator-studio/api";
import { unwrap } from "@/lib/terminal/api";
import { defaultIndicators } from "@/lib/terminal/types";
import { eligibleObservationChart } from "@/lib/research-scanner/identity";
import type { NativeCalculation } from "@/lib/indicator-studio/types";

const NativeResearchChart = dynamic(
  () =>
    import("@/components/terminal/NativeResearchChart").then(
      (module) => module.NativeResearchChart,
    ),
  { ssr: false },
);

export function ResearchObservationPanel({
  workspaceId,
  observationId,
  scope,
  refresh,
}: {
  workspaceId: string;
  observationId: string;
  scope: string;
  refresh: () => void;
}) {
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [experiments, setExperiments] =
    useState<CompatibleResearchExperiments | null>(null);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const operation = useRef<AbortController | null>(null);
  useEffect(
    () => () => operation.current?.abort(),
    [workspaceId, observationId, scope],
  );
  const detail = useQuery({
    queryKey: ["research-observation", scope, workspaceId, observationId],
    queryFn: async ({ signal }) =>
      unwrap(await api.researchObservation(workspaceId, observationId, signal)),
    retry: false,
  });
  const chart = useQuery({
    queryKey: ["research-observation-chart", scope, workspaceId, observationId],
    enabled: !!detail.data,
    queryFn: async ({ signal }) =>
      unwrap(
        await api.calculateResearchObservation(
          workspaceId,
          observationId,
          signal,
        ),
      ),
    retry: false,
    staleTime: 60_000,
  });
  const definitions = useQuery({
    queryKey: ["research-definitions", scope, workspaceId],
    queryFn: async ({ signal }) =>
      unwrap(await indicatorDefinitions(workspaceId, signal)),
    staleTime: 60_000,
    retry: false,
  });
  useEffect(() => {
    setNotes(detail.data?.observation.notes || "");
  }, [detail.data]);
  const data = detail.data;
  const response: NativeCalculation | null =
    chart.data &&
    data &&
    !chart.isFetching &&
    !chart.error &&
    eligibleObservationChart(workspaceId, data, chart.data)
      ? chart.data
      : null;
  async function save(destination?: string) {
    if (!data) return;
    operation.current?.abort();
    const controller = new AbortController();
    operation.current = controller;
    setBusy(true);
    setError("");
    try {
      unwrap(
        await api.updateResearchObservation(
          workspaceId,
          observationId,
          true,
          notes,
          controller.signal,
        ),
      );
      if (destination) {
        unwrap(
          await api.saveResearchSnapshot(
            workspaceId,
            observationId,
            controller.signal,
          ),
        );
        const updated = unwrap(
          await api.researchObservation(
            workspaceId,
            observationId,
            controller.signal,
          ),
        );
        if (destination === "Experiments") {
          const result = unwrap(
            await api.compatibleResearchExperiments(
              workspaceId,
              observationId,
              controller.signal,
            ),
          );
          if (!controller.signal.aborted) {
            setExperiments(result);
            await detail.refetch();
            refresh();
          }
        } else if (!controller.signal.aborted)
          window.location.assign(
            updated.chart_url +
              "&researchAction=" +
              encodeURIComponent(destination),
          );
      } else if (!controller.signal.aborted) {
        await detail.refetch();
        refresh();
      }
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(
          failure instanceof Error
            ? failure.message
            : "Research observation could not be saved.",
        );
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  if (detail.isPending)
    return <p role="status">Loading historical evidence…</p>;
  if (!data || detail.error)
    return (
      <p role="alert">
        {detail.error?.message || "Historical observation is unavailable."}
      </p>
    );
  return (
    <section aria-label="Historical observation detail">
      <header>
        <h2>
          {data.observation.symbol} · {data.observation.timeframe}
        </h2>
        <p>
          {categoryLabel(data.observation.category)} ·{" "}
          {data.observation.observation_at} · {data.observation.quality}
        </p>
      </header>
      <p>
        Selected research cutoff: {data.observation.observation_at}. Native{" "}
        {data.observation.timeframe} observation became available at{" "}
        {data.observation.evidence_json.native_observation_at}.
      </p>
      <p>{data.observation.explanation}</p>
      <div className="qr-research-actions">
        <Link href={data.chart_url}>Open full historical terminal</Link>
        <button
          type="button"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
        >
          Chart theme: {theme}
        </button>
      </div>
      <div
        className="qr-research-chart qt-native-appearance"
        data-terminal-theme={theme}
      >
        {data.configuration && (
          <NativeResearchChart
            candles={[]}
            chartType={data.configuration.chart_type}
            theme={theme}
            indicators={defaultIndicators}
            drawings={[]}
            tool="cursor"
            zones={[]}
            precision={6}
            onDraw={() => undefined}
            onEvidence={() => undefined}
            onRange={() => undefined}
            onOlder={() => undefined}
            nativeStudio={{
              configuration: data.configuration,
              definitions: definitions.data || [],
              response,
              drawings: [],
              loading: chart.isPending,
              onInspect: () => undefined,
              onCreate: () => undefined,
              onMove: () => undefined,
              onPaneHeights: () => undefined,
            }}
          />
        )}
      </div>
      {chart.error && (
        <p role="alert">
          {chart.error.message} Original persisted evidence below remains
          available.
        </p>
      )}
      {response && (
        <div className="qr-research-evidence">
          {response.regimes.map((regime) => (
            <section key={regime.timeframe}>
              <h3>
                {regime.timeframe} historical regime: {regime.classification}
              </h3>
              <p>{regime.explanation}</p>
              <p>Eligible close: {regime.available_at || "Unavailable"}</p>
            </section>
          ))}
          {response.indicators.map((indicator) => (
            <details key={indicator.instance_id}>
              <summary>
                {categoryLabel(indicator.indicator_id)} · {indicator.status}
              </summary>
              <p>{indicator.explanation}</p>
              <dl>
                {indicator.readings.map((item) => (
                  <div key={item.output_id}>
                    <dt>{categoryLabel(item.output_id)}</dt>
                    <dd>{item.value ?? "Unavailable"}</dd>
                  </div>
                ))}
              </dl>
              <p>
                Parameters: {JSON.stringify(indicator.parameters)} ·{" "}
                {indicator.calculation_version}
              </p>
            </details>
          ))}
        </div>
      )}
      <details open>
        <summary>Persisted evidence, contradictions & limitations</summary>
        <pre>{JSON.stringify(data.observation.evidence_json, null, 2)}</pre>
      </details>
      <label>
        Research notes
        <textarea
          maxLength={5000}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />
      </label>
      <div className="qr-research-actions">
        <button type="button" disabled={busy} onClick={() => void save()}>
          Save observation & notes
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void save("Copilot")}
        >
          Ask Copilot
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void save("Experiments")}
        >
          Inspect compatible experiments
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void save("Paper Lab")}
        >
          Open manual Paper Lab
        </button>
      </div>
      {experiments && (
        <section aria-label="Compatible historical experiments">
          <h3>Existing experiment compatibility at this historical cutoff</h3>
          {experiments.candidates.map((candidate) => (
            <p key={candidate.id}>
              {candidate.label} · {candidate.status}
              {candidate.status === "AVAILABLE" && (
                <Link
                  href={
                    data.chart_url +
                    "&researchAction=Experiments&researchExperimentId=" +
                    encodeURIComponent(candidate.id)
                  }
                >
                  Open compatible historical experiment
                </Link>
              )}
            </p>
          ))}
          {!experiments.candidates.length && (
            <p>
              No eligible compatible experiments were found. No experiment is
              started automatically.
            </p>
          )}
          {experiments.limitations.map((limitation) => (
            <p key={limitation}>{limitation}</p>
          ))}
          <Link href={data.chart_url + "&researchAction=Experiments"}>
            Open historical experiment workspace
          </Link>
        </section>
      )}
      <p>
        These actions save immutable research context. Experiments, AI questions
        and virtual replay remain explicit actions in their existing workspaces.
      </p>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
