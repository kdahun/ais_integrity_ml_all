<#
  VDE-TER 층 적재기 (Windows / PowerShell) — 생성기 ds_0NN.vde.* → DB 세 테이블 → 관문 B

    .\load_vde.ps1 ds_025
    .\load_vde.ps1 ds_025 ds_026 ds_027          # 여러 벌
    .\load_vde.ps1 ds_025 -Force                 # 그 벌의 VDE 행만 지우고 다시 넣는다

  AIS·ASM 적재기(load_datagen.ps1)와 따로 둔다 — VDE 층만 넣고 ais_messages · asm_messages ·
  타입별 테이블은 한 행도 건드리지 않는다(TRUNCATE·--rebuild 없음). 접속정보는 .env.local 하나.

  단계 (하나라도 실패하면 멈춘다)
    ① 적재      scripts\datagen\load_vde_raw.py  — manifest → vde_messages · vde_shore_txlog(_gaps) + 정답지 parquet
    ② 관문 B    scripts\datagen\verify_vde_load.py — DB 행 = 정답지 site 1 수신 행 100 %
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0, ValueFromRemainingArguments = $true)]
    [string[]] $RunId,
    [switch] $Force
)

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Repo
. (Join-Path $Repo 'envfile.ps1')
$null = Import-EnvFile

if ($env:AIS_DB_NAME -eq 'ais_analysis_db') { Write-Host "✖ 실해역 DB 에는 적재하지 않습니다." -ForegroundColor Red; exit 1 }
$Py = Join-Path $Repo 'venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { Write-Host "✖ venv 가 없습니다 (venv\Scripts\python.exe)" -ForegroundColor Red; exit 1 }

$args1 = @('scripts\datagen\load_vde_raw.py') + $RunId
if ($Force) { $args1 += '--force' }
Write-Host "`n▶ ① VDE 적재 — $($RunId -join ', ')" -ForegroundColor Cyan
& $Py @args1
if ($LASTEXITCODE -ne 0) { Write-Host "✖ 적재 실패 (exit $LASTEXITCODE)" -ForegroundColor Red; exit 1 }

Write-Host "`n▶ ② 관문 B (VDE)" -ForegroundColor Cyan
& $Py (@('scripts\datagen\verify_vde_load.py') + $RunId)
if ($LASTEXITCODE -ne 0) { Write-Host "✖ 관문 B 실패 — 적재 결과가 정답지와 다릅니다" -ForegroundColor Red; exit 1 }
Write-Host "`n✓ VDE 적재·관문 B 통과" -ForegroundColor Green
