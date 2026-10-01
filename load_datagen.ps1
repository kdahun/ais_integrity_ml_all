<#
  생성 데이터 적재기 (Windows / PowerShell) — manifest → TXT → DB → 대조를 한 번에

    .\load_datagen.ps1 ds_001
    .\load_datagen.ps1 ds_001 ds_002            # 여러 벌을 순서대로
    .\load_datagen.ps1 ds_001 -DryRun           # 아무것도 안 하고 점검만
    .\load_datagen.ps1 ds_001 -KeepTxt          # 적재 후 TXT 를 지우지 않는다
    .\load_datagen.ps1 ds_001 -SkipGenVerify    # 생성기 verify.py 관문을 건너뛴다

  mac 쪽 scripts/datagen/collect.sh 는 "생성부터" 하는 스크립트라 sh 전용이고
  이 PC 에서 못 돈다. 이 파일은 그중 **이미 생성된 벌을 적재하는 부분만** 떼어
  Windows 용으로 옮긴 것이다. collect.sh 는 손대지 않았다 — mac 에서 그대로 쓴다.

  단계 (하나라도 실패하면 그 자리에서 멈춘다)
    ⓪ 점검      venv · 스크립트 · manifest · DB 접속 · 이미 적재됐는지
    ① 관문 A    생성기 verify.py — 통과 못 하면 적재하지 않는다
    ② to_txt    manifest → 실해역 형식 TXT + 정답지 parquet 분리
    ③ 적재      load_ais_raw.py — 누적 적재 (--rebuild 는 절대 쓰지 않는다)
    ④ 관문 B    verify_load.py — DB 행을 정답지와 하나씩 대조
    ⑤ 요약      DB 총 행수 · 기간 · 벌 목록
    ⑥ 정리      TXT 삭제 (-KeepTxt 면 남긴다)

  ⚠ --rebuild 는 이 스크립트가 절대 넘기지 않는다. 그 플래그는 ais_messages ·
     asm_messages · 타입별 테이블을 전부 비우고 다시 넣는다 — 지금 들어 있는
     130만 행이 날아간다. 다시 만들어야 할 일이 생기면 손으로 직접 실행할 것.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0, ValueFromRemainingArguments = $true)]
    [string[]] $RunId,

    [string] $DbName   = $(if ($env:AIS_DB_NAME)     { $env:AIS_DB_NAME }     else { 'ais_datagen_s1' }),
    [string] $DbHost   = $(if ($env:AIS_DB_HOST)     { $env:AIS_DB_HOST }     else { 'localhost' }),
    [string] $DbPort   = $(if ($env:AIS_DB_PORT)     { $env:AIS_DB_PORT }     else { '5432' }),
    [string] $DbUser   = $(if ($env:AIS_DB_USER)     { $env:AIS_DB_USER }     else { 'sim_user' }),
    [string] $Password = $env:AIS_DB_PASSWORD,

    [string] $GenOut   = $env:AISINT_GENERATOR_OUT,      # 비면 아래에서 형제 저장소 out\ 를 찾는다

    [switch] $DryRun,
    [switch] $KeepTxt,
    [switch] $SkipGenVerify,
    [switch] $Force
)

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Repo

# ── .env.local (저장소 뿌리) — 환경변수 기본값. 이미 설정된 값·인자로 준 값이 이긴다 ──────
# param 기본값은 이 파일을 읽기 전에 정해지므로, 인자로 안 준 것만 다시 고른다.
. (Join-Path $Repo 'envfile.ps1')
$fromFile = Import-EnvFile
if ($fromFile) {
    if (-not $PSBoundParameters.ContainsKey('DbName')   -and $env:AIS_DB_NAME)          { $DbName   = $env:AIS_DB_NAME }
    if (-not $PSBoundParameters.ContainsKey('DbHost')   -and $env:AIS_DB_HOST)          { $DbHost   = $env:AIS_DB_HOST }
    if (-not $PSBoundParameters.ContainsKey('DbPort')   -and $env:AIS_DB_PORT)          { $DbPort   = $env:AIS_DB_PORT }
    if (-not $PSBoundParameters.ContainsKey('DbUser')   -and $env:AIS_DB_USER)          { $DbUser   = $env:AIS_DB_USER }
    if (-not $PSBoundParameters.ContainsKey('Password') -and $env:AIS_DB_PASSWORD)      { $Password = $env:AIS_DB_PASSWORD }
    if (-not $PSBoundParameters.ContainsKey('GenOut')   -and $env:AISINT_GENERATOR_OUT) { $GenOut   = $env:AISINT_GENERATOR_OUT }
    Write-Host "[env] .env.local 에서 읽음: $($fromFile -join ', ')" -ForegroundColor DarkGray
}

