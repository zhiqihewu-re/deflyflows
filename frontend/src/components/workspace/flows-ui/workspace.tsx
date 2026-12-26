"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileStack, PanelRightOpen } from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { v4 as uuid } from "uuid";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { fetch as gateway } from "@/core/api/fetcher";
import { useAuth } from "@/core/auth/AuthProvider";
import { getBackendBaseURL } from "@/core/config";
import { useI18nContext } from "@/core/i18n/context";
import { editorStrings } from "@/core/i18n/locales/flows-editor";

import { useFlowSelection } from "../flow-selection";

import { DeckEditor } from "./editors";
import {
  createDraft,
  documentSchema,
  proposeEdit,
  type FlowDocument,
} from "./model";

const endpoint = () => getBackendBaseURL() + "/api/flows-ui/documents";
const historySchema = z.object({
  document: documentSchema,
  history: z.array(documentSchema),
});
type History = z.infer<typeof historySchema>;
type Edit = ReturnType<typeof proposeEdit>;
type Memory = {
  draft: FlowDocument;
  selected: string;
  moved: string;
  tab: string;
  scroll: number;
  dirty: boolean;
};
type Action = "save" | "restore" | "generate";

async function read(threadId: string, signal: AbortSignal, id?: string) {
  const response = await gateway(
    endpoint() +
      (id ? "/" + encodeURIComponent(id) : "") +
      "?thread_id=" +
      encodeURIComponent(threadId),
    { signal, cache: "no-store" },
  );
  if (!response.ok) throw new Error(String(response.status));
  return (await response.json()) as unknown;
}

