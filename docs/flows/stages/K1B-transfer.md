# K1B 真实资料受控暂存

仅限用户授权的 Flows 开发环境。读取边界沿用 [真实对账清单](K1B-source-check.md)，另收录 docs/std 中用户补充的三个指定 PDF。执行前确认只读核对与复制许可均有效。开发库应用角色使用只读事务。仅通过进程管道传送限定文档与块，不向日志输出正文、原表、账号凭据。不要将暂存包直接用于检索、发布或转发。

在 dev/src 使用 PowerShell 7，解释器和缓存沿用 K1A。

```powershell
$env:PYTHONPATH="$(Resolve-Path backend);$(Resolve-Path ../work/cache)/k1a"
$env:PYTHONUTF8='1'
$env:FLOWS_ENV='dev'
$env:K1B_READ_SCOPE='cement-ash-stage'
$run=Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$out=(New-Item -ItemType Directory "../work/test-results/standards/K1B/$run").FullName
git rev-parse HEAD > "$out/commit.txt"
git status --short > "$out/worktree.txt"
& ../../.venv/Scripts/python.exe -B -m app.flows.detection.transfer > "$out/transfer.json"
"transfer exit=$LASTEXITCODE" | Set-Content "$out/exit.txt"
```

退出 0 后，按 transfer.json 的 folder 到 dev/work/fixtures/standards 查找 manifest.json。两轮分别读取相同范围，比较完整清单（不含读取时间），校验临时目录内的文件集合、摘要、大小及记录数。通过后在同卷改名，重复批次只读验证已有目录，损坏时拒绝覆盖。失败退出 2，查明原因后整批重开。临时目录在 dev/work/tmp。批次 ID 使用 source_check.fingerprint 对清单对象计算，文件级摘要直接使用原始字节。可独立调用 transfer.verify(批次目录的绝对 Path, 批次 ID) 校验落盘数据。

| 分类 | 内容和限制 |
| --- | --- |
| external | 三份 PDF 原始字节。保留独立出处，不能代替 reports 已发布正文 |
| registry、structured、lookups | 登记三表、专业原始字段、五类关联表。按 PostgreSQL JSONB 文本逐行排序，保留重复行和源端字段。授权清单之外的表不读取 |
| pending、quarantine | 均未发布。按真实四侧差异分别保存待核和隔离的 source、validated/clean、validated/quality、library、blocks。library 保存文档 ID、编号、文件名、创建时间、正文、清洗件、源端当前状态与块数，不复制后台任务或全库构建历史 |
| quarantine/foreign | GB/T 50146 清洗行 1193 起及跨界块独立存放。保留隔离原件完整性，不得混入目标条款 |

图片仅按质量记录中的非推广引用查找 source 及 validated/clean 下的 images 或 assets。逐条登记缺失位置，不以图片名猜配。所有内容只作审验输入。未操作运行知识库、活动指针、正式发布或备份。
