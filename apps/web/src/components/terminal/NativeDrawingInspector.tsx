"use client";

import type { NativeDrawingsState } from "./useNativeDrawings";

export function NativeDrawingInspector({
  manager,
}: {
  manager: NativeDrawingsState;
}) {
  const selected = manager.drawings.find(
    (drawing) => drawing.id === manager.selected,
  );
  return (
    <details className="qt-native-drawings">
      <summary>
        Research annotations ·{" "}
        {manager.drawings.filter((item) => !item.deleted).length}
      </summary>
      {manager.error && <p role="alert">{manager.error}</p>}
      <label>
        Annotation
        <select
          value={selected?.id || ""}
          onChange={(event) => manager.setSelected(event.target.value)}
        >
          <option value="">Select an annotation</option>
          {manager.drawings.map((item) => (
            <option key={item.id} value={item.id}>
              {item.tool} · {item.text || item.points[0]?.time}{" "}
              {item.deleted ? "(deleted)" : ""}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <fieldset disabled={manager.saving}>
          <legend>
            {selected.tool} · original cutoff {selected.observation_at}
          </legend>
          <label>
            Locked
            <input
              type="checkbox"
              checked={selected.locked}
              onChange={(event) =>
                void manager.update(selected, { locked: event.target.checked })
              }
            />
          </label>
          <fieldset disabled={selected.locked}>
            <label>
              Visible
              <input
                type="checkbox"
                checked={selected.visible}
                onChange={(event) =>
                  void manager.update(selected, {
                    visible: event.target.checked,
                  })
                }
              />
            </label>
            <label>
              Text
              <input
                key={`${selected.id}:${selected.revision}`}
                defaultValue={selected.text}
                maxLength={300}
                onBlur={(event) => {
                  if (event.target.value !== selected.text)
                    void manager.update(selected, { text: event.target.value });
                }}
              />
            </label>
            <label>
              Color
              <input
                type="color"
                value={selected.appearance.color}
                onChange={(event) =>
                  void manager.update(selected, {
                    appearance: {
                      ...selected.appearance,
                      color: event.target.value,
                    },
                  })
                }
              />
            </label>
            {selected.points.map((point, index) => (
              <label key={`${selected.id}:${selected.revision}:${index}`}>
                Point {index + 1} · {point.time}
                <input
                  aria-label={`Point ${index + 1} price`}
                  type="number"
                  step="any"
                  defaultValue={point.price}
                  onBlur={(event) => {
                    if (
                      event.target.value &&
                      event.target.value !== point.price
                    )
                      void manager.update(selected, {
                        points: selected.points.map((value, position) =>
                          position === index
                            ? { ...value, price: event.target.value }
                            : value,
                        ),
                      });
                  }}
                />
              </label>
            ))}
            <button
              type="button"
              onClick={() =>
                void manager.update(selected, { deleted: !selected.deleted })
              }
            >
              {selected.deleted ? "Restore" : "Delete annotation"}
            </button>
          </fieldset>
        </fieldset>
      )}
    </details>
  );
}
