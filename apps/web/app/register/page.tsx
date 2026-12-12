import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { AuthCard } from "@/components/auth/AuthCard";
import { AuthLayout } from "@/components/auth/AuthLayout";
import { getPublicEnv } from "@/config/env";
import { getServerIdentity } from "@/lib/api/server-auth";
import { safeAuthDestination } from "@/lib/auth/redirects";
import { getAuthSessionToken } from "../api/auth/session";

export const metadata: Metadata = { title: "Create your account", robots: { index: false, follow: false } };

export default async function RegisterPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  if (getPublicEnv().authMode === "session" && await getAuthSessionToken()) {
    const identity = await getServerIdentity();
    if (identity.ok && identity.data.authenticated) redirect(safeAuthDestination(next));
  }
  return <AuthLayout><AuthCard mode="register" nextPath={next} /></AuthLayout>;
}
