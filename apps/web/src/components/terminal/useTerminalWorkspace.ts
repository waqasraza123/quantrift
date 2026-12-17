"use client";

import * as scannerApi from "@/lib/research-scanner/api";
import { useNativeIndicatorStudio } from "./useNativeIndicatorStudio";
import { useNativeDrawings } from "./useNativeDrawings";
import type { ChartCandle } from "@/lib/charts/types";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { apiGet } from "@/lib/api/client";
import { researchDrawings } from "@/lib/market-research/chart";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import { listDataSources } from "@/lib/api/dataSources";
import { listLiveSubscriptions } from "@/lib/api/liveFeeds";
import { listWatchlists, listWatchlistItems } from "@/lib/api/watchlists";
import { getSignal, getAnalysisRunSignal } from "@/lib/api/signals";
import type { AnalysisRun, SymbolRead, Workspace } from "@/lib/api/types";
import {
  normalizeChartCandles,
  timeframeToMilliseconds,
} from "@/lib/charts/candles";
import { candlePage, unwrap, signalChartEvidence } from "@/lib/terminal/api";
import { parsePreferences } from "@/lib/terminal/preferences";
import {
  defaultPreferences,
  timeframes,
  toolNames,
  type Drawing,
  type DrawingTool,
  type Timeframe,
  type WorkspacePreferences,
  type TerminalChartHandle,
} from "@/lib/terminal/types";

type ResearchNote = {
  id: string;
  title: string;
  note: string;
  href: string;
  created: string;
};
const emptyDrawings: Drawing[] = [];

