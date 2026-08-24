"""ASM 판정 전용 조회 — `asm_messages` + `asm_msg_1·3·5·7` 을 한 장으로.

AIS 쪽 `threat/data.py` 와 완전히 갈라 둔다. **테이블도 시간축도 다르지 않지만
메시지 번호 체계가 겹치기 때문**이다 — ASM Msg 1 은 Scheduled Broadcast 고 AIS
Msg 1 은 위치보고다. 한 표에 섞으면 `msg_type == 1` 을 쓰는 규칙이 두 종류를
조용히 함께 집는다.

`vsi_time` 재조립은 rulebase·threat 와 같은 식이다. 같은 식을 쓰지 않으면 세
엔진의 시간축이 어긋나 프레임 단위 집계가 서로 안 맞는다.

## 슬롯 수를 payload 길이에서 낸다

관측자는 버스트가 몇 슬롯을 먹었는지 본다. 그 값이 문장 길이에 그대로 남는다 —
1슬롯 352비트 → 59글자, 2슬롯 864 → 144, 3슬롯 1376 → 230 (Table 27/29).
정답지의 `asm_num_slots` 를 쓰면 누설이므로 <b>문장에서 센다</b>.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from ..rulebase.db import get_engine

# threat/data.py 와 같은 식. COALESCE·vsi_hour<24 가드도 같은 이유다
# (수신기 시각 미동기 시 VSI 가 센티널 24:60:60 으로 온다).
_VSI_TIME = """
COALESCE(CASE WHEN t.vsi_hour < 24 THEN
    date(t.recv_time - interval '9 hours')
    + make_interval(hours=>t.vsi_hour, mins=>t.vsi_minute, secs=>t.vsi_second)
    + interval '9 hours' END, t.recv_time)
"""

# 문장 길이 → 슬롯 수. 표에 없는 길이는 1슬롯으로 본다(Msg 5·7 은 43글자).
_NUM_SLOTS = """
CASE length(split_part(m.asm_raw, ',', 6))
     WHEN 230 THEN 3 WHEN 144 THEN 2 ELSE 1 END
"""

_SQL = f"""
SELECT t.source_id, t.mmsi, t.msg_type, t.dest_mmsi,
       {_VSI_TIME} AS vsi_time,
       date_trunc('minute', {_VSI_TIME}) AS frame,
       t.vsi_slot, t.vsi_rssi, t.vsi_snr,
       t.block_id, t.tbc, t.si1, t.ns1, t.si2, t.ns2, t.si3, t.ns3,
       t.comm_state, t.data_count,
       m.site_id, split_part(m.asm_raw, ',', 5) AS channel,
       {_NUM_SLOTS} AS num_slots
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, NULL::INTEGER AS dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr,
         block_id, tbc, si1, ns1, si2, ns2, si3, ns3, comm_state, data_count
    FROM asm_msg_1
  UNION ALL
  SELECT source_id, mmsi, 3, dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr,
         block_id, tbc, si1, ns1, si2, ns2, si3, ns3, comm_state, data_count
    FROM asm_msg_3
  UNION ALL
  SELECT source_id, mmsi, 5, dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr,
         NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
    FROM asm_msg_5
  UNION ALL
  SELECT source_id, mmsi, 7, NULL,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr,
         NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
    FROM asm_msg_7
) t
JOIN asm_messages m ON m.id = t.source_id
ORDER BY t.mmsi, vsi_time
"""

# ASM_SLOT_INTRUSION_AIS 는 <b>다른 링크</b>를 봐야 한다. AIS 가 그 프레임의 그
# 슬롯을 쓰고 있었는지만 알면 되므로 (frame, slot) 두 열만 가져온다.
_AIS_SLOTS_SQL = f"""
SELECT DISTINCT date_trunc('minute', {_VSI_TIME}) AS frame, t.vsi_slot
FROM (
  SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_1
  UNION ALL SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_3
  UNION ALL SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_4
  UNION ALL SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_20
) t
WHERE t.vsi_slot IS NOT NULL
"""


def load() -> pd.DataFrame:
    """DB → ASM 판정용 표 한 장. 접속 DB 는 환경변수(AIS_DB_NAME)가 정한다."""
    with get_engine().connect() as conn:
        df = pd.read_sql(text(_SQL), conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    df["frame"] = pd.to_datetime(df["frame"])
    return df


def load_ais_slots() -> pd.DataFrame:
    """AIS 가 점유한 (frame, vsi_slot). 선택 규칙 위반 판정에만 쓴다."""
    with get_engine().connect() as conn:
        df = pd.read_sql(text(_AIS_SLOTS_SQL), conn)
    df["frame"] = pd.to_datetime(df["frame"])
    return df