# 생성기 산출물 폴더 — 비었으면 형제 저장소에서 찾는다(절대경로를 박지 않는다). aisint/paths.py 와 같은 규칙.
if (-not $GenOut) {
    $GenOut = Join-Path (Split-Path -Parent $Repo) 'integrity_msg_generator\out'
    foreach ($n in 'integrity_msg_generator_datagen', 'integrity_msg_generator') {
        $c = Join-Path (Split-Path -Parent $Repo) "$n\out"
        if (Test-Path -LiteralPath $c) { $GenOut = $c; break }
    }
} elseif (-not [System.IO.Path]::IsPathRooted($GenOut)) {
    $GenOut = Join-Path $Repo $GenOut
}

# ── 화면 도우미 ───────────────────────────────────────────────
function Say  ($m) { Write-Host ""; Write-Host "▶ $m" -ForegroundColor Cyan }
function Ok   ($m) { Write-Host "  o $m" -ForegroundColor Green }
function Warn ($m) { Write-Host "  ! $m" -ForegroundColor Yellow }
function Die  ($m) { Write-Host ""; Write-Host "✖ $m" -ForegroundColor Red; exit 1 }

# 네이티브 명령의 종료코드를 반드시 확인한다. PowerShell 은 exit 1 을 예외로
# 올려 주지 않아서, 이 검사를 빠뜨리면 실패한 단계를 지나쳐 계속 진행한다.
function Run ($exe, $argList, $label) {
    & $exe @argList
    if ($LASTEXITCODE -ne 0) { Die "$label 실패 (exit $LASTEXITCODE). 여기서 멈춥니다." }
}

Write-Host ""
Write-Host "═══ 생성 데이터 적재 ═══════════════════════════════════" -ForegroundColor White
Write-Host "  벌      : $($RunId -join ', ')"
Write-Host "  DB      : $DbUser@${DbHost}:$DbPort/$DbName"
Write-Host "  생성기  : $GenOut"
if ($DryRun) { Write-Host "  모드    : DryRun — 점검만 하고 아무것도 바꾸지 않습니다" -ForegroundColor Yellow }

# ══════════════════════════════════════════════════════════════
# ⓪ 점검
# ══════════════════════════════════════════════════════════════
Say "⓪ 점검"

# 실해역 DB 차단 — dbconf.py 도 거부하지만 여기서 먼저 막는다.
# 실측에 생성 데이터가 섞이면 되돌릴 수 없다.
if ($DbName -eq 'ais_analysis_db') { Die "실해역 DB($DbName)에는 적재하지 않습니다." }
Ok "DB 이름이 실해역이 아님 ($DbName)"

