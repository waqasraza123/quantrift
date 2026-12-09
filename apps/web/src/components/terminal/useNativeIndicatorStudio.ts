"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as api from "@/lib/indicator-studio/api";
import {
  calculationKey,
  eligibleCalculation,
} from "@/lib/indicator-studio/identity";
import { unwrap } from "@/lib/terminal/api";
import type {
  NativeCalculationRequest,
  NativeTimeframe,
  StudioConfiguration,
  StudioProfile,
} from "@/lib/indicator-studio/types";

type Context = {
  workspaceId: string;
  symbolId: string;
  sourceId: string;
  timeframe: NativeTimeframe;
  observationAt: string | null;
  ownerScope: string;
  simulationId?: string | null;
  researchSnapshotId?: string | null;
  discoveryObservationId?: string | null;
};

export function useNativeIndicatorStudio(context: Context) {
  const client = useQueryClient();
  const [configuration, setConfiguration] =
    useState<StudioConfiguration | null>(null);
  const [preferenceRevision, setPreferenceRevision] = useState<number | null>(
    null,
  );
  const [dirty, setDirty] = useState(false);
  const [selectedProfile, setSelectedProfile] = useState<string | null>(null);

  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const scope = `${context.ownerScope}:${context.workspaceId}`;
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const configurationRef = useRef(configuration);
  configurationRef.current = configuration;
  const operations = useRef(new Set<AbortController>());
  const availability = useQuery({
    queryKey: ["native-studio-availability", scope],
    enabled: !!context.workspaceId,
    queryFn: async ({ signal }) =>
      unwrap(await api.studioAvailability(context.workspaceId, signal)),
    staleTime: 30_000,
    retry: false,
  });
  const enabled = availability.data?.enabled === true;
  const candleLimit = Math.min(
    configuration?.history_candles || 500,
    availability.data?.limits.history || 2000,
    2000,
  );
  const setCandleLimit = (value: number | ((previous: number) => number)) =>
    modify((current) => ({
      ...current,
      history_candles: Math.max(
        20,
        Math.min(
          2000,
          typeof value === "function" ? value(current.history_candles) : value,
        ),
      ),
    }));
  const definitions = useQuery({
    queryKey: ["native-studio-definitions", scope],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.indicatorDefinitions(context.workspaceId, signal)),
    staleTime: 300_000,
    retry: false,
  });
  const templates = useQuery({
    queryKey: ["native-studio-templates", scope],
    enabled,
    queryFn: async ({ signal }) =>
      unwrap(await api.studioTemplates(context.workspaceId, signal)),
    staleTime: 300_000,
    retry: false,
  });
  const preferences = useQuery({
    queryKey: ["native-studio-preferences", scope],
    enabled: enabled && availability.data?.can_persist,
    queryFn: async ({ signal }) =>
      unwrap(await api.studioPreferences(context.workspaceId, signal)),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const profiles = useQuery({
    queryKey: ["native-studio-profiles", scope],
    enabled: enabled && availability.data?.can_persist,
    queryFn: async ({ signal }) =>
      unwrap(await api.studioProfiles(context.workspaceId, signal)),
    retry: false,
  });

  useEffect(() => {
    operations.current.forEach((controller) => controller.abort());
    operations.current.clear();
    setConfiguration(null);
    setSelectedProfile(null);
    setPreferenceRevision(null);
    setDirty(false);
    setSaving(false);
    setError("");
    return () => operations.current.forEach((controller) => controller.abort());
  }, [scope]);

  useEffect(() => {
    if (
      dirty ||
      configuration ||
      (availability.data?.can_persist && preferences.isPending)
    )
      return;
    const persisted = preferences.data;
    const fallback = templates.data?.find(
      (item) => item.id === "clean_structure",
    )?.configuration;
    if (persisted || fallback) {
      setConfiguration(structuredClone(persisted?.configuration || fallback!));
      setPreferenceRevision(persisted?.revision ?? null);
    }
  }, [
    preferences.data,
    preferences.isPending,
    availability.data?.can_persist,
    templates.data,
    dirty,
    configuration,
  ]);

  const modify = useCallback(
    (change: (current: StudioConfiguration) => StudioConfiguration) => {
      setConfiguration((current) => {
        if (!current) return current;
        const changed = change(current);
        return changed.comparison_regime_instance_id &&
          !changed.indicators.some(
            (instance) => instance.id === changed.comparison_regime_instance_id,
          )
          ? { ...changed, comparison_regime_instance_id: null }
          : changed;
      });
      setDirty(true);
    },
    [],
  );

  const request = useMemo<NativeCalculationRequest | null>(() => {
    if (
      !enabled ||
      !configuration ||
      !context.symbolId ||
      !context.sourceId ||
      !context.observationAt ||
      !Number.isFinite(Date.parse(context.observationAt))
    )
      return null;
    return {
      workspace_id: context.workspaceId,
      symbol_id: context.symbolId,
      source_id: context.sourceId,
      timeframe: context.timeframe,
      observation_at: new Date(context.observationAt).toISOString(),
      configuration: context.simulationId
        ? { ...configuration, comparison_timeframes: [context.timeframe] }
        : configuration,
      candle_limit: candleLimit,
      warmup_candles: Math.min(
        configuration.warmup_candles,
        Math.max(0, (availability.data?.limits.history || 3000) - candleLimit),
      ),
      simulation_id: context.simulationId || null,
      research_snapshot_id: context.researchSnapshotId || null,
      discovery_observation_id: context.discoveryObservationId || null,
    };
  }, [
    enabled,
    configuration,
    context.workspaceId,
    context.symbolId,
    context.sourceId,
    context.timeframe,
    context.observationAt,
    context.simulationId,
    context.researchSnapshotId,
    context.discoveryObservationId,
    candleLimit,
    availability.data?.limits.history,
  ]);
  const requestRef = useRef(request);
  requestRef.current = request;
  const identity = request ? calculationKey(request) : "";
  useEffect(() => {
    void client.cancelQueries({
      queryKey: ["native-indicator-observation", scope],
      predicate: (query) => query.queryKey[2] !== identity,
    });
  }, [client, scope, identity]);
  const [debounced, setDebounced] = useState<NativeCalculationRequest | null>(
    null,
  );
  useEffect(() => {
    if (!request) {
      setDebounced(null);
      return;
    }
    const timer = window.setTimeout(() => setDebounced(request), 300);
    return () => window.clearTimeout(timer);
  }, [identity]);
  const debouncedIdentity = debounced ? calculationKey(debounced) : "";
  const calculation = useQuery({
    queryKey: ["native-indicator-observation", scope, debouncedIdentity],
    enabled: !!debounced && enabled && identity === debouncedIdentity,
    queryFn: async ({ signal }) => {
      if (!debounced) throw new Error("Select a historical observation first.");
      const result = unwrap(await api.calculateNative(debounced, signal));
      if (!eligibleCalculation(result, debounced))
        throw new Error(
          "Historical response does not match the selected dataset and cutoff.",
        );
      return result;
    },
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 0,
    gcTime: 120_000,
  });
  const response = useMemo(() => {
    const currentRequest = requestRef.current;
    return identity === debouncedIdentity &&
      !calculation.isFetching &&
      currentRequest &&
      calculation.data &&
      eligibleCalculation(calculation.data, currentRequest)
      ? calculation.data
      : null;
  }, [identity, debouncedIdentity, calculation.data, calculation.isFetching]);

  async function operation<T>(
    run: (controller: AbortController) => Promise<T>,
  ): Promise<T | null> {
    if (operations.current.size) return null;
    const owner = scopeRef.current;
    const controller = new AbortController();
    operations.current.add(controller);
    setSaving(true);
    setError("");
    try {
      const result = await run(controller);
      return controller.signal.aborted || owner !== scopeRef.current
        ? null
        : result;
    } catch (failure) {
      if (!controller.signal.aborted && owner === scopeRef.current)
        setError(
          failure instanceof Error
            ? failure.message
            : "Unable to save chart settings.",
        );
      return null;
    } finally {
      operations.current.delete(controller);
      if (owner === scopeRef.current) setSaving(false);
    }
  }

  function savedConfiguration(): StudioConfiguration | null {
    if (!configuration) return null;
    return {
      ...configuration,
      historical_context:
        request && !context.simulationId
          ? {
              workspace_id: request.workspace_id,
              symbol_id: request.symbol_id,
              source_id: request.source_id,
              timeframe: request.timeframe,
              observation_at: request.observation_at,
            }
          : null,
    };
  }

  async function saveLayout() {
    if (!configuration || saving) return;
    const captured = configuration;
    const layout = savedConfiguration();
    if (!layout) return;
    const saved = await operation(async (controller) =>
      unwrap(
        await api.saveStudioPreferences(
          context.workspaceId,
          layout,
          preferenceRevision,
          controller.signal,
        ),
      ),
    );
    if (saved) {
      setPreferenceRevision(saved.revision);
      if (configurationRef.current === captured) {
        setDirty(false);
        setConfiguration(saved.configuration);
      }
      client.setQueryData(["native-studio-preferences", scope], saved);
    }
  }

  async function saveProfile(name: string, updateExisting: boolean) {
    if (!configuration || saving) return;
    const existing = updateExisting
      ? profiles.data?.find((item) => item.id === selectedProfile)
      : undefined;
    const saved = await operation(async (controller) =>
      unwrap(
        await api.writeStudioProfile(
          context.workspaceId,
          name,
          savedConfiguration()!,
          existing,
          controller.signal,
        ),
      ),
    );
    if (saved) {
      setSelectedProfile(saved.id);
      await profiles.refetch();
    }
  }

  async function removeProfile(profile: StudioProfile) {
    const result = await operation(async (controller) =>
      unwrap(
        await api.deleteStudioProfile(
          context.workspaceId,
          profile,
          controller.signal,
        ),
      ),
    );
    if (result) {
      if (selectedProfile === profile.id) setSelectedProfile(null);
      await profiles.refetch();
    }
  }

  async function duplicateProfile(profile: StudioProfile, name: string) {
    const result = await operation(async (controller) =>
      unwrap(
        await api.duplicateStudioProfile(
          context.workspaceId,
          profile,
          name,
          controller.signal,
        ),
      ),
    );
    if (result) {
      setSelectedProfile(result.id);
      setConfiguration(result.configuration);
      setDirty(true);
      await profiles.refetch();
    }
  }

  async function importProfile(name: string, value: unknown) {
    if (!value || typeof value !== "object") {
      setError("Choose a valid configuration JSON object.");
      return;
    }
    const result = await operation(async (controller) =>
      unwrap(
        await api.importStudioProfile(
          context.workspaceId,
          name,
          value as StudioConfiguration,
          controller.signal,
        ),
      ),
    );
    if (result) {
      setSelectedProfile(result.id);
      setConfiguration(result.configuration);
      setDirty(true);
      await profiles.refetch();
    }
  }

  async function saveObservation() {
    if (!request || saving || !response) return null;
    const selected = calculationKey(request);
    const result = await operation(async (controller) =>
      unwrap(await api.saveNativeObservation(request, controller.signal)),
    );
    return requestRef.current && calculationKey(requestRef.current) === selected
      ? result
      : null;
  }

  function applyProfile(profile: StudioProfile) {
    setConfiguration(structuredClone(profile.configuration));
    setSelectedProfile(profile.id);
    setDirty(true);
  }

  function applyTemplate(identifier: string) {
    const found = templates.data?.find((item) => item.id === identifier);
    if (found) {
      setConfiguration(structuredClone(found.configuration));
      setSelectedProfile(null);
      setDirty(true);
    }
  }

  return {
    enabled,
    availability: availability.data,
    definitions: definitions.data || [],
    templates: templates.data || [],
    configuration,
    modify,
    profiles: profiles.data || [],
    selectedProfile,
    applyProfile,
    applyTemplate,
    saveLayout,
    saveProfile,
    removeProfile,
    duplicateProfile,
    importProfile,
    saveObservation,
    saving,
    dirty,
    request,
    response,
    active: enabled && !!context.observationAt,
    loading:
      !!request && (calculation.isFetching || identity !== debouncedIdentity),
    error:
      error ||
      calculation.error?.message ||
      definitions.error?.message ||
      preferences.error?.message ||
      "",
    setError,
    refresh: () => calculation.refetch(),
    candleLimit,
    loadOlder: () =>
      setCandleLimit((count) =>
        Math.min(count + 100, 2000, availability.data?.limits.history || 3000),
      ),
    setCandleLimit,
  };
}

export type NativeStudioState = ReturnType<typeof useNativeIndicatorStudio>;
