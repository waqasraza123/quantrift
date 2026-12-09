"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  apiDelete,
  apiGet,
  apiPatch,
  apiPost,
  apiProgressStream,
  apiPut,
} from "@/lib/api/client";
import {
  copilotBase,
  defaultPreferences,
  isActive,
  type Availability,
  type ContextVersion,
  type Conversation,
  type Message,
  type Preferences,
  type Progress,
  type Selection,
} from "@/lib/research-copilot/types";
import { validMessage } from "@/lib/research-copilot/validation";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function useResearchCopilot(state: TerminalWorkspaceState) {
  const workspaceId = state.workspace?.id;
  const [availability, setAvailability] = useState<Availability | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [contexts, setContexts] = useState<ContextVersion[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [preferences, setPreferences] =
    useState<Preferences>(defaultPreferences);
  const [progress, setProgress] = useState<Progress[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [allContexts, setAllContexts] = useState(false);
  const generation = useRef(0);
  const version = useRef(0);
  const requests = useRef(new Set<AbortController>());
  const selectedId = useRef<string | null>(null);
  const pending = useRef<{ identity: string; id: string } | null>(null);
  const cursors = useRef(new Map<string, number>());
  const workspaceScope = useRef(workspaceId);
  workspaceScope.current = workspaceId;
  const context =
    contexts.find((item) => item.id === conversation?.currentContextId) || null;
  const visibleContext = useRef<string | null | undefined>(undefined);
  visibleContext.current = conversation
    ? allContexts
      ? null
      : context?.id
    : undefined;
  const active =
    messages.find((item) => item.role === "assistant" && isActive(item)) ||
    null;
  const upsert = useCallback((message: Message) => {
    version.current += 1;
    setMessages((rows) =>
      [...rows.filter((item) => item.id !== message.id), message]
        .sort((a, b) => a.ordinal - b.ordinal)
        .slice(-200),
    );
  }, []);

  const reloadConversations = useCallback(
    async (signal?: AbortSignal) => {
      if (!workspaceId) return;
      const result = await apiGet<Conversation[]>(
        `${copilotBase}/conversations`,
        {
          normalize: false,
          signal,
          query: { workspace_id: workspaceId, limit: 50 },
        },
      );
      if (signal?.aborted || workspaceScope.current !== workspaceId) return;
      if (result.ok && Array.isArray(result.data))
        setConversations(
          result.data.filter((item) => item.workspaceId === workspaceId),
        );
      else
        setError(
          result.ok
            ? "Conversation history response is invalid."
            : result.error.message,
        );
    },
    [workspaceId],
  );

  useEffect(() => {
    generation.current += 1;
    requests.current.forEach((controller) => controller.abort());
    requests.current.clear();
    selectedId.current = null;
    pending.current = null;
    cursors.current.clear();
    setConversation(null);
    setContexts([]);
    setMessages([]);
    setConversations([]);
    setProgress([]);
    setError("");
    setDraft("");
    setBusy(false);
    setAvailability(null);
    setPreferences(defaultPreferences);
    if (!workspaceId) return;
    const preferenceVersion = version.current;
    const controller = new AbortController();
    void Promise.all([
      apiGet<Availability>(`${copilotBase}/availability`, {
        normalize: false,
        signal: controller.signal,
      }),
      apiGet<Preferences>(`${copilotBase}/preferences`, {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId },
      }),
      reloadConversations(controller.signal),
    ]).then(([available, saved]) => {
      if (controller.signal.aborted || workspaceScope.current !== workspaceId)
        return;
      if (available.ok && typeof available.data.available === "boolean")
        setAvailability(available.data);
      else
        setAvailability({
          available: false,
          canGenerate: false,
          reason: available.ok
            ? "Copilot availability is invalid."
            : available.error.message,
          maxMessageChars: 4000,
          tools: [],
        });
      if (saved.ok && preferenceVersion === version.current)
        setPreferences(saved.data);
    });
    return () => {
      controller.abort();
      requests.current.forEach((item) => item.abort());
      generation.current += 1;
    };
  }, [workspaceId, reloadConversations]);

  const selectConversation = (row: Conversation | null) => {
    generation.current += 1;
    requests.current.forEach((controller) => controller.abort());
    requests.current.clear();
    selectedId.current = row?.id || null;
    pending.current = null;
    setConversation(row);
    setContexts([]);
    setMessages([]);
    setProgress([]);
    setAllContexts(false);
    setDraft("");
    setError("");
    setBusy(false);
  };

  useEffect(() => {
    if (!state.copilotConversationId || !workspaceId) return;
    const controller = new AbortController();
    void apiGet<Conversation>(
      `${copilotBase}/conversations/${state.copilotConversationId}`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId },
      },
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok && result.data.workspaceId === workspaceId)
        selectConversation(result.data);
      else
        setError(
          result.ok
            ? "Reflection conversation scope is invalid."
            : result.error.message,
        );
    });
    return () => controller.abort();
  }, [state.copilotConversationId, workspaceId]);

  const loadMessages = useCallback(
    async (
      id: string,
      contextId: string | null,
      signal?: AbortSignal,
      before?: number,
    ) => {
      if (!workspaceId) return;
      const owner = generation.current;
      const result = await apiGet<Message[]>(
        `${copilotBase}/conversations/${id}/messages`,
        {
          normalize: false,
          signal,
          query: {
            workspace_id: workspaceId,
            context_id: contextId || undefined,
            recent: true,
            before_ordinal: before,
            limit: 50,
          },
        },
      );
      if (
        signal?.aborted ||
        owner !== generation.current ||
        selectedId.current !== id ||
        visibleContext.current !== contextId
      )
        return;
      if (!result.ok) {
        setError(result.error.message);
        return;
      }
      if (
        !Array.isArray(result.data) ||
        !result.data.every(
          (item) => validMessage(item) && item.conversationId === id,
        )
      ) {
        setError("Conversation messages failed the response contract.");
        return;
      }
      setMessages((previous) => {
        const incoming = result.data.map((row) => {
          const saved = previous.find((item) => item.id === row.id);
          return saved && !isActive(saved) && isActive(row) ? saved : row;
        });
        const last = incoming.at(-1)?.ordinal ?? -1;
        const retained = previous.filter(
          (row) =>
            !incoming.some((item) => item.id === row.id) &&
            (before !== undefined || row.ordinal > last),
        );
        const combined = [...incoming, ...retained].sort(
          (a, b) => a.ordinal - b.ordinal,
        );
        return combined.slice(-200);
      });
    },
    [workspaceId],
  );

  useEffect(() => {
    if (!conversation || !workspaceId) return;
    const controller = new AbortController(),
      owner = generation.current,
      id = conversation.id;
    void apiGet<ContextVersion[]>(
      `${copilotBase}/conversations/${id}/contexts`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId, limit: 50 },
      },
    ).then((result) => {
      if (
        controller.signal.aborted ||
        owner !== generation.current ||
        selectedId.current !== id
      )
        return;
      if (result.ok && Array.isArray(result.data)) setContexts(result.data);
      else
        setError(
          result.ok
            ? "Research context response is invalid."
            : result.error.message,
        );
    });
    return () => controller.abort();
  }, [conversation?.id, workspaceId]);

  useEffect(() => {
    if (!conversation || !context) return;
    const controller = new AbortController();
    setMessages([]);
    void loadMessages(
      conversation.id,
      allContexts ? null : context.id,
      controller.signal,
    );
    return () => controller.abort();
  }, [conversation?.id, context?.id, allContexts, loadMessages]);

  useEffect(() => {
    if (!active || !workspaceId || !conversation) return;
    const controller = new AbortController(),
      owner = generation.current,
      id = active.id,
      parent = conversation.id;
    let terminal = false;
    const refresh = async () => {
      const seen = version.current;
      const result = await apiGet<Message>(
        `${copilotBase}/conversations/${parent}/messages/${id}`,
        {
          normalize: false,
          signal: controller.signal,
          query: { workspace_id: workspaceId },
        },
      );
      if (
        controller.signal.aborted ||
        owner !== generation.current ||
        selectedId.current !== parent ||
        seen !== version.current
      )
        return;
      if (result.ok && validMessage(result.data) && result.data.id === id) {
        upsert(result.data);
        terminal = !isActive(result.data);
      } else if (!result.ok) setError(result.error.message);
      else {
        setError("The response failed the validated conversational contract.");
        terminal = true;
      }
    };
    const onEvent = async (event: Progress) => {
      if (
        controller.signal.aborted ||
        owner !== generation.current ||
        selectedId.current !== parent ||
        event.messageId !== id ||
        !/^\d+$/.test(event.id)
      )
        return;
      const ordinal = Number(event.id);
      if (ordinal <= (cursors.current.get(id) || 0)) return;
      cursors.current.set(id, ordinal);
      setProgress((items) =>
        [...items.filter((item) => item.messageId === id), event].slice(-30),
      );
      await refresh();
    };
    const pause = () =>
      new Promise<void>((resolve) => {
        const finish = () => {
          clearTimeout(timer);
          controller.signal.removeEventListener("abort", finish);
          resolve();
        };
        const timer = setTimeout(finish, 1500);
        controller.signal.addEventListener("abort", finish, { once: true });
        if (controller.signal.aborted) finish();
      });
    void (async () => {
      while (
        !controller.signal.aborted &&
        !terminal &&
        owner === generation.current
      ) {
        try {
          await apiProgressStream<Progress>(
            `${copilotBase}/conversations/${parent}/messages/${id}/events`,
            {
              signal: controller.signal,
              query: { workspace_id: workspaceId },
              after: cursors.current.get(id) || 0,
              onEvent,
            },
          );
        } catch {
          if (controller.signal.aborted) return;
          const events = await apiGet<Progress[]>(
            `${copilotBase}/conversations/${parent}/messages/${id}/events`,
            {
              normalize: false,
              signal: controller.signal,
              query: {
                workspace_id: workspaceId,
                after: cursors.current.get(id) || 0,
              },
            },
          );
          if (events.ok && Array.isArray(events.data))
            for (const event of events.data) await onEvent(event);
          else if (!events.ok) setError(events.error.message);
        }
        if (!controller.signal.aborted && !terminal) await refresh();
        if (!terminal) await pause();
      }
    })();
    return () => controller.abort();
  }, [active?.id, active?.status, workspaceId, conversation?.id, upsert]);

  async function action<T>(
    path: string,
    body: unknown,
    method: "POST" | "PATCH" | "DELETE" | "PUT" = "POST",
  ): Promise<T | undefined> {
    if (!workspaceId || busy) return;
    const owner = generation.current,
      controller = new AbortController();
    requests.current.add(controller);
    version.current += 1;
    setBusy(true);
    setError("");
    const options = {
      normalize: false,
      signal: controller.signal,
      timeoutMs: 20000,
      query: { workspace_id: workspaceId },
    };
    const result =
      method === "DELETE"
        ? await apiDelete<T>(path, options)
        : method === "PATCH"
          ? await apiPatch<T>(path, body, options)
          : method === "PUT"
            ? await apiPut<T>(path, body, options)
            : await apiPost<T>(path, body, options);
    requests.current.delete(controller);
    if (controller.signal.aborted || owner !== generation.current) return;
    setBusy(false);
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    version.current += 1;
    return result.data;
  }

  const newConversation = async () => {
    if (active || busy || !workspaceId) return;
    const snapshotId = state.researchSnapshot?.id || null;
    const identity = JSON.stringify({
      snapshotId,
      workspaceId,
      kind: "conversation",
    });
    if (pending.current?.identity !== identity)
      pending.current = { identity, id: crypto.randomUUID() };
    const result = await action<Conversation>(`${copilotBase}/conversations`, {
      workspaceId,
      requestId: pending.current.id,
      title: state.researchSnapshot
        ? `${state.researchSnapshot.snapshot.symbol} historical research`
        : "Market research education",
      context: { snapshotId, mode: "as_of" },
    });
    if (result) {
      pending.current = null;
      selectConversation(result);
      await reloadConversations();
      return result;
    }
    return null;
  };
  const send = async (text = draft) => {
    if (!conversation || !context || active || !text.trim()) return;
    const identity = JSON.stringify({
      conversation: conversation.id,
      context: context.id,
      text,
    });
    if (pending.current?.identity !== identity)
      pending.current = { identity, id: crypto.randomUUID() };
    const result = await action<Message>(
      `${copilotBase}/conversations/${conversation.id}/messages`,
      { requestId: pending.current.id, contextId: context.id, text },
    );
    if (result && !validMessage(result)) {
      setError("The submitted message failed the response contract.");
      return;
    }
    if (result && validMessage(result)) {
      pending.current = null;
      setDraft("");
      upsert(result);
      await loadMessages(conversation.id, allContexts ? null : context.id);
    }
  };
  const cancel = async (message: Message) => {
    if (!conversation) return;
    const result = await action<Message>(
      `${copilotBase}/conversations/${conversation.id}/messages/${message.id}/cancel`,
      undefined,
    );
    if (result && validMessage(result)) upsert(result);
  };
  const retry = async (message: Message) => {
    if (!conversation || !context || message.contextId !== context.id) return;
    const identity = `retry:${message.id}:${context.id}`;
    if (pending.current?.identity !== identity)
      pending.current = { identity, id: crypto.randomUUID() };
    const result = await action<Message>(
      `${copilotBase}/conversations/${conversation.id}/messages/${message.id}/retry`,
      { requestId: pending.current.id, contextId: context.id },
    );
    if (result && validMessage(result)) {
      pending.current = null;
      upsert(result);
    }
  };
  const changeContext = async (selection: Selection) => {
    if (!conversation || active) return;
    const identity = JSON.stringify({
      conversation: conversation.id,
      selection,
    });
    if (pending.current?.identity !== identity)
      pending.current = { identity, id: crypto.randomUUID() };
    const result = await action<ContextVersion>(
      `${copilotBase}/conversations/${conversation.id}/contexts`,
      { requestId: pending.current.id, selection },
    );
    if (result) {
      pending.current = null;
      setMessages([]);
      setProgress([]);
      setAllContexts(false);
      setContexts((rows) => [
        result,
        ...rows.filter((item) => item.id !== result.id),
      ]);
      setConversation({ ...conversation, currentContextId: result.id });
    }
  };
  const remove = async () => {
    if (!conversation) return;
    const result = await action<{ deleted: boolean }>(
      `${copilotBase}/conversations/${conversation.id}`,
      undefined,
      "DELETE",
    );
    if (result?.deleted) {
      selectConversation(null);
      await reloadConversations();
    }
  };
  const rename = async (title: string) => {
    if (!conversation) return;
    const result = await action<Conversation>(
      `${copilotBase}/conversations/${conversation.id}`,
      { title },
      "PATCH",
    );
    if (result) {
      setConversation(result);
      await reloadConversations();
    }
  };
  const savePreferences = async (value: Preferences | null) => {
    const result = await action<Preferences>(
      `${copilotBase}/preferences`,
      value,
      value ? "PUT" : "DELETE",
    );
    if (result) setPreferences(result);
  };
  const exportHistory = async () => {
    if (!conversation || !workspaceId) return;
    const owner = generation.current,
      controller = new AbortController();
    requests.current.add(controller);
    const result = await apiGet<unknown>(
      `${copilotBase}/conversations/${conversation.id}/export`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId, limit: 100 },
      },
    );
    requests.current.delete(controller);
    if (controller.signal.aborted || owner !== generation.current) return;
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(result.data, null, 2)], {
        type: "application/json",
      }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `quantrift-conversation-${conversation.id}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  };
  return {
    availability,
    conversations,
    conversation,
    contexts,
    context,
    messages,
    preferences,
    progress,
    draft,
    setDraft,
    error,
    setError,
    busy,
    active,
    allContexts,
    setAllContexts,
    selectConversation,
    newConversation,
    send,
    cancel,
    retry,
    changeContext,
    remove,
    rename,
    savePreferences,
    exportHistory,
    loadEarlier: () =>
      conversation && messages.length > 0
        ? loadMessages(
            conversation.id,
            allContexts ? null : context?.id || null,
            undefined,
            messages[0].ordinal,
          )
        : undefined,
  };
}

export type ResearchCopilotState = ReturnType<typeof useResearchCopilot>;