export function useTerminalWorkspace({
  workspace,
  selectedSymbol,
  timeframe,
  workspaces,
  symbols,
  scope,
  initialError,
  navigate,
}: {
  workspace?: Workspace;
  selectedSymbol?: SymbolRead;
  timeframe: Timeframe;
  workspaces: Workspace[];
  symbols: SymbolRead[];
  scope: string;
  initialError: string | null;
  navigate: (changes: Record<string, string | null>) => void;
}) {
  const params = useSearchParams();
  const nativeObservation = params.get("nativeObservation");
  const queryClient = useQueryClient();
  const [preferences, setPreferences] =
    useState<WorkspacePreferences>(defaultPreferences);
  const [hydrated, setHydrated] = useState(false);
  const [preferredSourceId, setPreferredSourceId] = useState("");
  const sampleWatchlistInitialized = useRef(false);
  const [search, setSearch] = useState("");
  const [marketSearch, setMarketSearch] = useState("");
  const [dialog, setDialog] = useState<
    "symbol" | "settings" | "indicatorStudio" | "shortcuts" | "save" | null
  >(null);
  const [tool, setTool] = useState<DrawingTool>("cursor");
  const [bottomTab, setBottomTab] = useState("Overview");
  const [paperLabRunId, setPaperLabRunId] = useState<string | null>(null);
  const [copilotConversationId, setCopilotConversationId] = useState<
    string | null
  >(null);
  const [nativeQuestion, setNativeQuestion] = useState<{
    snapshotId: string;
    question: string;
  } | null>(null);
  const [nativeIndicatorSettings, setNativeIndicatorSettings] = useState("");
  const [nativeEvidence, setNativeEvidence] = useState("");
  const [marketTab, setMarketTab] = useState("All markets");
  const [watchlistId, setWatchlistId] = useState("");
  const [marketLimit, setMarketLimit] = useState(60);
  const [range, setRange] = useState<{ start: number; end: number } | null>(
    null,
  );
  const [notice, setNotice] = useState(initialError || "");
  const [researchSnapshot, setResearchSnapshot] =
    useState<ResearchSnapshot | null>(null);
  const [researchFocus, setResearchFocus] = useState<{
    snapshotId: string;
    timestamp: string;
    timeframe: string;
  } | null>(null);
  const [researchOverlaysEnabled, setResearchOverlaysEnabled] = useState(false);
  const researchPreviousEnd = useRef<string | null>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [notes, setNotes] = useState<ResearchNote[]>([]);
  const [note, setNote] = useState("");
  const [redo, setRedo] = useState<Drawing[]>([]);
  const [selectedDrawing, setSelectedDrawing] = useState("");
  const chart = useRef<TerminalChartHandle>(null);
  const root = useRef<HTMLDivElement>(null);
  const storageKey = `quantrift:terminal:v1:${scope}`;

  const update = useCallback(
    (patch: Partial<WorkspacePreferences>) =>
      setPreferences((previous) => ({ ...previous, ...patch })),
    [],
  );

  useEffect(() => {
    try {
      setPreferredSourceId(localStorage.getItem(`${storageKey}:source`) || "");
      const stored = localStorage.getItem(storageKey);
      const restored = stored
        ? parsePreferences(JSON.parse(stored))
        : defaultPreferences;
      setPreferences(
        window.matchMedia("(max-width: 760px)").matches
          ? { ...restored, rightOpen: false, analystOpen: false }
          : window.matchMedia("(max-width: 1199px)").matches
            ? { ...restored, analystOpen: false }
            : restored,
      );
      const saved = JSON.parse(
        localStorage.getItem(`${storageKey}:research`) || "[]",
      ) as unknown;
      if (Array.isArray(saved))
        setNotes(
          saved
            .filter(
              (item): item is ResearchNote =>
                typeof item === "object" &&
                item !== null &&
                typeof item.id === "string" &&
                typeof item.title === "string" &&
                typeof item.note === "string" &&
                typeof item.href === "string" &&
                item.href.startsWith("/terminal?") &&
                typeof item.created === "string",
            )
            .slice(0, 100),
        );
    } catch {
      setNotice(
        "Browser storage is unavailable. Workspace preferences will last for this visit.",
      );
    }
    setHydrated(true);
  }, [storageKey]);
  useEffect(() => {
    if (!hydrated) return;
    const timer = setTimeout(() => {
      try {
        localStorage.setItem(storageKey, JSON.stringify(preferences));
      } catch {
        setNotice("Workspace preferences could not be saved in this browser.");
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [preferences, hydrated, storageKey]);
  useEffect(() => {
    let expiring = false;
    const expire = () => {
      if (expiring) return;
      expiring = true;
      setNotice("Your session expired. Returning to sign in…");
      void queryClient.cancelQueries();
      void fetch("/api/auth/expire", {
        method: "POST",
        credentials: "same-origin",
        signal: AbortSignal.timeout(3000),
      }).finally(() =>
        window.location.replace(
          `/login?${new URLSearchParams({ next: window.location.pathname + window.location.search })}`,
        ),
      );
    };
    window.addEventListener("quantrift:session-expired", expire);
    return () =>
      window.removeEventListener("quantrift:session-expired", expire);
  }, [queryClient]);
  useEffect(() => {
    const changed = () =>
      setFullscreen(document.fullscreenElement === root.current);
    document.addEventListener("fullscreenchange", changed);
    return () => document.removeEventListener("fullscreenchange", changed);
  }, []);

  const sourceQuery = useQuery({
    queryKey: ["terminal-sources", workspace?.id],
    enabled: !!workspace,
    queryFn: async () => unwrap(await listDataSources(workspace!.id)),
  });
  const sources = useMemo(() => sourceQuery.data || [], [sourceQuery.data]);
  const liveSubscriptions = useQuery({
    queryKey: ["terminal-live-subscriptions", workspace?.id, selectedSymbol?.id],
    enabled: !!workspace && !!selectedSymbol &&
      sources.some((item) => item.status === "active" && item.source_type === "websocket_live"),
    queryFn: async () => unwrap(await listLiveSubscriptions({
      workspaceId: workspace!.id,
      symbolId: selectedSymbol!.id,
    })),
    refetchInterval: 15000,
  });
  const liveSource = sources.find((item) =>
    item.status === "active" &&
    item.source_type === "websocket_live" &&
    liveSubscriptions.data?.some((subscription) =>
      subscription.status === "active" && subscription.timeframe === timeframe &&
      subscription.source_id === item.id
    )
  );
  const source =
    nativeObservation && params.get("sourceId")
      ? sources.find((item) => item.id === params.get("sourceId"))
      : sources.find((item) => item.id === params.get("sourceId")) ||
        sources.find((item) => item.id === preferredSourceId && item.provider !== "quantrift_sample") ||
        liveSource ||
        sources.find(
          (item) =>
            item.provider !== "quantrift_sample" &&
            item.source_type !== "websocket_live" && item.status === "active",
        ) ||
        sources.find((item) => item.provider === "quantrift_sample" && item.status === "active") ||
        sources[0];
  const liveChart = !nativeObservation && !params.get("endTime") &&
    source?.source_type === "websocket_live" && source.status === "active";
  useEffect(() => {
    const explicit = params.get("sourceId");
    if (explicit && source?.id === explicit) {
      try {
        localStorage.setItem(`${storageKey}:source`, explicit);
        setPreferredSourceId(explicit);
      } catch {
        return;
      }
    }
  }, [params, source?.id, storageKey]);
  useEffect(() => {
    if (!hydrated || source?.provider !== "quantrift_sample") return;
    const marker = `${storageKey}:sample-personalized`;
    try {
      if (localStorage.getItem(marker)) return;
      if (!localStorage.getItem(`${storageKey}:research`)) {
        const examples: ResearchNote[] = [
          {
            id: "starter-research-v1",
            title: "Sample: chart research",
            created: new Date().toISOString(),
            note: "Sample research on synthetic market history. Compare the candles with the calculated indicators, inspect the saved signal evidence, and review its observed outcome. Replace this note with your own observations.",
            href: `/terminal?${new URLSearchParams({ workspaceId: workspace?.id || "", symbolId: selectedSymbol?.id || "", sourceId: source.id, timeframe })}`,
          },
        ];
        localStorage.setItem(
          `${storageKey}:research`,
          JSON.stringify(examples),
        );
        setNotes(examples);
      }
      setPreferences((previous) =>
        previous.favorites.length
          ? previous
          : {
              ...previous,
              favorites: symbols
                .filter((item) => ["BTCUSDT", "ETHUSDT"].includes(item.symbol))
                .map((item) => item.id),
            },
      );
      localStorage.setItem(marker, "1");
    } catch {
      return;
    }
  }, [
    hydrated,
    source,
    storageKey,
    workspace?.id,
    selectedSymbol?.id,
    timeframe,
    symbols,
  ]);
  const researchScope = `${workspace?.id}:${selectedSymbol?.id}:${source?.id}`;
  useEffect(() => {
    setResearchSnapshot(null);
    setResearchFocus(null);
    setResearchOverlaysEnabled(false);
    researchPreviousEnd.current = null;
  }, [researchScope]);
  const scopedResearch =
    researchSnapshot &&
    researchSnapshot.snapshot.workspace_id === workspace?.id &&
    researchSnapshot.snapshot.symbol_id === selectedSymbol?.id &&
    researchSnapshot.snapshot.source_id === source?.id &&
    (!nativeObservation ||
      Date.parse(researchSnapshot.snapshot.observation_at) ===
        Date.parse(nativeObservation))
      ? researchSnapshot
      : null;
  const researchLines = useMemo(
    () =>
      researchOverlaysEnabled
        ? researchDrawings(scopedResearch, timeframe)
        : [],
    [scopedResearch, researchOverlaysEnabled, timeframe],
  );
  const contextKey = `${selectedSymbol?.id}:${source?.id || "default"}:${timeframe}`;
  const drawings = preferences.drawings[contextKey] || emptyDrawings;
  useEffect(() => {
    setNativeQuestion(null);
    setNativeEvidence("");
    setRedo([]);
    setSelectedDrawing("");
    setTool("cursor");
    setRange(null);
  }, [contextKey, nativeObservation]);

  const context = useMemo(
    () => ({
      workspaceId: workspace?.id || "",
      symbolId: selectedSymbol?.id || "",
      sourceId: source?.id || "",
      timeframe,
    }),
    [workspace?.id, selectedSymbol?.id, source?.id, timeframe],
  );
  const nativeTimeframeInvalid =
    !!params.get("timeframe") &&
    !timeframes.some((item) => item === params.get("timeframe"));
  const nativeStudio = useNativeIndicatorStudio({
    ...context,
    ownerScope: scope,
    discoveryObservationId: params.get("researchDiscovery"),
    researchSnapshotId:
      scopedResearch?.snapshot.native_indicator_evidence?.configuration
        .timeframe === timeframe
        ? scopedResearch.id
        : null,
    observationAt:
      bottomTab === "Paper Lab" || nativeTimeframeInvalid
        ? null
        : nativeObservation,
  });
  const nativeActive = !!params.get("nativeObservation");
  useEffect(() => {
    const action = params.get("researchAction");
    if (["Copilot", "Experiments", "Paper Lab"].includes(action || "")) {
      setBottomTab(action!);
      update({ bottomOpen: true });
    }
  }, [params, workspace?.id, update]);
  const discoveryId = params.get("researchDiscovery");
  const discovery = useQuery({
    queryKey: ["terminal-scanner-context", scope, workspace?.id, discoveryId],
    enabled: nativeActive && !!workspace && !!discoveryId,
    queryFn: async ({ signal }) =>
      unwrap(
        await scannerApi.researchObservation(
          workspace!.id,
          discoveryId!,
          signal,
        ),
      ),
    retry: false,
  });
  const restoredDiscovery = useRef("");
  useEffect(() => {
    const item = discovery.data;
    const key = `${scope}:${workspace?.id}:${discoveryId}:${nativeObservation}`;
    if (!nativeActive || !discoveryId) {
      restoredDiscovery.current = "";
      return;
    }
    if (
      !nativeActive ||
      !item ||
      !nativeStudio.configuration ||
      !nativeStudio.enabled ||
      restoredDiscovery.current === key
    )
      return;
    if (
      item.observation.source_id !== source?.id ||
      item.observation.symbol_id !== selectedSymbol?.id
    )
      return;
    restoredDiscovery.current = key;
    nativeStudio.modify(() => item.configuration);
    const action = params.get("researchAction");
    if (["Copilot", "Experiments", "Paper Lab"].includes(action || "")) {
      setBottomTab(action!);
      update({ bottomOpen: true });
    }
  }, [
    scope,
    workspace?.id,
    discoveryId,
    nativeObservation,
    nativeActive,
    discovery.data,
    nativeStudio.configuration,
    nativeStudio.enabled,
    nativeStudio.modify,
    source?.id,
    selectedSymbol?.id,
    params,
    update,
  ]);
  useEffect(() => {
    const snapshotId =
      discovery.data?.observation.snapshot_id ||
      params.get("researchSnapshotId");
    if (!workspace || !nativeActive || !snapshotId) return;
    const controller = new AbortController();
    void apiGet<ResearchSnapshot>(`/market-research/snapshots/${snapshotId}`, {
      signal: controller.signal,
      query: { workspace_id: workspace.id },
    }).then((result) => {
      if (controller.signal.aborted) return;
      if (!result.ok) {
        setNotice(result.error.message);
        return;
      }
      const record = result.data;
      if (
        record.snapshot.workspace_id !== workspace.id ||
        record.snapshot.symbol_id !== selectedSymbol?.id ||
        record.snapshot.source_id !== source?.id ||
        Date.parse(record.snapshot.observation_at) !==
          Date.parse(nativeObservation || "")
      )
        return;
      setResearchSnapshot(record);
      if (params.get("researchAction") === "Copilot") {
        setNativeQuestion({
          snapshotId: record.id,
          question:
            "Explain the saved historical scanner observation, native indicator evidence, timeframe disagreements and data-quality limitations.",
        });
      }
    });
    return () => controller.abort();
  }, [
    workspace?.id,
    selectedSymbol?.id,
    source?.id,
    nativeActive,
    nativeObservation,
    discovery.data,
    params,
  ]);

  const nativeDrawings = useNativeDrawings({
    ...context,
    ownerScope: scope,
    observationAt: params.get("nativeObservation"),
    enabled: nativeActive,
    canPersist: nativeStudio.availability?.can_persist === true,
    maxDrawings: nativeStudio.availability?.limits.drawings || 200,
  });
  useEffect(() => {
    if (nativeActive && nativeStudio.configuration)
      update({
        theme: nativeStudio.configuration.theme,
        chartType: nativeStudio.configuration.chart_type,
      });
  }, [
    nativeActive,
    nativeStudio.configuration?.theme,
    nativeStudio.configuration?.chart_type,
    update,
  ]);
  const saveNativeResearchObservation = async () => {
    const saved = await nativeStudio.saveObservation();
    if (saved) {
      setResearchSnapshot(saved);
      setNotice("Saved immutable native historical observation.");
    }
    return saved;
  };
  const explainNative = async (question: string) => {
    const saved = await saveNativeResearchObservation();
    if (!saved) return;
    setNativeQuestion({ snapshotId: saved.id, question });
    setBottomTab("Copilot");
    update({ bottomOpen: true });
  };
  const enabled = !!(
    !nativeActive &&
    context.workspaceId &&
    context.symbolId &&
    context.sourceId &&
    bottomTab !== "Paper Lab"
  );
  const recent = useQuery({
    queryKey: ["terminal-recent", context, params.get("endTime"), liveChart],
    enabled,
    queryFn: ({ signal }) =>
      candlePage(
        context,
        params.get("endTime") &&
          Number.isFinite(Date.parse(params.get("endTime")!))
          ? new Date(Date.parse(params.get("endTime")!) + 1).toISOString()
          : undefined,
        signal,
        liveChart,
      ),
    refetchInterval:
      params.get("endTime") || source?.provider === "quantrift_sample"
        ? false
        : liveChart ? 3000 : 15000,
    refetchIntervalInBackground: false,
  });
  const anchor = useRef<{ key: string; timestamp: string | undefined }>({
    key: "",
    timestamp: undefined,
  });
  const dataKey = JSON.stringify([context, params.get("endTime")]);
  if (anchor.current.key !== dataKey)
    anchor.current = { key: dataKey, timestamp: undefined };
  if (!anchor.current.timestamp && recent.data?.length)
    anchor.current.timestamp = recent.data[0].timestamp;
  const older = useInfiniteQuery({
    queryKey: ["terminal-history", context, params.get("endTime")],
    enabled: false,
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      candlePage(context, pageParam || anchor.current.timestamp, signal),
    getNextPageParam: (page, pages) =>
      page.length > 0 && pages.length < 10 ? page[0].timestamp : undefined,
  });
  const loadOlder = useCallback(() => {
    if (nativeActive) {
      nativeStudio.loadOlder();
      return;
    }
    if (
      anchor.current.timestamp &&
      !older.isFetching &&
      (!older.data || older.hasNextPage) &&
      (older.data?.pages.length || 0) < 10
    )
      void older.fetchNextPage();
  }, [older, nativeActive, nativeStudio.loadOlder]);
  const candles = useMemo<ChartCandle[]>(() => {
    if (nativeActive)
      return (nativeStudio.response?.candles || []).map((candle) => ({
        id: candle.id,
        timestamp: candle.timestamp,
        open: Number(candle.open),
        high: Number(candle.high),
        low: Number(candle.low),
        close: Number(candle.close),
        volume: candle.volume === null ? null : Number(candle.volume),
        isFinal: true,
        qualityScore: null,
      }));
    const unique = new Map(
      [...(older.data?.pages.flat() || []), ...(recent.data || [])].map(
        (candle) => [candle.timestamp, candle],
      ),
    );
    return normalizeChartCandles([...unique.values()]);
  }, [older.data, recent.data, nativeActive, nativeStudio.response]);
  const latest = candles.at(-1);
  const runs = useQuery({
    queryKey: ["terminal-runs", context],
    enabled:
      !nativeActive &&
      bottomTab !== "Paper Lab" &&
      !!workspace &&
      !!selectedSymbol,
    queryFn: async () =>
      unwrap(
        await apiGet<AnalysisRun[]>("/analysis-runs", {
          query: {
            workspace_id: workspace!.id,
            symbol_id: selectedSymbol!.id,
            timeframe,
            limit: 25,
          },
        }),
      ),
  });
  const matchingRuns = (nativeActive ? [] : runs.data || []).filter(
    (run) =>
      run.timeframe === timeframe && (!source || run.source_id === source.id),
  );
  const selectedRun =
    matchingRuns.find((run) => run.id === params.get("analysisRunId")) ||
    matchingRuns.find((run) => run.status === "completed") ||
    matchingRuns[0];
  const signalId = params.get("signalId");
  const signalQuery = useQuery({
    queryKey: ["terminal-signal", context, signalId ? "signal" : "run", signalId || selectedRun?.id],
    enabled:
      !nativeActive &&
      bottomTab !== "Paper Lab" &&
      (!!signalId || !!selectedRun),
    queryFn: async () => {
      const result = unwrap(
        await (signalId
          ? getSignal(signalId)
          : getAnalysisRunSignal(selectedRun!.id)),
      );
      if (
        result.signal.workspace_id !== context.workspaceId ||
        result.signal.symbol_id !== context.symbolId ||
        result.signal.timeframe !== timeframe
      )
        return null;
      return result;
    },
  });
  const classification =
    nativeActive || bottomTab === "Paper Lab" ? null : signalQuery.data || null;
  const evidence = useQuery({
    queryKey: ["terminal-evidence", context, classification?.signal.id],
    enabled: !!classification,
    queryFn: () => signalChartEvidence(classification!, selectedRun),
  });
  const zones = useMemo(
    () =>
      evidence.data?.analysisRun?.source_id === source?.id
        ? evidence.data?.overlays.zones || []
        : [],
    [evidence.data, source?.id],
  );
  useEffect(() => {
    const analysisSource = evidence.data?.analysisRun?.source_id;
    if (
      params.get("signalId") &&
      !params.get("sourceId") &&
      analysisSource &&
      sources.some((item) => item.id === analysisSource)
    ) {
      const next = new URLSearchParams(params.toString());
      next.set("sourceId", analysisSource);
      window.history.replaceState(null, "", `/terminal?${next}`);
    }
  }, [evidence.data, params, sources]);
  const watchlists = useQuery({
    queryKey: ["terminal-watchlists", workspace?.id],
    enabled: !!workspace,
    queryFn: async () => unwrap(await listWatchlists(workspace!.id)),
  });
  useEffect(() => {
    const sample = watchlists.data?.find(
      (item) => item.metadata_json.sample === true,
    );
    if (
      source?.provider === "quantrift_sample" &&
      sample &&
      !sampleWatchlistInitialized.current
    ) {
      sampleWatchlistInitialized.current = true;
      setWatchlistId(sample.id);
    }
  }, [source?.provider, watchlists.data]);
  const watchlistItems = useQuery({
    queryKey: ["terminal-watchlist-items", workspace?.id, watchlistId],
    enabled: !!watchlistId,
    queryFn: async () => unwrap(await listWatchlistItems(watchlistId)),
  });
  const filteredSymbols = symbols.filter(
    (symbol) =>
      `${symbol.symbol} ${symbol.display_name}`
        .toLowerCase()
        .includes(marketSearch.toLowerCase()) &&
      (marketTab !== "Favorites" ||
        preferences.favorites.includes(symbol.id)) &&
      (!watchlistId ||
        watchlistItems.data?.some((item) => item.symbol_id === symbol.id)),
  );
  const selectSymbol = (symbol: SymbolRead) => {
    navigate({
      symbolId: symbol.id,
      workspaceId: workspace?.id || null,
      signalId: null,
      analysisRunId: null,
      endTime: null,
    });
    setDialog(null);
    setSearch("");
  };
  const setDrawings = useCallback(
    (items: Drawing[]) =>
      setPreferences((previous) => ({
        ...previous,
        drawings: { ...previous.drawings, [contextKey]: items },
      })),
    [contextKey],
  );
  const undoDrawing = useCallback(() => {
    if (nativeActive) {
      void nativeDrawings.undo();
      return;
    }
    if (drawings.length) {
      setRedo((previous) => [...previous, drawings.at(-1)!]);
      setDrawings(drawings.slice(0, -1));
    }
  }, [drawings, setDrawings, nativeActive, nativeDrawings.undo]);
  const redoDrawing = () => {
    if (nativeActive) {
      void nativeDrawings.redo();
      return;
    }
    if (redo.length) {
      setDrawings([...drawings, redo.at(-1)!]);
      setRedo(redo.slice(0, -1));
    }
  };
  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await root.current?.requestFullscreen();
    } catch {
      setNotice("Fullscreen is unavailable in this browser.");
    }
  };
  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if (
        event.target instanceof HTMLElement &&
        event.target.closest(
          "input,textarea,select,[contenteditable=true],dialog",
        )
      )
        return;
      if (event.key === "Escape") {
        setTool("cursor");
        setMenu(null);
      }
      if (event.key === "/") {
        event.preventDefault();
        setDialog("symbol");
      }
      if (event.key.toLowerCase() === "a" && !event.metaKey && !event.ctrlKey)
        setPreferences((previous) => ({
          ...previous,
          analystOpen: !previous.analystOpen,
        }));
      if (event.key.toLowerCase() === "f" && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
        void toggleFullscreen();
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redoDrawing();
        else undoDrawing();
      }
      if (
        (event.key === "Delete" || event.key === "Backspace") &&
        (nativeActive ? nativeDrawings.selected : selectedDrawing)
      ) {
        event.preventDefault();
        if (nativeActive) {
          const selected = nativeDrawings.drawings.find(
            (item) => item.id === nativeDrawings.selected,
          );
          if (selected && !selected.locked)
            void nativeDrawings.update(selected, { deleted: true });
          return;
        }
        setDrawings(
          drawings.filter((drawing) => drawing.id !== selectedDrawing),
        );
        setSelectedDrawing("");
      }
      if (event.key === "?") setDialog("shortcuts");
    };
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  }, [undoDrawing, selectedDrawing, drawings, setDrawings]);
  const saveNote = () => {
    const saved: ResearchNote = {
      id: crypto.randomUUID(),
      title: `${selectedSymbol?.symbol || "Market"} · ${timeframe}`,
      note: note.trim(),
      href: `/terminal?${new URLSearchParams({ workspaceId: workspace?.id || "", symbolId: selectedSymbol?.id || "", sourceId: source?.id || "", timeframe, ...(params.get("signalId") ? { signalId: params.get("signalId")! } : {}), ...(nativeActive ? { nativeObservation: params.get("nativeObservation")! } : latest ? { endTime: latest.timestamp } : {}) })}`,
      created: new Date().toISOString(),
    };
    const next = [saved, ...notes].slice(0, 100);
    try {
      localStorage.setItem(`${storageKey}:research`, JSON.stringify(next));
      setNotes(next);
      setNote("");
      setDialog(null);
      setBottomTab("Research");
      update({ bottomOpen: true });
      setNotice("Research saved in this browser.");
    } catch {
      setNotice(
        "Research could not be saved. Your note is still available in the dialog.",
      );
    }
  };
  const onRange = useCallback(
    (start: number, end: number) =>
      setRange((previous) =>
        previous?.start === start && previous.end === end
          ? previous
          : { start, end },
      ),
    [],
  );
  const onInspect = useCallback((id: string) => {
    setSelectedDrawing(id);
    setBottomTab(id.startsWith("research:") ? "Intelligence" : "Evidence");
    setPreferences((previous) => ({ ...previous, bottomOpen: true }));
  }, []);
  const error =
    nativeActive &&
    (nativeTimeframeInvalid ||
      !workspace ||
      (!!params.get("symbolId") && !selectedSymbol) ||
      (!!params.get("sourceId") && sourceQuery.isSuccess && !source))
      ? new Error(
          "The requested historical workspace, symbol, source or timeframe is unavailable. Select an authorized dataset and supported timeframe.",
        )
      : nativeActive
        ? nativeStudio.error
          ? new Error(nativeStudio.error)
          : sourceQuery.error
        : recent.error || sourceQuery.error;
  const priceChange =
    latest && candles.length > 1 ? latest.close - candles.at(-2)!.close : null;
  const percentage =
    priceChange !== null && candles.at(-2)
      ? (priceChange / candles.at(-2)!.close) * 100
      : null;
  const price = (value: number) =>
    value.toLocaleString(undefined, {
      maximumFractionDigits: Math.min(10, selectedSymbol?.price_precision ?? 2),
    });
  const fresh =
    latest &&
    Date.now() - Date.parse(latest.timestamp) <
      (timeframeToMilliseconds(timeframe) || 3600000) * 2;
  const tools = (Object.keys(toolNames) as DrawingTool[]).filter(
    (item) => nativeActive || !["ruler", "text"].includes(item),
  );

  return {
    nativeStudio,
    saveNativeResearchObservation,
    nativeIndicatorSettings,
    setNativeIndicatorSettings,
    nativeActive,
    nativeDrawings,
    nativeEvidence,
    setNativeEvidence,
    nativeQuestion,
    setNativeQuestion,
    explainNative,
    paperLabRunId,
    setPaperLabRunId,
    copilotConversationId,
    setCopilotConversationId,
    scannerObservation: discovery.data || null,
    researchSnapshot: scopedResearch,
    researchFocus,
    setResearchFocus,
    researchPreviousEnd,
    setResearchSnapshot,
    researchOverlaysEnabled,
    setResearchOverlaysEnabled,
    researchLines,
    workspace,
    selectedSymbol,
    timeframe,
    workspaces,
    symbols,
    scope,
    navigate,
    params,
    preferences,
    setPreferences,
    hydrated,
    search,
    setSearch,
    marketSearch,
    setMarketSearch,
    dialog,
    setDialog,
    tool,
    setTool,
    bottomTab,
    setBottomTab,
    marketTab,
    setMarketTab,
    watchlistId,
    setWatchlistId,
    marketLimit,
    setMarketLimit,
    range,
    notice,
    setNotice,
    fullscreen,
    menu,
    setMenu,
    notes,
    setNotes,
    note,
    setNote,
    redo,
    setRedo,
    selectedDrawing,
    setSelectedDrawing,
    chart,
    root,
    storageKey,
    contextKey,
    drawings,
    update,
    sourceQuery,
    sources,
    source,
    liveChart,
    context,
    enabled,
    recent,
    older,
    loadOlder,
    candles,
    latest,
    runs,
    matchingRuns,
    selectedRun,
    signalQuery,
    classification,
    evidence,
    zones,
    watchlists,
    watchlistItems,
    filteredSymbols,
    selectSymbol,
    setDrawings,
    undoDrawing,
    redoDrawing,
    toggleFullscreen,
    saveNote,
    onRange,
    onInspect,
    error,
    priceChange,
    percentage,
    price,
    fresh,
    tools,
  };
}

export type TerminalWorkspaceState = ReturnType<typeof useTerminalWorkspace>;
