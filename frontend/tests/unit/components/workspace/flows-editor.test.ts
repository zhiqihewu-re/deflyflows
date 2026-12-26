import { describe, it, expect } from "@rstest/core";

import {
  createDraft,
  documentSchema,
  moveSection,
  newSample,
  proposeEdit,
  reviewSample,
} from "@/components/workspace/flows-ui/model";

describe("Defly Flows drafts", () => {
  it("moves by section id and confirms only the referenced slide, preserving the other five", () => {
    const doc = createDraft("deck", "test", "A");
    if (doc.kind !== "deck") throw Error();
    const pages = doc.content.sections.map((s, i) => ({
      ...s,
      title: "Page " + (i + 1),
      body: "A\nB\nC\nD",
    }));
    const target = pages[2]!;
    const sections = moveSection(pages, target.id, 1);
    expect(sections.map((s) => s.title)).toEqual([
      "Page 1",
      "Page 3",
      "Page 2",
      "Page 4",
      "Page 5",
      "Page 6",
    ]);
    const proposal = proposeEdit(
      { ...doc, content: { sections } },
      "把刚移上来的那页改成区域对比",
      "",
      target.id,
    );
    if (proposal?.next.kind !== "deck") throw Error();
    expect(proposal.before).toBe("Page 3");
    expect(proposal.next.content.sections[1]).toEqual({
      ...target,
      title: "区域对比",
    });
    expect(
      proposal.next.content.sections.filter((s) => s.id !== target.id),
    ).toEqual(pages.filter((s) => s.id !== target.id));
    expect(target.title).toBe("Page 3");
    const compressed = proposeEdit(
      proposal.next,
      "第二页再压缩成三点，其他不变。",
      "",
      "",
    );
    expect(compressed?.value).toBe("A\nB\nC");
    expect(compressed?.id).toBe(target.id);
    expect(
      proposeEdit(doc, "把刚移上来的那页改成区域对比", "", ""),
    ).toBeUndefined();
  });
  it("keeps local values and rejects ambiguous sample names", () => {
    const doc = createDraft("commission", "test", "A");
    if (doc.kind !== "commission") throw Error();
    const row = { ...newSample(), name: "砂", category: "A", quantity: "3 袋" };
    const other = {
      ...newSample(),
      name: "砂",
      category: "B",
      quantity: "9 袋",
    };
    doc.content.samples = [row];
    const proposal = proposeEdit(doc, "砂的数量改成4袋", row.id, "");
    expect(proposal?.before).toBe("3 袋");
    expect(proposal?.value).toBe("4袋");
    expect(row.quantity).toBe("3 袋");
    doc.content.samples.push(other);
    expect(proposeEdit(doc, "砂的数量改成4袋", row.id, "")).toBeUndefined();
    expect(reviewSample(row, doc.content.samples).mismatch).toBe(true);
    expect(proposeEdit(doc, "这组数量改成4袋", other.id, "")?.before).toBe(
      "9 袋",
    );
  });
  it("rejects invalid kinds, unknown shapes and external paths", () => {
    const doc = createDraft("review", "test", "A");
    expect(documentSchema.safeParse(doc).success).toBe(true);
    expect(documentSchema.safeParse({ ...doc, kind: "script" }).success).toBe(
      false,
    );
    expect(documentSchema.safeParse({ ...doc, kind: "deck" }).success).toBe(
      false,
    );
    for (const path of [
      "https://example.test",
      "/mnt/user-data/outputs/../uploads/file",
      "javascript:alert(1)",
    ]) {
      expect(
        documentSchema.safeParse({
          ...doc,
          artifacts: [{ name: "test", size: 1, path }],
        }).success,
      ).toBe(false);
    }
  });
});
