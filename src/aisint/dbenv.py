"""DB 접속정보 한 곳 — `.env.local`(= 환경변수)만 본다 (2026-10-01).

왜 바꿨나
    예전에는 다른 프로젝트 폴더(동결본 대시보드)의 `secrets.toml` 을 절대경로로 읽었다. 그 폴더가
    옮겨지거나 없는 PC 에서는 접속이 안 됐다. 이제 접속정보는 이 저장소 뿌리의 `.env.local` 에만 둔다
    (`aisint/envfile.py` 가 시작할 때 환경변수로 채운다). 창에서 `$env:X` 로 준 값이 파일보다 우선이다.

필요한 값 (`.env.example` 참고)
    AIS_DB_HOST · AIS_DB_PORT(기본 5432) · AIS_DB_USER · AIS_DB_PASSWORD   — 서버·계정
    AIS_DB_NAME        생성 데이터 DB (기본 ais_datagen_db). 실해역 이름이면 거부한다
    AIS_REAL_DB_NAME   실해역 DB (기본 ais_analysis_db)

DB 가 둘인 이유
    실해역 DB 에 생성 데이터를 넣으면 되돌릴 수 없다. 그래서 이름을 따로 두고, 생성 데이터 쪽 함수는
    실해역 이름을 받으면 멈춘다.

오류
    값이 비었으면 `DbConfigError` — 어떤 이름이 비었는지, `.env.local` 이 있는지·어디에 둬야 하는지를
    알려 준다. 접속이 실패하면 `connect()` 가 원인(비밀번호·주소·DB 이름)을 갈라 같은 오류로 알려 준다.
    **비밀번호는 어떤 메시지에도 넣지 않는다.**
"""
from __future__ import annotations

import os

from .envfile import ENV_FILE, ROOT, load_env

REAL_SEA_DB = "ais_analysis_db"
DEFAULT_DATAGEN_DB = "ais_datagen_db"

REAL, DATAGEN, CURRENT = "real", "datagen", "current"
_REQUIRED = ("AIS_DB_HOST", "AIS_DB_USER", "AIS_DB_PASSWORD")


class DbConfigError(RuntimeError):
    """DB 접속 설정이 없거나 틀렸다. 메시지에 고치는 방법이 들어 있다."""


def _where() -> str:
    example = ROOT / ".env.example"
    if ENV_FILE.is_file():
        return f"설정 파일: {ENV_FILE}"
    return (f"설정 파일이 없습니다: {ENV_FILE}\n"
            f"  견본을 복사해 값을 채우세요 →  Copy-Item {example.name} .env.local   "
            f"(mac: cp {example.name} .env.local)")


def db_params(kind: str = DATAGEN) -> dict:
    """psycopg2.connect(**…) 인자.

    kind
      "datagen"  생성 데이터 DB — AIS_DB_NAME (기본 ais_datagen_db). 실해역 이름이면 거부
      "real"     실해역 DB — AIS_REAL_DB_NAME (기본 ais_analysis_db)
      "current"  AIS_DB_NAME 이 있으면 그것, 없으면 실해역. 규칙엔진처럼 두 쪽에 다 쓰이는 코드가
                 예전 동작(환경변수 AIS_DB_NAME, 없으면 실해역)을 그대로 유지하려고 쓴다
    """
    load_env()
    missing = [k for k in _REQUIRED if not os.environ.get(k, "").strip()]
    if missing:
        raise DbConfigError(
            "DB 접속정보가 비어 있습니다: " + ", ".join(missing) + "\n  " + _where() + "\n"
            "  .env.local 에 이 이름들을 '이름=값' 으로 적으세요(비밀번호 포함, 이 파일은 git 에 올라가지 않습니다).")

    port_raw = os.environ.get("AIS_DB_PORT", "5432").strip() or "5432"
    try:
        port = int(port_raw)
    except ValueError:
        raise DbConfigError(f"AIS_DB_PORT 가 숫자가 아닙니다: {port_raw!r}\n  {_where()}") from None

    if kind == REAL:
        name = os.environ.get("AIS_REAL_DB_NAME", "").strip() or REAL_SEA_DB
    elif kind == DATAGEN:
        name = os.environ.get("AIS_DB_NAME", "").strip() or DEFAULT_DATAGEN_DB
        if name == REAL_SEA_DB:
            raise DbConfigError(
                f"AIS_DB_NAME 이 실해역 DB({REAL_SEA_DB})입니다. 생성 데이터 경로는 실해역 DB 를 쓰지 않습니다"
                f"(섞이면 되돌릴 수 없음).\n  생성 데이터 DB 이름을 적으세요(예: ais_datagen_s1). 실해역 DB 는 "
                f"AIS_REAL_DB_NAME 으로 따로 둡니다.\n  {_where()}")
    elif kind == CURRENT:
        name = (os.environ.get("AIS_DB_NAME", "").strip()
                or os.environ.get("AIS_REAL_DB_NAME", "").strip() or REAL_SEA_DB)
    else:
        raise ValueError(f"kind 는 {REAL!r}·{DATAGEN!r}·{CURRENT!r} 중 하나: {kind!r}")

    return {"host": os.environ["AIS_DB_HOST"].strip(), "port": port,
            "user": os.environ["AIS_DB_USER"].strip(),
            "password": os.environ["AIS_DB_PASSWORD"], "dbname": name}


