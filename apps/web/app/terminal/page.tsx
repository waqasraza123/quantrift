import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getPublicEnv } from "@/config/env";
import {
  getWorkspaceDefaultContext,
  listWorkspaces,
  listSymbols,
} from "@/lib/api/market";
import { TerminalWorkspace } from "@/components/terminal/TerminalWorkspace";
import "./terminal.css";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Research terminal",
  robots: { index: false, follow: false },
};

export default async function TerminalPage() {
  const sessionMode = getPublicEnv().authMode === "session";
  const [context, workspaces, symbols] = await Promise.all([
    sessionMode ? getWorkspaceDefaultContext() : null,
    sessionMode ? null : listWorkspaces(),
    listSymbols(),
  ]);
  if (
    sessionMode &&
    context &&
    ((!context.ok && context.error.status === 401) ||
      (context.ok && !context.data.user))
  )
    redirect("/login?next=%2Fterminal");
  if (context && !context.ok)
    return (
      <main className="qt-bootstrap-error">
        <h1>Research terminal unavailable</h1>
        <p>Your workspace could not be loaded. Please reload to reconnect.</p>
        <a href="/terminal">Try again</a>
      </main>
    );
  if (workspaces && !workspaces.ok && workspaces.error.status === 401)
    redirect("/login?next=%2Fterminal");
  return (
    <TerminalWorkspace
      workspaces={
        context?.ok
          ? context.data.available_workspaces
          : workspaces?.ok
            ? workspaces.data
            : []
      }
      symbols={symbols.ok ? symbols.data : []}
      userId={context?.ok ? context.data.user?.id || "local" : "local"}
      initialError={
        workspaces && !workspaces.ok
          ? workspaces.error.message
          : !symbols.ok
            ? symbols.error.message
            : null
      }
    />
  );
}
