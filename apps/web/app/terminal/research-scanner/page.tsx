import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getServerIdentity } from "@/lib/api/server-auth";
import { listWorkspaces } from "@/lib/api/market";
import { getPublicEnv } from "@/config/env";
import { AppShell } from "@/components/layout/AppShell";
import { ResearchScanner } from "@/components/research-scanner/ResearchScanner";
import "../terminal.css";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: "Historical research scanner",
  robots: { index: false, follow: false },
};

export default async function ResearchScannerPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const params = await searchParams;
  const identity = await getServerIdentity();
  if (
    getPublicEnv().authMode === "session" &&
    ((!identity.ok && identity.error.status === 401) ||
      (identity.ok && !identity.data.authenticated))
  )
    redirect("/login?next=%2Fterminal%2Fresearch-scanner");
  if (getPublicEnv().authMode === "session" && !identity.ok)
    return (
      <main className="qt-bootstrap-error">
        <h1>Historical research unavailable</h1>
        <p>Your session could not be verified. Reload to reconnect.</p>
        <a href="/terminal/research-scanner">Try again</a>
      </main>
    );
  const workspaces = await listWorkspaces();
  const selectedWorkspaceId =
    params.workspaceId ||
    (identity.ok ? identity.data.workspace?.id : undefined);
  const workspace = workspaces.ok
    ? selectedWorkspaceId
      ? workspaces.data.find((item) => item.id === selectedWorkspaceId)
      : workspaces.data[0]
    : undefined;
  return (
    <AppShell
      appName={getPublicEnv().appName}
      workspaceId={workspace?.id}
      workspaceName={workspace?.name}
    >
      <ResearchScanner
        initialWorkspaceId={selectedWorkspaceId}
        workspaces={workspaces.ok ? workspaces.data : []}
        userId={identity.ok ? identity.data.user?.id || "" : ""}
        initialError={
          !workspaces.ok
            ? workspaces.error.message
            : !identity.ok
              ? identity.error.message
              : null
        }
      />
    </AppShell>
  );
}
