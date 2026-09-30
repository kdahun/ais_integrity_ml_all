"""threat 엔진 전용 조회 — 전 메시지 타입을 한 장으로.

기존 `rulebase/data.py` 의 `_LOAD_SQL` 은 `ais_msg_1 UNION ALL ais_msg_3` 만 읽는다.
위협 1(비인가 제어)의 근거인 Msg 4/16/20/22/23 과 VDO 가 그 조회에 없어 **판정기에
도달조차 못 한다.** 그 SQL 은 골든 테스트 기준선이라 손대지 않고, 여기에 따로 짠다.

조회 대상
    1 · 2 · 3        선박 동적 (슬롯·comm state·좌표 — 2 는 할당 모드, comm state 는 1 과 같다)
    5                선박 정적 (정적 정보 사칭 라벨을 Msg 5 행에도 달려고 — 2026-09-30 추가)
    4 · 16 · 20 · 22 · 23 기지국 제어 (권한·사칭. 16 은 할당 명령 — 2026-09-30 추가)
    6 · 7 · 10 · 11 · 12 · 13   질의와 응답 (질의 폭주)

## DB 마다 있는 테이블이 다르다 (2026-09-30)

실해역 DB(`ais_analysis_db`)에는 ais_msg_2·16·22·23 테이블이 없고(실측에 그 메시지가
없어 원본 적재기가 만들지 않았다), `ais_messages` 에 `sentence_type` 열도 없다
(실측 수집엔 VDO 가 아예 없다 — ais_raw 접두로 유도한다). 그래서 **모든 분기를
to_regclass / 컬럼 존재 확인으로 조립**한다 — 있는 테이블만 union 에 들어가므로
실해역에서도 같은 코드가 돈다. 생성 DB 는 적재기가 전 테이블을 만들어 전부 들어간다.

`vsi_time` 재조립은 rulebase 와 같은 식이다 — VSI 의 hhmmss 를 recv_time 의 날짜에
얹고 KST 로 되돌린다. 같은 식을 쓰지 않으면 두 엔진의 시간축이 어긋난다.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from ..rulebase.db import get_engine

# COALESCE·vsi_hour<24 가드는 rulebase/_LOAD_SQL 과 같은 이유다 —
# 수신기 시각 미동기 시 VSI 가 센티널 24:60:60 으로 온다.
_VSI_TIME = """
COALESCE(CASE WHEN t.vsi_hour < 24 THEN
    date(t.recv_time - interval '9 hours')
    + make_interval(hours=>t.vsi_hour, mins=>t.vsi_minute, secs=>t.vsi_second)
    + interval '9 hours' END, t.recv_time)
"""

# 타입별 union 분기. full = comm state·운동 필드가 있는 위치 보고(SOTDMA),
# itdma = 운동 필드만, pos = 좌표만 있는 것, min = 슬롯·세기뿐인 것.
_BRANCH_FULL = ("SELECT source_id, mmsi, {n} AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,\n"
                "         vsi_slot, slot_timeout, sub_message, speed, heading, course,\n"
                "         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_{n}")
# Msg 3 (ITDMA) — comm state 열 구성이 SOTDMA 와 달라 time-out·sub message 는 비우지만
# 운동 필드(속도·선수·침로)는 1·2 와 같다. 비우면 RI_DIST_BAD 가 공칭 주기를 못 낸다.
_BRANCH_ITDMA = ("SELECT source_id, mmsi, {n} AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,\n"
                 "         vsi_slot, NULL, NULL, speed, heading, course,\n"
                 "         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_{n}")
_BRANCH_POS = ("SELECT source_id, mmsi, {n} AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,\n"
               "         vsi_slot, NULL, NULL, NULL, NULL, NULL,\n"
               "         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_{n}")
_BRANCH_MIN = ("SELECT source_id, mmsi, {n} AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,\n"
               "         vsi_slot, NULL, NULL, NULL, NULL, NULL,\n"
               "         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_{n}")

# (msg_type, 분기 모양). 열 구성은 2026-09-29 까지의 조회와 같다(Msg 16 만 추가).
_TABLES = [
    (1, _BRANCH_FULL), (2, _BRANCH_FULL), (3, _BRANCH_ITDMA),
    (4, _BRANCH_POS), (5, _BRANCH_MIN), (16, _BRANCH_MIN), (20, _BRANCH_MIN),
    (22, _BRANCH_MIN), (23, _BRANCH_MIN),
    (6, _BRANCH_MIN), (7, _BRANCH_MIN), (10, _BRANCH_MIN),
    (11, _BRANCH_POS), (12, _BRANCH_MIN), (13, _BRANCH_MIN),
]


def _existing(conn, names: list[str]) -> set[str]:
    q = "SELECT unnest(ARRAY[%s]) AS n" % ",".join(f"to_regclass('{t}')::text" for t in names)
    got = {r[0] for r in conn.execute(text(q)) if r[0] is not None}
    return got


def _has_column(conn, table: str, column: str) -> bool:
    q = text("SELECT 1 FROM information_schema.columns "
             "WHERE table_name = :t AND column_name = :c")
    return conn.execute(q, {"t": table, "c": column}).scalar() is not None


def _build_sql(conn) -> str:
    names = [f"ais_msg_{n}" for n, _ in _TABLES]
    have = _existing(conn, names)
    branches = [tpl.format(n=n) for n, tpl in _TABLES if f"ais_msg_{n}" in have]
    if not branches:
        raise RuntimeError("ais_msg_* 테이블이 하나도 없다 — DB 를 확인할 것")
    # 실해역 ais_messages 에는 sentence_type 열이 없다(수집에 VDO 자체가 없음) —
    # 원문 접두로 유도한다. 값 의미는 같다: VDO = 기지국 자기 송신의 유선 사본.
    if _has_column(conn, "ais_messages", "sentence_type"):
        stype = "m.sentence_type"
    else:
        stype = ("CASE WHEN m.ais_raw LIKE '!AIVDO%' THEN 'VDO' "
                 "ELSE 'VDM' END AS sentence_type")
    return f"""
