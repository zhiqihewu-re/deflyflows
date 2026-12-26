import { expect, test } from "@playwright/test";

import { mockLangGraphAPI } from "./utils/mock-api";

test.use({
  locale: "zh-CN",
  launchOptions: process.env.FLOWS_TEST_CHANNEL
    ? { channel: process.env.FLOWS_TEST_CHANNEL }
    : {},
});
test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1" ||
    new URL(route.request().url()).hostname === "localhost"
      ? route.continue()
      : route.abort(),
  );
  mockLangGraphAPI(page);

  await page.route("**/api/flows-ui/**", (route) =>
    route.fulfill({
      json: {
        documents: [],
        files: [],
        reviews: [],
        runs: [],
        partial: false,
        next_offset: null,
      },
    }),
  );
});
test("Defly Flows home and side panel", async ({ page }) => {
  test.setTimeout(150000);
  await page.goto("/workspace/chats/new");
  await expect(page.getByRole("button", { name: "制作演示文稿" })).toBeVisible({
    timeout: 24000,
  });
  await expect(page.getByText("继续上次工作")).toHaveCount(0);
  await page.screenshot({
    animations: "disabled",
    path: "test-results/defly-home.png",
  });
  await page.getByRole("button", { name: "制作演示文稿" }).click();
  await expect(
    page.getByRole("button", { name: "全屏", exact: true }),
  ).toBeVisible({ timeout: 20000 });
  await page.getByRole("button", { name: "全屏", exact: true }).click();
  await expect(page.getByRole("button", { name: "退出全屏" })).toBeVisible();
  await page.getByText("从销售表生成大纲").click();
  await page
    .getByLabel(/粘贴 CSV/)
    .fill(
      "区域,产品,销售额,客户\n华南,材料甲,100,甲方\n华东,材料乙,220.50,乙方",
    );
  await page.getByRole("button", { name: "预览大纲" }).click();
  await expect(page.getByText(/销售额合计.*320.50/)).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "采用大纲" }).click();
  await page.getByRole("button", { name: "上移 3", exact: true }).click();
  await page.getByLabel(/输入局部修改/).fill("把刚移上来的那页改成区域对比");
  await page.getByRole("button", { name: "带入对话", exact: true }).click();
  await page.getByRole("button", { name: "应用建议" }).click();
  await expect(
    page.getByRole("button", { name: /02.*区域对比/ }),
  ).toBeVisible();
  await page.screenshot({
    animations: "disabled",
    path: "test-results/defly-deck.png",
  });
  await page.getByRole("button", { name: "退出全屏" }).click();
  await expect(
    page.getByRole("button", { name: "全屏", exact: true }),
  ).toBeVisible();
});
test("pending documents and file index", async ({ page }) => {
  test.setTimeout(90000);
  await page.route("**/api/flows-ui/index**", (route) =>
    route.fulfill({
      json: {
        documents: [
          {
            id: "fc09c652-7744-49f2-86df-a2326fbfc932",
            thread_id: "demo",
            updated_at: "2026-12-26",
            title: "样品核对",
            kind: "commission",
            revision: 1,
            status: "draft",
          },
        ],
        files: [
          {
            name: "demo.pdf",
            path: "/mnt/user-data/uploads/demo.pdf",
            thread_id: "demo",
            updated_at: "2026-12-26",
            size: 99,
          },
        ],
        reviews: [],
        runs: [],
        partial: false,
        next_offset: null,
      },
    }),
  );
  await page.goto("/workspace/chats/new");
  await expect(page.getByText("继续上次工作")).toBeVisible({ timeout: 30000 });
  await page.getByRole("link", { name: "任务", exact: true }).click();
  await expect(page.getByRole("heading",{name:"任务",exact:true})).toBeVisible({timeout:30000});
  await expect(page.getByText("样品核对")).toBeVisible({ timeout: 20000 });
  await page.getByRole("link", { name: "文件", exact: true }).click();
  await expect(page.getByRole("heading",{name:"文件",exact:true})).toBeVisible({timeout:30000});
  await expect(page.getByText("demo.pdf")).toBeVisible({ timeout: 20000 });
});

test("phone draft survives return to chat", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/workspace/chats/new");
  await page.getByRole("button", { name: "委托草稿" }).click();
  const project = page.getByLabel("工程名称");
  await project.fill("示例工程");
  await page.screenshot({
    animations: "disabled",
    path: "test-results/defly-mobile.png",
  });
  await page
    .getByRole("button", { name: "返回对话", exact: true })
    .first()
    .click();
  await page.getByRole("button", { name: "打开工作区" }).click();
  await expect(project).toHaveValue("示例工程");
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390);
});
test("report progress reads only its existing task", async ({ page }) => {
  const task = "ac097d0d-4a11-42ec-8d33-0367507af50a";
  const requests: string[] = [];
  await page.route("**/api/flows-ui/reviews**", (route) => {
    const url = new URL(route.request().url());
    requests.push(route.request().method() + " " + url.search);
    return route.fulfill({
      json: {
        partial: false,
        reviews: [
          {
            task_id: task,
            thread_id: url.searchParams.get("thread_id"),
            updated_at: "2026-12-26",
            title: "合成测试卷",
            sandbox: false,
            status: url.searchParams.has("refresh") ? "completed" : "running",
            artifacts: [],
            source_names: ["test.pdf"],
            overall_status: null,
            issue_count: null,
            gap_count: null,
            partial: null,
            verified: false,
          },
        ],
      },
    });
  });
  await page.goto("/workspace/chats/new");
  await page.getByRole("button", { name: "报告审查" }).click();
  await page.getByText("合成测试卷").click();
  await page.getByRole("button", { name: "查进度" }).click();
  await expect(
    page.getByRole("button", { name: "准备补取请求" }),
  ).toBeVisible();
  expect(requests.filter((r) => r.includes("refresh=true"))).toEqual([
    expect.stringMatching(new RegExp("^GET .*task_id=" + task + "(?:&|$)")),
  ]);
  await expect(page.getByText("业务结论 · 待核")).toBeVisible();
  await page.screenshot({
    animations: "disabled",
    path: "test-results/defly-review.png",
  });
});

test("disabled workspace falls back to native chat", async ({ page }) => {
  await page.route("**/api/flows-ui/**", (route) =>
    route.fulfill({ status: 404, json: {} }),
  );
  const response = page.waitForResponse((r) =>
    r.url().includes("/api/flows-ui/index"),
  );
  await page.goto("/workspace/chats/new");
  await response;
  await expect(page.getByPlaceholder("今天我能为你做些什么？")).toBeVisible();
  await expect(page.getByRole("button", { name: "制作演示文稿" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("link", { name: "任务", exact: true }),
  ).toHaveCount(0);
});
