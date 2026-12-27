import { expect, it } from "@rstest/core";

import { flowWork, reviewSchema, reviewState } from "@/core/flows-index";

const receipt = reviewSchema.parse({
  thread_id: "thread",
  task_id: "task",
  title: "示例",
  updated_at: "2026-12-27",
  status: "completed",
  sandbox: false,
  source_names: ["sample.pdf"],
  verified: true,
  overall_status: "insufficient_evidence",
  partial: true,
  issue_count: 0,
  gap_count: 4,
  artifacts: ["json", "pdf"].map((ext) => ({
    name: "result." + ext,
    path: "/mnt/user-data/outputs/result." + ext,
    size: 32,
  })),
});

it("keeps inconclusive work on the home page and in pending tasks even with both downloads", () => {
  expect(reviewState(receipt)).toMatchObject({
    pending: true,
    noConclusion: true,
    incomplete: true,
    summary: "noConclusion",
  });
  const jobs = flowWork([
    {
      documents: [],
      runs: [],
      reviews: [receipt],
      files: [],
      partial: false,
      next_offset: null,
    },
  ]);
  expect(jobs.filter((job) => job.pending)).toHaveLength(1);
  expect(reviewState({ ...receipt, sandbox: true }).pending).toBe(false);
});

it("preserves pending work when coverage or evidence is unresolved", () => {
  const clear = {
    ...receipt,
    partial: false,
    gap_count: 0,
    overall_status: "pass",
  };
  expect(reviewState(clear).pending).toBe(false);
  expect(reviewState({ ...clear, partial: true }).summary).toBe("incomplete");
  expect(reviewState({ ...clear, verified: false }).summary).toBe("pending");
  expect(reviewState({ ...clear, gap_count: 4 }).pending).toBe(true);
  expect(reviewState({ ...clear, gap_count: null }).pending).toBe(true);
  expect(reviewState({ ...clear, needs_attention: true }).pending).toBe(true);
  expect(reviewState({ ...clear, artifacts: [] }).summary).toBe("missing");
});
