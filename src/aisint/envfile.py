"""저장소 뿌리의 `.env.local` 을 읽어 환경변수로 넣는다 (2026-10-01).

왜 있나
    스크립트들은 DB 접속정보·PC 별 경로를 환경변수(AIS_DB_HOST·AIS_DB_PASSWORD 등)로 받는다.
    예전에는 PowerShell 창마다 그 값을 쳐야 했다. 이제 `.env.local` 한 파일에 적어 두면 모든 스크립트가
    읽는다. 접속정보 해석은 `dbenv.py`, 경로 기본값은 `paths.py`.

규칙
    - 파일이 없으면 아무 것도 채우지 않는다. 그 뒤 DB 를 쓰는 단계에서 `dbenv` 가 어떤 이름을 어디에
      적을지 알려 주고 멈춘다(창에서 환경변수로 줬으면 그대로 돈다).
    - **이미 설정된 환경변수가 이긴다.** 창에서 `$env:X=...` 로 준 값, PowerShell 스크립트가
      넘긴 값은 덮어쓰지 않는다. 파일은 "기본값" 자리다.
    - 형식: 한 줄에 `이름=값`. `#` 으로 시작하는 줄과 빈 줄은 무시. 값 양끝의 따옴표 한 쌍은 벗긴다.
      `export ` 접두는 허용(셸 파일과 같이 쓰려고).
    - DB 비밀번호도 여기 적는다 — `.env.local` 은 git 에 올리지 않는다(.gitignore). 견본은 `.env.example`.

같은 규칙의 PowerShell 판: 저장소 뿌리 `envfile.ps1` (load_datagen.ps1·run_console.ps1 이 부른다).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env.local"

_loaded: dict[str, str] | None = None


def parse(text: str) -> dict[str, str]:
    """`.env` 형식 문자열 → {이름: 값}. 잘못된 줄은 건너뛴다."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if not key or not key.replace("_", "").isalnum():
            continue
        # 값 뒤의 ` # 주석` 은 따옴표 밖에서만 떼어 낸다
        if val[:1] in ("'", '"'):
            q = val[0]
            end = val.find(q, 1)
            val = val[1:end] if end > 0 else val[1:]
        else:
            hash_at = val.find(" #")
            if hash_at >= 0:
                val = val[:hash_at].rstrip()
        out[key] = val
    return out


def load_env(path: Path | None = None) -> dict[str, str]:
    """파일을 읽어 아직 없는 환경변수만 채운다. 실제로 넣은 것을 돌려준다. 여러 번 불러도 한 번만 읽는다."""
    global _loaded
    if _loaded is not None and path is None:
        return _loaded
    p = Path(path) if path else ENV_FILE
    applied: dict[str, str] = {}
    if p.is_file():
        for k, v in parse(p.read_text(encoding="utf-8")).items():
            if k not in os.environ:
                os.environ[k] = v
                applied[k] = v
    if path is None:
        _loaded = applied
    # PYTHONIOENCODING 은 파이썬이 켜질 때만 읽힌다 — 파일에서 왔으면 지금 표준 출력에 바로 적용한다
    # (안 하면 Windows 기본 cp949 로 한글·기호를 찍다가 UnicodeEncodeError 로 죽는다).
    enc = applied.get("PYTHONIOENCODING")
    if enc:
        import sys
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding=enc.split(":")[0], errors="replace")
            except (AttributeError, ValueError, LookupError):
                pass
    return applied
