"""설정 일원화 — 경로·DB 접속·모델 파라미터 (통합본).

동결본 3개가 각자 들고 있던 경로 상수를 여기 하나로 합쳤다. 경로는 전부
통합 저장소 안을 가리킨다. DB 접속정보는 저장소 뿌리의 `.env.local`(환경변수)에서
`aisint.dbenv` 가 읽는다 — 다른 프로젝트 폴더의 secrets.toml 을 더는 보지 않는다
(2026-10-01). 비밀번호는 코드·git 어디에도 없다.

output/ 배치
  shared/   세 엔진이 공통으로 먹는 원천. 기존 ais_integrity_ml/output 의
            1:1 사본이다. 경로 의미가 드리프트하지 않도록 일부러 쪼개지
            않았다 — events·df·train_table·train_meta·model_a 가 여기 있다.
  knn/      kNN 채점 원장(test_eval_log.jsonl)과 버전별 성적(v3~v8)
  rules/    규칙엔진 디스크 캐시(DB 지문 키)
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
DATA = ROOT / "data"
ARTIFACTS = ROOT / "artifacts"
OUTPUT = ROOT / "output"

SHARED = OUTPUT / "shared"
KNN_OUT = OUTPUT / "knn"
RULES_OUT = OUTPUT / "rules"

# 이관 호환 별칭 — 기존 코드가 config.ML_OUTPUT 이라는 이름을 쓴다.
# 통합본에서는 "자매 저장소의 output" 이 아니라 "공통 원천" 을 뜻한다.
ML_OUTPUT = SHARED
EVENTS_PARQUET = SHARED / "events.parquet"
REGISTRY_JSON = SHARED / "registry.json"

# kNN 트랙 산출물 뿌리 덮어쓰기 — 두 벌(예: 실해역 · 생성데이터)을 나란히 두고
# 각자의 콘솔로 보기 위한 것. 안 주면 위 기본 경로 그대로다.
#   AISINT_KNN_HOME=<dir> → <dir>/data · <dir>/artifacts · <dir>/shared
# OUTPUT(발표·datagen·채점 원장)은 건드리지 않는다 — kNN 산출물 셋만 옮긴다.
_KNN_HOME = os.environ.get("AISINT_KNN_HOME")
if _KNN_HOME:
    _h = Path(_KNN_HOME).expanduser()
    DATA, ARTIFACTS, SHARED = _h / "data", _h / "artifacts", _h / "shared"
    ML_OUTPUT = SHARED
    EVENTS_PARQUET = SHARED / "events.parquet"
    REGISTRY_JSON = SHARED / "registry.json"

# ── 외부 원천 ──────────────────────────────────────────────
# DB 접속정보: .env.local 의 AIS_DB_HOST/PORT/USER/PASSWORD + AIS_REAL_DB_NAME (aisint.dbenv).

# ── 모델 파라미터 (DESIGN.md §2·§3) ───────────────────────
SEED = 42
K_NEIGHBORS = 7            # 특허 도 4 "Nearest 7 Samples"
GATE_PERCENTILE = 99.0     # Unknown 게이트: 정상 valid 거리의 p99
FBETA = 1.0                # 코드별 임계 튜닝 지표 (F1, 필요 시 조정)
DBSCAN_MIN_SAMPLES = 20
REFERENCE_NORMAL_CAP = 60_000   # 참조 지도의 정상 행 표본 상한
MIN_VALID_MMSI = 1_000_000      # 유효 MMSI 하한 (무효 식별자 제외 집계용)


def db_dsn() -> dict:
    """실해역 DB 의 psycopg2 접속 인자 — .env.local(환경변수)에서 (aisint.dbenv).

    값이 비면 aisint.dbenv.DbConfigError 가 무엇을 어디에 적을지 알려 준다.
    """
    from .. import dbenv
    return dbenv.db_params(dbenv.REAL)