$Py = Join-Path $Repo 'venv\Scripts\python.exe'
if (-not (Test-Path $Py)) {
    Die (@"
venv 가 없습니다. 먼저:
      & "`$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv venv
      .\venv\Scripts\pip.exe install -r requirements.txt
"@)
}
Ok "venv 파이썬"

foreach ($s in 'to_txt.py', 'load_ais_raw.py', 'verify_load.py', 'loaded.py') {
    if (-not (Test-Path (Join-Path $Repo "scripts\datagen\$s"))) { Die "스크립트가 없습니다: scripts\datagen\$s" }
}
Ok "적재 스크립트 4개"

if (-not (Test-Path $GenOut)) { Die "생성기 out 디렉터리가 없습니다: $GenOut" }

# 벌마다 manifest 가 실제로 있는지 먼저 전부 본다 (중간에 멈추지 않도록)
$Todo = @()
foreach ($id in $RunId) {
    $gz    = Join-Path $GenOut "$id.manifest.jsonl.gz"
    $plain = Join-Path $GenOut "$id.manifest.jsonl"
    if     (Test-Path $gz)    { $mf = $gz }
    elseif (Test-Path $plain) { $mf = $plain }
    else { Die "manifest 가 없습니다: $GenOut\$id.manifest.jsonl[.gz]" }
    $mb = [math]::Round((Get-Item $mf).Length / 1MB, 1)
    Ok "manifest $id  ($mb MB)"
    $Todo += $id
}

# 비밀번호 — 인자(-Password) > 환경변수·.env.local(AIS_DB_PASSWORD). 화면에 찍지 않는다.
# 묻지 않는다: 비어 있으면 어디에 적을지 알려 주고 멈춘다(2026-10-01 — secrets.toml 은 더 쓰지 않는다).
if (-not $Password) {
    $envFile = Join-Path $Repo '.env.local'
    if (Test-Path -LiteralPath $envFile) {
        Die "DB 비밀번호가 비어 있습니다. $envFile 에 AIS_DB_PASSWORD=... 를 적으세요."
    } else {
        Die "설정 파일이 없습니다: $envFile`n  Copy-Item .env.example .env.local 로 만든 뒤 AIS_DB_USER·AIS_DB_PASSWORD 등을 채우세요."
    }
}
Ok "DB 접속정보 — .env.local / 환경변수"

# 하위 스크립트는 전부 dbconf.py 를 거치므로 환경변수로만 넘기면 된다.
$env:AIS_DB_HOST = $DbHost
$env:AIS_DB_PORT = $DbPort
$env:AIS_DB_USER = $DbUser
$env:AIS_DB_PASSWORD = $Password
$env:AIS_DB_NAME = $DbName
$env:AISINT_GENERATOR_OUT = $GenOut       # ← 빠뜨리면 to_txt 가 mac 경로를 본다
$env:PYTHONPATH = Join-Path $Repo 'src'

# 접속 확인 — 여기서 틀리면 뒤 단계가 전부 무의미하다
$probe = @'
import sys
sys.path.insert(0, "scripts/datagen")
import psycopg2, dbconf
d = dbconf.dsn()
c = psycopg2.connect(**d)
with c.cursor() as cur:
    cur.execute("SELECT count(*), max(recv_time) FROM ais_messages")
    n, t = cur.fetchone()
print(f"{n}|{t}")
c.close()
'@
$probeOut = $probe | & $Py -
if ($LASTEXITCODE -ne 0) { Die "DB 접속 실패. 호스트·비밀번호·DB 이름을 확인하세요." }
$before, $lastTime = $probeOut.Trim().Split('|')
Ok "DB 접속 — 현재 $('{0:N0}' -f [int64]$before) 행, 마지막 수신 $lastTime"

# 이미 적재된 벌은 건너뛴다 (loaded.py 가 exit 0 이면 있다는 뜻)
$Skip = @()
foreach ($id in $Todo) {
    & $Py 'scripts\datagen\loaded.py' $id 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        if ($Force) { Warn "$id 은 이미 DB 에 있습니다 — -Force 라 그대로 진행합니다" }
        else        { Warn "$id 은 이미 DB 에 있습니다 — 건너뜁니다"; $Skip += $id }
    }
}
$Todo = $Todo | Where-Object { $Skip -notcontains $_ }
if (-not $Todo) { Write-Host ""; Ok "적재할 벌이 없습니다. 끝."; exit 0 }

if ($DryRun) {
    Write-Host ""
    Write-Host "DryRun — 여기까지 점검했습니다. 적재 대상: $($Todo -join ', ')" -ForegroundColor Yellow
    exit 0
}

# ══════════════════════════════════════════════════════════════
# 벌마다 ① ~ ④
# ══════════════════════════════════════════════════════════════
$GenRepo = Split-Path -Parent $GenOut

