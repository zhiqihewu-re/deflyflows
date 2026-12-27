"use client";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { fetch } from "@/core/api/fetcher";
import { urlOfArtifact } from "@/core/artifacts/utils";
import { useAuth } from "@/core/auth/AuthProvider";
import { getBackendBaseURL } from "@/core/config";
import { reviewSchema, reviewState } from "@/core/flows-index";
import { useI18n } from "@/core/i18n/hooks";
import { flowCopy, reviewCopy } from "@/core/i18n/locales/flows";

import { useFlowSelection } from "./flow-selection";

async function read(thread: string, signal: AbortSignal, task?: string) {
  const params = new URLSearchParams({ thread_id: thread });
  if (task) {
    params.set("task_id", task);
    params.set("refresh", "true");
  }
  const result = await fetch(
    getBackendBaseURL() + "/api/flows-ui/reviews?" + params.toString(),
    { signal, cache: "no-store" },
  );
  if (!result.ok) throw new Error("Cannot read review");
  const parsed = z
    .object({ reviews: z.array(reviewSchema), partial: z.boolean() })
    .parse(await result.json());
  return parsed.reviews.filter((r) => r.thread_id === thread);
}

function Receipt({
  receipt: r,
  active,
}: {
  receipt: z.infer<typeof reviewSchema>;
  active: boolean;
}) {
  const { locale } = useI18n();
  const t = reviewCopy[locale],
    labels = flowCopy[locale].status;
  const { onAsk } = useFlowSelection();
  const { user } = useAuth();
  const [expanded, setExpanded] = useState(active);
  const remote = useQuery({
    queryKey: [
      "review-refresh",
      user?.id,
      r.thread_id,
      r.task_id,
      r.updated_at,
    ],
    enabled: false,
    retry: false,
    queryFn: ({ signal }) => read(r.thread_id, signal, r.task_id ?? undefined),
  });
  const data = r.sandbox
    ? r
    : (remote.data?.find((row) => !row.sandbox && row.task_id === r.task_id) ??
      r);
  const status = Object.hasOwn(labels, data.status)
    ? labels[data.status as keyof typeof labels]
    : t[data.status as "uncertain" | "accepted" | "processing" | "timeout"];
  const verified = !r.sandbox && data.verified;
  const overall = data.overall_status;
  const { summary, noConclusion, incomplete } = reviewState(data);
  const finding =
    verified &&
    (overall === "pass" ||
      overall === "fail" ||
      overall === "insufficient_evidence")
      ? t[overall]
      : t.pending;
  return (
    <div className="bg-card rounded-xl border p-3 text-sm">
      <button
        type="button"
        className="flex w-full items-center gap-2 text-left"
        onClick={() => setExpanded(!expanded)}
        aria-expanded={expanded}
      >
        <span className="text-primary font-medium">
          {r.sandbox ? t.sandbox : t.live}
        </span>
        <span className="min-w-0 flex-1 truncate">{r.title}</span>
        <span className="max-w-[48%] text-right text-xs">
          {summary ? t[summary] : status}
        </span>
        <span>{expanded ? "−" : "+"}</span>
      </button>
      {expanded && (
        <div className="mt-2 space-y-2 break-words">
          <p className="text-muted-foreground text-xs">
            {r.task_id} {r.source_names.join(" · ")}
          </p>
          <p>
            {t.execution} · {status}
          </p>
          <p>
            {t.coverage} ·{" "}
            {r.sandbox
              ? t.simulated
              : !verified || data.partial === null
                ? t.pending
                : data.partial
                  ? t.partial
                  : t.full}
          </p>
          <p>
            {t.result} · {r.sandbox ? t.simulated : finding}
          </p>
          {noConclusion && <p className="font-medium">{t.inconclusiveNote}</p>}
          <p>
            {incomplete && t.partialDelivery + " · "}
            {t.filesOnly} {data.artifacts.length}/2
          </p>
          {verified &&
            (data.issue_count !== null || data.gap_count !== null) && (
              <p>
                {t.entries} {data.issue_count ?? t.pending} · {t.gap}{" "}
                {data.gap_count ?? t.pending}
              </p>
            )}
          <div className="flex flex-wrap gap-2">
            {data.artifacts.map((a) => (
              <a
                key={a.path}
                href={urlOfArtifact({
                  threadId: r.thread_id,
                  filepath: a.path,
                  download: true,
                })}
                className="text-primary underline"
              >
                {flowCopy[locale].download}{" "}
                {a.name.split(".").at(-1)?.toUpperCase()}
              </a>
            ))}
          </div>
          {!r.sandbox && r.task_id && (
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={remote.isFetching}
                onClick={() => void remote.refetch()}
              >
                {t.progress}
              </Button>
              {data.status === "completed" &&
                data.artifacts.length < 2 &&
                r.source_names.length > 0 && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      onAsk(
                        t.request +
                          " " +
                          JSON.stringify({
                            task_id: r.task_id,
                            files: r.source_names,
                          }),
                      )
                    }
                  >
                    {t.prepare}
                  </Button>
                )}
            </div>
          )}
          {remote.isError && <p role="alert">{t.refreshFailed}</p>}
        </div>
      )}
    </div>
  );
}

export function FlowReceipts({
  threadId,
  running,
}: {
  threadId: string;
  running: boolean;
}) {
  const { user } = useAuth();
  const selected = useSearchParams().get("review");
  const { data } = useQuery({
    queryKey: ["flow-receipts", user?.id, threadId, running],
    queryFn: ({ signal }) => read(threadId, signal),
    retry: false,
    enabled: !running,
  });
  if (!data?.length) return null;
  return (
    <div className="mb-2 max-h-[26dvh] space-y-1 overflow-auto">
      {[...data]
        .sort(
          (a, b) =>
            Number(b.task_id === selected) - Number(a.task_id === selected),
        )
        .map((r) => (
          <Receipt
            key={[r.thread_id, r.task_id, r.updated_at, selected].join("/")}
            receipt={r}
            active={(r.task_id ?? "pending") === selected}
          />
        ))}
    </div>
  );
}
