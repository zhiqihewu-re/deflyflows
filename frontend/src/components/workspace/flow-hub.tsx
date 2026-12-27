"use client";
import {
  ArrowUpRight,
  ChevronRight,
  ClipboardList,
  Download,
  FileCheck2,
  Files,
  Presentation,
  RefreshCw,
  Search,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { SidebarMenuButton, SidebarMenuItem } from "@/components/ui/sidebar";
import { urlOfArtifact } from "@/core/artifacts/utils";
import { buildArtifactViewerURL } from "@/core/artifacts/viewer";
import { flowWork, reviewState, useFlowIndex } from "@/core/flows-index";
import { useI18n } from "@/core/i18n/hooks";
import { flowCopy, reviewCopy } from "@/core/i18n/locales/flows";
import { pathOfThread } from "@/core/threads/utils";

import { useFlowSelection, type FlowKind } from "./flow-selection";
import { WorkspaceSidebarTrigger } from "./workspace-sidebar-trigger";

const icons = {
  review: FileCheck2,
  commission: ClipboardList,
  deck: Presentation,
  runs: ClipboardList,
};
const kinds = ["review", "commission", "deck"] as const;

export function FlowLinks() {
  const { locale } = useI18n();
  const t = flowCopy[locale];
  const path = usePathname();
  const { data } = useFlowIndex();
  if (!data?.length) return null;
  const count = flowWork(data).filter((item) => item.pending).length;
  return (["tasks", "files"] as const).map((section) => {
    const Icon = section === "tasks" ? ClipboardList : Files;
    const url = "/workspace/" + section;
    return (
      <SidebarMenuItem key={section}>
        <SidebarMenuButton asChild tooltip={t[section]} isActive={path === url}>
          <Link href={url} aria-label={t[section]}>
            <Icon />
            <span>{t[section]}</span>
            {section === "tasks" && count > 0 && (
              <span className="bg-primary/10 text-primary ml-auto rounded-full px-2 text-xs group-data-[collapsible=icon]:hidden">
                {count}
                {data.at(-1)?.next_offset ? "+" : ""}
              </span>
            )}
          </Link>
        </SidebarMenuButton>
      </SidebarMenuItem>
    );
  });
}

function WorkRow({ row }: { row: ReturnType<typeof flowWork>[number] }) {
  const { locale } = useI18n();
  const t = flowCopy[locale];
  const Icon = icons[row.kind];
  const rc = reviewCopy[locale];
  const summary = "sandbox" in row ? reviewState(row).summary : null;
  const status = Object.hasOwn(t.status, row.status)
    ? t.status[row.status as keyof typeof t.status]
    : row.status;
  return (
    <Link
      href={row.href}
      className="hover:bg-accent focus-visible:ring-ring flex min-h-14 items-center gap-3 rounded-xl px-3 py-2 text-sm focus-visible:ring-2"
    >
      <Icon className="text-primary size-4 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{row.title || t.untitled}</p>
        <p className="text-muted-foreground text-xs">
          {"sandbox" in row
            ? row.sandbox
              ? rc.sandbox
              : rc.live
            : t[row.kind]}{" "}
          · {"revision" in row ? "V" + row.revision + " · " : ""}
          {row.updated_at.slice(0, 10)}
          {"sandbox" in row &&
            summary === "noConclusion" &&
            " · " + rc.partialDelivery}
        </p>
      </div>
      <span className="text-muted-foreground max-w-[48%] text-right text-xs">
        {"sandbox" in row
          ? summary
            ? rc[summary]
            : Object.hasOwn(rc, row.status)
              ? rc[row.status as keyof typeof rc]
              : status
          : status}
      </span>
      <ChevronRight className="text-muted-foreground size-4" />
    </Link>
  );
}

export function FlowStart({ fallback }: { fallback: React.ReactNode }) {
  const { locale } = useI18n();
  const t = flowCopy[locale];
  const { start } = useFlowSelection();
  const { data } = useFlowIndex();
  const [busy, setBusy] = useState<FlowKind>();
  if (!start || !data?.length) return fallback;
  const pending = flowWork(data)
    .filter((item) => item.pending)
    .slice(0, 3);
  return (
    <div className="w-full">
      <div className="flex flex-wrap items-center justify-center gap-2">
        {kinds.map((kind) => {
          const Icon = icons[kind];
          return (
            <Button
              type="button"
              key={kind}
              variant="outline"
              disabled={!!busy}
              onClick={() => {
                setBusy(kind);
                void start(kind).finally(() => setBusy(undefined));
              }}
              className="bg-card hover:border-primary/40 min-h-11 rounded-full px-4 shadow-none"
            >
              <Icon className="text-primary" />
              {t[kind]}
            </Button>
          );
        })}
      </div>
      {pending.length > 0 && (
        <section className="mx-auto mt-7 max-w-xl text-left">
          <div className="text-muted-foreground mb-1 flex items-center justify-between px-3 text-xs">
            <h2>{t.resume}</h2>
            <Link
              href="/workspace/tasks"
              className="hover:text-primary inline-flex items-center gap-1"
            >
              {t.more}
              <ArrowUpRight className="size-3" />
            </Link>
          </div>
          {pending.map((row) => (
            <WorkRow key={row.key} row={row} />
          ))}
        </section>
      )}
    </div>
  );
}

export function FlowHub({ section }: { section: "tasks" | "files" }) {
  const { locale } = useI18n();
  const t = flowCopy[locale];
  const query = useFlowIndex();
  const pages = query.data ?? [];
  const [text, setText] = useState("");
  const [filter, setFilter] = useState("all");
  const filters =
    section === "files"
      ? (["all", "uploads", "outputs"] as const)
      : (["all", "pending", "review", "commission", "deck", "runs"] as const);
  const match = (s: string) =>
    s.toLowerCase().includes(text.trim().toLowerCase());
  const items = flowWork(pages).filter(
    (row) =>
      (filter === "all" ||
        (filter === "pending" ? row.pending : filter === row.kind)) &&
      match(row.title),
  );
  const files = Array.from(
    new Map(
      pages
        .flatMap((p) => p.files)
        .map((f) => [JSON.stringify([f.thread_id, f.path]), f]),
    ).values(),
  )
    .filter(
      (f) =>
        (filter === "all" ||
          f.path.startsWith("/mnt/user-data/" + filter + "/")) &&
        match(f.name),
    )
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return (
    <main className="h-dvh min-w-0 flex-1 overflow-auto px-4 py-6 sm:px-10">
      <div className="mx-auto max-w-4xl">
        <div className="flex items-center gap-2">
          <WorkspaceSidebarTrigger className="md:hidden" />
          <h1 className="flex-1 text-2xl font-semibold">{t[section]}</h1>
          <Button
            variant="outline"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw />
            {t.refresh}
          </Button>
        </div>
        <label className="bg-card focus-within:ring-ring mt-6 flex items-center gap-2 rounded-xl border px-4 focus-within:ring-2">
          <Search className="text-muted-foreground size-4" />
          <input
            className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-none"
            aria-label={t.search}
            placeholder={t.search}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </label>
        <div className="my-4 flex flex-wrap gap-1">
          {filters.map((f) => (
            <Button
              key={f}
              variant={filter === f ? "secondary" : "ghost"}
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
            >
              {t[f]}
            </Button>
          ))}
        </div>
        {(query.isError || (!query.isPending && !pages.length)) && (
          <p role="alert">{t.failedLoad}</p>
        )}
        {pages.some((p) => p.partial) && <p role="status">{t.partial}</p>}
        {query.isPending ? (
          <div className="bg-muted h-16 animate-pulse rounded-xl" />
        ) : (
          <div className="bg-card divide-y rounded-xl border p-2">
            {section === "tasks"
              ? items.map((row) => <WorkRow key={row.key} row={row} />)
              : files.map((f) => {
                  const target = { threadId: f.thread_id, filepath: f.path };
                  return (
                    <div
                      key={JSON.stringify(target)}
                      className="flex flex-wrap items-center gap-3 px-3 py-4 text-sm"
                    >
                      <Files className="text-primary size-4" />
                      <a
                        className="min-w-36 flex-1 truncate font-medium hover:underline"
                        href={buildArtifactViewerURL({
                          ...target,
                          isMock: false,
                        })}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {f.name}
                        <span className="text-muted-foreground block text-xs">
                          {f.updated_at.slice(0, 10)} ·{" "}
                          {Math.ceil(f.size / 1024)} KB
                        </span>
                      </a>
                      <Link
                        href={pathOfThread(f.thread_id)}
                        className="text-muted-foreground hover:underline"
                      >
                        {t.source}
                      </Link>
                      <a
                        className="text-primary inline-flex items-center gap-1"
                        href={urlOfArtifact({ ...target, download: true })}
                      >
                        <Download className="size-4" />
                        {t.download}
                      </a>
                    </div>
                  );
                })}
            {pages.length > 0 &&
              !(section === "tasks" ? items : files).length && (
                <p className="text-muted-foreground py-12 text-center text-sm">
                  {t.empty}
                </p>
              )}
          </div>
        )}
        {query.hasNextPage && (
          <Button
            className="mx-auto my-4 flex"
            variant="outline"
            disabled={query.isFetching}
            onClick={() => void query.fetchNextPage()}
          >
            {t.load}
          </Button>
        )}
      </div>
    </main>
  );
}
