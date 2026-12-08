"use client";

import { timeframes } from "@/lib/terminal/types";
import type { ResearchCopilotState } from "./useResearchCopilot";

export function CopilotPreferences({ chat }: { chat: ResearchCopilotState }) {
  return (
    <details>
      <summary>Explicit educational preferences</summary>
      <label>
        Explanation depth
        <select
          value={chat.preferences.explanationDepth}
          onChange={(event) =>
            void chat.savePreferences({
              ...chat.preferences,
              explanationDepth: event.target
                .value as typeof chat.preferences.explanationDepth,
            })
          }
        >
          {["brief", "standard", "detailed"].map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
      </label>
      <label>
        Terminology
        <select
          value={chat.preferences.terminology}
          onChange={(event) =>
            void chat.savePreferences({
              ...chat.preferences,
              terminology: event.target
                .value as typeof chat.preferences.terminology,
            })
          }
        >
          <option value="plain">Plain language</option>
          <option value="technical">Technical terms</option>
        </select>
      </label>
      <label>
        Presentation
        <select
          value={chat.preferences.presentation}
          onChange={(event) =>
            void chat.savePreferences({
              ...chat.preferences,
              presentation: event.target
                .value as typeof chat.preferences.presentation,
            })
          }
        >
          <option value="structured">Structured evidence</option>
          <option value="narrative">Narrative</option>
        </select>
      </label>
      {(["higherTimeframe", "lowerTimeframe"] as const).map((field) => (
        <label key={field}>
          Preferred {field === "higherTimeframe" ? "higher" : "lower"} timeframe
          <select
            disabled={chat.busy}
            value={chat.preferences[field]}
            onChange={(event) =>
              void chat.savePreferences({
                ...chat.preferences,
                [field]: event.target.value,
              })
            }
          >
            {timeframes.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      ))}
      <label>
        <input
          type="checkbox"
          checked={chat.preferences.detailedLimitations}
          onChange={(event) =>
            void chat.savePreferences({
              ...chat.preferences,
              detailedLimitations: event.target.checked,
            })
          }
        />{" "}
        Prefer detailed explanations of statistical limitations; critical
        warnings always remain visible
      </label>
      <button
        disabled={chat.busy}
        onClick={() => void chat.savePreferences(null)}
      >
        Delete saved preferences
      </button>
    </details>
  );
}
