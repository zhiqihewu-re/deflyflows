import { afterEach, describe, expect, it, rs } from "@rstest/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

import { FlowSelection } from "@/components/workspace/flow-selection";
import {
  FlowsCard,
  FlowsPanel,
  FlowsProvider,
} from "@/components/workspace/flows-ui";
import { fetch as gateway } from "@/core/api/fetcher";
import { useIsMobile } from "@/hooks/use-mobile";

rs.mock("@/core/api/fetcher", () => ({ fetch: rs.fn() }));
rs.mock("@/core/auth/AuthProvider", () => ({
  useAuth: () => ({ user: { id: "test-user" } }),
}));
rs.mock("@/core/i18n/context", () => ({
  useI18nContext: () => ({ locale: "zh-CN" }),
}));
rs.mock("@/core/config", () => ({ getBackendBaseURL: () => "" }));
rs.mock("@/core/uploads/hooks", () => ({
  useUploadFiles: () => ({
    mutateAsync: async () => ({ files: [{ filename: "本次检测报告.pdf" }] }),
  }),
  useUploadedFiles: (_id: string, pages: boolean) => ({
    data: {
      files: pages
        ? [
            { filename: "本次检测报告.pdf", size: 120, page_count: 4 },
            { filename: "旧报告.pdf", size: 23, page_count: 2 },
          ]
        : [],
    },
  }),
}));
rs.mock("@/hooks/use-mobile", () => ({ useIsMobile: rs.fn(() => false) }));
afterEach(() => {
  cleanup();
  rs.clearAllMocks();
});
describe("FlowsUI editor", () => {
  it("auto-selects acknowledged PDFs without submitting, ignoring older thread files", async () => {
    rs.mocked(gateway).mockImplementation(async () =>
      Response.json({ documents: [] }),
    );
    const client = new QueryClient();
    const ask = rs.fn();
    const { container } = render(
      <QueryClientProvider client={client}>
        <FlowSelection.Provider
          value={{
            kind: "review",
            registerEdit: rs.fn(),
            onSelect: rs.fn(),
            onClose: rs.fn(),
            onAsk: ask,
            registerComposer: rs.fn(),
          }}
        >
          <FlowsProvider threadId="review-test">
            <FlowsPanel />
          </FlowsProvider>
        </FlowSelection.Provider>
      </QueryClientProvider>,
    );
    await screen.findByText("旧报告.pdf");
    fireEvent.change(container.querySelector("input[type=file]")!, {
      target: { files: [new File(["PDF"], "本次检测报告.pdf")] },
    });
    expect(await screen.findByDisplayValue("检测报告")).toBeDefined();
    expect(screen.getByDisplayValue("4")).toBeDefined();
    expect(screen.getAllByLabelText("文件角色")).toHaveLength(1);
    expect(ask).not.toHaveBeenCalled();
    expect(
      rs
        .mocked(gateway)
        .mock.calls.filter((call) => call[1]?.method === "POST"),
    ).toHaveLength(0);
    client.clear();
  });
  it("preserves sample input across narrow panel close and resume, focusing the same review item", async () => {
    rs.mocked(useIsMobile).mockReturnValue(true);
    rs.mocked(gateway).mockImplementation(async () =>
      Response.json({ documents: [] }),
    );
    const client = new QueryClient();
    const surface = (open: boolean) => (
      <QueryClientProvider client={client}>
        <FlowSelection.Provider
          value={{
            kind: "commission",
            registerEdit: rs.fn(),
            onSelect: rs.fn(),
            onClose: rs.fn(),
            onAsk: rs.fn(),
            registerComposer: rs.fn(),
          }}
        >
          <FlowsProvider threadId="commission-test">
            {open && <FlowsPanel />}
          </FlowsProvider>
        </FlowSelection.Provider>
      </QueryClientProvider>
    );
    const { rerender } = render(surface(true));
    fireEvent.click(await screen.findByRole("button", { name: /样品 1/ }));
    fireEvent.change(screen.getByLabelText("样品名称"), {
      target: { value: "Sample A" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "整单核对" })[0]!);
    fireEvent.click(screen.getByRole("button", { name: "定位" }));
    expect(document.activeElement).toBe(screen.getByLabelText("样品类别"));
    fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
    rerender(surface(false));
    rerender(surface(true));
    expect(screen.getByDisplayValue("Sample A")).toBeDefined();
    expect(screen.queryByRole("button", { name: "全屏" })).toBeNull();
    rs.mocked(useIsMobile).mockReturnValue(false);
    client.clear();
  });
  it("does not write on launch; edits and approves exactly the moved page, saves once", async () => {
    const client = new QueryClient();
    const select = rs.fn();
    const edits: { current: ((text: string) => boolean) | null } = {
      current: null,
    };
    const registerEdit = (edit: typeof edits.current) => {
      edits.current = edit;
    };
    const requests: string[] = [];
    rs.mocked(gateway).mockImplementation(async (_url, options) => {
      if (options?.method !== "POST") return Response.json({ documents: [] });
      if (typeof options.body !== "string") throw Error("Expected JSON");
      const raw = options.body;
      requests.push(raw);
      return Response.json({
        ...JSON.parse(raw),
        updated_at: "2026-01-01",
        artifacts: [],
        status: "draft",
        revision: 1,
      });
    });
    render(
      <QueryClientProvider client={client}>
        <FlowSelection.Provider
          value={{
            kind: "deck",
            registerEdit,
            onSelect: select,
            onClose: rs.fn(),
            onAsk: rs.fn(),
            registerComposer: rs.fn(),
          }}
        >
          <FlowsProvider threadId="test">
            <FlowsCard />
            <FlowsPanel />
          </FlowsProvider>
        </FlowSelection.Provider>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByLabelText("上移 3"));
    act(() => {
      expect(edits.current?.("把刚移上来的那页改成区域对比")).toBe(true);
    });
    expect(requests).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "应用建议" }));
    expect(screen.getByDisplayValue("区域对比")).toBeDefined();
    const save = screen.getByRole("button", { name: "保存草稿" });
    fireEvent.click(save);
    fireEvent.click(save);
    await waitFor(() => expect(select).toHaveBeenCalledTimes(1));
    expect(requests).toHaveLength(1);
    expect(JSON.parse(requests[0]!).content.sections[1].title).toBe("区域对比");
    client.clear();
  });
});
