"use client";

import type { NativeStudioState } from "./useNativeIndicatorStudio";

export function NativeIndicatorLegend({
  studio,
  onSettings,
}: {
  studio: NativeStudioState;
  onSettings: (id: string) => void;
}) {
  return (
    <div className="qt-indicator-legend qt-native-legend">
      {studio.configuration?.indicators.map((instance) => {
        const definition = studio.definitions.find(
          (item) => item.id === instance.indicator_id,
        );
        const result = studio.response?.indicators.find(
          (item) => item.instance_id === instance.id,
        );
        return (
          <span
            key={instance.id}
            style={{ opacity: instance.visible ? 1 : 0.5 }}
          >
            <button
              type="button"
              title={result?.explanation}
              onClick={() => onSettings(instance.id)}
            >
              {definition?.name || instance.indicator_id}{" "}
              {Object.values(instance.parameters).slice(0, 3).join("/")}{" "}
              {result && result.status !== "ready"
                ? result.status.replaceAll("_", " ")
                : result?.readings[0]?.value !== null &&
                    result?.readings[0]?.value !== undefined
                  ? Number(result.readings[0].value).toPrecision(5)
                  : "—"}
            </button>
            <button
              type="button"
              aria-label={`${instance.visible ? "Hide" : "Show"} ${definition?.name || instance.indicator_id}`}
              onClick={() =>
                studio.modify((current) => ({
                  ...current,
                  indicators: current.indicators.map((item) =>
                    item.id === instance.id
                      ? { ...item, visible: !item.visible }
                      : item,
                  ),
                }))
              }
            >
              {instance.visible ? "◉" : "○"}
            </button>
            <button
              type="button"
              aria-label={`Remove ${definition?.name || instance.indicator_id}`}
              onClick={() =>
                studio.modify((current) => ({
                  ...current,
                  indicators: current.indicators.filter(
                    (item) => item.id !== instance.id,
                  ),
                }))
              }
            >
              ×
            </button>
          </span>
        );
      })}
    </div>
  );
}
