"use client";

import type {
  IndicatorDefinition,
  IndicatorInstance,
  ParameterSchema,
  Scalar,
  StudioConfiguration,
} from "@/lib/indicator-studio/types";
import type { NativeStudioState } from "./useNativeIndicatorStudio";

function numericSchema(schema: ParameterSchema): ParameterSchema | undefined {
  return ["integer", "number"].includes(schema.type || "")
    ? schema
    : schema.anyOf?.find((item) =>
        ["integer", "number"].includes(item.type || ""),
      );
}

export function IndicatorSettings({
  instance,
  definition,
  studio,
}: {
  instance: IndicatorInstance;
  definition: IndicatorDefinition;
  studio: NativeStudioState;
}) {
  const update = (change: Partial<IndicatorInstance>) =>
    studio.modify((configuration) => ({
      ...configuration,
      indicators: configuration.indicators.map((item) =>
        item.id === instance.id ? { ...item, ...change } : item,
      ),
    }));
  const parameter = (name: string, value: Scalar) =>
    update({ parameters: { ...instance.parameters, [name]: value } });
  return (
    <section
      aria-label={`${definition.name} settings`}
      className="qt-native-settings"
    >
      <h3>{definition.name}</h3>
      <p className="qt-muted">{definition.description}</p>
      <fieldset>
        <legend>Calculation · version {definition.calculation_version}</legend>
        <div className="qt-native-input-grid">
          {Object.entries(definition.parameter_schema.properties || {}).map(
            ([name, schema]) => {
              const numeric = numericSchema(schema);
              return (
                <label key={name}>
                  {schema.title || name.replaceAll("_", " ")}
                  {schema.enum ? (
                    <select
                      value={String(instance.parameters[name] ?? "")}
                      onChange={(event) => parameter(name, event.target.value)}
                    >
                      {schema.enum.map((option) => (
                        <option key={String(option)} value={String(option)}>
                          {String(option).replaceAll("_", " ")}
                        </option>
                      ))}
                    </select>
                  ) : numeric ? (
                    <input
                      type="number"
                      value={String(instance.parameters[name] ?? "")}
                      min={numeric.minimum ?? numeric.exclusiveMinimum}
                      max={numeric.maximum ?? numeric.exclusiveMaximum}
                      step={numeric.type === "integer" ? 1 : "any"}
                      onChange={(event) => {
                        const value = event.target.value;
                        parameter(
                          name,
                          numeric.type === "integer" && value !== ""
                            ? Number(value)
                            : value,
                        );
                      }}
                    />
                  ) : schema.type === "boolean" ? (
                    <input
                      type="checkbox"
                      checked={instance.parameters[name] === true}
                      onChange={(event) =>
                        parameter(name, event.target.checked)
                      }
                    />
                  ) : (
                    <input
                      value={String(instance.parameters[name] ?? "")}
                      onChange={(event) => parameter(name, event.target.value)}
                    />
                  )}
                  {schema.description && <small>{schema.description}</small>}
                </label>
              );
            },
          )}
        </div>
        <p>{definition.warmup_description}</p>
        <p className="qt-muted">{definition.compatibility}</p>
      </fieldset>
      <fieldset>
        <legend>Appearance · updates without numerical recalculation</legend>
        <div className="qt-native-input-grid">
          {(["color", "secondary_color", "negative_color"] as const).map(
            (name) => (
              <label key={name}>
                {name.replaceAll("_", " ")}
                <input
                  type="color"
                  value={instance.appearance[name]}
                  onChange={(event) =>
                    update({
                      appearance: {
                        ...instance.appearance,
                        [name]: event.target.value,
                      },
                    })
                  }
                />
              </label>
            ),
          )}
          <label>
            Line width
            <input
              type="number"
              min={1}
              max={4}
              value={instance.appearance.line_width}
              onChange={(event) =>
                update({
                  appearance: {
                    ...instance.appearance,
                    line_width: Math.max(
                      1,
                      Math.min(4, Number(event.target.value)),
                    ),
                  },
                })
              }
            />
          </label>
          <label>
            Line style
            <select
              value={instance.appearance.line_style}
              onChange={(event) =>
                update({
                  appearance: {
                    ...instance.appearance,
                    line_style: event.target.value as
                      "solid" | "dashed" | "dotted",
                  },
                })
              }
            >
              {["solid", "dashed", "dotted"].map((style) => (
                <option key={style}>{style}</option>
              ))}
            </select>
          </label>
          <label>
            Opacity
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={instance.appearance.opacity}
              onChange={(event) =>
                update({
                  appearance: {
                    ...instance.appearance,
                    opacity: event.target.value,
                  },
                })
              }
            />
          </label>
          {(["shading", "markers", "labels"] as const).map((name) => (
            <label key={name}>
              {name}
              <input
                type="checkbox"
                checked={instance.appearance[name]}
                onChange={(event) =>
                  update({
                    appearance: {
                      ...instance.appearance,
                      [name]: event.target.checked,
                    },
                  })
                }
              />
            </label>
          ))}
          <label>
            Chart pane
            <select
              value={instance.pane_id}
              onChange={(event) => update({ pane_id: event.target.value })}
            >
              {studio.configuration?.panes
                .filter((pane) =>
                  definition.compatible_panes.includes(pane.kind),
                )
                .map((pane) => (
                  <option key={pane.id} value={pane.id}>
                    {pane.title}
                  </option>
                ))}
            </select>
          </label>
        </div>
      </fieldset>
      <button
        type="button"
        className="qt-text-button"
        onClick={() => update({ parameters: { ...definition.defaults } })}
      >
        Reset calculation defaults
      </button>
    </section>
  );
}