def describe(p: dict) -> str:
    """로그용 한 줄 — 비밀번호 없이."""
    return f"{p['user']}@{p['host']}:{p['port']}/{p['dbname']}"


def explain_failure(exc: Exception, p: dict) -> str:
    """접속 실패 예외 → 고치는 방법. 원문에서 비밀번호가 새지 않게 첫 줄만, 그것도 거른다."""
    raw = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    if p.get("password") and p["password"] in raw:
        raw = raw.replace(p["password"], "***")
    low = raw.lower()
    if "password authentication failed" in low or "no password supplied" in low:
        hint = "아이디 또는 비밀번호가 틀렸습니다 → .env.local 의 AIS_DB_USER·AIS_DB_PASSWORD 를 확인하세요."
        if p["host"] in ("localhost", "127.0.0.1", "::1"):
            hint += ("\n  이 PC 에서는 localhost 가 WSL 안의 다른 Postgres 로 갈 수 있습니다 → "
                     "AIS_DB_HOST 를 LAN 주소(예: 192.168.50.9)로 바꿔 보세요.")
    elif "does not exist" in low and "database" in low:
        hint = "그런 DB 가 없습니다 → AIS_DB_NAME(생성 데이터) 또는 AIS_REAL_DB_NAME(실해역) 이름을 확인하세요."
    elif any(s in low for s in ("could not connect", "connection refused", "timeout", "timed out",
                                 "could not translate host", "no route", "unreachable")):
        hint = ("DB 서버에 닿지 않습니다 → AIS_DB_HOST·AIS_DB_PORT 를 확인하고, DB 컨테이너"
                "(Rancher Desktop 의 postgis)가 켜져 있는지 보세요.")
    else:
        hint = ".env.local 의 AIS_DB_* 값을 확인하세요."
    return f"DB 접속 실패 ({describe(p)}): {raw}\n  → {hint}\n  {_where()}"


def connect(kind: str = DATAGEN, **kw):
    """psycopg2 연결. 실패하면 원인과 고치는 방법을 담은 DbConfigError."""
    import psycopg2
    p = db_params(kind)
    kw.setdefault("connect_timeout", 10)
    try:
        return psycopg2.connect(**p, **kw)
    except psycopg2.OperationalError as e:
        raise DbConfigError(explain_failure(e, p)) from None


def sqlalchemy_url(kind: str = DATAGEN):
    """SQLAlchemy URL 객체. 문자열로 찍으면 비밀번호가 *** 로 가려진다. 특수문자도 안전하다."""
    from sqlalchemy.engine import URL
    p = db_params(kind)
    return URL.create("postgresql+psycopg2", username=p["user"], password=p["password"],
                      host=p["host"], port=p["port"], database=p["dbname"])
