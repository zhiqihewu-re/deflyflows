# Defly Flows 工作区 API

本页描述开发源码。尚未对运行中的服务执行迁移或部署。工作区共用 DeerFlow 的会话、权限、线程写入预约和文件下载路径。只有交互式登录会话可访问，写请求沿用网关 CSRF 保护。所有接口前缀均为 `/api/flows-ui`，Docker 中由现有 nginx 的 `location /api/` 转给 Gateway。

## 入口

| 方法与路由 | 行为 |
| --- | --- |
| GET `/index?offset=0&limit=40` | 当前用户可见的未归档、非托管工作线程。按线程分页，返回 documents、runs、reviews、files、partial、next_offset。limit 取 1 至 100。索引中的文稿仅含 id、thread_id、kind、title、revision、updated_at、status。正文及版本成果链接通过会话文稿接口读取。 |
| GET `/documents?thread_id=…` | 当前会话各文稿的最新版本。无文稿时为空列表。 |
| GET `/documents/{uuid}?thread_id=…` | document 和 history。历史从最新到最旧，包含当前版本。 |
| POST `/documents` | 保存、恢复或显式生成，返回该动作对应的文稿。 |
| GET `/reviews?thread_id=…` | 仅读取当前会话已保存的 reports 回执。 |
| GET `/reviews?thread_id=…&refresh=true&task_id=…` | 仅在开发环境按指定真实任务回执向桥接服务请求 `/review/progress`。不提交、不取件、不修改缓存，也不回退到沙箱。 |

文稿读写均检查 thread_id 格式、线程存在性及所属用户，保存还需线程写权限。预约成功后再次检查归属。runs 和 reviews 需要运行读取权限。保存或打开委托草稿不会向德飞写入，保存审查草稿不会向 reports 提交。

## 写入边界

完整请求示例采用空白委托草稿。示例中的线程须已存在且属于当前用户。

```json
{
  "thread_id": "example",
  "id": "ae4e3c7c-1b22-4298-a5cb-c6d5754cb9d8",
  "request_id": "546cfa12-4336-444f-b936-47d70c91b92c",
  "base_revision": 0,
  "action": "save",
  "kind": "commission",
  "title": "示例工程",
  "content": {"project":"示例工程","client":"","source":"用户输入","samples":[]}
}
```

- `kind` 仅接收 commission、deck、review。后端 Pydantic 校验嵌套结构、数组上限、UUID、同组重复 ID、类型及内容大小，拒绝多余字段。正文按 UTF-8 JSON 限 256 KiB。审查文件名称须出现在本会话上传目录的普通文件清单中。角色、页码和疑点来自草稿，不能证明已核实或已授权。
- `action=save` 保存草稿。`generate` 只生成 deck，固定模板导出可编辑 PPTX 和 Markdown。`restore` 需要 restore_revision，按服务端历史恢复标题和内容，已有成果保留原引用。每次成功动作产生新 revision，因此中间草稿也有版本号。
- 以用户、线程和 request_id 为幂等范围。相同载荷重试返回已有快照及当前可见文件。旧基线、同编号异载荷、相同已生成内容重复生成或线程有活动写入时返回 409。刷新最新历史并核对本地输入后再决定是否提交。跨线程或已删除线程返回 404，非法字段及不存在的上传文件返回 422。
- 生成文件使用服务端名称且拒绝覆盖。第二份写入或数据库提交正常抛错时回滚本次新建文件。文件系统与 SQLite 无法跨介质原子提交，进程被强杀可能留下未登记文件。先按原请求编号核对并重试，禁止把仅存在于文件目录的输出算成完成交付。
- 访问文稿时按大小及 SHA-256 核对成果，失效文件从该版本链接中移除，状态降为 ready。文件总表展示实际存在的普通文件，不能代替成果校验。下载仍经原生线程 artifact 接口授权。

## 状态与范围

每个线程仅取最近一条执行状态。该状态不代表业务结论或完整交付。每个上传、输出目录最多展示 200 个顶层普通文件，单线程最多投影 100 条 reports 回执。清单截断或局部读取失败时返回 partial。next_offset 表示存在后续线程页。

真实回执从线程私有目录 `.reports-review` 读取，沙箱回执来自 `.reports-sandbox`。只返回指定字段，隐藏 ticket、摘要和密钥。只有真实任务已完成且结果 JSON 与私有摘要一致时才展示回执保存的结论及数量。旧版仅有任务号的记录显示为已受理，缺失字段保留 null。原生审查、沙箱和真实 reports 独立展示。页面不得据文件数量推算原生审查预期交付数。

## 存储与回退

首次写入在用户所属线程根目录创建 `.flows-ui.sqlite3`，位于沙箱挂载的 user-data 之外。GET 不建库。revisions 保存请求摘要和不可变版本快照。文件留在该线程 outputs 目录，沿用原线程删除生命周期。备份应在写入停止后同时保留线程目录、版本库与文件，按权限加密保管。无需修改主数据库结构。多实例要求共用线程存储且支持 SQLite 文件锁，分布式存储上的锁行为尚未验证。

若需关闭，向所有 Gateway 实例注入 `FLOWS_UI_ENABLED=0`，经授权且在途写入结束后按环境规范重建或重启以加载变量。默认启用。关闭后工作区路由返回 404，前端可据此隐藏入口，既有原生会话和已授权文件仍走原接口。该开关不撤销已发出的外部任务，也不关闭原生工具。回退到先前镜像时保留线程目录和私有版本库，重新启用前在隔离副本验证可读性。不可用空库覆盖新内容。

## 离线复验

在已安装开发依赖的仓库根目录执行以下命令。

```powershell
uv run --no-sync --project backend python -m pytest backend/tests/test_flows_ui_router.py backend/tests/blocking_io/test_flows_ui_router.py -q
```

本次使用开发镜像 `ebdcde1f` 的独立临时容器，关闭网络，仅以只读方式挂载开发代码，临时目录使用 tmpfs。标准库 unittest 运行 7 个 ASGI 用例和 1 个线程切换用例通过。ASGI 采用测试身份、替代线程存储和预约入口、真实文稿数据库和文件、模拟桥接 HTTP 传输。覆盖并发冲突、跨用户、错误输入、真实与沙箱隔离、进度只读、成果缺失、写入失败回滚、版本恢复、关闭开关和 GET 无建库。线程用例验证 5 条路径在事件循环以外获取存储对象。镜像未带 pytest，尚未执行完整 Blockbuster 检测、网关全套测试、真实模型联调、真实报告复审或多实例回退演练。
