"use client";
import { useSearchParams } from "next/navigation";
import { createContext, useCallback, useContext, useMemo, useRef } from "react";

export type FlowKind = "review" | "commission" | "deck";
type Edit = (text: string) => boolean;
interface Selection {
  kind?: FlowKind;
  documentId?: string;
  onSelect: (id: string) => void;
  onClose: () => void;
  onAsk: (text: string) => void;
  registerEdit: (edit: Edit | null) => void;
  registerComposer: (ask: ((text: string) => void) | null) => void;
  start?: (kind: FlowKind) => Promise<void>;
}
const noop = () => undefined;
export const FlowSelection = createContext<Selection>({
  onSelect: noop,
  onClose: noop,
  onAsk: noop,
  registerComposer: noop,
  registerEdit: noop,
});
export const useFlowSelection = () => useContext(FlowSelection);
function replaceDocument(id?: string) {
  const url = new URL(window.location.href);
  url.searchParams.delete("flow");
  if (id) url.searchParams.set("document", id);
  else url.searchParams.delete("document");
  window.history.replaceState(null, "", url);
}
export function useFlowController(start?: Selection["start"]) {
  const params = useSearchParams();
  const edit = useRef<Edit | null>(null);
  const composer = useRef<((text: string) => void) | null>(null);
  const registerEdit = useCallback<Selection["registerEdit"]>((fn) => {
    edit.current = fn;
  }, []);
  const registerComposer = useCallback<Selection["registerComposer"]>((fn) => {
    composer.current = fn;
  }, []);
  const documentId = params.get("document") ?? undefined;
  const kind = params.get("flow");
  const selection = useMemo<Selection>(
    () => ({
      kind:
        kind === "review" || kind === "deck" || kind === "commission"
          ? kind
          : undefined,
      documentId,
      start,
      onSelect: replaceDocument,
      onClose: () => replaceDocument(),
      onAsk: (text) => composer.current?.(text),
      registerEdit,
      registerComposer,
    }),
    [documentId, kind, start, registerEdit, registerComposer],
  );
  return { selection, edit };
}