SELECT t.mmsi, t.msg_type,
       {_VSI_TIME} AS vsi_time,
       t.vsi_slot, t.slot_timeout, t.sub_message,
       t.speed, t.heading, t.course, t.vsi_rssi, t.vsi_snr, t.lon, t.lat,
       m.site_id, {stype},
       split_part(m.ais_raw, ',', 5) AS channel,
       date_trunc('minute', {_VSI_TIME}) AS frame
FROM (
  {"  UNION ALL ".join(b + chr(10) for b in branches)}
) t
JOIN ais_messages m ON m.id = t.source_id
ORDER BY t.mmsi, vsi_time
"""


def load() -> pd.DataFrame:
    """DB → 판정용 표 한 장. 접속 DB 는 환경변수(AIS_DB_NAME)가 정한다."""
    with get_engine().connect() as conn:
        df = pd.read_sql(text(_build_sql(conn)), conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    df["frame"] = pd.to_datetime(df["frame"])
    return df


# ── 부가 조회 (2026-09-30 사칭·무허가 룰) ───────────────────────────

_MSG5_SQL = f"""
SELECT t.mmsi, {_VSI_TIME} AS vsi_time,
       t.callsign, t.shipname, t.destination,
       t.to_bow, t.to_stern, t.to_port, t.to_starboard
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second,
             callsign, shipname, destination,
             to_bow, to_stern, to_port, to_starboard FROM ais_msg_5) t
JOIN ais_messages m ON m.id = t.source_id
"""


def load_msg5() -> pd.DataFrame | None:
    """정적 정보(Msg 5) — SPOOF_STATIC_DATA 판정용. 테이블이 없으면 None."""
    with get_engine().connect() as conn:
        if conn.execute(text("SELECT to_regclass('ais_msg_5')")).scalar() is None:
            return None
        df = pd.read_sql(text(_MSG5_SQL), conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    return df


_MSG20_SQL = f"""
SELECT t.mmsi, {_VSI_TIME} AS vsi_time,
       date_trunc('minute', {_VSI_TIME}) AS frame, t.vsi_slot,
       split_part(m.ais_raw, ',', 5) AS channel, m.site_id,
       t.offset1, t.number1, t.increment1, t.offset2, t.number2, t.increment2,
       t.offset3, t.number3, t.increment3, t.offset4, t.number4, t.increment4
FROM (SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot,
             offset1, number1, increment1, offset2, number2, increment2,
             offset3, number3, increment3, offset4, number4, increment4
        FROM ais_msg_20) t
JOIN ais_messages m ON m.id = t.source_id
"""


def load_msg20_blocks() -> pd.DataFrame | None:
    """Msg 20 예약 블록(재원 대조용 — timeout 은 국별 순환값이라 뺀다)."""
    with get_engine().connect() as conn:
        if conn.execute(text("SELECT to_regclass('ais_msg_20')")).scalar() is None:
            return None
        df = pd.read_sql(text(_MSG20_SQL), conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    df["frame"] = pd.to_datetime(df["frame"])
    return df


def load_sites() -> pd.DataFrame | None:
    """수신소 좌표(rx_sites) — RSSI 거리 모델의 기준점."""
    with get_engine().connect() as conn:
        if conn.execute(text("SELECT to_regclass('rx_sites')")).scalar() is None:
            return None
        df = pd.read_sql(text("SELECT id AS site_id, code, lat, lon FROM rx_sites"), conn)
    return df
