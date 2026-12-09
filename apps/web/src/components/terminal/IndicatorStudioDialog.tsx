"use client";

import { useState } from "react";
import {
  nativeAppearance,
  type IndicatorInstance,
} from "@/lib/indicator-studio/types";
import { TerminalDialog } from "./TerminalDialog";
import {
  IndicatorSettings,
  ChartAppearanceSettings,
} from "./IndicatorSettings";
import { NativePaneSettings } from "./NativePaneSettings";
import { NativeProfileControls } from "./NativeProfileControls";
import type { NativeStudioState } from "./useNativeIndicatorStudio";

export function IndicatorStudioDialog({
  studio,
  onClose,
  onTheme,
  initialSelected = "",
}: {
  studio: NativeStudioState;
  initialSelected?: string;
  onClose: () => void;
  onTheme: (theme: "dark" | "light") => void;
}) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState(initialSelected);
  const configuration = studio.configuration;
  const definition = studio.definitions.find(
    (item) =>
      item.id ===
      configuration?.indicators.find((item) => item.id === selected)
        ?.indicator_id,
  );
  const instance = configuration?.indicators.find(
    (item) => item.id === selected,
  );
  const updateInstances = (
    change: (items: IndicatorInstance[]) => IndicatorInstance[],
  ) =>
    studio.modify((current) => ({
      ...current,
      indicators: change(current.indicators),
    }));
  const add = (identifier: string, duplicate?: IndicatorInstance) => {
    const found = studio.definitions.find((item) => item.id === identifier);
    if (!found || !configuration) return;
    if (
      configuration.indicators.length >=
      (studio.availability?.limits.instances || 24)
    ) {
      studio.setError("Remove an indicator before adding another instance.");
      return;
    }
    let pane = configuration.panes.find(
      (item) =>
        item.id === duplicate?.pane_id ||
        (item.id === found.default_pane &&
          found.compatible_panes.includes(item.kind)),
    );
    if (
      !pane &&
      configuration.panes.length >= (studio.availability?.limits.panes || 8)
    )
      pane = configuration.panes.find((item) =>
        found.compatible_panes.includes(item.kind),
      );
    if (
      !pane &&
      configuration.panes.length >= (studio.availability?.limits.panes || 8)
    ) {
      studio.setError("Remove a pane before adding this indicator.");
      return;
    }
    const paneId = pane?.id || crypto.randomUUID();
    const added: IndicatorInstance = duplicate
      ? { ...structuredClone(duplicate), id: crypto.randomUUID() }
      : {
          id: crypto.randomUUID(),
          indicator_id: found.id,
          calculation_version: "native_indicators_v1",
          parameters: { ...found.defaults },
          appearance: { ...nativeAppearance },
          visible: true,
          pane_id: paneId,
        };
    studio.modify((current) => ({
      ...current,
      panes: pane
        ? current.panes
        : [
            ...current.panes,
            {
              id: paneId,
              title: found.name,
              kind: found.compatible_panes[0],
              height: 120,
              collapsed: false,
            },
          ],
      indicators: [...current.indicators, added],
    }));
    setSelected(added.id);
  };
  return (
    <TerminalDialog title="Indicator Studio" onClose={onClose}>
      <div className="qt-native-studio">
        <p>
          Native historical calculations · no executable scripts. Select an
          explicit observation in the terminal to inspect values.
        </p>
        {studio.error && (
          <p role="alert" className="qt-native-error">
            {studio.error}
          </p>
        )}
        <label>
          Research template
          <select
            defaultValue=""
            onChange={(event) => {
              if (event.target.value) studio.applyTemplate(event.target.value);
              event.target.value = "";
            }}
          >
            <option value="">Apply an editable template</option>
            {studio.templates.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <div className="qt-native-studio-columns">
          <section>
            <h3>Discover indicators</h3>
            <input
              aria-label="Search indicators"
              placeholder="Search indicators"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <select
              aria-label="Indicator category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              <option value="">All categories</option>
              {[
                ...new Set(studio.definitions.map((item) => item.category)),
              ].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
            <div className="qt-native-catalog">
              {studio.definitions
                .filter(
                  (item) =>
                    (!category || item.category === category) &&
                    `${item.name} ${item.description}`
                      .toLowerCase()
                      .includes(search.toLowerCase()),
                )
                .map((item) => (
                  <article key={item.id}>
                    <strong>{item.name}</strong>
                    <p>{item.description}</p>
                    <button type="button" onClick={() => add(item.id)}>
                      Add indicator
                    </button>
                  </article>
                ))}
            </div>
          </section>
          <section>
            <h3>Active instances</h3>
            {configuration?.indicators.map((item, index) => (
              <div key={item.id} className="qt-native-instance">
                <button
                  type="button"
                  aria-pressed={selected === item.id}
                  onClick={() => setSelected(item.id)}
                >
                  {studio.definitions.find(
                    (definition) => definition.id === item.indicator_id,
                  )?.name || item.indicator_id}{" "}
                  <small>{Object.values(item.parameters).join(" · ")}</small>
                </button>
                <div className="qt-native-actions">
                  <button
                    type="button"
                    onClick={() =>
                      updateInstances((items) =>
                        items.map((value) =>
                          value.id === item.id
                            ? { ...value, visible: !value.visible }
                            : value,
                        ),
                      )
                    }
                  >
                    {item.visible ? "Hide" : "Show"}
                  </button>
                  <button
                    type="button"
                    onClick={() => add(item.indicator_id, item)}
                  >
                    Duplicate
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      updateInstances((items) =>
                        items.filter((value) => value.id !== item.id),
                      )
                    }
                  >
                    Remove
                  </button>
                  <button
                    type="button"
                    disabled={!index}
                    onClick={() =>
                      updateInstances((items) => {
                        const next = [...items];
                        [next[index - 1], next[index]] = [
                          next[index],
                          next[index - 1],
                        ];
                        return next;
                      })
                    }
                  >
                    Move up
                  </button>
                  <button
                    type="button"
                    disabled={index === configuration.indicators.length - 1}
                    onClick={() =>
                      updateInstances((items) => {
                        const next = [...items];
                        [next[index + 1], next[index]] = [
                          next[index],
                          next[index + 1],
                        ];
                        return next;
                      })
                    }
                  >
                    Move down
                  </button>
                </div>
              </div>
            ))}
          </section>
        </div>
        {instance && definition && (
          <IndicatorSettings
            key={instance.id}
            instance={instance}
            definition={definition}
            studio={studio}
          />
        )}
        <details>
          <summary>Chart appearance & historical windows</summary>
          <ChartAppearanceSettings studio={studio} />
          <label>
            Theme
            <select
              value={configuration?.theme || "dark"}
              onChange={(event) => {
                const theme = event.target.value as "dark" | "light";
                studio.modify((current) => ({ ...current, theme }));
                onTheme(theme);
              }}
            >
              <option value="dark">Dark</option>
              <option value="light">Light</option>
            </select>
          </label>
          <fieldset>
            <legend>Historical comparison windows</legend>
            <label>
              Broader context regime settings
              <select
                value={configuration?.comparison_regime_instance_id || ""}
                onChange={(event) =>
                  studio.modify((current) => ({
                    ...current,
                    comparison_regime_instance_id: event.target.value || null,
                  }))
                }
              >
                <option value="">Default EMA / ADX settings</option>
                {configuration?.indicators
                  .filter(
                    (item) => item.indicator_id === "historical_market_regime",
                  )
                  .map((instance) => (
                    <option key={instance.id} value={instance.id}>
                      Regime instance ·{" "}
                      {Object.values(instance.parameters).join(" / ")}
                    </option>
                  ))}
              </select>
            </label>
            {(["5m", "1h", "4h"] as const).map((frame) => (
              <label key={frame}>
                {frame}
                <input
                  type="checkbox"
                  checked={configuration?.comparison_timeframes.includes(frame)}
                  onChange={(event) =>
                    studio.modify((current) => {
                      const frames = current.comparison_timeframes.filter(
                        (item) => item !== frame,
                      );
                      return {
                        ...current,
                        comparison_timeframes: event.target.checked
                          ? [...frames, frame].slice(-3)
                          : frames.length
                            ? frames
                            : [frame],
                      };
                    })
                  }
                />
              </label>
            ))}
          </fieldset>
        </details>
        <details>
          <summary>Manage panes</summary>
          <NativePaneSettings studio={studio} />
        </details>
        <details>
          <summary>Profiles, import & export</summary>
          <NativeProfileControls studio={studio} onTheme={onTheme} />
        </details>
      </div>
    </TerminalDialog>
  );
}
