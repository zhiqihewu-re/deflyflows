import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { v4 as uuid } from "uuid";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { resolveArtifactURL } from "@/core/artifacts/utils";
import { useI18nContext } from "@/core/i18n/context";
import type { Copy } from "@/core/i18n/locales/flows-editor";
import { useUploadedFiles, useUploadFiles } from "@/core/uploads/hooks";

import { salesOutline } from "../flows-sales";

import { Field } from "./editors";
import {
  attachReviewFiles,
  reviewRequest,
  type ReviewUpload,
  type Draft,
  type FlowDocument,
  type Section,
} from "./model";

export function Artifacts({ doc, t }: { doc: FlowDocument; t: Copy }) {
  return (
    <div className="flex flex-wrap gap-2">
      {doc.status === "ready" && (
        <span role="status">{t.unavailableFiles}</span>
      )}
      {doc.artifacts.map((a) => (
        <a
          key={a.path}
          download={a.name}
          className="text-primary break-all underline underline-offset-4"
          href={resolveArtifactURL(a.path, doc.thread_id) + "?download=true"}
        >
          {a.name} · {Math.ceil(a.size / 1024)} KB
        </a>
      ))}
    </div>
  );
}

export function Attachments({
  doc,
  t,
  setDoc,
  preview,
  ask,
  saved,
  saving,
}: {
  doc: FlowDocument;
  t: Copy;
  setDoc: (draft: FlowDocument) => void;
  preview: (name: string) => void;
  ask: (message: string) => void;
  saved: boolean;
  saving?: boolean;
}) {
  const { data, isLoading, isError, isFetching, refetch } = useUploadedFiles(
    doc.thread_id,
    doc.kind === "review",
  );
  const upload = useUploadFiles(doc.thread_id);
  const client = useQueryClient();
  const batchKey = ["flows-review-upload", doc.thread_id, doc.id];
  // Keep successful uploads scoped to the active draft. Switching between the
  // full screen and the side panel may unmount this picker during the upload.
  const batch = useQuery<ReviewUpload[]>({
    queryKey: batchKey,
    enabled: false,
    queryFn: () => [],
  });
  const queueUploads = async (files: File[]) => {
    if (doc.kind !== "review") {
      upload.mutate(files);
      return;
    }
    const result = await upload.mutateAsync(files).catch(() => null);
    if (!result?.files.length) return;
    const added = result.files.map(({ filename, page_count }) => ({
      filename,
      page_count,
    }));
    client.setQueryData<ReviewUpload[]>(batchKey, (old) => [
      ...(old ?? []),
      ...added,
    ]);
  };
  useEffect(() => {
    if (doc.kind !== "review" || saving || isFetching || !batch.data?.length)
      return;
    const key = ["flows-review-upload", doc.thread_id, doc.id];
    const additions = client.getQueryData<ReviewUpload[]>(key);
    if (!additions?.length) return;
    const next = attachReviewFiles(doc, additions, data?.files ?? [], t);
    client.setQueryData(key, []);
    if (next !== doc) setDoc(next);
  }, [batch.data, client, doc, saving, isFetching, data, setDoc, t]);
  const input = useRef<HTMLInputElement>(null);
  const files = data?.files ?? [];
  const selected = doc.kind === "review" ? doc.content.files : [];
  const total = selected.reduce(
    (sum, f) =>
      sum + (files.find((item) => item.filename === f.name)?.size ?? Infinity),
    0,
  );
  const verified =
    saved &&
    !saving &&
    !upload.isPending &&
    !isFetching &&
    !batch.data?.length &&
    !isError &&
    selected.length > 0 &&
    selected.length <= 10 &&
    total <= 25 * 1024 * 1024 &&
    selected.every(
      (f) => /\.pdf$/i.test(f.name) && f.role.trim() && f.relation.trim(),
    );
  const prepare = () => {
    if (verified && doc.kind === "review") ask(reviewRequest(doc, t));
  };
  return (
    <div className="space-y-3 rounded-xl border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>{t.files}</strong>
        <input
          ref={input}
          type="file"
          hidden
          multiple
          accept={doc.kind === "review" ? ".pdf" : undefined}
          onChange={(event) => {
            const files = Array.from(event.currentTarget.files ?? []);
            event.currentTarget.value = "";
            if (files.length) void queueUploads(files);
          }}
        />
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={upload.isPending}
          onClick={() => input.current?.click()}
        >
          <FileUp />
          {upload.isPending ? t.working : t.upload}
        </Button>
      </div>
      {doc.kind === "review" && (
        <p className="text-muted-foreground">{t.inferred}</p>
      )}
      {(upload.isError || !!upload.data?.skipped_files.length) && (
        <p role="alert" className="text-destructive">
          {t.uploadError}
        </p>
      )}
      {isError ? (
        <Button type="button" variant="outline" onClick={() => void refetch()}>
          {t.retry}
        </Button>
      ) : (
        !files.length && (
          <p className="text-muted-foreground">
            {isLoading ? t.load : t.noFiles}
          </p>
        )
      )}
      {files.map((f) => {
        const name = f.filename;
        const pdf = /\.pdf$/i.test(name);
        const included = selected.some((item) => item.name === name);
        return (
          <div key={name} className="flex flex-wrap items-center gap-1">
            <span className="min-w-24 flex-1 break-all">{name}</span>
            {pdf && (
              <Button
                variant="ghost"
                type="button"
                size="sm"
                onClick={() => preview(name)}
              >
                {t.preview}
              </Button>
            )}
            {doc.kind === "review" ? (
              pdf && (
                <Button
                  type="button"
                  size="sm"
                  disabled={included}
                  variant="outline"
                  onClick={() =>
                    setDoc(attachReviewFiles(doc, [f], files, t, true))
                  }
                >
                  {included ? t.included : t.addFile}
                </Button>
              )
            ) : (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() =>
                  ask(
                    (doc.kind === "deck" ? t.askDeck : t.askAbout) +
                      "\n" +
                      JSON.stringify(name),
                  )
                }
              >
                {t.sourceData}
              </Button>
            )}
          </div>
        );
      })}
      {doc.kind === "review" && selected.length > 0 && (
        <div className="space-y-2 border-t pt-3">
          <strong>{t.real}</strong>
          <p className="text-muted-foreground">{t.bundle}</p>
          <Button
            type="button"
            variant="outline"
            onClick={prepare}
            disabled={!verified}
          >
            {t.prepare}
          </Button>
        </div>
      )}
    </div>
  );
}

