"""설정 일원화 — 경로·DB 접속·모델 파라미터 (통합본).

동결본 3개가 각자 들고 있던 경로 상수를 여기 하나로 합쳤다. 경로는 전부
통합 저장소 안을 가리킨다. 예외는 DB 접속정보 하나인데, 그것만은 규칙엔진
대시보드의 secrets.toml 을 그대로 읽는다 — 접속정보를 코드에 복사해 두지
않기 위해서다(변경 시 한 곳만 고치면 되게).

output/ 배치
  shared/   세 엔진이 공통으로 먹는 원천. 기존 ais_integrity_ml/output 의
            1:1 사본이다. 경로 의미가 드리프트하지 않도록 일부러 쪼개지
            않았다 — events·df·train_table·train_meta·model_a 가 여기 있다.
  knn/      kNN 채점 원장(test_eval_log.jsonl)과 버전별 성적(v3~v8)
  rules/    규칙엔진 디스크 캐시(DB 지문 키)
"""
from __future__ import annotations

import os
import tomllib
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
# 동결본의 secrets.toml 이 접속정보 원천. AISINT_SECRETS 로 덮어쓸 수 있다.
SECRETS_TOML = Path(os.environ.get(
    "AISINT_SECRETS",
    "~/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml",
)).expanduser()

# ── 모델 파라미터 (DESIGN.md §2·§3) ───────────────────────
SEED = 42
K_NEIGHBORS = 7            # 특허 도 4 "Nearest 7 Samples"
GATE_PERCENTILE = 99.0     # Unknown 게이트: 정상 valid 거리의 p99
FBETA = 1.0                # 코드별 임계 튜닝 지표 (F1, 필요 시 조정)
DBSCAN_MIN_SAMPLES = 20
REFERENCE_NORMAL_CAP = 60_000   # 참조 지도의 정상 행 표본 상한
MIN_VALID_MMSI = 1_000_000      # 유효 MMSI 하한 (무효 식별자 제외 집계용)


def db_dsn() -> dict:
    """secrets.toml 의 [postgres] 절 → psycopg2 접속 인자."""
    with open(SECRETS_TOML, "rb") as f:
        pg = tomllib.load(f)["postgres"]
    return {"host": pg["host"], "port": int(pg.get("port", 5432)),
            "user": pg["user"], "password": pg["password"],
            "dbname": pg["dbname"]}
