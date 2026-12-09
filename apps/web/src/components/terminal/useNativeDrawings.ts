"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { studioDrawings, writeStudioDrawing } from "@/lib/indicator-studio/api";
import type {
  NativeCalculation,
  NativeDrawing,
  NativeDrawingWrite,
  NativeTimeframe,
} from "@/lib/indicator-studio/types";
import { nativeAppearance } from "@/lib/indicator-studio/types";
import { unwrap } from "@/lib/terminal/api";

type Change = { before: NativeDrawing | null; after: NativeDrawing };
type Context = {
  workspaceId: string;
  symbolId: string;
  sourceId: string;
  timeframe: NativeTimeframe;
  observationAt: string | null;
  ownerScope: string;
  enabled: boolean;
  canPersist: boolean;
  maxDrawings: number;
};

export function useNativeDrawings(context: Context) {
  const client = useQueryClient();
  const scope = JSON.stringify([
    context.ownerScope,
    context.workspaceId,
    context.symbolId,
    context.sourceId,
    context.timeframe,
    context.observationAt,
  ]);
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const [selected, setSelected] = useState("");
  const [undo, setUndo] = useState<Change[]>([]);
  const [redo, setRedo] = useState<Change[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const activeRequest = useRef<AbortController | null>(null);
  const queryKey = ["native-chart-drawings", scope];
  const query = useQuery({
    queryKey,
    enabled:
      context.enabled &&
      context.canPersist &&
      !!context.observationAt &&
      !!context.symbolId &&
      !!context.sourceId,
    queryFn: async ({ signal }) =>
      unwrap(
        await studioDrawings(
          context.workspaceId,
          {
            symbol_id: context.symbolId,
            source_id: context.sourceId,
            timeframe: context.timeframe,
            observation_at: context.observationAt!,
          },
          signal,
        ),
      ),
    retry: false,
    refetchOnWindowFocus: false,
  });
  useEffect(() => {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setUndo([]);
    setRedo([]);
    setSelected("");
    setError("");
    setSaving(false);
    return () => activeRequest.current?.abort();
  }, [scope]);

  async function persist(
    value: NativeDrawingWrite,
  ): Promise<NativeDrawing | null> {
    if (!context.canPersist || activeRequest.current) return null;
    const owner = scopeRef.current;
    const controller = new AbortController();
    activeRequest.current = controller;
    setSaving(true);
    setError("");
    const result = await writeStudioDrawing(
      context.workspaceId,
      value,
      controller.signal,
    );
    if (owner !== scopeRef.current || controller.signal.aborted) return null;
    activeRequest.current = null;
    setSaving(false);
    if (!result.ok) {
      setError(result.error.message);
      return null;
    }
    client.setQueryData<NativeDrawing[]>(queryKey, (current) => [
      result.data,
      ...(current || []).filter((drawing) => drawing.id !== result.data.id),
    ]);
    setSelected(result.data.id);
    return result.data;
  }

  function write(drawing: NativeDrawing): NativeDrawingWrite {
    const { revision, created_at, updated_at, exchange, market, ...stored } =
      drawing;
    return { ...stored, expected_revision: revision };
  }

  async function create(
    tool: NativeDrawing["tool"],
    points: NativeDrawing["points"],
    response: NativeCalculation | null,
  ) {
    if (!response || !context.observationAt) return;
    if (!context.canPersist) {
      setError(
        "Sign in with chart preference permission to save research annotations.",
      );
      return;
    }
    if (
      (query.data || []).filter((drawing) => !drawing.deleted).length >=
      context.maxDrawings
    ) {
      setError("Delete a drawing before adding another.");
      return;
    }
    const saved = await persist({
      id: crypto.randomUUID(),
      symbol_id: context.symbolId,
      source_id: context.sourceId,
      timeframe: context.timeframe,
      observation_at: new Date(context.observationAt).toISOString(),
      tool,
      points,
      text: tool === "text" ? "Research annotation" : "",
      appearance: { ...nativeAppearance },
      visible: true,
      locked: false,
      deleted: false,
      expected_revision: null,
    });
    if (saved) {
      setUndo((history) =>
        [...history, { before: null, after: saved }].slice(-100),
      );
      setRedo([]);
    }
  }

  async function update(
    drawing: NativeDrawing,
    change: Partial<NativeDrawingWrite>,
  ) {
    const saved = await persist({ ...write(drawing), ...change });
    if (saved) {
      setUndo((history) =>
        [...history, { before: drawing, after: saved }].slice(-100),
      );
      setRedo([]);
    }
  }

  async function undoChange() {
    const change = undo.at(-1);
    if (!change) return;
    const current = query.data?.find(
      (drawing) => drawing.id === change.after.id,
    );
    if (!current) return;
    const target = change.before
      ? { ...write(change.before), expected_revision: current.revision }
      : { ...write(current), deleted: true };
    if (await persist(target)) {
      setUndo((history) => history.slice(0, -1));
      setRedo((history) => [...history, change]);
    }
  }

  async function redoChange() {
    const change = redo.at(-1);
    if (!change) return;
    const current = query.data?.find(
      (drawing) => drawing.id === change.after.id,
    );
    if (!current) return;
    if (
      await persist({
        ...write(change.after),
        expected_revision: current.revision,
      })
    ) {
      setRedo((history) => history.slice(0, -1));
      setUndo((history) => [...history, change]);
    }
  }

  return {
    drawings: query.data || [],
    selected,
    setSelected,
    create,
    update,
    undo: undoChange,
    redo: redoChange,
    canUndo: !!undo.length && !saving,
    canRedo: !!redo.length && !saving,
    saving,
    error: error || query.error?.message || "",
    setError,
    refresh: query.refetch,
  };
}

export type NativeDrawingsState = ReturnType<typeof useNativeDrawings>;
