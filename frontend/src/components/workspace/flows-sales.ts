import Papa from "papaparse";
import { v4 as uuid } from "uuid";

import type { Locale } from "@/core/i18n/locale";
import { salesCopy } from "@/core/i18n/locales/flows";

import type { Section } from "./flows-ui/model";

// Monetary amounts are accumulated in integer hundredths. No currency or
// reporting period is inferred from a sheet with no such metadata.
export function salesOutline(text: string, locale: Locale): Section[] {
  const t = salesCopy[locale];
  if (text.length > 1000000) throw new Error(t.invalid);
  const table = Papa.parse<string[]>(text.trim(), {
    skipEmptyLines: "greedy",
    delimitersToGuess: [",", "\t", ";"],
  });
  const header = table.data.shift()?.map((v) => v.trim().toLowerCase());
  if (
    !header ||
    !table.data.length ||
    table.errors.length ||
    new Set(header).size !== header.length
  )
    throw new Error(t.invalid);
  const column = (aliases: string[]) => {
    const found = header.flatMap((v, i) => (aliases.includes(v) ? [i] : []));
    if (found.length > 1) throw new Error(t.invalid);
    return found[0] ?? -1;
  };
  const area = column(["区域", "地区", "region"]),
    product = column(["产品", "产品名称", "product"]),
    amount = column(["销售额", "销售金额", "sales", "revenue"]),
    client = column(["客户", "客户名称", "customer"]);
  const groups = [area, product, ...(client >= 0 ? [client] : [])].map(
    (index) => ({ index, values: new Map<string, number>() }),
  );
  let total = 0,
    absolute = 0;
  for (const row of table.data) {
    const value = row[amount]?.trim();
    if (
      row.length !== header.length ||
      !value ||
      !/^[-+]?\d+(?:\.\d{1,2})?$/.test(value)
    )
      throw new Error(t.invalid);
    const parts = value.replace(/^[-+]/, "").split(".");
    const units =
      (Number(parts[0]) * 100 + Number((parts[1] ?? "").padEnd(2, "0"))) *
      (value.startsWith("-") ? -1 : 1);
    absolute += Math.abs(units);
    if (!Number.isSafeInteger(absolute) || absolute > 1e14)
      throw new Error(t.invalid);
    total += units;
    for (const { index, values } of groups) {
      const label = row[index]?.trim();
      if (!label || label.length > 60 || /[\r\n]/.test(label))
        throw new Error(t.invalid);
      values.set(label, (values.get(label) ?? 0) + units);
    }
  }
  const fmt = (n: number) =>
    (n / 100).toLocaleString(locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  const ranked = groups.map(({ values }) =>
    Array.from(values).sort((a, b) => b[1] - a[1]),
  );
  const lines = (i: number) =>
    ranked[i]!.slice(0, 5).map(([key, n]) => key + " · " + fmt(n));
  const slide = (title: string, rows: string[]) => ({
    id: uuid(),
    title,
    body: rows.join("\n"),
  });
  return [
    slide(t.overview, [
      t.total + fmt(total),
      t.rows + table.data.length,
      t.units,
    ]),
    slide(t.products, lines(1)),
    slide(t.regions, lines(0)),
    slide(t.clients, client >= 0 ? lines(2) : [t.noClients]),
    slide(t.focus, [
      t.regions + " · " + lines(0)[0],
      t.products + " · " + lines(1)[0],
      t.limit,
    ]),
    slide(t.follow, t.next),
  ];
}
