# K1C 开发快照与恢复

本轮使用 [K1B 暂存](K1B-transfer.md) 和 [恢复层](K1B-recovery.md)。未获签认的真实候选只能由开发资料管理员核验。测试不接入 reports，不连接现有服务数据库，不写任何正式指针。真实业务日期、标准适用性和签认引用不得从演练结果推断。

## 运行与输出

从 dev/src 的 develop 工作树运行。需要已校验的两份输入、Python 3.12、psycopg 3、Docker 和 postgres:16-alpine。不要启用 Python 优化模式。脚本在本机回环随机端口创建临时 PostgreSQL，使用临时凭据和内存卷，退出后销毁。每次运行都生成新备份。

```powershell
$env:PYTHONPATH="$(Resolve-Path backend);$(Resolve-Path ../work/cache)/k1a"
$env:PYTHONUTF8='1'
$env:FLOWS_ENV='dev'
& ../../.venv/Scripts/python.exe -B backend/tests/run_snapshot_trial.py
```

退出 0 后按输出的 UTC 运行号查看结果。dev/work/test-results/standards/K1C/运行号 中 transitions.json 保存合成并发和审计，restore.json 保存真实候选恢复结果与耗时，review.csv 为 C1–F4 待填模板。race 中 2 代表成功写入第二代，0 代表预期代数已经过期。精确的提交和工作区差异见 commit.txt、worktree.txt。失败时保留运行号，禁止复用不完整输出。

- data/dev/artifacts/standards/候选ID/candidate.json 是候选清单，ID 为清单字节 SHA-256。文件中有范围、父批次、版本、数量、异常、文件名与摘要。审批在数据库 decision 表按快照 ID 关联，避免签认改变内容标识。未授权的真实候选没有审批记录。
- data/dev/backups/standards/运行号 下 candidate.dump 是包含真实资料的受控 PostgreSQL 备份，manifest.json 为原件及恢复件的摘要清单。两者与 K1B 父批次、恢复层都须保留，权限与原件相同，不作为日志或缓存。不要把备份文件发到聊天、Git 或未授权环境。
- review.csv 每行绑定同一候选，由技术负责人指定复核人填写业务日期、适用版本和修改单、应查项、排除项、可选项、禁止结果及依据。保留原始模板。签认后按确认范围另存受控测试区，登记文件摘要和签认依据。未签认前无专业答案、无 K2 业务可读快照。

## 事务和权限

单独的 flows_snapshot schema 通过 snapshots.install 显式安装在空白演练库。snapshot.sql 创建清单、二进制文件对象、审批、单行活动指针、历史和停用表。schema 所有者是受信任的安装和暂存角色。普通读取、复核、切换分别使用独立角色。未向 PUBLIC 授予函数执行权。真实候选库不发放复核和发布权限，合成库单独授权演练。

1. 暂存事务校验文件集合、大小及摘要和声明范围。复核时重新验证并拒绝未处理例外。复核引用仅用于工程测试，不构成人工审批。
2. 发布或回退必须携带预期代数。锁定 head 后比较代数并重新验证目标，检查审批、前一快照、发布历史和停用状态，同一事务推进代数和审计。回退只切指针，无数据删除。停用后历史读也拒绝该快照。
3. 读取端先固定快照 ID，再按 ID、路径通过 read_asset 获取已发布文件。旧请求保留原 ID，撤销数据库执行权限后旧请求同样失效。此演练仅验证数据库角色，未接 Gateway 机构权限。

## 独立恢复

用 pg_dump -Fc 备份，先核对备份字节 SHA-256 与 restore.json，再用 pg_restore --single-transaction --exit-on-error 还原至无业务表的独立空库。目标取同一 PostgreSQL 大版本，须先准备 k1c_owner、k1c_reader、k1c_reviewer、k1c_publisher 同名角色并重新配置凭据，数据库转储不含集群角色。仅还原受信任的本地备份。脚本在同一临时实例的独立空数据库完成此过程，未演练跨主机灾备。

真实库比对清单、全部文件字节、审批计数、审计和指针。合成库恢复后验证两代历史读和回退结果。截断备份、篡改包、越权、源范围错误或过期代数均须失败。恢复失败时保留旧快照，先排查版本、摘要、权限、磁盘及角色依赖，在新空库重新执行。
