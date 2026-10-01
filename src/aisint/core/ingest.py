"""M1 ingest — DB 메시지 + 규칙엔진 산출물 라벨 → data/table.parquet

경로: DB 로드(규칙엔진 로더와 동일 SQL) → enrich(frame·segment·dist·침로)
      → features.py 43개 → events.parquet 라벨·hold 조인 → 불변식 검증 → 저장
DB 는 읽기 전용으로만 접근한다.
"""
from __future__ import annotations

import json

import pandas as pd
import psycopg2

from . import config
from .enrich import enrich
from .features import build_features
from .labels import attach_hold_flags, attach_labels, check_invariants

# 규칙엔진 로더(data.py 2026-08-18)와 동일한 로드 SQL — 원 주석 요지:
#  · channel 은 타입별 테이블에 없어 원문 5번째 필드에서 추출
#  · vsi_hour < 24 가드: 시각 미동기 센티널(24:60:60)을 recv_time 폴백으로
#  · vsi_slot NULL 행(실측 1건)은 슬롯 체인을 깨므로 제외
LOAD_SQL = """
SELECT t.mmsi, t.msg_type,
       COALESCE(CASE WHEN t.vsi_hour < 24 THEN
           date(t.recv_time - interval '9 hours')
           + make_interval(hours=>t.vsi_hour, mins=>t.vsi_minute, secs=>t.vsi_second)
           + interval '9 hours' END, t.recv_time) AS vsi_time,
       t.vsi_slot, t.slot_timeout, t.sub_message, t.speed, t.status, t.heading, t.course,
       t.vsi_rssi, t.vsi_snr, t.lon, t.lat,
       m.site_id,
       split_part(m.ais_raw, ',', 5) AS channel
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, slot_timeout, sub_message, speed, status, heading, course,
         vsi_rssi, vsi_snr, lon, lat
  FROM ais_msg_1
  UNION ALL
  SELECT source_id, mmsi, 3, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, speed, status, heading, course,
         vsi_rssi, vsi_snr, lon, lat
  FROM ais_msg_3
) t
JOIN ais_messages m ON m.id = t.source_id
WHERE t.vsi_slot IS NOT NULL
ORDER BY t.mmsi, vsi_time
"""
SITES_SQL = "SELECT id AS site_id, code, name, lat, lon FROM rx_sites ORDER BY id"

# Msg 2(할당 모드 위치 보고) — Msg 1 과 필드·SOTDMA comm state 가 같고 ID 만 2 다.
# 실해역 DB(ais_analysis_db)에는 ais_msg_2 테이블이 없다(실측에 Msg 2 가 없어 원본
# 적재기가 만들지 않았다). 그래서 LOAD_SQL 에 못 박지 않고, 테이블이 있는 DB
# (생성 데이터)에서만 load_sql() 이 아래 분기를 끼운다 — 실해역 경로는 기존과
# 문자 그대로 같은 SQL 이라 골든 테스트 기준이 유지된다.
MSG2_EXISTS_SQL = "SELECT to_regclass('ais_msg_2')"
LOAD_MSG2_BRANCH = """  UNION ALL
  SELECT source_id, mmsi, 2, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, slot_timeout, sub_message, speed, status, heading, course,
         vsi_rssi, vsi_snr, lon, lat
  FROM ais_msg_2
"""


def load_sql(conn) -> str:
    """접속한 DB 에 맞는 로드 SQL — ais_msg_2 가 있으면 Msg 2 분기를 포함한다."""
    with conn.cursor() as cur:
        cur.execute(MSG2_EXISTS_SQL)
        has2 = cur.fetchone()[0] is not None
    if not has2:
        return LOAD_SQL
    return LOAD_SQL.replace("  FROM ais_msg_1\n", "  FROM ais_msg_1\n" + LOAD_MSG2_BRANCH, 1)


def load_db() -> tuple[pd.DataFrame, pd.DataFrame]:
    from .. import dbenv   # 실패하면 원인·고칠 곳을 알려 준다(.env.local)
    with dbenv.connect(dbenv.REAL) as conn:
        df = pd.read_sql(load_sql(conn), conn)
        sites = pd.read_sql(SITES_SQL, conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    return df, sites


# df.parquet(규칙엔진 산출물)에서 그대로 가져올 입력 컬럼 — 판정값(actual_gap,
# chain_*, ri_reason, is_violation 등)은 여기 없어서 자연히 배제된다.
PARQUET_INPUT_COLS = [
    "mmsi", "msg_type", "vsi_time", "vsi_slot", "slot_timeout", "sub_message",
    "speed", "status", "heading", "course", "vsi_rssi", "vsi_snr", "lon", "lat",
    "site_id", "channel", "frame", "segment_id", "dist_km", "changing_course",
]


def run(source: str = "db") -> pd.DataFrame:
    """source='db' (기본, 사내망) 또는 'parquet' (규칙엔진 산출물 우회)."""
    if source == "db":
        print("[1/5] DB 로드 …")
        df, sites = load_db()
        print(f"      메시지 {len(df):,}행 · 수신지 {len(sites)}곳")
        print("[2/5] enrich (frame·segment·dist·침로) …")
        df = enrich(df, sites)
    else:
        print("[1/5] df.parquet 로드 (DB 접근 불가 시 우회 — 동일 형태 산출물) …")
        df = pd.read_parquet(config.ML_OUTPUT / "df.parquet",
                             columns=PARQUET_INPUT_COLS)
        print(f"      메시지 {len(df):,}행")
        print("[2/5] enrich 생략 (parquet 에 이미 포함) …")

    print("[3/5] 특징 43개 생성 …")
    reservations = pd.read_parquet(config.ML_OUTPUT / "reservations.parquet")
    X = build_features(df, reservations)

    print("[4/5] 라벨·hold 조인 + 불변식 …")
    events = pd.read_parquet(config.EVENTS_PARQUET)
    registry = json.load(open(config.REGISTRY_JSON))
    X = attach_labels(X, events)
    check_invariants(X)
    X = attach_hold_flags(X, events, registry)

    print("[5/5] 전방(판정 지연) feature + 저장 …")
    # 리뷰 결함 수정(2026-08-18): ingest 재실행이 전방 컬럼 없이 덮어쓰면
    # percode 전처리기가 KeyError — 테이블 스키마의 일부로 항상 포함한다.
    from .forward import add_forward_features
    X = add_forward_features(X)
    config.DATA.mkdir(exist_ok=True)
    out = config.DATA / "table.parquet"
    X.to_parquet(out)
    print(f"      {out} ({len(X):,}행 × {X.shape[1]}열)")
    return X


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["db", "parquet"], default="db")
    run(source=ap.parse_args().source)
