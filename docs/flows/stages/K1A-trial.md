# K1A 离线演练

在 develop 工作树 dev/src 下开一个独立 PowerShell 7 进程。离线校验只需 Python 3.12 标准库。完整演练另需 Docker、postgres:16-alpine 和 psycopg 3（含 binary）。例子沿用项目运维解释器及开发工具缓存。已装驱动时可省去安装步骤。

```powershell
$py = '../../.venv/Scripts/python.exe'
$env:PYTHONUTF8='1'
$env:FLOWS_ENV='dev'
$env:PYTHONPATH=(Resolve-Path backend).Path
& $py -B -m app.flows.detection.trial validate
& $py -B -m unittest discover -s backend/tests -p test_flows_knowledge.py -v
# 首次准备独立缓存
& $py -B -m pip install --no-cache-dir --target ../work/cache/k1a 'psycopg[binary]==3.3.11' ruff==0.17.8
$env:PYTHONPATH=(Resolve-Path ../work/cache/k1a).Path
& ./backend/tests/run_knowledge_trial.ps1 -Python $py
```

脚本新建只绑定回环随机端口的临时数据库，数据在 tmpfs，退出即销毁。仅初始化使用容器内管理员，业务连接固定 flows_dev_synthetic 库、k1a 非管理角色、开发域备注、K1A_PORT 与 K1A_PASSWORD。K1A_TEST_PG=1 只在隔离演练开启。验证错误目标时故意暂不设置库备注。运行目录为 dev/work/test-results/standards/K1A/运行号，含 commit.txt、worktree.txt、input.sha256、server.txt、tests.txt、exit.txt 和逐命令 JSON。仅凭 commit.txt 不能判断是否带本地差异。

## 命令与边界

统一前缀为 `python -B -m app.flows.detection.trial`。下表各步由脚本在容器存活期间执行。输出为标准输出 JSON，0 表示操作成功，2 表示参数、输入、授权或快照不可用，3 表示数据库或迁移故障。查询同时查看 status 与各来源 gaps。

| 参数 | 行为与产物 |
| --- | --- |
| validate | 内存校验和模拟对账，validate.json |
| up、down、up | 独立 flows_knowledge 版本 1，事务建表、回退空库、重建。已有数据拒绝降级。不会挂入 Gateway 自动迁移 |
| import [--fixture standards.synthetic.jsonl] | 只读固定测试资产。首次和重放分别保存 first.json 与 replay.json |
| reconcile 批次ID | 从库中逐条重算终态、目标和映射，reconcile.json |
| query "GB 175-2023" 快照ID | 指定版水泥，cement.json。GB175 查全部年份 |
| query "GB/T 1596-2017" 快照ID | 主文及修改单，ash.json。追加 /XG1-2024 可单查修改单 |

## 数据语义

任一来源超出机构或许可范围，整批禁止创建或替换活动指针。仍保存逐条账本，并可按试验快照 ID 查看获准成员。固定的 10 行样例含跨机构来源，因此 eligible_for_activation 为 false。该字段表示入选资格，历史批次重放不会改写指针。双库测试使用剔除第 8 行后的 9 行输入建立非空活动指针，再验证混合批次、撤权及中断。

每行是带 synthetic=true 的独立合成来源包。原始文件字节 SHA-256 标识输入，规范化 JSON 摘要与系统、字符串主键、来源版本共同标识源修订。正文按 UTF-8 摘要引用，样例全文为一个块，只记录起始行，不推算页码。标准身份与含年份、修改后缀的版本分开，修改单必须引用本批可用主版。来源通过 mapping 关联版本、块与结构化行，多来源可共享相同目标。文档通过来源继承发布状态。试验只支持合成 GB 与 GB/T 编号，不判定业务日期或专业适用性。

每批是完整输入。按输入位置记录 outcome，异常和缺口进 exception_record。能枚举完毕与内容齐全分别判断。损坏输入返回失败行、未核区间与已枚举前缀终态，整批不入库。相同批次重放返回首次账本，不切回旧指针。非空有效成员、试验清单和 synthetic 指针在同一事务写入，使用 PostgreSQL 事务咨询锁。分量版本暂共用批次 ID，索引、模型与规则均为 unavailable。只读取固定试验范围和明确快照，授权不符在查询前拒绝。这里没有真实发布、Gateway 授权接入或备份恢复流程。

合成样例共 10 条。预期导入 5、复用 1、隔离 3、范围外 1。2 个标准、4 个版本（含修改单）、3 个文档、3 个块、4 个结构化行、5 条有效来源映射。第 3 行仅结构化可用，第 6、7、9 行分别为坏引用、未发布和无正文且无结构化信息。第 8 行不在可见范围。
