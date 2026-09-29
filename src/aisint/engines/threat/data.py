"""threat 엔진 전용 조회 — 전 메시지 타입을 한 장으로.

기존 `rulebase/data.py` 의 `_LOAD_SQL` 은 `ais_msg_1 UNION ALL ais_msg_3` 만 읽는다.
위협 1(비인가 제어)의 근거인 Msg 4/20/22/23 과 VDO 가 그 조회에 없어 **판정기에
도달조차 못 한다.** 그 SQL 은 골든 테스트 기준선이라 손대지 않고, 여기에 따로 짠다.

조회 대상
    1 · 2 · 3        선박 동적 (슬롯·comm state·좌표 — 2 는 할당 모드, comm state 는 1 과 같다)
    4 · 20 · 22 · 23 기지국 제어 (권한·사칭)
    6 · 7 · 10 · 11 · 12 · 13   질의와 응답 (질의 폭주)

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

_SQL = f"""
SELECT t.mmsi, t.msg_type,
       {_VSI_TIME} AS vsi_time,
       t.vsi_slot, t.slot_timeout, t.sub_message,
       t.speed, t.heading, t.course, t.vsi_rssi, t.vsi_snr, t.lon, t.lat,
       m.site_id, m.sentence_type,
       split_part(m.ais_raw, ',', 5) AS channel,
       date_trunc('minute', {_VSI_TIME}) AS frame
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, slot_timeout, sub_message, speed, heading, course,
         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_1
  UNION ALL SELECT source_id, mmsi, 3, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, speed, heading, course,
         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_3
  UNION ALL SELECT source_id, mmsi, 4, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_4
  UNION ALL SELECT source_id, mmsi, 20, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_20
  UNION ALL SELECT source_id, mmsi, 22, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_22
  UNION ALL SELECT source_id, mmsi, 23, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_23
  UNION ALL SELECT source_id, mmsi, 6, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_6
  UNION ALL SELECT source_id, mmsi, 7, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_7
  UNION ALL SELECT source_id, mmsi, 10, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_10
  UNION ALL SELECT source_id, mmsi, 11, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_11
  UNION ALL SELECT source_id, mmsi, 12, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_12
  UNION ALL SELECT source_id, mmsi, 13, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, NULL, NULL, NULL, NULL, NULL,
         vsi_rssi, vsi_snr, NULL, NULL FROM ais_msg_13
) t
JOIN ais_messages m ON m.id = t.source_id
ORDER BY t.mmsi, vsi_time
"""

# Msg 2(할당 모드 위치 보고) — Msg 1 과 필드·SOTDMA comm state 가 같고 ID 만 2 다.
# ais_msg_2 는 이 분기 이후에 적재된 DB 에만 있으므로(구 DB·실해역에는 없다),
# 테이블이 있을 때만 union 에 끼운다.
_MSG2_BRANCH = """  UNION ALL SELECT source_id, mmsi, 2, recv_time, vsi_hour, vsi_minute, vsi_second,
         vsi_slot, slot_timeout, sub_message, speed, heading, course,
         vsi_rssi, vsi_snr, lon, lat FROM ais_msg_2
"""


def load() -> pd.DataFrame:
    """DB → 판정용 표 한 장. 접속 DB 는 환경변수(AIS_DB_NAME)가 정한다."""
    with get_engine().connect() as conn:
        sql = _SQL
        if conn.execute(text("SELECT to_regclass('ais_msg_2')")).scalar() is not None:
            sql = sql.replace("lon, lat FROM ais_msg_1\n",
                              "lon, lat FROM ais_msg_1\n" + _MSG2_BRANCH, 1)
        df = pd.read_sql(text(sql), conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    df["frame"] = pd.to_datetime(df["frame"])
    return df
