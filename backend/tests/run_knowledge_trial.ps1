# Run from dev/src in a fresh PowerShell 7 process. Never reuse a deployed database.
param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
if ((git branch --show-current) -ne 'develop' -or
    (Get-Location).Path -ne (Resolve-Path "$PSScriptRoot/../..").Path -or
    (Split-Path (Resolve-Path ..) -Leaf) -ne 'dev') {
    throw 'Run only from the develop worktree at dev/src'
}
$py = $Python
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = "$(Resolve-Path backend)$([IO.Path]::PathSeparator)$env:PYTHONPATH"
$run = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$out = (New-Item -ItemType Directory -Path "../work/test-results/standards/K1A/$run").FullName
Write-Output $out
git rev-parse HEAD > "$out/commit.txt"
git status --short > "$out/worktree.txt"
Get-FileHash backend/tests/standards.synthetic.jsonl | Select-Object -ExpandProperty Hash > "$out/input.sha256"
$env:FLOWS_ENV='dev'
$env:K1A_TEST_PG='1'
$env:K1A_PASSWORD=[guid]::NewGuid().ToString('N')
$env:POSTGRES_PASSWORD=[guid]::NewGuid().ToString('N')
$id=docker run --rm -d -e POSTGRES_PASSWORD -e POSTGRES_DB=flows_dev_synthetic -p 127.0.0.1::5432 --tmpfs /var/lib/postgresql/data postgres:16-alpine
if ($LASTEXITCODE) { throw 'container' }
try {
 $env:K1A_PORT=(docker port $id 5432/tcp).Split(':')[-1]
 for ($i=0;$i -lt 40;$i++) {
  docker exec $id pg_isready -q -h 127.0.0.1 -U postgres
  if (!$LASTEXITCODE) {break}
  Start-Sleep -Milliseconds 400
 }
 function Invoke-TrialAdmin($statement) {
  $statement | docker exec -i $id psql -X -v ON_ERROR_STOP=1 -U postgres -d flows_dev_synthetic
  if ($LASTEXITCODE) {throw 'setup'}
 }
 Invoke-TrialAdmin "SELECT version();" | Tee-Object -FilePath "$out/server.txt"
 Invoke-TrialAdmin "CREATE ROLE k1a LOGIN PASSWORD '$env:K1A_PASSWORD'; GRANT CREATE ON DATABASE flows_dev_synthetic TO k1a;"
 function Invoke-TrialStep($file,$expected,[string[]]$arguments) {
  & $py -m app.flows.detection.trial @arguments > "$out/$file.json"
  "$file exit=$LASTEXITCODE" | Tee-Object -FilePath "$out/exit.txt" -Append
  if ($LASTEXITCODE -ne $expected) {Get-Content "$out/$file.json"; throw $file}
 }
 Invoke-TrialStep wrong-target 2 up
 Invoke-TrialAdmin "COMMENT ON DATABASE flows_dev_synthetic IS 'flows/dev/K1A/synthetic';"
 & $py -m unittest discover -s backend/tests -p test_flows_knowledge.py -v 2>&1 | Tee-Object -FilePath "$out/tests.txt"
 "tests exit=$LASTEXITCODE" | Add-Content "$out/exit.txt"
 if ($LASTEXITCODE) {throw 'tests'}
 Invoke-TrialStep missing 3 import
 Invoke-TrialStep init 0 up
 Invoke-TrialStep rollback 0 down
 Invoke-TrialStep up 0 up
 Invoke-TrialStep invalid-path 2 @('import','--fixture','../other')
 Invoke-TrialStep validate 0 validate
 Invoke-TrialStep first 0 import
 Invoke-TrialStep replay 0 import
 $report=Get-Content -Raw "$out/first.json" | ConvertFrom-Json
 Invoke-TrialStep reconcile 0 @('reconcile',$report.batch)
 Invoke-TrialStep cement 0 @('query','GB 175-2023',$report.snapshot)
 Invoke-TrialStep ash 0 @('query','GB/T 1596-2017',$report.snapshot)
 Invoke-TrialStep protected 3 down
 if ((Get-FileHash "$out/first.json","$out/replay.json","$out/reconcile.json","$out/validate.json").Hash | Group-Object | Where-Object Count -ne 4) {throw 'mismatch'}
} finally {
 docker stop -t 2 $id
 $env:K1A_PASSWORD=$null
 $env:POSTGRES_PASSWORD=$null
}