function useEditor(threadId: string, userId: string) {
  const { locale } = useI18nContext();
  const t = editorStrings(locale);
  const client = useQueryClient();
  const { documentId, kind, onSelect, onAsk, registerEdit } =
    useFlowSelection();
  const scope = documentId ?? kind;
  const [open, setOpen] = useState(Boolean(scope));
  const [activeScope, setActiveScope] = useState(scope);
  const [full, setFull] = useState(false);
  const close = useCallback(() => {
    setOpen(false);
    setFull(false);
  }, []);
  const [view, setView] = useState<Memory>();
  const [previews, setPreviews] = useState<{ name: string; page: number }[]>(
    [],
  );
  const [prompt, setPrompt] = useState("");
  const [csv, setCsv] = useState("");
  const [source, setSource] = useState("");
  const [suggestion, setSuggestion] = useState<Edit>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState<number>();
  const inflight = useRef<AbortController | null>(null);
  const last = useRef<{ payload: string; request: string } | null>(null);
  const key = ["flows-ui-documents", userId, threadId] as const;
  const drafts = [
    "flows-ui-editing",
    userId,
    threadId,
    documentId ?? kind,
  ] as const;
  const documents = useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => {
      const parsed = z
        .object({ documents: z.array(z.unknown()) })
        .parse(await read(threadId, signal));
      return parsed.documents.flatMap((row) => {
        const result = documentSchema.safeParse(row);
        return result.success && result.data.thread_id === threadId
          ? [result.data]
          : [];
      });
    },
    retry: false,
    staleTime: 30000,
  });
  const details = useQuery({
    queryKey: [...key, documentId],
    enabled: !!documentId,
    retry: false,
    queryFn: async ({ signal }) => {
      const result = historySchema.parse(
        await read(threadId, signal, documentId),
      );
      if (
        [result.document, ...result.history].some(
          (doc) => doc.thread_id !== threadId || doc.id !== documentId,
        )
      )
        throw new Error("Invalid document");
      return result;
    },
  });
  const latest = details.data?.document;
  const doc = activeScope === scope ? view?.draft : undefined;
  const selected =
    doc?.kind === "commission"
      ? ((
          doc.content.samples.find((s) => s.id === view?.selected) ??
          doc.content.samples[0]
        )?.id ?? "")
      : doc?.kind === "deck"
        ? ((
            doc.content.sections.find((s) => s.id === view?.selected) ??
            doc.content.sections[0]
          )?.id ?? "")
        : (view?.selected ?? "");
  const dirty = view?.dirty ?? false;
  const tab = view?.tab ?? "basic";
  const history = details.data?.history ?? [];
  const stale = !!(latest && doc && latest.revision > doc.revision);
  const currentTitle = kind ? t[kind] : "";
  useEffect(() => {
    if (activeScope === scope) return;
    setActiveScope(scope);
    if (documentId && view?.draft.id === documentId) return;
    inflight.current?.abort();
    inflight.current = null;
    last.current = null;
    setView(undefined);
    setBusy(false);
    setOpen(!!scope);
    setFull(false);
    setPrompt("");
    setCsv("");
    setSource("");
    setPreviews([]);
    setSuggestion(undefined);
    setVersion(undefined);
    setError("");
  }, [activeScope, scope, documentId, view?.draft.id]);
  useEffect(() => {
    if (activeScope !== scope) return;
    const key = ["flows-ui-editing", userId, threadId, documentId ?? kind];
    const existing = client.getQueryData<Memory>(key);
    if (documentId && !latest) return;
    const draft =
      latest ?? (kind ? createDraft(kind, threadId, currentTitle) : undefined);
    if (!draft) return;
    setView(
      (old) =>
        old ??
        (existing &&
        (existing.dirty || existing.draft.revision === draft.revision)
          ? existing
          : {
              draft,
              selected: "",
              moved: "",
              tab: "basic",
              scroll: 0,
              dirty: false,
            }),
    );
  }, [
    activeScope,
    scope,
    client,
    latest,
    kind,
    documentId,
    userId,
    threadId,
    currentTitle,
  ]);
  useEffect(() => {
    if (
      !view ||
      activeScope !== scope ||
      (view.draft.revision > 0 && !documentId)
    )
      return;
    client.setQueryData(
      ["flows-ui-editing", userId, threadId, documentId ?? kind],
      view,
    );
  }, [activeScope, scope, client, userId, threadId, documentId, kind, view]);
  useEffect(
    () => () => {
      inflight.current?.abort();
    },
    [],
  );
  useEffect(() => {
    if (!dirty && !csv && !source && !prompt) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, csv, source, prompt]);
  const select = (id: string) => setView((v) => v && { ...v, selected: id });
  const setTab = (tab: string) => setView((v) => v && { ...v, tab });
  const onMove = (id: string) => setView((v) => v && { ...v, moved: id });
  const setScroll = useCallback(
    (scroll: number) =>
      setView((v) => (v && v.scroll !== scroll ? { ...v, scroll } : v)),
    [],
  );
  const setDoc = (draft: FlowDocument) => {
    if (inflight.current || version) return;
    setView((v) => v && { ...v, draft, dirty: true });
    setError("");
    setSuggestion(undefined);
  };
  const applyInstruction = useCallback(
    (text: string) => {
      if (!doc || version || inflight.current || suggestion) return false;
      const proposal = proposeEdit(doc, text, selected, view?.moved ?? "");
      if (!proposal) return false;
      select(proposal.id);
      if (doc.kind === "commission") setTab("sample");
      setSuggestion(proposal);
      setOpen(true);
      return true;
    },
    [doc, version, suggestion, selected, view?.moved],
  );
  useEffect(() => {
    registerEdit(applyInstruction);
    return () => registerEdit(null);
  }, [registerEdit, applyInstruction]);
  const reload = async () => {
    if (dirty && !window.confirm(t.confirmDiscard)) return;
    const result = await details.refetch();
    if (!result.data || result.isError) return;
    setView((v) => v && { ...v, draft: result.data.document, dirty: false });
    setVersion(undefined);
    setSuggestion(undefined);
    setError("");
  };
  async function save(action: Action, restore_revision?: number) {
    if (!doc || !view || inflight.current || stale || suggestion) return;
    if (action === "generate" && !window.confirm(t.confirmGen)) return;
    if (action === "restore" && dirty) return;
    const controller = new AbortController();
    inflight.current = controller;
    setBusy(true);
    setError("");
    try {
      const body = {
        action,
        id: doc.id,
        thread_id: threadId,
        title: doc.title,
        kind: doc.kind,
        content: doc.content,
        base_revision: doc.revision,
        restore_revision,
      };
      const payload = JSON.stringify(body);
      if (last.current?.payload !== payload)
        last.current = { payload, request: uuid() };
      const response = await gateway(endpoint(), {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, request_id: last.current.request }),
      });
      if (controller.signal.aborted) return;
      if (!response.ok) {
        if (response.status === 409) {
          setError(t.conflict);
          if (documentId) void details.refetch();
        } else
          setError(
            response.status === 422 || response.status === 400
              ? t.invalid
              : t.failure,
          );
        return;
      }
      const updated = documentSchema.parse(await response.json());
      if (
        controller.signal.aborted ||
        updated.id !== doc.id ||
        updated.thread_id !== threadId
      )
        return;
      last.current = null;
      const next = { ...view, draft: updated, dirty: false };
      setView(next);
      setVersion(undefined);
      client.setQueryData<History>([...key, updated.id], {
        document: updated,
        history: [
          updated,
          ...history.filter((d) => d.revision < updated.revision),
        ],
      });
      client.setQueryData([...drafts.slice(0, -1), updated.id], next);
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["flows-ui-index"] });
      if (documentId !== updated.id) {
        client.removeQueries({ queryKey: drafts, exact: true });
        onSelect(updated.id);
      }
    } catch {
      if (!controller.signal.aborted) setError(t.failure);
    } finally {
      if (!controller.signal.aborted) {
        inflight.current = null;
        setBusy(false);
      }
    }
  }
  return {
    t,
    doc,
    documents: documents.data ?? [],
    open,
    setOpen,
    close,
    full,
    setFull,
    dirty,
    selected,
    select,
    onMove,
    scroll: view?.scroll ?? 0,
    setScroll,
    tab,
    setTab,
    history,
    version,
    setVersion,
    busy,
    save,
    setDoc,
    stale,
    reload,
    suggestion,
    setSuggestion,
    applyInstruction,
    onAsk,
    onSelect,
    previews,
    setPreviews,
    prompt,
    setPrompt,
    imports: { csv, setCsv, source, setSource },
    error: details.isError ? t.unavailable : stale ? t.conflict : error,
    retry: details.refetch,
  };
}

