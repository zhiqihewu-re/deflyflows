# reports ｜ 沙箱现状与业务适配

## 已验证的路径

证据来自 V1.1.0 开发验收报告及 v110-live.log。历史测试使用百炼中国大陆 qwen-cn 下的 deepseek-v4.1-flash-1214，模型服务经百炼。供应商账号、Flows 登录身份和桥接服务授权是三层不同身份。连接名不能证明账号持有人。密钥和账号详情不写入文档。

1. 原生 Pro 短答和 Ultra 子任务曾分别通过。两任务历史统计 11199 和 52331 Token，共 63530，已含子智能体 2680，合计 6 次任务调用，另有独立探测。费用未对账。
2. Ultra → DeerFlow 原生 task 委派 reports → 批准指定合成 probe.pdf 的 reports_sandbox → reports-bridge:8090/sandbox → host.docker.internal:18561/api/integration/ 下 sandbox/submit、status、result、detailed-report/{task_id}/pdf → JSON 与 PDF → present_files。
3. 沙箱任务 2eeb18d7-0d93-4c86-9a22-8a68292ed7d7。PDF 290680 字节、JSON 3151 字节，下载均 200。跨线程取件被拒，同线程重复取件复用。该记录只证明当次调用和交付。没有真实报告、正式审查或准确性结论。

Flows 入口为 dev/src/deploy/flows-v1/templates/reports_tool.py、reports_bridge.py。当前工具按用户和会话约束单 PDF，利用摘要和完成文件复用结果。桥接短轮询适合快速返回的模拟任务。不能依赖该轮询承接长时真实审查，不能只替换提交 URL 就上线。

## 对方代码契约，待运行核实

D:\项目\reports\worktrees\dev\backend\integration 下查 router.py、access.py、submission.py、bridge.py、store.py、events.py、projection.py、artifacts.py。只读研究。下列为 /api/integration 下相对路径，不是执行授权。

|步骤|接口或字段|界面应处理|
|---|---|---|
|提交|POST /submit，multipart 可涉及 files、file_urls、report_source、description、tenant_id、callback_url 和回调令牌|description 用作名称，不能当任意审查指令。按权限和文件角色校验，回显 task_id、queued_count、payload_files、skipped_items，部分跳过必须提示|
|进度|GET /status/{task_id}，/stream/{task_id}?since=|保存事件游标，心跳或流超时后查状态。submitted、processing、running、completed、failed、timeout 分开显示|
|阶段|parse、understand、audit、explain|解析、理解、审查、说明。25/50/75/90 为阶段标记，不能推算剩余时间。无可信比例用阶段文字|
|结果|GET /result/{task_id}|同时解析 HTTP 和业务码。处理中 202，HTTP 200 仍须检查 42900 超时、50000 失败等。缺失字段不可补造|
|交付|/annotated-pdf/{task_id}、/detailed-report/{task_id}、/detailed-report/{task_id}/pdf、/usage|逐项核查授权、任务归属、文件存在和格式。未生成、无权限、已过期分别提示。当前桥只交付已验证的两类成果|

## 推荐界面与状态规则，待定稿

- **提交前**　用户说“审查这份报告”，显示已选文件、角色、目标环境、预计行为和授权范围。多个文件或含原始记录时先确认关联关系。沙箱仅接收适配器允许的测试文件，不对真实业务给出模拟结论。
- **执行中**　持久记录本地任务、用户、线程、文件摘要、环境、外部任务号和游标。提交后由后台跟踪，刷新只取状态。提交响应丢失且无任务号时标记“提交结果待核实”，先对账，禁止盲目重提。导出失败仅重取成果。未确认远端取消能力前，只提供停止关注或关闭视图。
- **结果**　分开呈现任务执行、审查结论和材料覆盖。overall_status 的 fail 可表示发现问题，pass 表示未发现确定性问题，insufficient_evidence 提示未产出有效结论。结合 partial、review_limitations、issue_count、gap_count 显示局限与待补证据。结果缺失、失败或零问题不可直接显示合格。
- **证据**　按实际返回呈现问题描述、位置、原文、依据、建议、three_section_analysis 与 standard_versions。原件与批注件可切换，缺页码或坐标就保留文字定位。追问绑定问题 ID、报告和版本，不能将模型解释回写为原结论。
- **复查**　建议保存业务编号、人工处理、变更和复查状态，重审产生新任务关联原任务。用户明确授权后才提交。准确性用实卷逐条核对漏审、误报、依据、定位和最终展示，追溯原始材料到最终输出。保持跨材料通用，禁按个例写死。

上线前还要明确租户与账号映射、提交幂等及查询、文件角色与容量、计费、回调认证、超时取消、成果保留、敏感数据边界。真实联调需单独授权，当前不切接口。
