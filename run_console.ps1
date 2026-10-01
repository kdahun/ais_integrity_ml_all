<#
.SYNOPSIS
    무결성 판정 콘솔 (FastAPI :8765) — kNN 판정 · Unknown 서류철 · PCA 군집 조감도.

.DESCRIPTION
    run.sh 의 `console` 갈래에 해당한다. 그 셸 스크립트는 macOS 기준이라 Windows 에서
    안 돈다.

    uvicorn 은 모듈 경로(aisint.apps.console.app:app)로 앱을 부르므로 `aisint` 를
    찾을 수 있게 --app-dir src 를 반드시 준다. (streamlit 화면들이 PYTHONPATH 를
    쓰는 것과 같은 이유다 — aisint 는 pip 설치본이 아니라 src\ 안의 소스다.)

    화면이 읽는 것은 전부 파일이다 — artifacts\ (reference·percode·gate·thresholds),
    data\dossiers\dossiers.json (서류철 + PCA 지도). 없으면 /api/* 가 500 을 낸다:
      scripts\knn\run_ingest.py → run_train.py → run_cluster.py 순으로 만든다.

    접속정보는 AISINT_SECRETS 가 가리키는 secrets.toml 에 맡긴다 — 이 파일은
    비밀번호를 다루지 않는다. 생성데이터 DB 로 붙이려면 dbname 이 ais_datagen_s1 인
    파일을 -Secrets 로 준다 (core.config.db_dsn 은 AIS_DB_NAME 을 보지 않는다).

    두 벌을 나란히 보려면 -KnnHome 으로 산출물 뿌리를 준다 (AISINT_KNN_HOME):
      <home>\data · <home>\artifacts · <home>\shared 를 읽는다. 안 주면 저장소의
      data\ · artifacts\ · output\shared\ (기본 벌) 다.

.EXAMPLE
    .\run_console.ps1                                                   # 기본 벌 (:8765)
    .\run_console.ps1 -Port 8766 -KnnHome output\knn\homes\realsea         # 실해역 벌
    .\run_console.ps1 -Secrets C:\path\secrets_datagen.toml
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [string]$Secrets = "",
    [string]$KnnHome = ""
)

$ErrorActionPreference = "Stop"
$Repo = $PSScriptRoot
$Uvi  = Join-Path $Repo "venv\Scripts\uvicorn.exe"

# ── .env.local (저장소 뿌리) — 환경변수 기본값. 이미 설정된 값·인자로 준 값이 이긴다 ──────
. (Join-Path $Repo 'envfile.ps1')
$fromFile = Import-EnvFile
if ($fromFile) {
    if ($fromFile -contains 'AISINT_KNN_HOME') {
        Write-Host "[env] .env.local 의 AISINT_KNN_HOME 은 무시합니다 — -KnnHome 으로 고르세요." -ForegroundColor Yellow
        Remove-Item Env:AISINT_KNN_HOME -ErrorAction SilentlyContinue
    }
    Write-Host "[env] .env.local 에서 읽음: $($fromFile -join ', ')" -ForegroundColor DarkGray
}

if (-not (Test-Path $Uvi)) { Write-Host "x uvicorn 이 없다: $Uvi" -ForegroundColor Red; exit 1 }

# ── 포트 확인 — 우리 것이 아닌 프로세스는 절대 죽이지 않는다 ──────────────────
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $p = Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue
    Write-Host "[run] 포트 $Port 를 이미 누가 쓰고 있습니다: PID $($busy[0].OwningProcess) $($p.ProcessName)" -ForegroundColor Yellow
    Write-Host "      자동으로 죽이지 않습니다. -Port 로 다른 포트를 주거나 직접 정리하세요."
    exit 1
}

# ── 산출물 뿌리 — -KnnHome이 있으면 그 아래를 본다 (config.AISINT_KNN_HOME) ─────
if ($KnnHome) {
    $KnnHomeAbs = if ([System.IO.Path]::IsPathRooted($KnnHome)) { $KnnHome } else { Join-Path $Repo $KnnHome }
    $env:AISINT_KNN_HOME = $KnnHomeAbs
    $Base = $KnnHomeAbs
    $need = @("artifacts\reference.joblib", "data\dossiers\dossiers.json")
} else {
    Remove-Item Env:AISINT_KNN_HOME -ErrorAction SilentlyContinue
    $Base = $Repo
    $need = @("artifacts\reference.joblib", "data\dossiers\dossiers.json")
}

# ── 산출물 확인 — 없으면 화면이 500 을 내므로 미리 알린다 ─────────────────────
$miss = $need | Where-Object { -not (Test-Path (Join-Path $Base $_)) }
if ($miss) {
    Write-Host "[run] 아직 없는 산출물: $($miss -join ', ')" -ForegroundColor Yellow
    Write-Host "      scripts\knn\run_ingest.py → run_train.py → run_cluster.py 를 먼저 돌리세요. 그대로 띄우긴 합니다."
}

if ($Secrets) { $env:AISINT_SECRETS = $Secrets }
elseif (-not $env:AISINT_SECRETS) {
    $env:AISINT_SECRETS = "C:/Develop/AIS_msg_analysis/dashboard/.streamlit/secrets.toml"
}
$env:PYTHONIOENCODING = "utf-8"

Write-Host ""
Write-Host "[run] 무결성 판정 콘솔  http://localhost:$Port" -ForegroundColor Green
Write-Host "[run] 산출물 뿌리  $Base$(if ($KnnHome) { '  (AISINT_KNN_HOME)' } else { '  (기본 벌)' })"
Write-Host "[run] 군집 조감도는 첫 화면의 🗺 군집 지도 — 투영 PCA·커널PCA·Isomap·t-SNE, 축 구성 표시"
Write-Host "[run] 종료하려면 Ctrl+C"
Write-Host ""

& $Uvi aisint.apps.console.app:app --app-dir (Join-Path $Repo "src") --port $Port --host 127.0.0.1
