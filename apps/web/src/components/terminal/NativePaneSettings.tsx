"use client";

import { useState } from "react";
import type { PaneKind } from "@/lib/indicator-studio/types";
import type { NativeStudioState } from "./useNativeIndicatorStudio";

export function NativePaneSettings({ studio }: { studio: NativeStudioState }) {
  const [kind, setKind] = useState<PaneKind>("oscillator");
  const configuration = studio.configuration;
  if (!configuration) return null;
  const move = (index: number, direction: number) =>
    studio.modify((current) => {
      const panes = [...current.panes];
      const target = index + direction;
      if (index < 1 || target < 1 || target >= panes.length) return current;
      [panes[index], panes[target]] = [panes[target], panes[index]];
      return { ...current, panes };
    });
  return (
    <section aria-label="Indicator pane management">
      <h3>Panes</h3>
      <p className="qt-muted">
        Panes share the chart time axis and crosshair. Drag separators in the
        chart or set heights below.
      </p>
      {configuration.panes.map((pane, index) => (
        <div key={pane.id} className="qt-native-pane-row">
          <label>
            Title
            <input
              value={pane.title}
              maxLength={60}
              onChange={(event) =>
                studio.modify((current) => ({
                  ...current,
                  panes: current.panes.map((item) =>
                    item.id === pane.id
                      ? { ...item, title: event.target.value }
                      : item,
                  ),
                }))
              }
            />
          </label>
          <label>
            Height
            <input
              type="number"
              min={30}
              max={1000}
              value={pane.height}
              onChange={(event) =>
                studio.modify((current) => ({
                  ...current,
                  panes: current.panes.map((item) =>
                    item.id === pane.id
                      ? {
                          ...item,
                          height: Math.max(
                            30,
                            Math.min(1000, Number(event.target.value)),
                          ),
                        }
                      : item,
                  ),
                }))
              }
            />
          </label>
          <button
            type="button"
            disabled={index <= 1}
            onClick={() => move(index, -1)}
            aria-label={`Move ${pane.title} pane up`}
          >
            ↑
          </button>
          <button
            type="button"
            disabled={index === 0 || index === configuration.panes.length - 1}
            onClick={() => move(index, 1)}
            aria-label={`Move ${pane.title} pane down`}
          >
            ↓
          </button>
          {index > 0 && (
            <>
              <button
                type="button"
                onClick={() =>
                  studio.modify((current) => ({
                    ...current,
                    panes: current.panes.map((item) =>
                      item.id === pane.id
                        ? { ...item, collapsed: !item.collapsed }
                        : item,
                    ),
                  }))
                }
              >
                {pane.collapsed ? "Expand" : "Collapse"}
              </button>
              <button
                type="button"
                title="Remove pane and indicators assigned to it"
                onClick={() =>
                  studio.modify((current) => ({
                    ...current,
                    panes: current.panes.filter((item) => item.id !== pane.id),
                    indicators: current.indicators.filter(
                      (item) => item.pane_id !== pane.id,
                    ),
                  }))
                }
              >
                Remove pane & indicators
              </button>
            </>
          )}
        </div>
      ))}
      <div className="qt-native-inline">
        <label>
          New pane type
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as PaneKind)}
          >
            <option value="oscillator">Oscillator</option>
            <option value="volume">Volume</option>
          </select>
        </label>
        <button
          type="button"
          disabled={
            configuration.panes.length >=
            (studio.availability?.limits.panes || 8)
          }
          onClick={() =>
            studio.modify((current) => ({
              ...current,
              panes: [
                ...current.panes,
                {
                  id: crypto.randomUUID(),
                  title: kind === "volume" ? "Volume" : "Oscillator",
                  kind,
                  height: 150,
                  collapsed: false,
                },
              ],
            }))
          }
        >
          Add pane
        </button>
      </div>
    </section>
  );
}
