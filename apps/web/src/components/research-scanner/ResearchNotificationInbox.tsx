"use client";

import Link from "next/link";
import type { ApiResult } from "@/lib/api/types";
import type { ResearchInbox } from "@/lib/research-scanner/types";
import * as api from "@/lib/research-scanner/api";

export function ResearchNotificationInbox({
  workspaceId,
  inbox,
  busy,
  inboxOffset,
  setInboxOffset,
  setSelectedRun,
  perform,
}: {
  workspaceId: string;
  inbox: ResearchInbox | undefined;
  busy: boolean;
  inboxOffset: number;
  setInboxOffset: (offset: number) => void;
  setSelectedRun: (id: string) => void;
  perform: <T>(
    action: (signal: AbortSignal) => Promise<ApiResult<T>>,
  ) => Promise<T | undefined>;
}) {
  return (
    <section id="research-inbox" aria-label="Research notification center">
      <h2>Research inbox · {inbox?.unread_count || 0} unread</h2>
      <button
        type="button"
        disabled={busy || !inbox?.unread_count}
        onClick={() =>
          void perform((signal) =>
            api.readAllResearchNotifications(workspaceId, signal),
          )
        }
      >
        Mark all as read
      </button>
      <ul className="qr-research-list">
        {inbox?.messages.map((message) => (
          <li key={message.id}>
            <h3>
              {message.title}
              {message.read_at || message.channel !== "in_app"
                ? ""
                : " · Unread"}
            </h3>
            <p>{message.body}</p>
            <p>
              {message.channel} · {message.status} · {message.created_at} ·
              Provider attempts: {message.attempts}
            </p>
            {message.error_message && (
              <p role="alert">{message.error_message}</p>
            )}
            <div className="qr-research-actions">
              {typeof message.payload_json.run_id === "string" && (
                <button
                  type="button"
                  onClick={() => {
                    setSelectedRun(String(message.payload_json.run_id));
                    document
                      .querySelector('[aria-label="Research run history"]')
                      ?.scrollIntoView({ behavior: "smooth" });
                  }}
                >
                  Inspect research digest
                </button>
              )}
              {typeof message.payload_json.url === "string" &&
                message.payload_json.url.startsWith("/terminal?") && (
                  <Link href={message.payload_json.url}>
                    Inspect research artifact
                  </Link>
                )}
              {!message.read_at && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void perform((signal) =>
                      api.readResearchNotification(
                        workspaceId,
                        message.id,
                        signal,
                      ),
                    )
                  }
                >
                  Mark as read
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {!inbox?.messages.length && (
        <p>
          No research notifications. Delivery requires explicit opt-in and
          server enablement.
        </p>
      )}
      <div className="qr-research-actions">
        <button
          type="button"
          disabled={!inboxOffset}
          onClick={() => setInboxOffset(Math.max(0, inboxOffset - 30))}
        >
          Newer notifications
        </button>
        <button
          type="button"
          disabled={inbox?.messages.length !== 30}
          onClick={() => setInboxOffset(inboxOffset + 30)}
        >
          Older notifications
        </button>
      </div>
    </section>
  );
}
