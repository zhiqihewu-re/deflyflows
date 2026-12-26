# DeerFlow 交互机制与扩展边界

以 dev/src 的 9d1c85e5 为代码基线。下表为源码调查，具体用户会话中的效果须另做运行验证。路径相对 dev/src，前端组件栏的 W 指 frontend/src/components/workspace，核心栏的 C 指 frontend/src/core。

|入口|已有能力|建议接入点与限制|
|---|---|---|
|W/messages/message-group.tsx|组织对话、工具及特殊消息|增加受控类型分派，保留历史消息路径|
|W/messages/human-input-card.tsx|文本、长文本、单选、多选、数字、日期、复选、必填，提交摘要和结构化回答|简单追问复用。多轮可编辑业务文稿须独立保存版本|
|W/messages/subtask-card.tsx，C/tasks/lifecycle.ts|展示子任务与生命周期|区分聊天运行、子任务和外部业务任务，分别保存标识|
|C/threads/hooks.ts、tool-approvals.ts，backend/app/gateway/routers/thread_runs.py|线程流、恢复和工具批准入口|沿用认证及流，检查批准是否覆盖当前动作和对象|
|W/artifacts/artifact-viewer.tsx、W/sidecar/artifact-rewrite-review.tsx、C/artifacts/editing.ts，backend/app/gateway/routers/artifacts.py|成果预览、草稿、修改审核与基于内容摘要的冲突保护|复用预览下载与冲突交互，补充结构化章节顺序和历史|
|W/settings/model-center.tsx、backend/app/gateway/routers/managed_models.py、backend/packages/harness/deerflow/config/managed_models.py|连接、模型、用量相关管理，保留加密配置|设置用固定页面，凭证不进入消息。聊天只引用已获权限的模型|
|skills/public/ppt-generation/SKILL.md|以图像组成幻灯片的路径|需验证文本可编辑性。若不够，在既有工具扩展点补受控模板导出|

模型中心保持管理员管理连接、目录读取或手填、确认后测试启用、停用、收藏和默认选择。百炼中国大陆、DeepSeek 官方、火山方舟、智谱、硅基流动及 OpenAI 兼容入口为重点。保留其他原生预设。模型发现不等于启用，批量测试可能收费。用量按任务归属解释，子调用避免重复累计，不能当厂商账单。前端单测参考 frontend/tests/unit/core/artifacts/editing.test.ts 和 frontend/tests/unit/core/tasks/lifecycle.test.ts。

## 任务书约束与技术建议

原始快照、动作样例及约束见 [07](07-原任务书阶段C与D.md)。flowsui/1 是内部消息示例，未与 Google A2UI 实现互通。以下为落地草案，无新增接口或表已部署。

1. 用户输入或卡片动作 → 现有认证与线程 → 服务端加载用户可访问的最新业务状态 → 需要时让模型给出结构化建议 → 程序校验并生成界面 → 用户确认 → 原生工具或 Worker → 状态回传 → 持久化成果引用。确定性操作无需再调用模型。
2. 后端用 Pydantic 或既有校验器导出 JSON Schema，前端同源类型加运行时校验，正反样例共享。组件、字段、绑定路径、动作白名单。文件、模型名、Markdown 内 JSON 一律按数据处理。拒绝脚本、HTML 执行、动态导入、任意表达式、工具和路径。
3. 下行沿用消息与 SSE，surface.snapshot 全量、surface.patch 局部、surface.closed 关闭交互。sequence 按 surfaceId 排序，revision 按 documentId 标识内容。重复事件忽略，缺号或基准不匹配重取快照，未保存输入独立保留。重连和历史回放不触发工具。
4. 上行以认证请求发送 surface.action，优先复用已有通道。提交 surfaceId、documentId、baseRevision、requestId、action 和受控 payload。服务端查用户、线程、对象、章节和文件关系及当前授权。相同请求返回原结果，同 ID 异载荷拒绝。旧版返回冲突和最新摘要。生成按文稿、版本和格式去重。
5. taskId 与外部任务号持久关联，artifactId 解析到授权文件。数据库保存业务真值，Redis 可做短期协调。拟划分 ui_surfaces、business_tasks、business_documents、document_revisions、ui_actions、business_artifacts 六类逻辑记录，先映射现有存储，尚未决定建表。敏感内容最小化留存，日志用脱敏关联号。
6. 功能开关关闭、旧客户端、未知协议、错误数据或组件缺失时保留可操作文字、原生表单和已授权下载。关闭扩展后停止新增交互，历史内容可读，权限继续执行。迁移、只读兼容、回退及保留期限另定。

## 待验证的关键断点

检查现有流是否保留自定义事件、刷新后动作能否查回、跨标签并发和审批绑定是否足够。先用模拟事件与固定夹具覆盖重复、乱序、恶意输入和跨用户访问，再做浏览器和真实文件验证。评估模型调用次数、输入输出 Token、并发、时延及费用时分开记录实测与估算。新协议和 UI 尚无性能数据。
