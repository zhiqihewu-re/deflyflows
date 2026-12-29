# K1B 图表恢复

输入为 [受控暂存](K1B-transfer.md) 中经核验的固定父批次。恢复层与父批次并列，保留真实原图引用和缺失事实，禁止把衍生 PNG 重命名成旧 JPG。复核使用物理 PDF 页（从 1 起）和纸面页码，manifest.json 同时记录 PDF 摘要、渲染宽度及左上角像素坐标 xywh。Poppler 的 pdftoppm 需在 PATH 中。

在 dev/src 运行以下 PowerShell 命令。

```powershell
$env:PYTHONPATH=(Resolve-Path backend).Path
$env:PYTHONUTF8='1'
$env:FLOWS_ENV='dev'
$out=(New-Item -ItemType Directory ("../work/test-results/standards/K1B/"+(Get-Date -Format 'yyyyMMdd-HHmmss-fff'))).FullName
& ../../.venv/Scripts/python.exe -B -m app.flows.detection.recovery > "$out/recovery.json"
if ($LASTEXITCODE -eq 0) {
  (Get-Content -Raw "$out/recovery.json" | ConvertFrom-Json).remaining | Select-Object code,line,status,target | Export-Csv -NoTypeInformation -Encoding utf8BOM "$out/remaining.csv"
}
```

- 退出 0 后在 dev/work/fixtures/standards 下按 folder 找到恢复层。先以 transfer.verify 校验父批次和恢复层，再按 restored 中的标准号、清洗行号与原引用三项匹配。仅 GB 175 第 255 行可改读 T5.png。T5.html 来自父批次原件 241 行。T5.json 为包含比较符号和单位的展开矩阵，28 d 跨行值只沿用到同等级 R 行。
- GB 175 表 1–4、GB 31893 图 A.1、主版及修改单表 A.1 和 A.2、GB/T 39701 表 A.1 为额外取证。主版表和修改后表分开，应用时仍须按业务日期核对。未将图像自动转为专业结论。
- remaining 保留每个未恢复位置。needs_matching_source 需相应版本原件，foreign_boundary 属异文区，promotional_context 邻近推广内容，no_pdf_counterpart 无匹配页。后两类不猜测图片内容。退出 2 表示未成功核验，不能用作发布输入。