export function ChartAppearanceSettings({
  studio,
}: {
  studio: NativeStudioState;
}) {
  const configuration = studio.configuration;
  if (!configuration) return null;
  const change = (patch: Partial<StudioConfiguration["chart"]>) =>
    studio.modify((current) => ({
      ...current,
      chart: { ...current.chart, ...patch },
    }));
  return (
    <section
      className="qt-native-input-grid"
      aria-label="Native chart appearance"
    >
      {(
        [
          "up_body",
          "down_body",
          "up_wick",
          "down_wick",
          "up_border",
          "down_border",
        ] as const
      ).map((name) => (
        <label key={name}>
          {name.replaceAll("_", " ")}
          <input
            type="color"
            value={configuration.chart[name]}
            onChange={(event) => change({ [name]: event.target.value })}
          />
        </label>
      ))}
      <label>
        Chart type
        <select
          value={configuration.chart_type}
          onChange={(event) =>
            studio.modify((current) => ({
              ...current,
              chart_type: event.target
                .value as StudioConfiguration["chart_type"],
            }))
          }
        >
          <option value="candles">Candles</option>
          <option value="bars">OHLC bars</option>
          <option value="line">Line</option>
          <option value="area">Area</option>
        </select>
      </label>
      <label>
        Price scale
        <select
          value={configuration.chart.price_scale}
          onChange={(event) =>
            change({
              price_scale: event.target
                .value as StudioConfiguration["chart"]["price_scale"],
            })
          }
        >
          <option value="linear">Linear</option>
          <option value="logarithmic">Logarithmic</option>
          <option value="percentage">Percentage · price-only series</option>
        </select>
      </label>
      {(["border_visible", "auto_scale", "grid_visible"] as const).map(
        (name) => (
          <label key={name}>
            {name.replaceAll("_", " ")}
            <input
              type="checkbox"
              checked={configuration.chart[name]}
              onChange={(event) => change({ [name]: event.target.checked })}
            />
          </label>
        ),
      )}
      <label>
        Historical display candles
        <input
          type="number"
          min={20}
          max={Math.min(2000, studio.availability?.limits.history || 3000)}
          step={100}
          value={studio.candleLimit}
          onChange={(event) =>
            studio.setCandleLimit(
              Math.max(20, Math.min(2000, Number(event.target.value))),
            )
          }
        />
      </label>
      <label>
        Warmup candles
        <input
          type="number"
          min={0}
          max={2000}
          value={configuration.warmup_candles}
          onChange={(event) =>
            studio.modify((current) => ({
              ...current,
              warmup_candles: Math.max(
                0,
                Math.min(2000, Number(event.target.value)),
              ),
            }))
          }
        />
        <small>
          Effective warmup:{" "}
          {studio.request?.warmup_candles ?? configuration.warmup_candles};
          bounded by the server history limit.
        </small>
      </label>
      <label>
        Drawing toolbar
        <input
          type="checkbox"
          checked={configuration.toolbar_visible}
          onChange={(event) =>
            studio.modify((current) => ({
              ...current,
              toolbar_visible: event.target.checked,
            }))
          }
        />
      </label>
      <label>
        Drawings visible
        <input
          type="checkbox"
          checked={configuration.drawings_visible}
          onChange={(event) =>
            studio.modify((current) => ({
              ...current,
              drawings_visible: event.target.checked,
            }))
          }
        />
      </label>
    </section>
  );
}
