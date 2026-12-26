import { expect, it } from "@rstest/core";

import { salesOutline } from "@/components/workspace/flows-sales";

it("aggregates tabular sales without inventing currency, period or clients", () => {
  const pages = salesOutline(
    "区域,产品,销售额\n华南,产品一,10.05\n华东,产品二,-1.09\n华南,产品一,3.3",
    "zh-CN",
  );
  expect(pages).toHaveLength(6);
  expect(new Set(pages.map((p) => p.id)).size).toBe(6);
  expect(pages[0]?.body).toContain("12.26");
  expect(pages[2]?.body).toContain("华南 · 13.35");
  expect(pages[3]?.body).toContain("缺少客户列");
});
it("rejects incomplete, duplicate or ambiguous columns and invalid amounts", () => {
  for (const csv of [
    "区域,产品\n甲,乙",
    "区域,产品,销售额,金额,销售额\n甲,乙,1,1,1",
    "区域,产品,销售额\n甲,乙,",
    "区域,产品,销售额\n甲,乙,0.001",
    "区域,产品,销售额\n甲,乙,=1+2",
  ]) {
    expect(() => salesOutline(csv, "zh-CN")).toThrow();
  }
});
it("accepts pasted spreadsheets and preserves customer names as data", () => {
  const pages = salesOutline(
    "Region\tProduct\tSales\tCustomer\nNorth\tA\t42.5\tconstructor",
    "en-US",
  );
  expect(pages[3]?.body).toBe("constructor · 42.50");
});
