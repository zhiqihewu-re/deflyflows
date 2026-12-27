import { ArrowDown, ArrowUp, GripVertical, Plus, Trash2 } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { v4 as uuid } from "uuid";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { Copy } from "@/core/i18n/locales/flows-editor";
import { cn } from "@/lib/utils";

import {
  moveSection,
  newParameter,
  newSample,
  reviewSample,
  type Draft,
  type Kind,
} from "./model";

export function Field({
  label,
  value,
  onChange,
  multiline = false,
  maxLength,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  multiline?: boolean;
  maxLength?: number;
}) {
  const Control = multiline ? Textarea : Input;
  return (
    <label className="block min-w-0 space-y-1 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <Control
        maxLength={maxLength}
        value={value}
        onChange={(e) => onChange(e.currentTarget.value)}
        className={cn("bg-background", multiline && "min-h-20 resize-y")}
      />
    </label>
  );
}

export function Tab({
  active,
  children,
  onClick,
}: {
  active: boolean;
  children: React.ReactNode;
  onClick: () => void;
}) {
  return (
    <Button
      type="button"
      size="sm"
      aria-pressed={active}
      variant={active ? "secondary" : "ghost"}
      onClick={onClick}
      className="h-auto min-h-9 max-w-full text-left whitespace-normal max-sm:min-h-11"
    >
      {children}
    </Button>
  );
}

function Remove({ t, action }: { t: Copy; action: () => void }) {
  return (
    <Button
      type="button"
      size="icon"
      variant="ghost"
      aria-label={t.remove}
      onClick={() => {
        if (window.confirm(t.confirmRemove)) action();
      }}
    >
      <Trash2 />
    </Button>
  );
}

type Props<K extends Kind> = {
  t: Copy;
  doc: Draft<K>;
  setDoc: (doc: Draft<K>) => void;
  selected: string;
  select: (id: string) => void;
};

