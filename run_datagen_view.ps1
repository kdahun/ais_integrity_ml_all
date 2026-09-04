<#
  생성 데이터 슬롯 뷰어 실행기 (Windows / PowerShell)

    .\run_datagen_view.ps1
    .\run_datagen_view.ps1 -Port 8503 -Password 'xxxx'
    .\run_datagen_view.ps1 -DbName ais_datagen_db     # 다른 생성 DB 를 볼 때

  기존 run.sh 는 zsh 전용 문법(${(f)pids})과 lsof 에 의존해 이 PC 에서 못 돈다.
  그래서 고치지 않고 이 파일을 따로 두었다 — run.sh 는 mac 쪽에서 그대로 쓴다.

  이 스크립트가 띄우는 것은 판정 없는 경량 슬롯 뷰어 하나뿐이다.
  기존 세 화면(8765·8501·8502)과 포트가 겹치지 않게 기본 8503 을 쓴다.

  종료는 Ctrl+C. 백그라운드에 아무것도 남기지 않는다.
#>
[CmdletBinding()]
param(
    [int]    $Port     = 8503,
    [string] $DbName   = $(if ($env:AIS_DB_NAME) { $env:AIS_DB_NAME } else { 'ais_datagen_s1' }),
    [string] $DbHost   = $(if ($env:AIS_DB_HOST) { $env:AIS_DB_HOST } else { 'localhost' }),
    [string] $DbPort   = $(if ($env:AIS_DB_PORT) { $env:AIS_DB_PORT } else { '5432' }),
    [string] $DbUser   = $(if ($env:AIS_DB_USER) { $env:AIS_DB_USER } else { 'sim_user' }),
    [string] $Password = $env:AIS_DB_PASSWORD
)

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Repo

# ── 실해역 DB 차단 ────────────────────────────────────────────
# engines/rulebase/db.py 의 기본 DB 가 실해역이라, 환경변수를 빠뜨리면 조용히
# 실측을 보게 된다. 이 뷰어는 반대로 못 박고 실해역 이름이면 아예 멈춘다.
if ($DbName -eq 'ais_analysis_db') {
    Write-Host "[run] 실해역 DB(ais_analysis_db)에는 붙지 않습니다. -DbName 을 바꾸세요." -ForegroundColor Red
    exit 1
}

# ── venv 확인 ─────────────────────────────────────────────────
$Py  = Join-Path $Repo 'venv\Scripts\python.exe'
$Lit = Join-Path $Repo 'venv\Scripts\streamlit.exe'
if (-not (Test-Path $Py)) {
    Write-Host "[run] venv 가 없습니다. 먼저 아래를 실행하세요:" -ForegroundColor Yellow
    Write-Host "      & `"$env:LOCALAPPDATA\Programs\Python\Python312\python.exe`" -m venv venv"
    Write-Host "      .\venv\Scripts\pip.exe install pandas numpy SQLAlchemy psycopg2-binary streamlit plotly"
    exit 1
}
if (-not (Test-Path $Lit)) {
    Write-Host "[run] streamlit 이 venv 에 없습니다:" -ForegroundColor Yellow
    Write-Host "      .\venv\Scripts\pip.exe install streamlit plotly"
    exit 1
}

# ── 비밀번호 ──────────────────────────────────────────────────
# 저장소에 적어 두지 않는다. 환경변수에 없으면 물어본다.
if ([string]::IsNullOrEmpty($Password)) {
    $Password = Read-Host "DB 비밀번호 ($DbUser@$DbHost/$DbName)"
}

# ── 포트 확인 ─────────────────────────────────────────────────
# 우리 것이 아닌 프로세스는 절대 죽이지 않는다. 멈춰서 알려만 준다.
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $p = Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue
    Write-Host "[run] 포트 $Port 를 이미 누가 쓰고 있습니다: PID $($busy[0].OwningProcess) $($p.ProcessName)" -ForegroundColor Yellow
    Write-Host "      자동으로 죽이지 않습니다. -Port 로 다른 포트를 주거나 직접 정리하세요."
    exit 1
}

# ── 환경변수 ──────────────────────────────────────────────────
$env:PYTHONPATH      = Join-Path $Repo 'src'
$env:AIS_DB_HOST     = $DbHost
$env:AIS_DB_PORT     = $DbPort
$env:AIS_DB_USER     = $DbUser
$env:AIS_DB_PASSWORD = $Password
$env:AIS_DB_NAME     = $DbName

Write-Host ""
Write-Host "[run] 생성 데이터 슬롯 뷰어  http://localhost:$Port" -ForegroundColor Green
Write-Host "[run] DB $DbUser@$DbHost`:$DbPort/$DbName (읽기 전용 · 판정 없음)"
Write-Host "[run] 종료하려면 Ctrl+C"
Write-Host ""

& $Lit run (Join-Path $Repo 'src\aisint\apps\datagen_view\app.py') `
    --server.port $Port --server.headless true
