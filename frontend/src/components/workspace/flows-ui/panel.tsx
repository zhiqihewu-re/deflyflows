"use client";
import {
  ChevronLeft,
  History,
  Maximize2,
  Minimize2,
  Send,
  X,
} from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useIsMobile } from "@/hooks/use-mobile";
import { cn } from "@/lib/utils";

import { CommissionEditor, DeckEditor, Field, ReviewEditor } from "./editors";
import { Artifacts, Attachments, ImportDeck, Preview } from "./files";
import { useFlowsEditor } from "./workspace";

export function FlowsPanel() {
  const editor = useFlowsEditor();
  const mobile = useIsMobile();
  const [showHistory, setShowHistory] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const full = editor?.full ?? false;
  const hasPreview = !!editor?.previews.length;
  const savedScroll = editor?.scroll ?? 0;
  const lastScroll = useRef(savedScroll);
  useLayoutEffect(() => {
    lastScroll.current = savedScroll;
  }, [savedScroll]);
  useLayoutEffect(() => {
    if (scroll.current) scroll.current.scrollTop = lastScroll.current;
  }, [full, mobile, hasPreview, editor?.doc?.id]);
  if (!editor) return null;
  const {
    previews,
    setPreviews,
    prompt,
    setPrompt,
    doc,
    t,
    error,
    close,
    retry,
    setFull,
    version,
    setVersion,
    history,
    busy,
    dirty,
    suggestion,
    setSuggestion,
    save,
    selected,
    select,
    setDoc,
    onMove,
    tab,
    setTab,
    stale,
  } = editor;
  if (!doc)
    return (
      <div className="flex flex-wrap items-center gap-2 p-4 text-sm">
        <p>{error || t.load}</p>
        {error && (
          <Button type="button" variant="outline" onClick={() => void retry()}>
            {t.retry}
          </Button>
        )}
        <Button type="button" variant="ghost" onClick={close}>
          {t.close}
        </Button>
      </div>
    );
  const current = history.find((v) => v.revision === version) ?? doc;
  const locked = current !== doc;
  const setPreview = (name: string) => {
    setPreviews((list) => {
      if (list.some((p) => p.name === name)) return list;
      const next = { name, page: 1 };
      return full && !mobile ? [...list.slice(-1), next] : [next];
    });
  };
  const ask = (message: string) => {
    if (!message.trim()) return;
    editor.onAsk(message);
    setPrompt("");
    if (mobile) close();
    else setFull(false);
  };
  const send = () => {
    if (!prompt.trim()) return;
    if (editor.applyInstruction(prompt)) {
      setPrompt("");
      return;
    }
    const ref =
      current.kind === "commission"
        ? (current.content.samples.find((s) => s.id === selected) ??
          current.content.samples[0])
        : current.kind === "deck"
          ? (current.content.sections.find((s) => s.id === selected) ??
            current.content.sections[0])
          : current.content.issues.find((i) => i.id === selected);
    ask(
      t.askAbout +
        " · " +
        current.title +
        " · V" +
        current.revision +
        "\n" +
        (ref ? JSON.stringify(ref) + "\n" : "") +
        prompt,
    );
  };
  const invalidDeck =
    doc.kind === "deck" &&
    (!doc.content.sections.length ||
      doc.content.sections.some(
        (p) =>
          !p.title.trim() ||
          !p.body.trim() ||
          p.title.length > 60 ||
          p.body.length > 480 ||
          p.body.split("\n").length > 10,
      ));
  const block = busy || stale || !!suggestion || !doc.title.trim();
  const panel = (
    <section className="bg-background @container flex size-full min-h-0 flex-col overflow-hidden text-sm">
      <header className="bg-card flex flex-wrap items-center gap-1 border-b p-3">
        {(mobile || full) && (
          <Button
            type="button"
            variant="ghost"
            aria-label={t.close}
            onClick={close}
            className="max-sm:h-11"
          >
            <ChevronLeft />
            {t.close}
          </Button>
        )}
        <span className="min-w-16 flex-1 truncate font-medium">
          {t[doc.kind]}
        </span>
        <span aria-live="polite" className="text-muted-foreground">
          {locked
            ? t.readOnly
            : busy
              ? t.working
              : dirty || !doc.revision
                ? t.unsaved
                : "V" + doc.revision}
        </span>
        {history.length > 0 && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t.history}
            title={t.history}
            onClick={() => setShowHistory(!showHistory)}
            aria-expanded={showHistory}
          >
            <History />
          </Button>
        )}
        {!mobile && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={full ? t.exit : t.full}
            title={full ? t.exit : t.full}
            onClick={() => setFull(!full)}
          >
            {full ? <Minimize2 /> : <Maximize2 />}
          </Button>
        )}
        {!mobile && !full && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t.close}
            onClick={close}
          >
            <X />
          </Button>
        )}
      </header>
      {showHistory && (
        <div className="bg-muted/40 max-h-[26dvh] space-y-2 overflow-y-auto border-b p-3">
          {history.map((d) => (
            <div key={d.revision} className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant={version === d.revision ? "secondary" : "outline"}
                disabled={busy}
                onClick={() => {
                  setVersion(d.revision);
                  setPreviews([]);
                }}
              >
                V{d.revision} · {d.title.slice(0, 24)}
              </Button>
              <time className="text-muted-foreground">
                {new Date(d.updated_at).toLocaleString()}
              </time>
              <Artifacts doc={d} t={t} />
            </div>
          ))}
        </div>
      )}
      {(error || stale) && (
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <span role="alert" className="text-destructive">
            {error}
          </span>
          {stale && (
            <Button type="button" variant="outline" onClick={editor.reload}>
              {t.reset}
            </Button>
          )}
        </div>
      )}
      {suggestion && (
        <div
          role="status"
          className="bg-secondary max-h-[36dvh] space-y-2 overflow-y-auto p-3 break-words whitespace-pre-wrap"
        >
          <p>
            {t.current} · {suggestion.before || t.empty}
          </p>
          <p>
            {t.suggested} · {suggestion.value}
          </p>
          {suggestion.field === "body" && <p>{t.truncated}</p>}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setSuggestion(undefined)}
            >
              {t.keep}
            </Button>
            <Button type="button" onClick={() => setDoc(suggestion.next)}>
              {t.change}
            </Button>
          </div>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        <div
          ref={scroll}
          onScroll={(e) => editor.setScroll(e.currentTarget.scrollTop)}
          className={cn(
            "min-w-0 flex-1 overflow-y-auto",
            hasPreview && (!full || mobile) && "hidden",
            hasPreview && full && "max-w-md border-r",
          )}
        >
          <div className="mx-auto max-w-3xl space-y-4 p-4">
            {locked ? (
              <div className="space-y-3 break-words whitespace-pre-wrap">
                <h3 className="font-medium">
                  {current.title} · V{current.revision}
                </h3>
                {current.kind === "deck" &&
                  current.content.sections.map((page, i) => (
                    <div key={page.id} className="rounded-lg border p-3">
                      <strong>
                        {i + 1}. {page.title}
                      </strong>
                      <p>{page.body}</p>
                    </div>
                  ))}
                {current.kind === "commission" && (
                  <>
                    <p>
                      {current.content.project} · {current.content.client}
                    </p>
                    <p>{current.content.source}</p>
                    {current.content.samples.map((s, i) => (
                      <div key={s.id} className="rounded-lg border p-3">
                        <strong>
                          {i + 1}. {s.name} · {s.category} · {s.quantity} ·{" "}
                          {s.batch}
                        </strong>
                        {s.parameters.map((p) => (
                          <p key={p.id}>
                            {[
                              p.name,
                              p.method,
                              p.conditions,
                              p.standard,
                              p.criterion,
                            ].join(" · ")}
                          </p>
                        ))}
                      </div>
                    ))}
                  </>
                )}
                {current.kind === "review" && (
                  <>
                    {current.content.files.map((f) => (
                      <p key={f.id}>
                        {[f.name, f.role, f.pages, f.relation].join(" · ")}
                      </p>
                    ))}
                    <p>{current.content.notes}</p>
                    {current.content.issues.map((row) => (
                      <p key={row.id}>
                        {[
                          row.title,
                          row.source,
                          row.comparison,
                          row.basis,
                          row.notes,
                        ].join("\n")}
                      </p>
                    ))}
                  </>
                )}
              </div>
            ) : (
              <fieldset
                disabled={locked || busy || !!suggestion}
                className="min-w-0 space-y-4"
              >
                <Field
                  label={t.title}
                  value={current.title}
                  maxLength={180}
                  onChange={(title) => setDoc({ ...doc, title })}
                />
                {!locked && (
                  <Attachments
                    saving={busy}
                    doc={doc}
                    t={t}
                    setDoc={setDoc}
                    preview={setPreview}
                    ask={ask}
                    saved={!dirty && !!doc.revision && !stale}
                  />
                )}
                {current.kind === "review" && (
                  <ReviewEditor
                    doc={current}
                    {...{ t, setDoc, selected, select }}
                    preview={setPreview}
                  />
                )}
                {current.kind === "commission" && (
                  <CommissionEditor
                    doc={current}
                    {...{ t, setDoc, selected, select, tab, setTab }}
                  />
                )}
                {current.kind === "deck" && (
                  <>
                    {!locked && (
                      <ImportDeck
                        imports={editor.imports}
                        doc={current}
                        {...{ t, setDoc }}
                      />
                    )}
                    <DeckEditor
                      doc={current}
                      {...{ t, setDoc, selected, select, onMove }}
                    />
                  </>
                )}
              </fieldset>
            )}
            {(!dirty || locked) && <Artifacts doc={current} t={t} />}
          </div>
        </div>
        {(mobile || !full ? previews.slice(-1) : previews).map((item) => (
          <Preview
            key={item.name}
            item={item}
            threadId={doc.thread_id}
            t={t}
            set={(next) =>
              setPreviews((prev) =>
                prev.map((p) => (p.name === item.name ? next : p)),
              )
            }
            close={() =>
              setPreviews((prev) => prev.filter((p) => p.name !== item.name))
            }
          />
        ))}
      </div>
      <footer className="bg-card max-h-[38dvh] space-y-2 overflow-y-auto border-t p-3 [&_button]:max-w-full [&_button]:whitespace-normal max-sm:[&_button]:min-h-11">
        {hasPreview && (
          <Button
            type="button"
            variant="outline"
            onClick={() => setPreviews([])}
          >
            <ChevronLeft />
            {t.returnPreview}
          </Button>
        )}
        {locked ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setVersion(undefined)}
            >
              {t.edit}
            </Button>
            {dirty && <p>{t.readonlyNote}</p>}
            <Button
              type="button"
              disabled={block || dirty || current.revision >= doc.revision}
              onClick={() => save("restore", current.revision)}
            >
              {t.restore}
            </Button>
          </div>
        ) : (
          !hasPreview && (
            <>
              {(full || mobile) && (
                <div className="flex gap-2">
                  <Input
                    value={prompt}
                    onChange={(e) => setPrompt(e.currentTarget.value)}
                    aria-label={t.askHint}
                    placeholder={t.askHint}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.nativeEvent.isComposing)
                        send();
                    }}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={send}
                    disabled={!prompt.trim()}
                  >
                    <Send />
                    {t.ask}
                  </Button>
                </div>
              )}
              <div className="flex flex-wrap items-center justify-end gap-2">
                {invalidDeck && (
                  <span className="text-muted-foreground mr-auto">
                    {t.needsContent}
                  </span>
                )}
                <Button
                  type="button"
                  variant={doc.kind === "deck" ? "outline" : "default"}
                  disabled={block || (!dirty && !!doc.revision)}
                  onClick={() => save("save")}
                >
                  {t.save}
                </Button>
                {doc.kind === "deck" && (
                  <Button
                    type="button"
                    disabled={
                      block ||
                      invalidDeck ||
                      (!dirty && doc.status === "delivered")
                    }
                    onClick={() => save("generate")}
                  >
                    {t.generate}
                  </Button>
                )}
              </div>
            </>
          )
        )}
      </footer>
    </section>
  );
  return full && !mobile ? (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) setFull(false);
      }}
    >
      <DialogContent
        className="h-dvh max-w-none grid-rows-[minmax(0,1fr)] gap-0 rounded-none border-0 p-0 sm:max-w-none"
        showCloseButton={false}
        aria-describedby={undefined}
      >
        <DialogTitle className="sr-only">{t.panel}</DialogTitle>
        {panel}
      </DialogContent>
    </Dialog>
  ) : (
    panel
  );
}
