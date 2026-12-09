"use client";

import Link from "next/link";
import { ResearchQueryProvider } from "./ResearchQueryProvider";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api/client";
import { researchAvailability } from "@/lib/research-scanner/api";
import { unwrap } from "@/lib/terminal/api";

export function ResearchInboxLink(props: {
  workspaceId: string;
  userId: string;
}) {
  return (
    <ResearchQueryProvider>
      <InboxLinkContent {...props} />
    </ResearchQueryProvider>
  );
}

function InboxLinkContent({
  workspaceId,
  userId,
}: {
  workspaceId: string;
  userId: string;
}) {
  const availability = useQuery({
    queryKey: ["research-inbox-availability", userId, workspaceId],
    enabled: !!userId,
    queryFn: async ({ signal }) =>
      unwrap(await researchAvailability(workspaceId, signal)),
    retry: false,
  });
  const summary = useQuery({
    queryKey: ["research-inbox-summary", userId, workspaceId],
    enabled: !!userId && availability.data?.enabled === true,
    queryFn: async ({ signal }) =>
      unwrap(
        await apiGet<{ unread_count: number }>(
          `/workspaces/${workspaceId}/research-scanner/inbox/summary`,
          { signal, normalize: false },
        ),
      ),
    refetchInterval: 30_000,
    retry: false,
  });
  return (
    <p className="mt-3 text-sm">
      <Link
        href={`/terminal/research-scanner?workspaceId=${encodeURIComponent(workspaceId)}#research-inbox`}
      >
        Historical research inbox
        {summary.data ? ` · ${summary.data.unread_count} unread` : ""}
      </Link>
      {summary.error && (
        <span role="status"> · Research inbox count is unavailable.</span>
      )}
    </p>
  );
}
