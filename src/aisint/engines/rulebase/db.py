"""DB 접속 및 쿼리 실행 계층.

- get_engine(): SQLAlchemy 엔진 1개를 캐시(@st.cache_resource)해 재사용
- run_query(): SQL 실행 후 DataFrame 반환. 결과는 @st.cache_data 로 캐싱

탭 코드는 이 모듈을 직접 쓰기보다 core/queries.py 의 함수를 통해 접근한다.
"""
import pandas as pd
from .cache import st
from sqlalchemy import create_engine, text


def _conn_params() -> dict:
    """DB 접속정보 — 저장소 뿌리 .env.local(환경변수)에서 (aisint.dbenv, 2026-10-01).

    예전에는 streamlit 의 .streamlit/secrets.toml 을 먼저 보고 환경변수로 떨어졌다. 이제 외부
    secrets 파일은 보지 않는다. DB 이름은 예전 폴백과 같게 AIS_DB_NAME, 없으면 실해역
    (AIS_REAL_DB_NAME, 기본 ais_analysis_db) — 생성 데이터 스크립트는 AIS_DB_NAME 을 넘겨 쓴다.
    값이 비면 무엇을 어디에 적을지 화면에 보여 주고 멈춘다.
    """
    from ... import dbenv
    try:
        return dbenv.db_params(dbenv.CURRENT)
    except dbenv.DbConfigError as e:
        st.error(str(e))
        st.stop()
        raise


@st.cache_resource
def get_engine():
    """DB 엔진(커넥션 풀). 접속정보는 _conn_params() 로 로드."""
    from sqlalchemy.engine import URL
    c = _conn_params()
    # URL.create — 비밀번호에 특수문자가 있어도 안전하고, 문자열로 찍히면 *** 로 가려진다
    url = URL.create("postgresql+psycopg2", username=c["user"], password=c["password"],
                     host=c["host"], port=int(c["port"]), database=c["dbname"])
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


@st.cache_data(ttl=600, show_spinner=False)
def run_query(sql: str, params: dict | None = None) -> pd.DataFrame:
    """SQL 실행 → DataFrame. (sql, params) 조합 단위로 10분 캐싱."""
    engine = get_engine()
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})
