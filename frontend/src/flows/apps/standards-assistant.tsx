"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetch as gateway } from "@/core/api/fetcher";
import { useAuth } from "@/core/auth/AuthProvider";
import { getBackendBaseURL } from "@/core/config";
import { useI18nContext } from "@/core/i18n/context";
import { standards } from "@/core/i18n/locales/standards";

type RefItem = {
  standard: string;
  location: string;
  role: string;
  text: string;
  page: number | null;
  block_id: string;
  evidence_id: string;
  row: string;
  column: string;
  footnote: string;
};
type Result = {
  hits: {
    ref: RefItem;
    reasons: ("exact" | "fulltext" | "vector")[];
    context: RefItem[];
  }[];
  trace: { snapshot_id: string; gaps: string[] };
};

export function StandardsAssistant({ threadId }: { threadId: string }) {
  const { user } = useAuth();
  return user ? (
    <SearchPanel
      key={JSON.stringify([user.id, threadId])}
      threadId={threadId}
    />
  ) : null;
}

function SearchPanel({ threadId }: { threadId: string }) {
  const { locale } = useI18nContext();
  const t = standards[locale];
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [detail, setDetail] = useState(false);
  const generation = useRef(0);
  const last = useRef<Record<string, string>>({});
  function clear() {
    generation.current++;
    setResult(undefined);
    setBusy(false);
    setError(false);
    setDetail(false);
  }
  async function run(body: Record<string, string>, expand = false) {
    clear();
    const seq = generation.current;
    setBusy(true);
    try {
      const response = await gateway(
        getBackendBaseURL() +
          "/api/flows-ui/standards/" +
          (expand ? "expand" : "search") +
          "?thread_id=" +
          encodeURIComponent(threadId),
        {
          method: "POST",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
      if (!response.ok) throw new Error();
      const next = (await response.json()) as Result;
      if (seq !== generation.current) return;
      if (!expand)
        last.current = { ...body, snapshot_id: next.trace.snapshot_id };
      setDetail(expand);
      setResult(next);
    } catch {
      if (seq === generation.current) setError(true);
    } finally {
      if (seq === generation.current) setBusy(false);
    }
  }
  function source(ref: RefItem) {
    return (
      <div key={ref.evidence_id} className="space-y-1">
        <div className="font-medium">
          {ref.standard} · {ref.location} · {ref.role}
        </div>
        <p className="break-words whitespace-pre-wrap">{ref.text}</p>
        <p className="text-muted-foreground">
          {ref.page ? t.page + " " + ref.page : t.block + " " + ref.block_id}{" "}
          {[ref.row, ref.column, ref.footnote].filter(Boolean).join(" · ")}
        </p>
      </div>
    );
  }
  return (
    <main className="mx-auto w-full max-w-3xl space-y-5 overflow-y-auto px-4 py-8 text-sm">
      <header className="space-y-2">
        <h1 className="text-xl font-semibold">{t.title}</h1>
        <p className="text-muted-foreground">{t.notice}</p>
      </header>
      <form
        className="grid gap-4 sm:grid-cols-2"
        onChange={clear}
        onSubmit={(e) => {
          e.preventDefault();
          const body = Object.fromEntries(
            new FormData(e.currentTarget),
          ) as Record<string, string>;
          void run(body);
        }}
      >
        <label className="space-y-1 sm:col-span-2">
          {t.query}
          <Input required name="text" maxLength={500} />
        </label>
        {(["material", "purpose"] as const).map((field) => (
          <label key={field} className="flex flex-col gap-1">
            {t[field]}
            <select
              className="bg-background h-10 rounded-md border px-3"
              name={field}
            >
              {standards["zh-CN"][
                field === "material" ? "materials" : "purposes"
              ].map((value, i) => (
                <option key={value} value={value}>
                  {t[field === "material" ? "materials" : "purposes"][i]}
                </option>
              ))}
            </select>
          </label>
        ))}
        <label className="space-y-1">
          {t.day}
          <Input type="date" required name="day" />
        </label>
        <label className="space-y-1">
          {t.standard}
          <Input name="standard" maxLength={80} />
        </label>
        <label className="space-y-1">
          {t.location}
          <Input name="location" maxLength={80} />
        </label>
        <Button className="self-end" disabled={busy} type="submit">
          {busy ? t.busy : t.run}
        </Button>
      </form>
      <section aria-live="polite" className="space-y-3">
        {error && <p role="alert">{t.error}</p>}
        {result && (
          <>
            {result.trace.gaps.length > 0 && (
              <p>
                {t.gap} ·{" "}
                {result.trace.gaps
                  .map((code) =>
                    code === "specified_basis_missing"
                      ? t.missing
                      : code.startsWith("conflicting_")
                        ? t.conflicts
                        : code,
                  )
                  .join(" / ")}
              </p>
            )}
            {!result.hits.length && !result.trace.gaps.length && (
              <p>{t.empty}</p>
            )}
            {detail && (
              <Button variant="outline" onClick={() => void run(last.current)}>
                {t.back}
              </Button>
            )}
            {result.hits.map(({ ref, context, reasons }) => (
              <article
                key={ref.evidence_id}
                className="bg-card space-y-3 rounded-lg border p-4"
              >
                {source(ref)}
                {detail ? (
                  <div className="space-y-3 border-l pl-4">
                    {context.map(source)}
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-3">
                    <span>{reasons.map((r) => t.reasons[r]).join(" · ")}</span>
                    <Button
                      variant="outline"
                      onClick={() =>
                        void run(
                          { ...last.current, evidence_id: ref.evidence_id },
                          true,
                        )
                      }
                    >
                      {t.more}
                    </Button>
                  </div>
                )}
              </article>
            ))}
          </>
        )}
      </section>
    </main>
  );
}
