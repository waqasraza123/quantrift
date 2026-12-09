"use client";

import { useEffect, useState } from "react";
import type {
  ResearchAvailability,
  ResearchSchedule,
  ScheduleSettings,
} from "@/lib/research-scanner/types";

export function ResearchSettings({
  schedule,
  availability,
  watchlists,
  datasets,
  emailChannels,
  busy,
  onSave,
}: {
  schedule: ResearchSchedule;
  availability: ResearchAvailability;
  watchlists: { id: string; name: string }[];
  datasets: {
    source_id: string;
    symbol_id: string;
    symbol: string;
    exchange: string;
  }[];
  emailChannels: { id: string; name: string }[];
  busy: boolean;
  onSave: (settings: ScheduleSettings) => void;
}) {
  const [draft, setDraft] = useState(schedule.settings);
  useEffect(() => setDraft(schedule.settings), [schedule]);
  const configure = (change: Partial<ScheduleSettings["configuration"]>) =>
    setDraft((current) => ({
      ...current,
      configuration: { ...current.configuration, ...change },
    }));
  const notify = (change: Partial<ScheduleSettings["notifications"]>) =>
    setDraft((current) => ({
      ...current,
      notifications: { ...current.notifications, ...change },
    }));
  return (
    <details>
      <summary>Schedule, research universe & delivery preferences</summary>
      {schedule.last_error_code && (
        <p role="alert">
          Scheduled research was not started: {schedule.last_error_code}. Review
          the saved research configuration.
        </p>
      )}
      {schedule.configuration_available === false && (
        <p role="alert">
          The stored configuration version is unsupported. This form shows safe
          defaults; saving explicitly replaces the unsupported configuration.
        </p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSave({ ...draft, expected_revision: schedule.revision });
        }}
      >
        <label>
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(event) =>
              setDraft({ ...draft, enabled: event.target.checked })
            }
          />{" "}
          Enable daily historical discovery
        </label>
        <div className="qr-research-fields">
          <label>
            Daily research time
            <input
              type="time"
              required
              value={draft.delivery_time}
              onChange={(event) =>
                setDraft({ ...draft, delivery_time: event.target.value })
              }
            />
          </label>
          <label>
            IANA timezone
            <input
              required
              value={draft.timezone}
              maxLength={80}
              onChange={(event) =>
                setDraft({ ...draft, timezone: event.target.value })
              }
              list="qr-timezones"
            />
            <datalist id="qr-timezones">
              <option>Asia/Karachi</option>
              <option>UTC</option>
              <option>America/New_York</option>
              <option>Europe/London</option>
            </datalist>
          </label>
          <label>
            Research universe
            <select
              value={draft.configuration.universe}
              onChange={(event) =>
                configure({
                  universe: event.target
                    .value as ScheduleSettings["configuration"]["universe"],
                })
              }
            >
              <option value="available">Available public spot datasets</option>
              <option value="watchlist">Existing research watchlist</option>
              <option value="collection">Selected historical collection</option>
            </select>
          </label>
          <label>
            Maximum datasets
            <input
              type="number"
              min={1}
              max={availability.max_datasets}
              value={draft.configuration.max_datasets}
              onChange={(event) =>
                configure({ max_datasets: Number(event.target.value) })
              }
              required
            />
          </label>
          <label>
            History per native timeframe
            <input
              type="number"
              min={150}
              max={availability.history_limit}
              value={draft.configuration.history_candles}
              onChange={(event) =>
                configure({ history_candles: Number(event.target.value) })
              }
              required
            />
          </label>
        </div>
        {draft.configuration.universe === "watchlist" && (
          <label>
            Watchlist
            <select
              required
              value={draft.configuration.watchlist_id || ""}
              onChange={(event) =>
                configure({ watchlist_id: event.target.value })
              }
            >
              <option value="">Select watchlist</option>
              {watchlists.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {draft.configuration.universe === "collection" && (
          <fieldset>
            <legend>Public spot collection</legend>
            {datasets.length ? (
              datasets.map((dataset) => {
                const selected = draft.configuration.datasets.some(
                  (item) =>
                    item.source_id === dataset.source_id &&
                    item.symbol_id === dataset.symbol_id,
                );
                return (
                  <label key={`${dataset.source_id}:${dataset.symbol_id}`}>
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={() =>
                        configure({
                          datasets: selected
                            ? draft.configuration.datasets.filter(
                                (item) =>
                                  item.source_id !== dataset.source_id ||
                                  item.symbol_id !== dataset.symbol_id,
                              )
                            : [
                                ...draft.configuration.datasets,
                                {
                                  source_id: dataset.source_id,
                                  symbol_id: dataset.symbol_id,
                                },
                              ],
                        })
                      }
                    />{" "}
                    {dataset.symbol} · {dataset.exchange} · spot
                  </label>
                );
              })
            ) : (
              <p>
                No eligible public spot datasets are available. Native timeframe
                coverage is checked during research.
              </p>
            )}
          </fieldset>
        )}
        <fieldset>
          <legend>Native historical comparison windows</legend>
          {(["4h", "1h", "5m"] as const).map((frame) => (
            <label key={frame}>
              <input
                type="checkbox"
                checked={draft.configuration.timeframes.includes(frame)}
                onChange={(event) =>
                  configure({
                    timeframes: event.target.checked
                      ? [...draft.configuration.timeframes, frame]
                      : draft.configuration.timeframes.filter(
                          (item) => item !== frame,
                        ),
                  })
                }
              />
              {frame}
            </label>
          ))}
        </fieldset>
        <details>
          <summary>Descriptive event thresholds</summary>
          <div className="qr-research-fields">
            {(
              [
                ["relative_volume_threshold", "Relative volume minimum", 1, 20],
                ["zscore_threshold", "Absolute price Z-score minimum", 1, 10],
                ["adx_change_threshold", "Absolute ADX change minimum", 1, 30],
                [
                  "bandwidth_growth_threshold",
                  "Bollinger bandwidth growth multiple",
                  1.01,
                  5,
                ],
                ["range_atr_threshold", "Candle range / ATR minimum", 1, 10],
              ] as const
            ).map(([key, label, min, max]) => (
              <label key={key}>
                {label}
                <input
                  type="number"
                  min={min}
                  max={max}
                  step="0.1"
                  required
                  value={draft.configuration[key]}
                  onChange={(event) =>
                    configure({ [key]: Number(event.target.value) })
                  }
                />
              </label>
            ))}
          </div>
        </details>
        <fieldset>
          <legend>Research notification preferences</legend>
          <label>
            <input
              type="checkbox"
              disabled={
                !availability.notifications_enabled &&
                !draft.notifications.enabled
              }
              checked={draft.notifications.enabled}
              onChange={(event) => notify({ enabled: event.target.checked })}
            />{" "}
            Opt in to in-app research notifications
          </label>
          <label>
            <input
              type="checkbox"
              checked={draft.notifications.muted}
              onChange={(event) => notify({ muted: event.target.checked })}
            />{" "}
            Mute delivery
          </label>
          <label>
            <input
              type="checkbox"
              checked={draft.notifications.daily_digest}
              onChange={(event) =>
                notify({ daily_digest: event.target.checked })
              }
            />{" "}
            One daily digest, including coverage problems
          </label>
          <label>
            <input
              type="checkbox"
              checked={draft.notifications.quiet_enabled}
              onChange={(event) =>
                notify({ quiet_enabled: event.target.checked })
              }
            />{" "}
            Quiet hours in {draft.timezone}
          </label>
          {draft.notifications.quiet_enabled && (
            <div className="qr-research-fields">
              <label>
                Quiet hours start
                <input
                  type="time"
                  required
                  value={draft.notifications.quiet_start}
                  onChange={(event) =>
                    notify({ quiet_start: event.target.value })
                  }
                />
              </label>
              <label>
                Quiet hours end
                <input
                  type="time"
                  required
                  value={draft.notifications.quiet_end}
                  onChange={(event) =>
                    notify({ quiet_end: event.target.value })
                  }
                />
              </label>
            </div>
          )}
          {availability.email_available ? (
            <>
              <label>
                <input
                  type="checkbox"
                  checked={draft.notifications.email_opt_in}
                  onChange={(event) =>
                    notify({ email_opt_in: event.target.checked })
                  }
                />{" "}
                Explicitly opt in to email at my verified account address
              </label>
              {draft.notifications.email_opt_in && (
                <label>
                  Approved research email channel
                  <select
                    required
                    value={draft.notifications.email_channel_id || ""}
                    onChange={(event) =>
                      notify({ email_channel_id: event.target.value })
                    }
                  >
                    <option value="">Select an approved channel</option>
                    {emailChannels.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <p>
                Email requires server enablement, a workspace channel approved
                for research digests and a verified account address.
              </p>
            </>
          ) : (
            <>
              <p>Email is disabled or its existing provider is unavailable.</p>
              {draft.notifications.email_opt_in && (
                <label>
                  <input
                    type="checkbox"
                    checked={draft.notifications.email_opt_in}
                    onChange={(event) =>
                      notify({ email_opt_in: event.target.checked })
                    }
                  />{" "}
                  Email opt-in retained; uncheck to withdraw consent
                </label>
              )}
            </>
          )}
          <p>Research and delivery run independently of browser sessions.</p>
        </fieldset>
        <button disabled={busy || !availability.can_write} type="submit">
          {busy ? "Saving…" : "Save research preferences"}
        </button>
        <p>
          Next scheduled research: {schedule.next_run_at || "Disabled"}. All
          runs exclude the latest seven calendar days. Saving preferences does
          not start a provider call or research assessment.
        </p>
      </form>
    </details>
  );
}
