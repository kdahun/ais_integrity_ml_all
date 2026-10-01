# 저장소 뿌리의 .env.local 을 읽어 환경변수 기본값을 채운다 (PowerShell 판).
# 파이썬 판(src/aisint/envfile.py)과 같은 규칙:
#   - 파일이 없으면 아무 일도 없다.
#   - 이미 설정된 환경변수는 덮어쓰지 않는다(창에서 준 $env:X 가 이긴다).
#   - "이름=값" 한 줄씩, # 주석·빈 줄 무시, 값 양끝 따옴표 한 쌍 제거, 'export ' 접두 허용.
# 쓰는 곳: . (Join-Path $PSScriptRoot 'envfile.ps1'); Import-EnvFile
function Import-EnvFile {
    param([string]$Path = (Join-Path $PSScriptRoot '.env.local'))
    if (-not (Test-Path -LiteralPath $Path)) { return @() }
    $applied = @()
    foreach ($raw in [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)) {
        $line = $raw.Trim().TrimStart([char]0xFEFF)
        if (-not $line -or $line.StartsWith('#')) { continue }
        if ($line.StartsWith('export ')) { $line = $line.Substring(7).TrimStart() }
        $eq = $line.IndexOf('=')
        if ($eq -lt 1) { continue }
        $key = $line.Substring(0, $eq).Trim()
        $val = $line.Substring($eq + 1).Trim()
        if ($key -notmatch '^[A-Za-z0-9_]+$') { continue }
        if ($val.Length -gt 0 -and ($val[0] -eq "'" -or $val[0] -eq '"')) {
            $q = $val[0]
            $end = $val.IndexOf($q, 1)
            $val = if ($end -gt 0) { $val.Substring(1, $end - 1) } else { $val.Substring(1) }
        } else {
            $h = $val.IndexOf(' #')
            if ($h -ge 0) { $val = $val.Substring(0, $h).TrimEnd() }
        }
        if (-not (Test-Path -LiteralPath "Env:$key")) {
            Set-Item -LiteralPath "Env:$key" -Value $val
            $applied += $key
        }
    }
    return $applied
}
