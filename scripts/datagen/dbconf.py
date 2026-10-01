"""생성 데이터 DB 의 접속정보 한 곳.

우선순위
  ① 환경변수 AIS_DB_HOST / PORT / USER / PASSWORD / NAME
  ② 동결본 규칙엔진의 secrets.toml (AISINT_SECRETS 로 경로 변경 가능)

**dbname 만은 실해역 DB 를 따라가지 않는다.** secrets.toml 의 dbname 은
ais_analysis_db(실측)라, 그대로 쓰면 생성 데이터가 실측에 섞인다 — 되돌릴 수 없다.
그래서 기본값을 ais_datagen_db 로 못 박고, 실측 DB 이름이 들어오면 거부한다.
"""
from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

# 저장소 뿌리 .env.local 을 먼저 읽는다 — 아래 SECRETS 가 모듈을 불러올 때 환경변수를 읽기 때문이다.
# (aisint 패키지를 불러오면 aisint/__init__.py 가 envfile.load_env() 를 부른다. 이미 설정된 값은 그대로.)
_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
import aisint  # noqa: E402,F401  (.env.local 적재 부수효과)

REAL_SEA_DB = "ais_analysis_db"          # 절대 쓰면 안 되는 이름
DEFAULT_DB = "ais_datagen_db"

SECRETS = Path(os.environ.get(
    "AISINT_SECRETS",
    "~/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml",
)).expanduser()


def dsn() -> dict:
    """psycopg2 접속 인자."""
    pg = {}
    if SECRETS.exists():
        try:
            with open(SECRETS, "rb") as f:
                pg = tomllib.load(f).get("postgres", {})
        except (OSError, tomllib.TOMLDecodeError):
            pg = {}

    out = {
        "host": os.getenv("AIS_DB_HOST", pg.get("host", "localhost")),
        "port": int(os.getenv("AIS_DB_PORT", pg.get("port", 5432))),
        "user": os.getenv("AIS_DB_USER", pg.get("user", "sim_user")),
        "password": os.getenv("AIS_DB_PASSWORD", pg.get("password", "")),
        # secrets.toml 의 dbname 은 일부러 무시한다 — 위 docstring 참고
        "dbname": os.getenv("AIS_DB_NAME", DEFAULT_DB),
    }
    if out["dbname"] == REAL_SEA_DB:
        raise SystemExit(
            f"실해역 DB({REAL_SEA_DB})에는 생성 데이터를 넣을 수 없습니다.\n"
            f"  AIS_DB_NAME 을 다른 이름으로 지정하세요 (기본 {DEFAULT_DB}).")
    return out
