# K1B 开发域真实来源对账

本轮授权仅限只读核对水泥、粉煤灰、对应工程与直接方法引用。固定版次与清洗定位见 backend/app/flows/connectors/reports_library.py 的 CODES。既有调查给出两个产品、一个修改单和四个工程标准，另按两材料产品表的试验方法引用核对可识别版次。无年份引用不自动指定版本。表行总量不等同于适用指标数量。

## 只读边界

- reports_audit.py 只从 reports 开发配置引用取得标准库连接。核对目标、只读事务及专业表权限。仅按固定版次查登记、版本、表引用及五类辅助表覆盖数量，实际映射与允许的 schema、表名一致才取数。每次取 128 行，按整行 JSONB 摘要多重集复核，保留重复次数。原表未提供通用行主键，完全重复的行无法凭摘要区分物理位置。
- 开发文档库沿用开发 API 容器已有配置。先核对 Compose 项目与服务标签，通过标准输入执行 reports_library.py，不落文件。该连接使用既有应用角色，启动参数和事务均设只读，核对 transaction_read_only 后只查指定编号或文件名前缀的文档与关联块。以文档当前状态核对已发布，未取全库构建历史。状态不能证明业务适用。
- 原件、清洗件及质量摘要分别核验。文档库块号沿用原值，行号从 1 起。raw_lf 按原件 LF 分行，raw_splitlines 和 clean 分别按解码原件与清洗件的 Python splitlines 分行。GB/T 50146 的 boundary 依次定位目标条款、条文说明、异文标题、异文编号及异文同号条款。已识别的异文区从清洗第 1193 行起单列，整份文件待复核，不能跨界取证。GB/T 1596 的 amendment 定位修改单标题、铵离子限值和方法；只对比限值、单位与方法摘要，不能据此认定修改单全部同源。
- 两轮各自使用独立可重复读事务，文件和数据库之间无分布式一致快照。比对两轮脱敏清单，辅助表只比数量。失败或发生变化从头重开。仅保存摘要、标准号、计数、质量标记和定位，不生成真实知识包。complete 表示本轮枚举和复核成功，仍须查 gaps、unresolved_references 与质量标记。

## 复现

仅在授权有效时于 dev/src 的 PowerShell 7 中执行。使用 K1A 已准备的 psycopg 驱动。不要在隔离测试、自动化 CI 或服务启动时调用。

```powershell
$env:PYTHONPATH="$(Resolve-Path backend);$(Resolve-Path ../work/cache)/k1a"
$env:PYTHONUTF8='1'
$env:FLOWS_ENV='dev'
$env:K1B_READ_SCOPE='cement-ash-audit'
$run=Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$out=(New-Item -ItemType Directory "../work/test-results/standards/K1B/$run").FullName
git rev-parse HEAD > "$out/commit.txt"
git status --short > "$out/worktree.txt"
& ../../.venv/Scripts/python.exe -B -m app.flows.detection.source_check > "$out/source.json"
"audit exit=$LASTEXITCODE" | Set-Content "$out/exit.txt"
if ($LASTEXITCODE -eq 0) {
  (Get-Content -Raw "$out/source.json" | ConvertFrom-Json).coverage | ConvertTo-Json -Depth 5 > "$out/coverage.json"
}
```

退出 0 时查 source.json 中的两轮时间和总摘要，coverage.json 为精简对账。退出 2 时不能沿用本次结果。故障注入和写入验证只在 [隔离合成环境](K1B-projection.md) 中执行。
