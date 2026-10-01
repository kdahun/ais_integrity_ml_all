<#
.SYNOPSIS
    규칙 판정 대시보드 (rules_view) — ML 분석 결과·군집 비교를 보는 화면.

.DESCRIPTION
    run.sh 의 `rules` 갈래에 해당한다. 그 셸 스크립트는 macOS 기준이라 Windows 에서
    안 돈다.

    반드시 필요한 것이 PYTHONPATH 다. `aisint` 는 pip 설치본이 아니라 src\ 안의
    소스라, src 를 경로에 넣지 않으면 페이지마다
    `ModuleNotFoundError: No module named 'aisint'` 로 죽는다 (run.sh:23 이
    export PYTHONPATH="$PWD/src" 를 하는 이유다).

    ⑥ ML 분석 결과 페이지는 output\datagen 의 JSON 만 읽어 DB 없이도 뜬다.
    나머지 페이지(①②⑤)는 규칙엔진이 DB 를 읽는다 — 접속정보는 .env.local(aisint.dbenv)에
    맡기므로 여기서 비밀번호를 다루지 않는다.

.EXAMPLE
    .\run_rules_view.ps1
    .\run_rules_view.ps1 -Port 8511
#>
[CmdletBinding()]
param(
    [int]$Port = 8501
)

$ErrorActionPreference = "Stop"
$Repo = $PSScriptRoot
$Lit  = Join-Path $Repo "venv\Scripts\streamlit.exe"

if (-not (Test-Path $Lit)) { Write-Host "x streamlit 이 없다: $Lit" -ForegroundColor Red; exit 1 }

# ── 포트 확인 — 우리 것이 아닌 프로세스는 절대 죽이지 않는다 ──────────────────
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $p = Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue
    Write-Host "[run] 포트 $Port 를 이미 누가 쓰고 있습니다: PID $($busy[0].OwningProcess) $($p.ProcessName)" -ForegroundColor Yellow
    Write-Host "      자동으로 죽이지 않습니다. -Port 로 다른 포트를 주거나 직접 정리하세요."
    exit 1
}

$env:PYTHONPATH = Join-Path $Repo 'src'
# DB 접속정보는 파이썬 쪽(aisint.dbenv)이 저장소 뿌리 .env.local 에서 읽는다(2026-10-01).
. (Join-Path $Repo 'envfile.ps1'); $null = Import-EnvFile

Write-Host ""
Write-Host "[run] 규칙 판정 대시보드  http://localhost:$Port" -ForegroundColor Green
Write-Host "[run] 좌측 '⑥ ML 분석 결과' → ④ 미분류 군집 탭에 선형/비선형 비교표"
Write-Host "[run] 종료하려면 Ctrl+C"
Write-Host ""

& $Lit run (Join-Path $Repo 'src\aisint\apps\rules_view\app.py') `
    --server.port $Port --server.headless true