foreach ($id in $Todo) {

    Write-Host ""
    Write-Host "── $id ───────────────────────────────────────────" -ForegroundColor White

    # ① 관문 A — 생성기 verify.py
    #    적재 후에는 못 잡는 결함들(VDM↔VSI 짝, 체크섬, 시각 단조, 조인 키 유일성)을
    #    여기서 거른다. 통과 못 한 벌을 넣으면 DB 를 다시 비워야 한다.
    $verify = Join-Path $GenRepo 'verify.py'
    if ($SkipGenVerify) {
        Warn "① 생성기 verify.py 건너뜀 (-SkipGenVerify)"
    } elseif (-not (Test-Path $verify)) {
        Warn "① verify.py 가 없습니다 ($verify) — 관문 없이 진행합니다"
    } else {
        Say "① 관문 A — 생성기 verify.py"
        Push-Location $GenRepo
        try {
            & $Py 'verify.py' $id
            $vrc = $LASTEXITCODE
        } finally { Pop-Location }
        if ($vrc -ne 0) {
            if ($Force) { Warn "verify 실패(exit $vrc) — -Force 라 그대로 진행합니다" }
            else {
                Die (@"
verify 실패 (exit $vrc). 적재하지 않고 멈춥니다.
  결함을 고쳐 다시 생성하거나, 내용을 확인한 뒤 -Force 로 강행하세요.
  적재 후에는 되돌리기 어렵습니다.
"@)
            }
        } else { Ok "verify 통과" }
    }

    # ② manifest → TXT
    #    벌마다 별도 디렉터리에 쓴다. data\datagen 을 공유하면 이전 벌의 txt 가
    #    같이 딸려 들어간다 — 적재기는 폴더 안의 txt 를 전부 보기 때문이다.
    $TxtDir = Join-Path $Repo "data\datagen\$id"
    Say "② manifest → TXT  ($TxtDir)"
    Run $Py @('scripts\datagen\to_txt.py', $id, '--gen-dir', $GenOut, '--out-dir', $TxtDir) 'to_txt.py'
    $nTxt = (Get-ChildItem $TxtDir -Recurse -Filter '*.txt' -ErrorAction SilentlyContinue).Count
    if ($nTxt -eq 0) { Die "TXT 가 하나도 만들어지지 않았습니다." }
    Ok "TXT $nTxt 개"

    $truth = Join-Path $Repo "output\datagen\truth\$id.parquet"
    if (Test-Path $truth) {
        $tkb = [math]::Round((Get-Item $truth).Length / 1MB, 1)
        Ok "정답지 분리 — output\datagen\truth\$id.parquet ($tkb MB)"
    } else {
        Warn "정답지 parquet 이 안 보입니다 — 슬롯맵 오버레이를 못 씁니다"
    }

    # ③ 적재 — cwd 가 scripts\datagen 이어야 한다.
    #    load_ais_raw.py 가 rx_sites·dbconf·schema·parse_by_type 을 최상위 모듈로
    #    import 하기 때문이다.
    Say "③ DB 적재 (누적 — --rebuild 없음)"
    Push-Location (Join-Path $Repo 'scripts\datagen')
    try {
        & $Py 'load_ais_raw.py' '--data-dir' $TxtDir
        $lrc = $LASTEXITCODE
    } finally { Pop-Location }
    if ($lrc -ne 0) { Die "load_ais_raw.py 실패 (exit $lrc)" }
    Ok "적재 완료"

    # ④ 관문 B — DB 행 ↔ 정답지 대조
    Say "④ 관문 B — verify_load.py"
    & $Py 'scripts\datagen\verify_load.py' $id '--gen-dir' $GenOut
    if ($LASTEXITCODE -ne 0) {
        Warn "verify_load 가 불일치를 보고했습니다 (exit $LASTEXITCODE)."
        Warn "적재 자체는 끝났습니다. 위 출력을 확인하세요."
    } else { Ok "정답지와 일치" }
}

# ══════════════════════════════════════════════════════════════
# ⑤ 요약
# ══════════════════════════════════════════════════════════════
Say "⑤ 요약"
$summary = @'
import sys
sys.path.insert(0, "scripts/datagen")
import psycopg2, dbconf
c = psycopg2.connect(**dbconf.dsn())
with c.cursor() as cur:
    cur.execute("SELECT count(*), count(DISTINCT src_file), min(recv_time), max(recv_time) FROM ais_messages")
    n, f, t0, t1 = cur.fetchone()
    cur.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
    size = cur.fetchone()[0]
    print(f"  DB {dbconf.dsn()['dbname']}   {n:,}행 / 파일 {f}개 / {size}")
    print(f"  기간 {t0} ~ {t1}  (KST)")
    cur.execute("""
        SELECT substring(src_file from '([^/]+?)_\\d{4}-\\d{2}-\\d{2}') AS run_id,
               count(*) AS rows, min(recv_time) AS lo, max(recv_time) AS hi
        FROM ais_messages GROUP BY 1 ORDER BY 3
    """)
    print("")
    print("  벌            행 수        시작                  끝")
    for r, rows, lo, hi in cur.fetchall():
        print(f"  {str(r):<12} {rows:>9,}   {lo}  {hi}")
c.close()
'@
$summary | & $Py -

# ══════════════════════════════════════════════════════════════
# ⑥ 정리
# ══════════════════════════════════════════════════════════════
if (-not $KeepTxt) {
    Say "⑥ 정리 — TXT 삭제 (-KeepTxt 면 남습니다)"
    foreach ($id in $Todo) {
        $d = Join-Path $Repo "data\datagen\$id"
        if (Test-Path $d) { Remove-Item $d -Recurse -Force; Ok "삭제 $d" }
    }
    Warn "manifest 와 정답지 parquet 은 지우지 않았습니다 — 슬롯맵 오버레이에 필요합니다"
} else {
    Say "⑥ 정리 건너뜀 (-KeepTxt)"
}

Write-Host ""
Write-Host "═══ 완료 ═══════════════════════════════════════════════" -ForegroundColor Green
Write-Host "  슬롯맵으로 확인:  .\run_datagen_view.ps1"
Write-Host ""
