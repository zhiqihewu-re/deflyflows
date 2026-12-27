"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { z } from "zod";

import { fetch } from "@/core/api/fetcher";
import { useAuth } from "@/core/auth/AuthProvider";
import { getBackendBaseURL } from "@/core/config";
import { isStaticWebsiteOnly } from "@/core/static-mode";
import { pathOfThread } from "@/core/threads/utils";

const base = z.object({ thread_id: z.string().min(1), updated_at: z.string() });
const item = base.extend({ title: z.string() });
const file = base.extend({
  name: z.string(),
  size: z.number().nonnegative(),
  path: z
    .string()
    .regex(/^\/mnt\/user-data\/(uploads|outputs)\/[^/\\]+$/)
    .refine((p) => !p.endsWith("/..") && !p.endsWith("/.")),
});
export const reviewSchema = item.extend({
  task_id: z.string().nullable(),
  sandbox: z.boolean(),
  status: z.enum([
    "uncertain",
    "accepted",
    "processing",
    "running",
    "failed",
    "timeout",
    "completed",
  ]),
  source_names: z.array(z.string()),
  overall_status: z.string().nullable(),
  issue_count: z.number().nullable(),
  gap_count: z.number().nullable(),
  partial: z.boolean().nullable(),
  verified: z.boolean(),
  needs_attention: z.boolean().optional(),
  artifacts: z.array(file.pick({ path: true, name: true, size: true })),
});
const indexSchema = z.object({
  reviews: z.array(reviewSchema).default([]),
  documents: z.array(
    item.extend({
      id: z.uuid(),
      kind: z.enum(["review", "commission", "deck"]),
      revision: z.number(),
      status: z.enum(["draft", "ready", "delivered"]),
    }),
  ),
  runs: z.array(item.extend({ run_id: z.string(), status: z.string() })),
  files: z.array(file),
  partial: z.boolean(),
  next_offset: z.number().nullable(),
});
export type FlowIndex = z.infer<typeof indexSchema>;
type Review = z.infer<typeof reviewSchema>;

export function reviewState(r: Review) {
  const finished = r.status === "completed";
  const noConclusion =
    !r.sandbox &&
    finished &&
    r.verified &&
    r.overall_status === "insufficient_evidence";
  const incomplete =
    !r.sandbox &&
    finished &&
    (noConclusion || (r.verified && r.partial === true));
  const pending =
    !r.sandbox &&
    (r.needs_attention === true ||
      !finished ||
      !r.verified ||
      r.partial !== false ||
      r.gap_count !== 0 ||
      r.artifacts.length !== 2 ||
      (r.overall_status !== "pass" && r.overall_status !== "fail"));
  const summary = noConclusion
    ? "noConclusion"
    : incomplete
      ? "incomplete"
      : finished && r.artifacts.length < 2
        ? "missing"
        : finished && pending
          ? "pending"
          : null;
  return { pending, noConclusion, incomplete, summary } as const;
}

export function flowWork(pages: FlowIndex[]) {
  const docs = pages.flatMap((p) =>
    p.documents.map((d) => ({
      ...d,
      key: d.thread_id + "/" + d.id,
      pending: d.status !== "delivered",
      href: pathOfThread(d.thread_id) + "?document=" + encodeURIComponent(d.id),
    })),
  );
  const runs = pages.flatMap((p) =>
    p.runs.map((r) => ({
      ...r,
      key: r.thread_id + "/" + r.run_id,
      kind: "runs" as const,
      pending: ["waiting", "queued", "running"].includes(r.status),
      href: pathOfThread(r.thread_id),
    })),
  );
  const reviews = pages.flatMap((p) =>
    p.reviews.map((r) => ({
      ...r,
      key: [r.thread_id, r.sandbox, r.task_id ?? r.updated_at].join("/"),
      kind: "review" as const,
      pending: reviewState(r).pending,
      href:
        pathOfThread(r.thread_id) +
        "?review=" +
        encodeURIComponent(r.task_id ?? "pending"),
    })),
  );
  const all = [...docs, ...reviews, ...runs].sort((a, b) =>
    b.updated_at.localeCompare(a.updated_at),
  );
  return Array.from(new Map(all.map((row) => [row.key, row])).values());
}
export function useFlowIndex() {
  const { user } = useAuth();
  return useInfiniteQuery({
    queryKey: ["flows-ui-index", user?.id],
    enabled: !!user && !isStaticWebsiteOnly(),
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }) => {
      const r = await fetch(
        getBackendBaseURL() + "/api/flows-ui/index?offset=" + pageParam,
        { signal, cache: "no-store" },
      );
      if (r.status === 404) return null;
      if (!r.ok) throw new Error("workspace unavailable");
      return indexSchema.parse(await r.json());
    },
    getNextPageParam: (page) => page?.next_offset ?? undefined,
    staleTime: 15000,
    retry: false,
    refetchOnWindowFocus: true,
    select: (data) => data.pages.filter((page): page is FlowIndex => !!page),
  });
}
