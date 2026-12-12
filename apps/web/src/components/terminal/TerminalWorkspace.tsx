"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { IndicatorStudioDialog } from "./IndicatorStudioDialog";
import { NativeObservationToolbar } from "./NativeObservationToolbar";
import { NativeIntelligenceDashboard } from "./NativeIntelligenceDashboard";
import { NativeIndicatorLegend } from "./NativeIndicatorLegend";
import { NativeDrawingInspector } from "./NativeDrawingInspector";
import { PaperLabPanel } from "./PaperLabPanel";
import { useSearchParams } from "next/navigation";
import { useState, type CSSProperties } from "react";
import {
  QueryCache,
  MutationCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { StarterContentGate } from "@/components/onboarding/StarterContentGate";
import { BrandMark } from "@/components/brand/BrandMark";
import { switchWorkspace } from "@/lib/api/billing";
import { getPublicEnv } from "@/config/env";
import type { SymbolRead, Workspace } from "@/lib/api/types";
import { changesHistoricalContext } from "@/lib/research-scanner/identity";
import { TerminalApiError } from "@/lib/terminal/api";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import {
  timeframes,
  toolNames,
  type Timeframe,
  type WorkspacePreferences,
} from "@/lib/terminal/types";
import { Icon } from "./Icon";
import { ResizeHandle } from "./ResizeHandle";
import { AnalystPanel } from "./AnalystPanel";
import { useTerminalWorkspace } from "./useTerminalWorkspace";
import { MarketPanel } from "./MarketPanel";
import { AnalysisPanel } from "./AnalysisPanel";
import { WorkspaceDialogs } from "./WorkspaceDialogs";

const Chart = dynamic(
  () =>
    import("./ResearchTerminalChart").then(
      (module) => module.ResearchTerminalChart,
    ),
  {
    ssr: false,
    loading: () => (
      <div className="qt-chart-loading" role="status">
        Loading chart engine…
      </div>
    ),
  },
);
type Props = {
  workspaces: Workspace[];
  symbols: SymbolRead[];
  userId: string;
  initialError: string | null;
};

export function TerminalWorkspace(props: Props) {
  const [client] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({
          onError: (error) => {
            if (
              error instanceof TerminalApiError &&
              error.status === 401 &&
              getPublicEnv().authMode === "session"
            )
              window.dispatchEvent(new Event("quantrift:session-expired"));
          },
        }),
        mutationCache: new MutationCache({
          onError: (error) => {
            if (
              error instanceof TerminalApiError &&
              error.status === 401 &&
              getPublicEnv().authMode === "session"
            )
              window.dispatchEvent(new Event("quantrift:session-expired"));
          },
        }),
        defaultOptions: {
          queries: {
            retry: false,
            staleTime: 30000,
            gcTime: 300000,
            refetchOnWindowFocus: false,
          },
          mutations: { retry: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <Workspace {...props} />
    </QueryClientProvider>
  );
}

function Workspace({ workspaces, symbols, userId, initialError }: Props) {
  const params = useSearchParams();
  const workspace =
    params.get("nativeObservation") && params.get("workspaceId")
      ? workspaces.find((item) => item.id === params.get("workspaceId"))
      : workspaces.find((item) => item.id === params.get("workspaceId")) ||
        workspaces[0];
  const selectedSymbol =
    params.get("nativeObservation") && params.get("symbolId")
      ? symbols.find((item) => item.id === params.get("symbolId"))
      : symbols.find((item) => item.id === params.get("symbolId")) ||
        symbols.find((item) => item.market_type === "crypto") ||
        symbols[0];
  const timeframe = (timeframes.find(
    (item) => item === params.get("timeframe"),
  ) || "1h") as Timeframe;
  const scope = `${userId}:${workspace?.id || "none"}`;
  return (
    <StarterContentGate workspaceId={workspace?.id} terminal>
      <WorkspaceContent
        key={scope}
        workspace={workspace}
        selectedSymbol={selectedSymbol}
        timeframe={timeframe}
        workspaces={workspaces}
        symbols={symbols}
        scope={scope}
        initialError={initialError}
        navigate={(changes) => {
          const next = new URLSearchParams(params.toString());
          if (changesHistoricalContext(next, changes)) {
            for (const name of [
              "researchDiscovery",
              "researchSnapshotId",
              "researchAction",
              "researchExperimentId",
            ])
              next.delete(name);
          }
          Object.entries(changes).forEach(([key, value]) => {
            if (value) next.set(key, value);
            else next.delete(key);
          });
          window.history.pushState(null, "", `/terminal?${next}`);
        }}
      />
    </StarterContentGate>
  );
}

function WorkspaceContent(props: Parameters<typeof useTerminalWorkspace>[0]) {
  const state = useTerminalWorkspace(props);
  const {
    nativeStudio,
    nativeActive,
    nativeDrawings,
    workspace,
    selectedSymbol,
    timeframe,
    workspaces,
    navigate,
    preferences,
    hydrated,
    setDialog,
    tool,
    setTool,
    setBottomTab,
    range,
    notice,
    setNotice,
    fullscreen,
    menu,
    setMenu,
    redo,
    setRedo,
    selectedDrawing,
    setSelectedDrawing,
    chart,
    root,
    contextKey,
    drawings,
    update,
    sourceQuery,
    sources,
    source,
    enabled,
    recent,
    older,
    loadOlder,
    candles,
    latest,
    classification,
    evidence,
    zones,
    setDrawings,
    undoDrawing,
    redoDrawing,
    toggleFullscreen,
    onRange,
    onInspect,
    error,
    priceChange,
    percentage,
    price,
    fresh,
    tools,
  } = state;
  if (state.bottomTab === "Paper Lab")
    return (
      <div
        ref={root}
        className="qt-terminal qt-paper-lab-terminal"
        data-terminal-theme={preferences.theme}
      >
        <PaperLabPanel state={state} />
      </div>
    );
  return (
    <div
      ref={root}
      className="qt-terminal"
      data-terminal-theme={preferences.theme}
      style={
        {
          "--qt-right-width": `${preferences.rightWidth}px`,
          "--qt-ai-width": `${preferences.analystWidth}px`,
          "--qt-bottom-height": `${preferences.bottomHeight}px`,
        } as CSSProperties
      }
    >
      <header className="qt-topbar">
        <Link href="/" className="qt-brand" aria-label="QuantRift home">
          <BrandMark className="h-6 w-6" />
          <span>
            QuantRift<span className="qt-brand-dot">.</span>
          </span>
        </Link>
        <nav aria-label="Terminal navigation" className="qt-main-nav">
          <Link className="is-active" href="/terminal">
            Terminal
          </Link>
          <Link
            href={`/terminal/research-scanner?workspaceId=${workspace?.id || ""}`}
          >
            Research discovery
          </Link>
          <Link href={`/scanner?workspaceId=${workspace?.id || ""}`}>
            Scanner
          </Link>
          <Link href={`/triage?workspaceId=${workspace?.id || ""}`}>
            Setups
          </Link>
          <Link href={`/journal?workspaceId=${workspace?.id || ""}`}>
            Journal
          </Link>
          <details className="qt-more">
            <summary>
              More <Icon name="down" size={12} />
            </summary>
            <div>
              <Link href="/command-center">Overview</Link>
              <Link href="/dashboard">Markets</Link>
              <Link href="/data/onboarding">Market data</Link>
              <Link href="/account">Account</Link>
              <Link href="/billing">Plan & billing</Link>
            </div>
          </details>
        </nav>
        <div className="qt-topbar-end">
          <span className="qt-workspace-label">WORKSPACE</span>
          <select
            aria-label="Workspace"
            value={workspace?.id || ""}
            onChange={async (event) => {
              const id = event.target.value;
              if (getPublicEnv().authMode === "session") {
                const result = await switchWorkspace(id);
                if (!result.ok) {
                  setNotice(result.error.message);
                  return;
                }
              }
              window.location.assign(
                `/terminal?${new URLSearchParams({ workspaceId: id })}`,
              );
            }}
          >
            {!workspaces.length && <option value="">No workspace</option>}
            {workspaces.map((item) => (
              <option value={item.id} key={item.id}>
                {item.name}
              </option>
            ))}
          </select>
          <button
            className="qt-icon-button"
            title="Keyboard shortcuts (?)"
            aria-label="Keyboard shortcuts"
            onClick={() => setDialog("shortcuts")}
          >
            <Icon name="help" size={17} />
          </button>
          <Link
            href="/account"
            className="qt-avatar"
            aria-label="Account settings"
          >
            Q
          </Link>
        </div>
      </header>
      <div className="qt-toolbar" role="toolbar" aria-label="Chart controls">
        <button
          className="qt-symbol-control"
          onClick={() => setDialog("symbol")}
        >
          <Icon name="search" size={16} />
          <strong>{selectedSymbol?.symbol || "Search markets"}</strong>
          <Icon name="down" size={12} />
        </button>
        <span className="qt-toolbar-divider" />
        <div className="qt-timeframes" aria-label="Chart timeframe">
          {timeframes.map((item) => (
            <button
              key={item}
              className={timeframe === item ? "is-active" : ""}
              aria-pressed={timeframe === item}
              onClick={() =>
                navigate({
                  timeframe: item,
                  signalId: null,
                  analysisRunId: null,
                  endTime: null,
                })
              }
            >
              {item}
            </button>
          ))}
        </div>
        <span className="qt-toolbar-divider" />
        <select
          className="qt-chart-type"
          aria-label="Chart type"
          value={preferences.chartType}
          onChange={(event) => {
            const chartType = event.target
              .value as WorkspacePreferences["chartType"];
            update({ chartType });
            if (nativeActive)
              nativeStudio.modify((current) => ({
                ...current,
                chart_type: chartType,
              }));
          }}
        >
          <option value="candles">Candles</option>
          <option value="bars">OHLC bars</option>
          <option value="line">Line</option>
          <option value="area">Area</option>
        </select>
        <button
          className="qt-toolbar-button"
          aria-label="Indicators"
          onClick={() =>
            setDialog(nativeActive ? "indicatorStudio" : "settings")
          }
        >
          <Icon name="settings" size={16} />
          <span>Indicators</span>
        </button>
        {nativeActive && (
          <select
            aria-label="Chart layout template"
            value=""
            onChange={(event) => {
              if (event.target.value)
                nativeStudio.applyTemplate(event.target.value);
            }}
          >
            <option value="">Layout templates</option>
            {nativeStudio.templates.map((template) => (
              <option key={template.id} value={template.id}>
                {template.name}
              </option>
            ))}
          </select>
        )}
        <div className="qt-toolbar-spacer" />
        <button
          className="qt-toolbar-button qt-ai-toggle"
          aria-pressed={preferences.analystOpen}
          onClick={() => update({ analystOpen: !preferences.analystOpen })}
        >
          <Icon name="ai" size={16} />
          <span>{nativeActive ? "Intelligence" : "AI Analyst"}</span>
        </button>
        <button
          className="qt-icon-button"
          onClick={() => chart.current?.screenshot()}
          title="Download chart image"
          aria-label="Download chart image"
          disabled={!candles.length}
        >
          <Icon name="screenshot" />
        </button>
        <button
          className="qt-icon-button"
          aria-label="Toggle theme"
          title="Toggle dark / light theme"
          onClick={() => {
            const theme = preferences.theme === "dark" ? "light" : "dark";
            update({ theme });
            if (nativeStudio.enabled)
              nativeStudio.modify((current) => ({ ...current, theme }));
          }}
        >
          <Icon name={preferences.theme === "dark" ? "sun" : "moon"} />
        </button>
        <button
          className="qt-icon-button"
          aria-label="Toggle market panel"
          title="Watchlist & market details"
          aria-pressed={preferences.rightOpen}
          onClick={() => update({ rightOpen: !preferences.rightOpen })}
        >
          <Icon name="panel" />
        </button>
        <button
          className="qt-icon-button"
          aria-label="Fullscreen chart workspace"
          title="Fullscreen (F)"
          onClick={() => void toggleFullscreen()}
        >
          <Icon name="fullscreen" />
        </button>
        <button className="qt-save-button" onClick={() => setDialog("save")}>
          <Icon name="save" size={15} />
          <span>Save research</span>
        </button>
      </div>
      <NativeObservationToolbar state={state} />
      {nativeActive && !nativeStudio.enabled && (
        <div className="qt-banner" role="status">
          Native historical Studio is disabled or unavailable.{" "}
          <button onClick={() => navigate({ nativeObservation: null })}>
            Exit historical view
          </button>
        </div>
      )}
      {notice && (
        <div className="qt-banner" role="status">
          <span>{notice}</span>
          <button
            className="qt-icon-button"
            onClick={() => setNotice("")}
            aria-label="Dismiss message"
          >
            <Icon name="close" size={14} />
          </button>
        </div>
      )}
      {state.researchSnapshot && state.researchOverlaysEnabled && (
        <div className="qt-banner" role="status">
          Historical research cutoff:{" "}
          {new Date(
            state.researchSnapshot.snapshot.observation_at,
          ).toISOString()}
          . Pivot links describe observations, not order instructions.
        </div>
      )}
      <main className="qt-main">
        <aside
          hidden={
            nativeActive &&
            nativeStudio.configuration?.toolbar_visible === false
          }
          className="qt-drawing-toolbar"
          aria-label="Drawing tools"
        >
          {tools.map((item) => (
            <button
              key={item}
              className={`qt-icon-button ${tool === item ? "is-active" : ""}`}
              onClick={() => setTool(item)}
              title={toolNames[item]}
              aria-label={toolNames[item]}
              aria-pressed={tool === item}
            >
              <Icon name={item} size={20} />
            </button>
          ))}
          <span className="qt-drawing-divider" />
          <button
            className="qt-icon-button"
            aria-label="Undo drawing"
            title="Undo drawing (Ctrl / Cmd Z)"
            onClick={undoDrawing}
            disabled={nativeActive ? !nativeDrawings.canUndo : !drawings.length}
          >
            <Icon name="undo" />
          </button>
          <button
            className="qt-icon-button"
            aria-label="Redo drawing"
            title="Redo drawing"
            onClick={redoDrawing}
            disabled={nativeActive ? !nativeDrawings.canRedo : !redo.length}
          >
            <Icon name="redo" />
          </button>
          <button
            className="qt-icon-button"
            aria-label="Delete selected drawing"
            title="Delete selected drawing"
            disabled={
              nativeActive
                ? !nativeDrawings.drawings.some(
                    (item) =>
                      item.id === nativeDrawings.selected &&
                      !item.locked &&
                      !item.deleted,
                  )
                : !drawings.some((item) => item.id === selectedDrawing)
            }
            onClick={() => {
              if (nativeActive) {
                const selected = nativeDrawings.drawings.find(
                  (item) => item.id === nativeDrawings.selected,
                );
                if (selected)
                  void nativeDrawings.update(selected, { deleted: true });
                return;
              }
              setDrawings(
                drawings.filter((item) => item.id !== selectedDrawing),
              );
              setSelectedDrawing("");
            }}
          >
            <Icon name="trash" />
          </button>
          <div className="qt-toolbar-spacer" />
          <button
            className="qt-icon-button"
            aria-label="Fit chart to data"
            title="Fit chart to data"
            onClick={() => chart.current?.fit()}
          >
            <Icon name="fullscreen" />
          </button>
        </aside>
        <div className="qt-center">
          <section
            className="qt-chart-workspace"
            aria-label={`${selectedSymbol?.symbol || "Market"} chart`}
            onContextMenu={(event) => {
              if (event.target instanceof HTMLCanvasElement) {
                event.preventDefault();
                setMenu({
                  x: Math.min(event.clientX, window.innerWidth - 220),
                  y: Math.min(event.clientY, window.innerHeight - 180),
                });
              }
            }}
          >
            <div className="qt-chart-heading">
              <div>
                <h1>
                  {selectedSymbol?.display_name || "Your market workspace"}
                  <span>
                    · {timeframe} · {source?.name || "Select a data source"}
                  </span>
                </h1>
                <div className="qt-market-price">
                  {latest ? (
                    <>
                      <strong>{price(latest.close)}</strong>
                      <span
                        className={
                          priceChange !== null && priceChange >= 0
                            ? "qt-up"
                            : "qt-down"
                        }
                      >
                        {priceChange !== null &&
                          `${priceChange >= 0 ? "+" : ""}${price(priceChange)}`}{" "}
                        {percentage !== null &&
                          `(${percentage >= 0 ? "+" : ""}${percentage.toFixed(2)}%)`}
                        <small>last candle</small>
                      </span>
                    </>
                  ) : (
                    <span className="qt-muted">
                      Real market data · no simulated prices
                    </span>
                  )}
                </div>
              </div>
              <button
                className="qt-chart-context-button"
                onClick={() =>
                  setDialog(nativeActive ? "indicatorStudio" : "settings")
                }
                title="Chart settings"
              >
                <Icon name="settings" size={16} />
              </button>
            </div>
            {nativeActive ? (
              <>
                <NativeIndicatorLegend
                  studio={nativeStudio}
                  onSettings={(id) => {
                    state.setNativeIndicatorSettings(id);
                    setDialog("indicatorStudio");
                  }}
                />
                {nativeDrawings.error && (
                  <p role="alert" className="qt-native-error">
                    {nativeDrawings.error}
                  </p>
                )}
                <NativeDrawingInspector manager={nativeDrawings} />
              </>
            ) : (
              <div className="qt-indicator-legend">
                {(["ema", "sma", "bollinger", "rsi", "macd", "volume"] as const)
                  .filter((name) => preferences.indicators[name])
                  .map((name) => (
                    <button
                      key={name}
                      onClick={() =>
                        update({
                          indicators: {
                            ...preferences.indicators,
                            [name]: false,
                          },
                        })
                      }
                      title={`Hide ${name.toUpperCase()}`}
                    >
                      {name.toUpperCase()}
                      {name === "ema"
                        ? ` ${preferences.indicators.emaPeriod}`
                        : name === "sma"
                          ? ` ${preferences.indicators.smaPeriod}`
                          : name === "rsi"
                            ? ` ${preferences.indicators.rsiPeriod}`
                            : ""}
                      <Icon name="close" size={10} />
                    </button>
                  ))}
                <span className="qt-calculation-label">
                  Calculated from loaded final candles
                </span>
              </div>
            )}
            {hydrated && (!nativeActive || nativeStudio.configuration) && (
              <Chart
                key={
                  nativeActive
                    ? "native-historical"
                    : `${contextKey}:${state.params.get("endTime") || "recent"}`
                }
                ref={chart}
                nativeStudio={
                  nativeActive && nativeStudio.configuration
                    ? {
                        configuration: nativeStudio.configuration,
                        definitions: nativeStudio.definitions,
                        response: nativeStudio.response,
                        drawings: nativeDrawings.drawings,
                        loading: nativeStudio.loading,
                        onInspect: (id) => {
                          nativeDrawings.setSelected(id);
                          state.setNativeEvidence(id);
                          nativeStudio.modify((current) => ({
                            ...current,
                            dashboard_mode: "detailed",
                          }));
                          update({ analystOpen: true });
                        },
                        onCreate: (tool, points) => {
                          void nativeDrawings.create(
                            tool,
                            points,
                            nativeStudio.response,
                          );
                          setTool("cursor");
                        },
                        onMove: (drawing, points) => {
                          void nativeDrawings.update(drawing, { points });
                        },
                        onPaneHeights: (heights) => {
                          if (
                            nativeStudio.configuration?.panes.some(
                              (pane) =>
                                !pane.collapsed &&
                                heights.has(pane.id) &&
                                Math.abs(
                                  (heights.get(pane.id) || pane.height) -
                                    pane.height,
                                ) > 1,
                            )
                          )
                            nativeStudio.modify((current) => ({
                              ...current,
                              panes: current.panes.map((pane) => ({
                                ...pane,
                                height: pane.collapsed
                                  ? pane.height
                                  : Math.max(
                                      30,
                                      Math.min(
                                        1000,
                                        heights.get(pane.id) || pane.height,
                                      ),
                                    ),
                              })),
                            }));
                        },
                      }
                    : undefined
                }
                candles={candles}
                theme={preferences.theme}
                chartType={preferences.chartType}
                indicators={preferences.indicators}
                drawings={drawings}
                tool={tool}
                zones={
                  state.researchSnapshot && state.researchOverlaysEnabled
                    ? []
                    : zones
                }
                researchDrawings={state.researchLines}
                researchSnapshotId={state.researchSnapshot?.id}
                researchFocus={state.researchFocus}
                researchCutoff={
                  state.researchOverlaysEnabled
                    ? state.researchSnapshot?.snapshot.observation_at
                    : undefined
                }
                candleDurationMs={
                  timeframeToMilliseconds(timeframe) || undefined
                }
                sampleData={source?.provider === "quantrift_sample"}
                precision={Math.min(10, selectedSymbol?.price_precision ?? 2)}
                signalTime={
                  state.researchSnapshot && state.researchOverlaysEnabled
                    ? undefined
                    : evidence.data?.analysisRun?.end_time || undefined
                }
                onDraw={(drawing) => {
                  if (drawings.length >= 100) {
                    setNotice("This chart has reached its 100 drawing limit.");
                    return;
                  }
                  setDrawings([...drawings, drawing]);
                  setRedo([]);
                  setTool("cursor");
                }}
                onEvidence={onInspect}
                onRange={onRange}
                onOlder={loadOlder}
              />
            )}
            {(!workspace ||
              !selectedSymbol ||
              (!sourceQuery.isPending && !source) ||
              (!nativeActive && !recent.isPending && !candles.length) ||
              error) && (
              <div className="qt-chart-state">
                <div className="qt-empty-icon">
                  <Icon name="candles" size={30} />
                </div>
                <h2>
                  {error
                    ? "Market data unavailable"
                    : !workspace
                      ? "Create your workspace"
                      : !selectedSymbol
                        ? "Add your first market"
                        : !source
                          ? "Connect a market data source"
                          : "No candles for this market"}
                </h2>
                <p>
                  {error?.message ||
                    "Choose a symbol, data source, and timeframe with ingested candle history to start researching."}
                </p>
                <div>
                  <Link
                    className="qt-primary-button"
                    href={`/data/onboarding?workspaceId=${workspace?.id || ""}`}
                  >
                    Manage market data <Icon name="arrow" size={14} />
                  </Link>
                  {error && (
                    <button
                      className="qt-toolbar-button"
                      onClick={() => {
                        void sourceQuery.refetch();
                        if (nativeActive) void nativeStudio.refresh();
                        else void recent.refetch();
                      }}
                    >
                      Retry connection
                    </button>
                  )}
                </div>
              </div>
            )}
            {recent.isPending && enabled && (
              <div className="qt-chart-state qt-loading-state" role="status">
                <div className="qt-loading-bars">
                  <i />
                  <i />
                  <i />
                  <i />
                  <i />
                </div>
                <p>Loading final candles…</p>
              </div>
            )}
            {!nativeActive && older.isFetching && (
              <div className="qt-history-loading" role="status">
                Loading earlier candles…
              </div>
            )}
          </section>
          {preferences.bottomOpen && (
            <ResizeHandle
              axis="vertical"
              reverse
              label="Resize analysis panel"
              value={preferences.bottomHeight}
              min={120}
              max={480}
              onChange={(bottomHeight) => update({ bottomHeight })}
            />
          )}
          <AnalysisPanel state={state} />
        </div>
        {preferences.analystOpen && (
          <>
            <ResizeHandle
              axis="horizontal"
              reverse
              label="Resize AI Analyst"
              value={preferences.analystWidth}
              min={270}
              max={500}
              onChange={(analystWidth) => update({ analystWidth })}
            />
            <div className="qt-ai-slot">
              {nativeActive ? (
                <NativeIntelligenceDashboard
                  studio={nativeStudio}
                  evidenceId={state.nativeEvidence}
                  onEvidence={state.setNativeEvidence}
                  onSave={() => void state.saveNativeResearchObservation()}
                  onExplain={(question) => void state.explainNative(question)}
                  onClose={() => update({ analystOpen: false })}
                />
              ) : (
                <AnalystPanel
                  key={classification?.signal.id || contextKey}
                  classification={classification}
                  symbol={selectedSymbol?.symbol || ""}
                  timeframe={timeframe}
                  range={range}
                  onClose={() => update({ analystOpen: false })}
                  onInspect={() => {
                    setBottomTab("Evidence");
                    update({ bottomOpen: true });
                  }}
                />
              )}
            </div>
          </>
        )}
        {preferences.rightOpen && (
          <>
            <ResizeHandle
              axis="horizontal"
              reverse
              label="Resize watchlist"
              value={preferences.rightWidth}
              min={230}
              max={440}
              onChange={(rightWidth) => update({ rightWidth })}
            />
            <MarketPanel state={state} />
          </>
        )}
      </main>
      <footer className="qt-statusbar">
        <div>
          <span
            className={`qt-status-dot ${error ? "is-error" : fresh ? "" : "is-stale"}`}
          />
          <span>
            {nativeActive
              ? "Historical native indicators"
              : error
                ? "Disconnected"
                : recent.isFetching
                  ? "Refreshing candles"
                  : latest
                    ? fresh
                      ? "Final candle data"
                      : "Historical / stale data"
                    : "Waiting for market data"}
          </span>
          <span className="qt-status-separator">|</span>
          <span>
            {source?.provider === "quantrift_sample"
              ? "Sample history"
              : nativeActive || state.params.get("endTime")
                ? "Historical view"
                : "15s refresh"}
          </span>
        </div>
        <div>
          <select
            aria-label="Chart data source"
            value={source?.id || ""}
            onChange={(event) =>
              navigate({
                sourceId: event.target.value,
                signalId: null,
                analysisRunId: null,
              })
            }
          >
            {!sources.length && <option value="">No data source</option>}
            {sources.map((item) => (
              <option value={item.id} key={item.id}>
                {item.name}
              </option>
            ))}
          </select>
          <span>UTC</span>
          <a
            href="/third-party-notices.txt"
            target="_blank"
            rel="noreferrer"
            title="TradingView Lightweight Charts™ · Copyright (с) 2025 TradingView, Inc."
            aria-label="Chart library attribution"
          >
            © TradingView
          </a>
          <span className="qt-status-separator">|</span>
          <span>{hydrated ? "Local workspace layout" : "Opening layout"}</span>
          <button
            onClick={() => setDialog("shortcuts")}
            aria-label="Keyboard shortcuts"
          >
            <Icon name="help" size={13} />
          </button>
        </div>
      </footer>
      {menu && (
        <>
          <button
            className="qt-menu-backdrop"
            aria-label="Close chart menu"
            onClick={() => setMenu(null)}
          />
          <div
            className="qt-context-menu"
            role="menu"
            style={{ left: menu.x, top: menu.y }}
          >
            <button
              role="menuitem"
              onClick={() => {
                chart.current?.fit();
                setMenu(null);
              }}
            >
              Reset chart view
            </button>
            <button
              role="menuitem"
              onClick={() => {
                chart.current?.screenshot();
                setMenu(null);
              }}
            >
              Download chart image
            </button>
            <button
              role="menuitem"
              onClick={() => {
                setDialog(nativeActive ? "indicatorStudio" : "settings");
                setMenu(null);
              }}
            >
              Indicators & settings
            </button>
            <button
              role="menuitem"
              onClick={() => {
                setDialog("save");
                setMenu(null);
              }}
            >
              Save research note
            </button>
          </div>
        </>
      )}
      {state.dialog === "indicatorStudio" && nativeStudio.enabled && (
        <IndicatorStudioDialog
          studio={nativeStudio}
          initialSelected={state.nativeIndicatorSettings}
          onClose={() => setDialog(null)}
          onTheme={(theme) => update({ theme })}
        />
      )}
      <WorkspaceDialogs state={state} />
      {fullscreen && (
        <span className="qt-sr-only" role="status">
          Fullscreen workspace. Press Escape to exit.
        </span>
      )}
    </div>
  );
}
