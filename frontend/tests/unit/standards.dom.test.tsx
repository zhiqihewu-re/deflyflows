import { afterEach, expect, it, rs } from "@rstest/core";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { fetch as gateway } from "@/core/api/fetcher";
import { StandardsAssistant } from "@/flows/apps/standards-assistant";

rs.mock("@/core/api/fetcher", () => ({ fetch: rs.fn() }));
rs.mock("@/core/auth/AuthProvider", () => ({
  useAuth: () => ({ user: { id: "demo" } }),
}));
rs.mock("@/core/i18n/context", () => ({
  useI18nContext: () => ({ locale: "zh-CN" }),
}));
rs.mock("@/core/config", () => ({ getBackendBaseURL: () => "" }));
afterEach(cleanup);

it("pins expansion, clears denied evidence, recovers and resets across threads", async () => {
  const hit = {
    ref: {
      standard: "GB",
      text: "<script>test</script>",
      evidence_id: "id",
      location: "表5",
      role: "产品",
      block_id: "C4",
    },
    context: [],
    reasons: ["exact"],
  };
  const data = { trace: { gaps: [], snapshot_id: "snap" }, hits: [hit] };
  const fetch = rs.mocked(gateway);
  fetch
    .mockResolvedValueOnce(Response.json(data))
    .mockResolvedValueOnce(new Response(null, { status: 403 }))
    .mockResolvedValueOnce(Response.json(data))
    .mockResolvedValueOnce(
      Response.json({
        ...data,
        hits: [
          {
            ...hit,
            context: [{ ...hit.ref, evidence_id: "head", text: "header" }],
          },
        ],
      }),
    );
  const view = render(<StandardsAssistant threadId="one" />);
  fireEvent.change(screen.getByLabelText("检索内容"), {
    target: { value: "水泥" },
  });
  fireEvent.change(screen.getByLabelText("业务日期"), {
    target: { value: "2026-12-28" },
  });
  fireEvent.click(screen.getByText("查找依据"));
  expect(await screen.findByText(hit.ref.text)).toBeTruthy();
  fireEvent.click(screen.getByText("展开证据"));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(fetch.mock.calls[1]?.[1]?.body).toContain('"snapshot_id":"snap"');
  expect(screen.queryByText(hit.ref.text)).toBeNull();
  fireEvent.click(screen.getByText("查找依据"));
  fireEvent.click(await screen.findByText("展开证据"));
  expect(await screen.findByText("header")).toBeTruthy();
  view.rerender(<StandardsAssistant threadId="other" />);
  expect(screen.queryByText("header")).toBeNull();
});
