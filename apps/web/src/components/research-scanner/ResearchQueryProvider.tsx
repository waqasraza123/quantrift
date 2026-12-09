"use client";

import { useState, type ReactNode } from "react";
import {
  QueryCache,
  MutationCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { TerminalApiError } from "@/lib/terminal/api";
import { getPublicEnv } from "@/config/env";

export function ResearchQueryProvider({ children }: { children: ReactNode }) {
  const [client] = useState(() => {
    const onError = (error: Error) => {
      if (
        typeof window !== "undefined" &&
        error instanceof TerminalApiError &&
        error.status === 401 &&
        getPublicEnv().authMode === "session"
      ) {
        window.location.assign(
          `/login?${new URLSearchParams({ next: window.location.pathname + window.location.search })}`,
        );
      }
    };
    return new QueryClient({
      queryCache: new QueryCache({ onError }),
      mutationCache: new MutationCache({ onError }),
      defaultOptions: {
        queries: {
          retry: false,
          staleTime: 30_000,
          gcTime: 300_000,
          refetchOnWindowFocus: false,
        },
      },
    });
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