export type PreviewState = { name: string; page: number };
export function Preview({
  threadId,
  t,
  item,
  set,
  close,
}: {
  threadId: string;
  t: Copy;
  item: PreviewState;
  set: (item: PreviewState) => void;
  close: () => void;
}) {
  const { data } = useUploadedFiles(threadId);
  const file = data?.files.find(
    (f) => f.filename === item.name && /\.pdf$/i.test(f.filename),
  );
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2 p-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-16 flex-1 truncate" title={item.name}>
          {item.name}
        </span>
        <Input
          aria-label={t.page}
          className="w-20"
          min={1}
          type="number"
          value={item.page}
          onChange={(e) =>
            set({
              ...item,
              page: Math.max(1, Math.floor(Number(e.currentTarget.value))),
            })
          }
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={t.returnPreview}
          onClick={close}
        >
          <X />
        </Button>
      </div>
      {file ? (
        <iframe
          key={item.page}
          title={item.name}
          src={
            resolveArtifactURL(
              "/mnt/user-data/uploads/" + file.filename,
              threadId,
            ) +
            "#page=" +
            item.page
          }
          className="bg-muted min-h-0 w-full flex-1 rounded-lg border"
        />
      ) : (
        <p>{t.verifyFiles}</p>
      )}
    </div>
  );
}

export function ImportDeck({
  doc,
  t,
  setDoc,
  imports,
}: {
  imports: {
    csv: string;
    setCsv: (value: string) => void;
    source: string;
    setSource: (value: string) => void;
  };
  doc: Draft<"deck">;
  t: Copy;
  setDoc: (doc: Draft<"deck">) => void;
}) {
  const { locale } = useI18nContext();
  const { csv, setCsv, source, setSource } = imports;
  const [preview, setPreview] = useState<Section[]>([]);
  const [salesError, setSalesError] = useState("");
  const [error, setError] = useState(false);
  return (
    <>
      <details className="space-y-2" open={!!csv}>
        <summary className="cursor-pointer">{t.sales}</summary>
        <Field
          multiline
          label={t.csv}
          value={csv}
          onChange={(v) => {
            setCsv(v);
            setPreview([]);
            setSalesError("");
          }}
        />
        <Button
          type="button"
          variant="outline"
          disabled={!csv.trim()}
          onClick={() => {
            try {
              setPreview(salesOutline(csv, locale));
              setSalesError("");
            } catch (e) {
              setSalesError(e instanceof Error ? e.message : t.invalid);
            }
          }}
        >
          {t.inspect}
        </Button>
        {salesError && <p role="alert">{salesError}</p>}
        {preview.map((s, i) => (
          <div key={s.id} className="rounded-lg border p-2">
            <strong>
              {i + 1}. {s.title}
            </strong>
            <p className="whitespace-pre-line">{s.body}</p>
          </div>
        ))}
        {preview.length > 0 && (
          <Button
            type="button"
            onClick={() => {
              if (!window.confirm(t.confirmImport)) return;
              setDoc({ ...doc, content: { sections: preview } });
              setCsv("");
              setPreview([]);
            }}
          >
            {t.use}
          </Button>
        )}
      </details>
      <details className="space-y-2" open={!!source}>
        <summary className="cursor-pointer">{t.importDeck}</summary>
        <Field multiline label={t.paste} value={source} onChange={setSource} />
        {error && <p role="alert">{t.importError}</p>}
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            const sections = source
              .trim()
              .split(/^##\s+/m)
              .slice(1)
              .map((text) => {
                const [title, ...lines] = text.trim().split(/\r?\n/);
                return {
                  id: uuid(),
                  title: title?.trim() ?? "",
                  body: lines
                    .map((line) => line.replace(/^\s*[-*•]\s+/, ""))
                    .join("\n")
                    .trim(),
                };
              });
            if (
              !sections.length ||
              sections.length > 100 ||
              sections.some(
                (s) =>
                  !s.title ||
                  !s.body ||
                  s.title.length > 60 ||
                  s.body.length > 480 ||
                  s.body.split("\n").length > 10,
              )
            ) {
              setError(true);
              return;
            }
            if (
              doc.content.sections.some((p) => p.title || p.body) &&
              !window.confirm(t.confirmImport)
            )
              return;
            setDoc({ ...doc, content: { sections } });
            setSource("");
            setError(false);
          }}
        >
          {t.importDeck}
        </Button>
      </details>
    </>
  );
}
