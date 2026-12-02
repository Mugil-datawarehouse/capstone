<#
.SYNOPSIS
  Retail360 refresh: load new files into RAW, run `dbt build`, review the results.

.DESCRIPTION
  1. (optional) -Batch N : upload data/batch_00N/*.csv to the stage with SnowSQL and call SP_LOAD_RAW
     (without -Batch the script assumes the daily Snowflake task TSK_LOAD_RAW_DAILY already loaded new files)
  2. dbt deps, then `dbt build`  (models + tests + snapshots in dependency order)
  3. Prints failed tests from target/run_results.json. Exit code 1 if anything failed, so the marts
     are not "published" (the dashboard / analysts should only trust a green build).

  Requires: SnowSQL connection named "retail360" (only for -Batch) and env vars SNOWFLAKE_ACCOUNT / USER / PASSWORD for dbt.

.EXAMPLE
  .\scripts\run_pipeline.ps1 -Batch 1       # initial load + build
  .\scripts\run_pipeline.ps1 -Batch 2       # refresh simulation: new orders + price/loyalty changes
  .\scripts\run_pipeline.ps1                # task already loaded the files - just build
#>
param(
    [int]$Batch = 0,
    [string]$SnowSqlConnection = "retail360"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Dbt {
    param([string[]]$DbtArgs)
    # `python -m dbt.cli.main` works even when the dbt script is not on PATH
    Push-Location (Join-Path $root "dbt_retail360")
    try { & python -W ignore -c "import sys; from dbt.cli.main import cli; sys.argv=['dbt']+sys.argv[1:]; cli()" @DbtArgs; return $LASTEXITCODE }
    finally { Pop-Location }
}

if ($Batch -gt 0) {
    $tag = "{0:D3}" -f $Batch
    Write-Host "== Step 1: upload batch $tag and load into RAW" -ForegroundColor Cyan
    snowsql -c $SnowSqlConnection -D batch=$tag -f sql/upload_batch.snowsql
    if ($LASTEXITCODE -ne 0) { throw "SnowSQL upload/load failed" }
}

Write-Host "== Step 2: dbt deps + build (models, tests, snapshots)" -ForegroundColor Cyan
[void](Invoke-Dbt @("deps"))
$code = Invoke-Dbt @("build")

Write-Host "== Step 3: review results" -ForegroundColor Cyan
$rr = Join-Path $root "dbt_retail360/target/run_results.json"
if (Test-Path $rr) {
    $res = (Get-Content $rr -Raw | ConvertFrom-Json).results
    $summary = $res | Group-Object status | ForEach-Object { "$($_.Name)=$($_.Count)" }
    Write-Host ("Results: " + ($summary -join "  "))
    $bad = $res | Where-Object { $_.status -in @("fail", "error", "warn") }
    if ($bad) {
        Write-Host "Failed / warned nodes:" -ForegroundColor Yellow
        $bad | ForEach-Object { Write-Host ("  [{0}] {1}  failures={2}" -f $_.status, $_.unique_id, $_.failures) }
    }
}
if ($code -ne 0) {
    Write-Host "dbt build FAILED - do not publish the marts. Investigate the nodes above, fix, and re-run." -ForegroundColor Red
    exit 1
}
Write-Host "dbt build succeeded - marts are safe to publish." -ForegroundColor Green
Write-Host "Optional: python -c ""...dbt docs generate"" -> see README 'Documentation'."
