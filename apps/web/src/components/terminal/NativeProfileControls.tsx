"use client";

import { useState } from "react";
import type { NativeStudioState } from "./useNativeIndicatorStudio";

export function NativeProfileControls({
  studio,
  onTheme,
}: {
  studio: NativeStudioState;
  onTheme: (theme: "dark" | "light") => void;
}) {
  const [name, setName] = useState("My research layout");
  const selected = studio.profiles.find(
    (profile) => profile.id === studio.selectedProfile,
  );
  const exportConfiguration = () => {
    if (!studio.configuration) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(studio.configuration, null, 2)], {
        type: "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "quantrift-indicator-profile.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return (
    <section aria-label="Saved indicator profiles">
      <h3>Profiles & layout</h3>
      <p>
        Profiles are private to your user in this workspace. Saving a layout
        preserves the active configuration across sessions.
      </p>
      <div className="qt-native-inline">
        <label>
          Saved profile
          <select
            value={studio.selectedProfile || ""}
            disabled={studio.saving}
            onChange={(event) => {
              const profile = studio.profiles.find(
                (item) => item.id === event.target.value,
              );
              if (profile) {
                studio.applyProfile(profile);
                setName(profile.name);
                onTheme(profile.configuration.theme);
              }
            }}
          >
            <option value="">Choose a profile</option>
            {studio.profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Profile name
          <input
            value={name}
            maxLength={100}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
      </div>
      <div className="qt-native-actions">
        <button
          type="button"
          disabled={
            !studio.availability?.can_persist || studio.saving || !name.trim()
          }
          onClick={() => void studio.saveProfile(name, false)}
        >
          Create profile
        </button>
        <button
          type="button"
          disabled={!selected || studio.saving || !name.trim()}
          onClick={() => void studio.saveProfile(name, true)}
        >
          Update / rename profile
        </button>
        <button
          type="button"
          disabled={!selected || studio.saving || !name.trim()}
          onClick={() =>
            selected &&
            void studio.duplicateProfile(selected, `${name.slice(0, 90)} copy`)
          }
        >
          Duplicate profile
        </button>
        <button
          type="button"
          disabled={!selected || studio.saving}
          onClick={() => selected && void studio.removeProfile(selected)}
        >
          Delete profile
        </button>
        <button
          type="button"
          disabled={!studio.configuration}
          onClick={exportConfiguration}
        >
          Export configuration JSON
        </button>
        <label className="qt-native-file">
          Import JSON
          <input
            type="file"
            accept="application/json,.json"
            disabled={!studio.availability?.can_persist || studio.saving}
            onChange={async (event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              if (file.size > 100000) {
                studio.setError(
                  "Choose configuration JSON smaller than 100 KB.",
                );
                return;
              }
              try {
                await studio.importProfile(
                  name,
                  JSON.parse(await file.text()) as unknown,
                );
              } catch {
                studio.setError(
                  "The selected file is not valid configuration JSON.",
                );
              }
              event.target.value = "";
            }}
          />
        </label>
        <button
          type="button"
          disabled={
            !studio.availability?.can_persist || studio.saving || !studio.dirty
          }
          onClick={() => void studio.saveLayout()}
        >
          {studio.saving ? "Saving…" : "Save current layout"}
        </button>
        <button
          type="button"
          disabled={studio.saving}
          onClick={() => studio.applyTemplate("clean_structure")}
        >
          Restore defaults
        </button>
      </div>
    </section>
  );
}
