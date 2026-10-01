"""생성 데이터 DB 의 접속정보 — 스크립트용 얇은 입구.

실제 규칙은 `src/aisint/dbenv.py` 한 곳에 있다(2026-10-01). 접속정보는 저장소 뿌리 `.env.local`
(= 환경변수 AIS_DB_HOST/PORT/USER/PASSWORD/NAME)에서만 온다. 다른 프로젝트 폴더의 secrets.toml 은
더는 보지 않는다.

**DB 이름은 실해역 DB 를 따라가지 않는다.** AIS_DB_NAME 이 비면 ais_datagen_db, 실해역 이름
(ais_analysis_db)이면 거부한다 — 생성 데이터가 실측에 섞이면 되돌릴 수 없다.
값이 비었거나 틀리면 `dbenv.DbConfigError` 가 무엇을 어디에 적을지 알려 준다.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aisint import dbenv  # noqa: E402  (불러올 때 .env.local 을 읽는다)
from aisint.dbenv import DbConfigError  # noqa: E402,F401  (스크립트가 잡을 수 있게 다시 내보냄)

REAL_SEA_DB = dbenv.REAL_SEA_DB          # 생성 데이터 경로에서 절대 쓰면 안 되는 이름
DEFAULT_DB = dbenv.DEFAULT_DATAGEN_DB


def dsn() -> dict:
    """생성 데이터 DB 의 psycopg2 접속 인자."""
    return dbenv.db_params(dbenv.DATAGEN)


def connect(**kw):
    """psycopg2 연결 — 실패하면 원인과 고치는 방법을 담은 DbConfigError."""
    return dbenv.connect(dbenv.DATAGEN, **kw)


def describe() -> str:
    """로그용 한 줄(비밀번호 없음)."""
    return dbenv.describe(dsn())
