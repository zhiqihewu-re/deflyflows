# Defly Flows 开发验证

仅代表当前开发工作树，未提交、部署或完成整卷业务验收。

|项目|本轮结果|
|---|---|
|前端|TypeScript、变更模块 ESLint 检查和 121 项专项测试通过|
|Next.js|Turbopack 编译、类型检查、177 个页面生成成功，Pagefind 扫描 151 份 HTML。Windows 采用下列进程级并发限制，Nextra 读取部分文档 Git 修改时间有警告|
|浏览器|Chrome 模拟 API，开发服务器与生产构建各 5 项通过。覆盖首页无待办、销售表大纲、第三页移到第二页再口述改标题、退出全屏、任务和文件跳转、手机深色草稿返回、仅查询指定报告进度和功能关闭降级|
|网关|7 项隔离 ASGI 测试和 1 项线程切换测试通过|
|reports|9 项模拟传输测试通过，未发起真实报告审查|
|C3|3 项导出测试通过。独立生成三版虚构示例，python-pptx 重开检查六页正文与标题，编辑标题、保存并重开成功。该文件验证与浏览器模拟分开执行|

工作区本地证据保存在 dev/defly-flows-qa，含四张模拟界面截图和 C3 目录。C3 文件使用虚构销售数据和手工组织的示例大纲调用真实生成器，V3 展示恢复后的内容。网关恢复时新增版本并复用旧成果引用。

## 前端复验

在 frontend 目录运行。浏览器使用测试身份和接口模拟，单独启动本机回环测试服务，不连接运行环境。以下构建设置仅用于本地进程。

```powershell
pnpm install --frozen-lockfile
$env:CIRCLE_NODE_TOTAL='3'
$env:RAYON_NUM_THREADS='2'
$env:TURBOPACK_THREADS='2'
$env:NODE_OPTIONS='--max-old-space-size=4096'
pnpm exec next build
node scripts/build-search-index.mjs
pnpm exec rstest run nav-layout translations.test viewer.test about-content.test remember-session-option workspace-sidebar chat-page-worker flows-editor flow-sales
$env:FLOWS_TEST_CHANNEL='chrome'
pnpm exec playwright test defly-flows.spec.ts --workers=1
```

详见 [网关测试及回退](workspace-api.md) 与 [reports 及 C3](reports-and-export.md)。未做完整 U01–U04、真实模型、真实下载、正式部署或多实例回退验收。