export function DeckEditor({
  t,
  doc,
  setDoc,
  selected,
  select,
  onMove,
  compact = false,
}: Props<"deck"> & { onMove: (id: string) => void; compact?: boolean }) {
  const { sections } = doc.content;
  const [drag, setDrag] = useState("");
  const page = sections.find((s) => s.id === selected) ?? sections[0];
  function move(id: string, to: number) {
    const next = moveSection(sections, id, to);
    if (next !== sections) {
      setDoc({ ...doc, content: { sections: next } });
      select(id);
      onMove(id);
    }
  }
  return (
    <div className="space-y-3">
      {!compact && (
        <p className="text-muted-foreground text-sm">{t.deckHint}</p>
      )}
      <ol className="divide-y rounded-lg border">
        {sections.map((s, i) => (
          <li
            key={s.id}
            className={cn(
              "flex min-w-0 items-center gap-1 px-2 py-1",
              s.id === page?.id && "bg-secondary/60",
            )}
            draggable
            onDragStart={(e) => {
              setDrag(s.id);
              e.dataTransfer.setData("text/plain", s.id);
            }}
            onDragEnd={() => setDrag("")}
            onDragOver={(e) => {
              if (drag) e.preventDefault();
            }}
            onDrop={(e) => {
              if (drag) {
                e.preventDefault();
                move(drag, i);
                setDrag("");
              }
            }}
          >
            <GripVertical
              aria-hidden
              className="text-muted-foreground size-4 shrink-0 cursor-grab"
            />
            <button
              type="button"
              className="focus-visible:ring-ring min-h-10 min-w-0 flex-1 truncate rounded-md text-left focus-visible:ring-2"
              onClick={() => select(s.id)}
              aria-pressed={page?.id === s.id}
            >
              <span className="text-muted-foreground mr-2 font-mono">
                {String(i + 1).padStart(2, "0")}
              </span>
              {s.title || t.title}
            </button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              disabled={!i}
              aria-label={t.up + " " + (i + 1)}
              onClick={() => move(s.id, i - 1)}
            >
              <ArrowUp />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              disabled={i === sections.length - 1}
              aria-label={t.down + " " + (i + 1)}
              onClick={() => move(s.id, i + 1)}
            >
              <ArrowDown />
            </Button>
          </li>
        ))}
      </ol>
      {!compact && (
        <>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              const id = uuid();
              setDoc({
                ...doc,
                content: {
                  sections: [...sections, { id, title: "", body: "" }],
                },
              });
              select(id);
            }}
          >
            <Plus />
            {t.addSlide}
          </Button>
          {page && (
            <div className="space-y-2 rounded-lg border p-3">
              <div className="flex items-center justify-between">
                <span>
                  {t.slide} {sections.indexOf(page) + 1} / {sections.length}
                </span>
                {sections.length > 1 && (
                  <Remove
                    t={t}
                    action={() => {
                      setDoc({
                        ...doc,
                        content: {
                          sections: sections.filter((s) => s.id !== page.id),
                        },
                      });
                      select("");
                    }}
                  />
                )}
              </div>
              {(["title", "body"] as const).map((k) => (
                <Field
                  key={k}
                  label={t[k]}
                  maxLength={k === "title" ? 60 : 480}
                  value={page[k]}
                  multiline={k === "body"}
                  onChange={(v) =>
                    setDoc({
                      ...doc,
                      content: {
                        sections: sections.map((s) =>
                          s.id === page.id ? { ...s, [k]: v } : s,
                        ),
                      },
                    })
                  }
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function CommissionEditor({
  t,
  doc,
  setDoc,
  selected,
  select,
  tab,
  setTab,
}: Props<"commission"> & { tab: string; setTab: (tab: string) => void }) {
  const c = doc.content;
  const { samples } = c;
  const s = samples.find((s) => s.id === selected) ?? samples[0];
  const region = useRef<HTMLDivElement>(null);
  const focusSample = useRef<string | undefined>(undefined);
  useLayoutEffect(() => {
    if (!focusSample.current || !region.current) return;
    if (tab === "sample") {
      const fields = Array.from(region.current.querySelectorAll("input"));
      const first =
        fields.find((field, index) => index !== 3 && !field.value.trim()) ??
        fields[0];
      first?.focus();
    } else if (tab === "check") {
      Array.from(
        region.current.querySelectorAll<HTMLButtonElement>(
          "button[data-locate]",
        ),
      )
        .find((btn) => btn.dataset.locate === focusSample.current)
        ?.focus();
      focusSample.current = undefined;
    }
  }, [tab]);
  const update = (patch: Partial<typeof c>) =>
    setDoc({ ...doc, content: { ...c, ...patch } });
  function changeSample(patch: Partial<(typeof samples)[number]>) {
    update({
      samples: samples.map((row) =>
        row.id === s?.id ? { ...row, ...patch } : row,
      ),
    });
  }
  const add = (copy: boolean) => {
    const row =
      copy && s
        ? {
            ...s,
            id: uuid(),
            batch: "",
            parameters: s.parameters.map((p) => ({ ...p, id: uuid() })),
          }
        : newSample();
    update({ samples: [...samples, row] });
    select(row.id);
    setTab("sample");
  };
  return (
    <div ref={region} className="space-y-4">
      <p className="text-muted-foreground">{t.manual}</p>
      <div className="flex flex-wrap gap-1">
        {(["basic", "sample", "check"] as const).map((k) => (
          <Tab key={k} active={tab === k} onClick={() => setTab(k)}>
            {t[k]}
            {k === "sample" && " " + samples.length}
          </Tab>
        ))}
      </div>
      {tab === "basic" &&
        (["project", "client", "source"] as const).map((k) => (
          <Field
            key={k}
            label={t[k]}
            value={c[k]}
            onChange={(v) => update({ [k]: v })}
            multiline={k === "source"}
          />
        ))}
      {tab === "check" && (
        <>
          <h3>
            {c.project || t.project} · {c.client || t.client}
          </h3>
          <p>{c.source || t.source}</p>
          {samples.map((row, i) => {
            const check = reviewSample(row, samples);
            return (
              <div key={row.id} className="space-y-2 rounded-lg border p-3">
                <strong>
                  {i + 1}. {row.name || t.sample} · {row.quantity}
                </strong>
                <p>
                  {row.category} ·{" "}
                  {row.parameters
                    .map((p) => p.name)
                    .filter(Boolean)
                    .join(" / ")}
                </p>
                <p className="text-muted-foreground">
                  {check.incomplete ? t.missing : t.verify}
                </p>
                {check.mismatch && (
                  <p className="text-destructive">{t.caution}</p>
                )}
                <Button
                  data-locate={row.id}
                  variant="outline"
                  type="button"
                  onClick={() => {
                    focusSample.current = row.id;
                    select(row.id);
                    setTab("sample");
                  }}
                >
                  {t.focus}
                </Button>
              </div>
            );
          })}
        </>
      )}
      {tab === "sample" && (
        <>
          <div className="flex flex-wrap gap-1">
            {samples.map((row, i) => (
              <Tab
                key={row.id}
                active={row.id === s?.id}
                onClick={() => select(row.id)}
              >
                {i + 1} {row.name || t.sample}
              </Tab>
            ))}
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => add(false)}
            >
              <Plus />
              {t.newSample}
            </Button>
          </div>
          {s && (
            <>
              <div className="flex items-center justify-between">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => add(true)}
                >
                  {t.copy}
                </Button>
                {samples.length > 1 && (
                  <Remove
                    t={t}
                    action={() => {
                      update({
                        samples: samples.filter((row) => row.id !== s.id),
                      });
                      select("");
                    }}
                  />
                )}
              </div>
              <div className="grid gap-3 @md:grid-cols-2">
                {(["name", "category", "quantity", "batch"] as const).map(
                  (k) => (
                    <Field
                      key={k}
                      value={s[k]}
                      label={t[k]}
                      onChange={(v) => changeSample({ [k]: v })}
                    />
                  ),
                )}
              </div>
              <p
                className={
                  reviewSample(s, samples).mismatch
                    ? "text-destructive"
                    : "text-muted-foreground"
                }
              >
                {t.caution}
              </p>
              {s.parameters.map((p, i) => (
                <div key={p.id} className="space-y-3 rounded-lg border p-3">
                  <div className="flex items-center justify-between">
                    <strong>
                      {t.param} {i + 1}
                    </strong>
                    <Remove
                      t={t}
                      action={() =>
                        changeSample({
                          parameters: s.parameters.filter(
                            (row) => row.id !== p.id,
                          ),
                        })
                      }
                    />
                  </div>
                  <div className="grid gap-3 @md:grid-cols-2">
                    {(
                      [
                        "name",
                        "method",
                        "conditions",
                        "standard",
                        "criterion",
                      ] as const
                    ).map((k) => (
                      <Field
                        key={k}
                        label={k === "name" ? t.param : t[k]}
                        value={p[k]}
                        onChange={(v) =>
                          changeSample({
                            parameters: s.parameters.map((row) =>
                              row.id === p.id ? { ...row, [k]: v } : row,
                            ),
                          })
                        }
                      />
                    ))}
                  </div>
                </div>
              ))}
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    changeSample({
                      parameters: [...s.parameters, newParameter()],
                    })
                  }
                >
                  <Plus />
                  {t.newParam}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setTab("check")}
                >
                  {t.check}
                </Button>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}

export function ReviewEditor({
  t,
  doc,
  setDoc,
  selected,
  select,
  preview,
}: Props<"review"> & { preview: (name: string) => void }) {
  const c = doc.content;
  const update = (patch: Partial<typeof c>) =>
    setDoc({ ...doc, content: { ...c, ...patch } });
  return (
    <div className="space-y-4">
      <p className="text-muted-foreground">{t.restrictions}</p>
      <strong>
        {t.reviewFiles} · {c.files.length}
        {c.files.length > 0 &&
          c.files.every((f) => /^[1-9]\d{0,6}$/.test(f.pages)) &&
          " · " +
            t.totalPages +
            " " +
            c.files.reduce((sum, f) => sum + Number(f.pages), 0)}
      </strong>
      {c.files.map((f) => (
        <div key={f.id} className="space-y-3 rounded-lg border p-3">
          <div className="flex items-center gap-2">
            <span className="min-w-0 flex-1 break-all">{f.name}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => preview(f.name)}
            >
              {t.preview}
            </Button>
            <Remove
              t={t}
              action={() =>
                update({ files: c.files.filter((row) => row.id !== f.id) })
              }
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            {(["role", "pages", "relation"] as const).map((k) => (
              <div key={k} className={k === "relation" ? "col-span-full" : ""}>
                <Field
                  label={t[k]}
                  value={f[k]}
                  onChange={(v) =>
                    update({
                      files: c.files.map((row) =>
                        row.id === f.id ? { ...row, [k]: v } : row,
                      ),
                    })
                  }
                />
              </div>
            ))}
          </div>
        </div>
      ))}
      <Field
        label={t.notes}
        value={c.notes}
        onChange={(notes) => update({ notes })}
        multiline
      />
      <h3 className="font-medium">
        {t.issues} · {c.issues.length}
      </h3>
      {c.issues.map((issue, i) => (
        <div key={issue.id} className="space-y-3 rounded-lg border p-3">
          <div className="flex items-center justify-between">
            <Tab
              active={selected === issue.id}
              onClick={() => select(issue.id)}
            >
              {t.issue} {i + 1} · {issue.title || t.verify}
            </Tab>
            <Remove
              t={t}
              action={() =>
                update({
                  issues: c.issues.filter((row) => row.id !== issue.id),
                })
              }
            />
          </div>
          {selected === issue.id &&
            (["title", "source", "comparison", "basis", "notes"] as const).map(
              (k) => (
                <Field
                  key={k}
                  label={
                    k === "source"
                      ? t.evidence
                      : k === "notes"
                        ? t.comment
                        : t[k]
                  }
                  multiline={k !== "title"}
                  value={issue[k]}
                  onChange={(v) =>
                    update({
                      issues: c.issues.map((row) =>
                        row.id === issue.id ? { ...row, [k]: v } : row,
                      ),
                    })
                  }
                />
              ),
            )}
        </div>
      ))}
      <Button
        type="button"
        variant="outline"
        onClick={() => {
          const id = uuid();
          update({
            issues: [
              ...c.issues,
              {
                id,
                title: "",
                source: "",
                comparison: "",
                basis: "",
                notes: "",
              },
            ],
          });
          select(id);
        }}
      >
        <Plus />
        {t.addIssue}
      </Button>
    </div>
  );
}
