<#
.SYNOPSIS
    발표용 차트 전량 생성 — output\발표\img\*.png

.DESCRIPTION
    scripts\presentation\run_pipeline.sh 의 마지막 단계(⑩ 차트 생성)에 해당한다.
    그 셸 스크립트는 macOS 기준(`./venv/bin/python`)이라 Windows 에서는 안 돈다.
    여기서는 같은 일을 PowerShell 로 한다.

    두 갈래를 함께 돌린다.
      make_charts.py    묶음 생성기 — 11장을 한 번에 (룰·ML·군집·흐름도)
      chart_*.py        개별 차트 — ml_test_metrics.json 이 있어야 도는 것들

    ml_test_metrics.json 은 compute_test_metrics.py 가 만든다. 없으면 개별 차트
    넷이 조용히 죽으므로 여기서 먼저 만든다(-SkipMetrics 로 건너뛸 수 있다).

.EXAMPLE
    .\run_charts.ps1
    .\run_charts.ps1 -SkipMetrics      # 지표 재계산 없이 그림만 다시
#>
[CmdletBinding()]
param(
    [switch]$SkipMetrics
)

$ErrorActionPreference = "Continue"
$Root = $PSScriptRoot
$Py   = Join-Path $Root "venv\Scripts\python.exe"
$Img  = Join-Path $Root "output\발표\img"

# DB 접속정보는 dbconf.py 가 secrets.toml 에서 읽는다 — 여기서 비밀번호를 다루지 않는다.
if (-not $env:AISINT_SECRETS) {
    $env:AISINT_SECRETS = "C:/Develop/AIS_msg_analysis/dashboard/.streamlit/secrets.toml"
}
if (-not $env:AIS_DB_NAME) { $env:AIS_DB_NAME = "ais_datagen_s1" }
$env:PYTHONIOENCODING = "utf-8"

function Say($m) { Write-Host ""; Write-Host ("> " + $m) -ForegroundColor Cyan }

if (-not (Test-Path $Py)) { Write-Host "x venv 가 없다: $Py" -ForegroundColor Red; exit 1 }

# ── 개별 차트가 요구하는 지표 ─────────────────────────────────────────────────
if (-not $SkipMetrics) {
    Say "compute_test_metrics.py  (ml_test_metrics.json)"
    & $Py "scripts\datagen\compute_test_metrics.py"
    if ($LASTEXITCODE -ne 0) { Write-Host "  ! 지표 계산 실패 — 개별 차트 일부가 빠진다" -ForegroundColor Yellow }
}

# ── 묶음 생성기 ───────────────────────────────────────────────────────────────
Say "make_charts.py  (묶음 11장)"
& $Py "scripts\presentation\make_charts.py"

# ── 개별 차트 ─────────────────────────────────────────────────────────────────
# chart_per_message 는 mac 임시 경로가 소스에 박혀 있고, chart_label_repair 는
# 2026-08-25 기준선의 코드를 요구한다. 지금 산출물로는 못 도므로 뺀다.
$charts = @(
    "chart_ml_metrics4",   # 24 모델별 정확도·정밀도·재현율·F1
    "chart_ml_per_model",  # 20 모델별 정확도 vs F1
    "chart_confusion",     # 25 혼동 행렬
    "chart_f1_vs_prauc",   # 21 모델의 실력(PR-AUC) vs 임계의 성적(F1)
    "chart_tuning_gain",   # 22 재튜닝 전후
    "chart_prob_to_f1"     # 19 확률 → 임계 → 지표
)
Say "개별 차트 $($charts.Count)장"
foreach ($c in $charts) {
    $out = & $Py ("scripts\presentation\{0}.py" -f $c) 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host ("  o " + $c) -ForegroundColor Green
    } else {
        Write-Host ("  x " + $c + " — " + ($out | Select-Object -Last 1)) -ForegroundColor Red
    }
}

Say "완료"
$png = Get-ChildItem $Img -Filter *.png -ErrorAction SilentlyContinue | Sort-Object Name
Write-Host ("  " + $png.Count + "장  →  " + $Img)
$png | ForEach-Object { Write-Host ("    " + $_.Name.PadRight(30) + ("{0,9:N0}" -f $_.Length) + " bytes") }
Write-Host ""
Write-Host "  PPTX 로 묶으려면:  node scripts\presentation\make_deck.js" -ForegroundColor DarkGray
