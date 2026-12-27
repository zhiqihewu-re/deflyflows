import { v4 as uuid } from "uuid";
import { z } from "zod";

import type { Copy } from "@/core/i18n/locales/flows-editor";
import type { UploadedFileInfo } from "@/core/uploads/api";

const string = z.string();
const id = z.uuid();
const parameter = z.object({
  id,
  name: string,
  method: string,
  conditions: string,
  standard: string,
  criterion: string,
});
const sample = z.object({
  id,
  name: string,
  category: string,
  quantity: string,
  batch: string,
  parameters: z.array(parameter),
});
const section = z.object({ id, title: string, body: string });
const file = z.object({
  id,
  name: string,
  role: string,
  pages: string,
  relation: string,
});
const issue = z.object({
  id,
  title: string,
  source: string,
  comparison: string,
  basis: string,
  notes: string,
});
const base = z.object({
  thread_id: string,
  id,
  revision: z.number().int().nonnegative(),
  updated_at: string,
  title: string,
  status: z.enum(["draft", "ready", "delivered"]),
  artifacts: z.array(
    z.object({
      name: string,
      size: z.number().nonnegative(),
      path: string
        .regex(/^\/mnt\/user-data\/outputs\/[^\\?#\x00-\x1f]+$/)
        .refine(
          (path) => !path.split("/").some((x) => x === ".." || x === "."),
        ),
    }),
  ),
});

export const documentSchema = z.discriminatedUnion("kind", [
  base.extend({
    kind: z.literal("commission"),
    content: z.object({
      project: string,
      client: string,
      source: string,
      samples: z.array(sample),
    }),
  }),
  base.extend({
    kind: z.literal("deck"),
    content: z.object({ sections: z.array(section) }),
  }),
  base.extend({
    kind: z.literal("review"),
    content: z.object({
      files: z.array(file),
      notes: string,
      issues: z.array(issue),
    }),
  }),
]);

export type FlowDocument = z.infer<typeof documentSchema>;
export type ReviewUpload = Pick<UploadedFileInfo, "filename" | "page_count">;

// A filename is only a suggestion. Ambiguous labels need manual classification.
function suggestRole(name: string, t: Copy) {
  const matches = [
    /委托|commission|entrust/i.test(name) && t.commissionRole,
    /任务|task|assignment/i.test(name) && t.taskRole,
    /报告|report/i.test(name) && t.reportRole,
    /记录|record/i.test(name) && t.recordRole,
  ].filter((match): match is string => typeof match === "string");
  if (matches.length) return matches.length === 1 ? (matches[0] ?? "") : "";
  const prefix = /^(WT|RW|BG|JL)(?:[-_.\s]|\d)/i.exec(name)?.[1]?.toUpperCase();
  if (prefix === "WT") return t.commissionRole;
  if (prefix === "RW") return t.taskRole;
  if (prefix === "BG") return t.reportRole;
  if (prefix === "JL") return t.recordRole;
  return "";
}

export function attachReviewFiles(
  doc: Draft<"review">,
  batch: ReviewUpload[],
  inventory: ReviewUpload[],
  t: Copy,
  manual = false,
) {
  const included = new Set(doc.content.files.map((f) => f.name));
  const files = doc.content.files.slice();
  for (const { filename: name, page_count } of batch) {
    if (!/\.pdf$/i.test(name) || included.has(name)) continue;
    included.add(name);
    const pages =
      inventory.find((f) => f.filename === name)?.page_count ?? page_count;
    files.push({
      id: uuid(),
      name,
      role: suggestRole(name, t),
      relation: manual ? t.chosen : t.sameBatch,
      pages:
        typeof pages === "number" && Number.isSafeInteger(pages) && pages > 0
          ? String(pages)
          : "",
    });
  }
  return files.length === doc.content.files.length
    ? doc
    : { ...doc, content: { ...doc.content, files } };
}

export function reviewRequest(doc: Draft<"review">, t: Copy) {
  const [filename, ...additional_filenames] = doc.content.files.map(
    (f) => f.name,
  );
  return (
    t.request +
    "\n" +
    JSON.stringify({
      reports_review: { action: "submit", filename, additional_filenames },
      files: doc.content.files.map(({ name, role, pages, relation }) => ({
        name,
        role,
        pages,
        relation,
      })),
      scope_and_budget_notes: doc.content.notes,
    })
  );
}
export type Draft<K extends FlowDocument["kind"]> = Extract<
  FlowDocument,
  { kind: K }
>;
export type Section = z.infer<typeof section>;
export type Sample = z.infer<typeof sample>;
export type Kind = FlowDocument["kind"];

export function newParameter() {
  return {
    id: uuid(),
    name: "",
    method: "",
    conditions: "",
    standard: "",
    criterion: "",
  };
}

export function newSample(): Sample {
  return {
    id: uuid(),
    name: "",
    category: "",
    quantity: "",
    batch: "",
    parameters: [newParameter()],
  };
}

export function createDraft(
  kind: Kind,
  thread_id: string,
  title: string,
): FlowDocument {
  const shared = {
    id: uuid(),
    thread_id,
    title,
    status: "draft" as const,
    revision: 0,
    updated_at: "",
    artifacts: [],
  };
  switch (kind) {
    case "commission":
      return {
        ...shared,
        kind,
        content: {
          project: "",
          client: "",
          source: "",
          samples: [newSample()],
        },
      };
    case "review":
      return { ...shared, kind, content: { files: [], notes: "", issues: [] } };
    case "deck":
      return {
        ...shared,
        kind,
        content: {
          sections: Array.from({ length: 6 }, () => ({
            id: uuid(),
            title: "",
            body: "",
          })),
        },
      };
  }
}

export function moveSection(
  sections: Section[],
  sectionId: string,
  to: number,
) {
  const from = sections.findIndex((s) => s.id === sectionId);
  if (from < 0 || to < 0 || to >= sections.length || from === to)
    return sections;
  const next = sections.slice();
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
}

export function reviewSample(s: Sample, samples: Sample[]) {
  const mismatch =
    !!s.name.trim() &&
    !!s.category.trim() &&
    samples.some(
      (other) =>
        other.id !== s.id &&
        other.name.trim() === s.name.trim() &&
        !!other.category.trim() &&
        other.category.trim() !== s.category.trim(),
    );
  return {
    mismatch,
    incomplete:
      !s.name.trim() ||
      !s.quantity.trim() ||
      !s.parameters.length ||
      s.parameters.some(
        (p) =>
          !p.name.trim() ||
          !p.method.trim() ||
          !p.standard.trim() ||
          !p.criterion.trim(),
      ),
  };
}

// Only deterministic, narrow changes are proposed locally. No tool instructions are
// inferred from Markdown, and ambiguous names must never select the first match.
export function proposeEdit(
  doc: FlowDocument,
  text: string,
  selected: string,
  moved: string,
) {
  const command = text.trim().replace(/[。.]$/, "");
  if (doc.kind === "deck") {
    const match =
      /^(?:请)?(?:把|将)?(刚移上来的那页|刚移动的那页|这一页|当前页|第[一二三四五六七八九\d]+页)(?:的)?(?:标题)?(?:修改为|改为|改成|改为：|设置为)([^，。；\n]+)$/.exec(
        command,
      );
    const compress =
      /^(?:请)?(?:把|将)?(刚移上来的那页|刚移动的那页|这一页|当前页|第[一二三四五六七八九\d]+页)(?:再)?压缩成[三3]点(?:，其他不变)?$/.exec(
        command,
      );
    const target = match?.[1] ?? compress?.[1];
    if (!target) return;
    const { sections } = doc.content;
    const n = target.slice(1, -1);
    const index = Number(n) || "一二三四五六七八九".indexOf(n) + 1;
    const page = target.startsWith("第")
      ? sections[index - 1]
      : sections.find(
          (p) => p.id === (target.startsWith("刚") ? moved : selected),
        );
    if (!page) return;
    const points = page.body
      .split(/\n+/)
      .map((x) => x.trim())
      .filter(Boolean);
    if (compress && points.length <= 3) return;
    const value = compress ? points.slice(0, 3).join("\n") : match?.[2]?.trim();
    if (!value) return;
    const field = compress ? "body" : "title";
    return {
      id: page.id,
      field,
      before: page[field],
      value,
      next: {
        ...doc,
        content: {
          sections: sections.map((s) =>
            s.id === page.id ? { ...s, [field]: value } : s,
          ),
        },
      },
    };
  }
  if (doc.kind === "commission") {
    const match =
      /^(?:请)?(?:把|将)?(.+?)(?:的)?数量(?:修改为|改为|改成|调整为)\s*(\d+(?:\.\d+)?\s*[\u4e00-\u9fa5a-zA-Z]{0,4})$/.exec(
        command,
      );
    if (!match) return;
    const name = match[1]!;
    const value = match[2]!;
    const samples = doc.content.samples;
    const matches = samples.filter((s) =>
      ["这组", "这组样品", "当前样品"].includes(name)
        ? s.id === selected
        : s.name === name,
    );
    if (matches.length !== 1) return;
    const row = matches[0]!;
    return {
      id: row.id,
      field: "quantity",
      before: row.quantity,
      value,
      next: {
        ...doc,
        content: {
          ...doc.content,
          samples: samples.map((s) =>
            s.id === row.id ? { ...s, quantity: value } : s,
          ),
        },
      },
    };
  }
}