type Editor = ReturnType<typeof useEditor>;
const Context = createContext<Editor | null>(null);
export function useFlowsEditor() {
  return useContext(Context);
}

export function FlowsProvider({
  threadId,
  children,
}: {
  threadId: string;
  children: ReactNode;
}) {
  const { user } = useAuth();
  return (
    <EditorProvider
      key={JSON.stringify([user?.id, threadId])}
      threadId={threadId}
      userId={user?.id ?? ""}
    >
      {children}
    </EditorProvider>
  );
}

function EditorProvider({
  children,
  threadId,
  userId,
}: {
  children: ReactNode;
  threadId: string;
  userId: string;
}) {
  const editor = useEditor(threadId, userId);
  return <Context.Provider value={editor}>{children}</Context.Provider>;
}

export function FlowsCard() {
  const editor = useFlowsEditor();
  const [expanded, setExpanded] = useState(false);
  if (!editor) return null;
  const { t, doc, documents, busy, error, selected, select, setDoc, onMove } =
    editor;
  if (!doc && !documents.length && !error) return null;
  return (
    <section
      aria-label={t.panel}
      className="bg-card mx-auto mb-2 max-h-[32dvh] w-full overflow-y-auto rounded-xl border p-2 text-sm shadow-xs"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <FileStack aria-hidden className="text-primary ml-1 size-4" />
        {doc ? (
          <>
            <span className="min-w-0 flex-1 truncate font-medium">
              {doc.title || t[doc.kind]}
            </span>
            <span className="text-muted-foreground">
              {editor.dirty || !doc.revision ? t.unsaved : "V" + doc.revision}
            </span>
            {doc.kind === "deck" && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setExpanded(!expanded)}
                aria-expanded={expanded}
              >
                {t.slide} · {doc.content.sections.length}
              </Button>
            )}
          </>
        ) : (
          <span>{error || t.panel}</span>
        )}
        {!doc &&
          documents.map((item) => (
            <Button
              key={item.id}
              type="button"
              size="sm"
              variant="outline"
              onClick={() => editor.onSelect(item.id)}
            >
              <span className="max-w-40 truncate">{item.title}</span>
            </Button>
          ))}
        {(doc ?? error) && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() =>
              editor.open ? editor.close() : editor.setOpen(true)
            }
          >
            <PanelRightOpen />
            {editor.open ? t.close : t.open}
          </Button>
        )}
      </div>
      {doc?.kind === "deck" && expanded && (
        <fieldset
          className="mt-2 min-w-0"
          disabled={busy || !!editor.version || !!editor.suggestion}
        >
          <DeckEditor
            compact
            {...{ doc, t, selected, select, setDoc, onMove }}
          />
        </fieldset>
      )}
    </section>
  );
}
