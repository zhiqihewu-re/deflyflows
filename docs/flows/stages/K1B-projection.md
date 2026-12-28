# K1B 合成来源适配契约

本轮仅验证适配边界和故障处理。真实库、真实原件和专业答案均未接入。表名标签只表达预期语义，不能据此推定外部数据库的实际列、表关系或许可。

## 输入及调用

在 dev/src 使用 [K1A 环境](K1A-trial.md) 与 PowerShell 7 独立进程。

```powershell
$env:PYTHONPATH=(Resolve-Path ../work/cache/k1a).Path
& ./backend/tests/run_knowledge_trial.ps1 -Python ../../.venv/Scripts/python.exe -Inventory
```

脚本在临时 PostgreSQL 的 k1b_sample.assets 构造合成输入。造数账号 k1b_seed、只读 k1b_reader 和目标 k1a 分开。行级安全策略只让读取者看 lab-a、synthetic-only、synthetic=true 的数据。目标账号无来源 schema 使用权。脚本结束后丢弃容器。结果在 dev/work/test-results/standards/K1B/运行号。

1. connectors/projected.py 的 projection 固定访问演练表。序列键为正整数，仅用于分页。payload 保留字符串来源主键 key、version、number、specialty、channel、institution、grant 与 synthetic。
2. extract 在可重复读的只读事务中获取授权总数，以递增键分页，单条 SQL 限时 3 秒。另开事务重新取数，核对完整摘要。发生断线、超时、短读或来源变化时返回失败阶段、最后读取键和预期总数，丢弃前缀，从头安全重开。时间记录为两轮开始时间，仅保证两次读出的内容一致。小样例在内存聚合，尚不支持大规模持久化断点。
3. detection/inventory.py 的 reconcile_assets 按专业与登记、正文、结构化、原件四侧计数。按标准号和年份、修改后缀对齐。缺整版或缺一侧、发布状态异常、原件摘要不符、坏块、修改关系不明等均阻止本轮写入。样例约定每文档一个完整块，原件为 UTF-8 文本。附录与独立修改单只有同版、同摘要、同正文时共用一个修改版本，保留两侧来源键。
4. rehearse 把通过校验的四个版本组装成 K1A 合成包，逐源摘要与原始结构化字段随行保存。17 个投影来源、4 个包的计数分开。inventory.json 含授权输入摘要、清单、试验快照及对账，trace.json 为两材料定位结果，drift.json 为复核失败样例。input.sha256 与 reconcile.json 仍对应同时运行的 K1A 回归。

## 专业、发布与修订

同一标准版本的登记、原件、正文及结构化行必须属于同一专业，修改单和主版专业也必须一致。每条投影须显式带有 publication=published，缺失或其他状态均阻止整批入库。这里的原件发布状态来自演练投影，后续真实接入须依据授权发布关系确定，不能凭磁盘文件存在推断。

number 中的年份与修改后缀确定标准版本。version 是各来源主键自身的修订号。独立修改单修订为 v2、附录仍为 v1 时，只有同版、专业一致、均发布、原文与摘要一致才合并。保留各自修订、形态及摘要，来源变化产生新快照，原快照仍可追溯。restart.json 保存错配和未发布的拒绝原因及重开后新修订的清单。

## 真实验证缺口

须由资料管理员确认来源实例、允许复制范围、正文和衍生索引使用权、可见机构、留存与备份范围，并提供只读受控连接引用。真实源适配须另行核实标准主表、版本和专业表映射、指标关联、设备、步骤、修约、文档发布与分块、多页表注和原件分层，按授权快照制定范围清单。不得将真实数据改标 synthetic 送入演练库。真实 B1–B3 尚未执行。
