"""생성 데이터 슬롯 뷰어 — 데이터 계층 (streamlit 비의존, 순수 SQL/pandas).

**이 모듈은 판정을 하지 않는다.** DB 에 적재된 원문을 그대로 읽어 한 프레임(1분)의
슬롯 배치를 보여주기 위한 것이다. 목적이 "적재된 데이터가 정합한가"를 눈으로
확인하는 것이므로, 규칙엔진 전처리(`engines/rulebase/data.py`)를 일부러 쓰지 않는다.

왜 별도로 만들었나 — 기존 `apps/signal_view` 의 프레임 슬롯맵은 `get_bundle()` 로
전량을 프리컴퓨트한다. 그 경로는 생성 데이터에서 세 가지가 무너진다.

  ① 수신 장소 3곳이 시간축에서 섞여 있어 `assign_segments()` 가 구간을 3행 단위로
     쪼갠다(1,088,316행 → 360,080구간). 그러면 보고주기·슬롯체인·유실 판정이 전부
     무의미해지고 모든 프레임이 "구간 시작/종료"로 찍힌다.
  ② 첫 기동에 40분 이상 걸린다.
  ③ `src/aisint/data_cache/` 의 git 추적 parquet 8개를 지우고 다시 쓴다.

그래서 기존 화면을 고치는 대신, **판정 없이 DB 만 읽는** 이 계층을 새로 두었다.
`apps/signal_view`·`engines`·`core` 는 한 줄도 건드리지 않는다. `data_cache` 도
읽지·쓰지·지우지 않는다.

여기 있는 함수는 전부 streamlit 을 모른다. 그래서 서버를 띄우지 않고
`tests/datagen_view/smoke_check.py` 로 그대로 검증할 수 있다.

## 링크 둘을 함께 본다 (AIS · ASM)

한 프레임에 두 무선 링크가 있다.

  AIS  `ais_messages`(+`ais_msg_*`)  161.975/162.025 MHz  채널 A/B
  ASM  `asm_messages`(+`asm_msg_*`)  161.950/162.000 MHz  ASM1/ASM2 (원문도 A/B 로 적힌다)

**같은 슬롯 번호라도 링크가 다르면 다른 물리 자원이다.** 그래서 한 격자에 겹쳐
그리되 색·기호로 가르고, 중복 점유는 `(link, channel, vsi_slot)` 로 센다 —
`(channel, vsi_slot)` 로 세면 AIS 와 ASM 이 서로를 침범한 것처럼 보인다.

## VDO 를 슬롯 점유로 세지 않는 근거

`ais_messages.sentence_type` 은 'VDM'(무선으로 받은 것) 또는 'VDO'(해안국이 유선으로
올려 보낸 자기 송신 사본)다. 스키마 주석이 직접 그렇게 적고 있고(`scripts/datagen/
schema.py`), 적재기는 VDO 를 만들 때 VSI 짝을 아예 붙이지 않는다
(`load_ais_raw.py`: `records.append((ts, mt, combined, None, "VDO"))`).
`to_txt.py` 도 같은 이유를 적어 두었다 — *"VDO 는 유선 사본이라 짝이 되는 VSI 가
없다"*.

DB 실측이 이를 그대로 확인해 준다 — **VDO 121,380행 전부 `vsi_slot IS NULL`** 이다.
슬롯·RSSI·SNR 은 수신기가 전파를 받으며 재는 값인데 VDO 는 전파를 탄 적이 없으므로
잴 값 자체가 없다. 따라서

  · 슬롯맵에 VDO 를 그리지 않는다 (그릴 좌표가 없다)
  · 점유 슬롯 수에 VDO 를 더하지 않는다 (더하면 없는 점유를 만들어 내는 것이다)
  · 다만 **프레임 요약의 링크별 개수에는 VDO 를 별도 줄로 표시한다** — 해안국 사칭
    판정이 "VDM 은 있는데 VDO 가 없다"를 보는 것이라, 있는지 없는지는 봐야 한다.
"""
from __future__ import annotations

import functools
import gzip
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

# ── 안전장치 ────────────────────────────────────────────────
REAL_SEA_DB = "ais_analysis_db"
"""실해역 DB. 이 뷰어는 절대 여기에 붙지 않는다."""

DEFAULT_DB = "ais_datagen_s1"
"""생성 데이터 실행용 DB (fix_v5 + asm_v6). 환경변수가 없으면 이 값을 쓴다.

`engines/rulebase/db.py` 의 기본값이 실해역(`ais_analysis_db`)이라, 환경변수를
빠뜨리면 조용히 실측을 보게 된다. 이 뷰어는 기본값을 반대로 못 박고, 실해역
이름이 들어오면 아예 거부한다 — `scripts/datagen/dbconf.py` 와 같은 방침이다.
"""

# ── 슬롯맵 격자 ──────────────────────────────────────────────
SLOTS_PER_FRAME = 2250      # 1프레임(60초) = 2,250 슬롯
MAP_COLS = 25               # 25열 × 90행 = 2,250 — 세로로 길게 (칸이 커진다)
MAP_ROWS = SLOTS_PER_FRAME // MAP_COLS
SLOT_SEC = 60.0 / SLOTS_PER_FRAME   # 슬롯 1칸 = 26.6667 ms

LINKS = ("AIS", "ASM")

# ── 시각 표현식 ──────────────────────────────────────────────
# 날짜는 recv_time(KST)에서, 시·분·초는 VSI(수신기가 메시지마다 찍는 TOA)에서 온다.
# 저장소 전체가 쓰는 규약과 같다(engines/rulebase/data.py `_LOAD_SQL`).
# vsi_hour >= 24 는 시각 미동기 센티널(24:60:60)이라 recv_time 으로 폴백한다.
def _vsi_time(a: str) -> str:
    return f"""
    COALESCE(
        CASE WHEN {a}.vsi_hour < 24 THEN
            date({a}.recv_time - interval '9 hours')
            + make_interval(hours => {a}.vsi_hour, mins => {a}.vsi_minute,
                            secs => {a}.vsi_second)
            + interval '9 hours'
        END,
        {a}.recv_time)"""


def _frame(a: str) -> str:
    return f"""
    COALESCE(
        CASE WHEN {a}.vsi_hour < 24 THEN
            date({a}.recv_time - interval '9 hours')
            + make_interval(hours => {a}.vsi_hour, mins => {a}.vsi_minute)
            + interval '9 hours'
        END,
        date_trunc('minute', {a}.recv_time))"""


# 위경도는 v_vsi 에 없다. 위치를 싣는 타입만 모아 source_id 로 붙인다.
# (정보스키마 확인 결과 lon/lat 을 가진 것은 이 여덟 개다. Msg 2 는 테이블이 있는
#  DB 에서만 _pos_union() 이 뒤에 끼운다 — 구 DB 에는 ais_msg_2 가 없다)
_POS = """
    SELECT source_id, lon, lat FROM ais_msg_1
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_3
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_4
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_9
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_11
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_18
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_19
    UNION ALL SELECT source_id, lon, lat FROM ais_msg_21
"""

# ASM 은 msg 1·3·5·7 네 테이블에 흩어져 있고 컬럼 구성이 서로 다르다.
# 슬롯맵에 필요한 최소 공통 열만 뽑아 세운다.
_ASM_UNION = """
    SELECT source_id, mmsi, 1 AS msg_type, recv_time,
           vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
      FROM asm_msg_1
    UNION ALL SELECT source_id, mmsi, 3, recv_time,
           vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
      FROM asm_msg_3
    UNION ALL SELECT source_id, mmsi, 5, recv_time,
           vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
      FROM asm_msg_5
    UNION ALL SELECT source_id, mmsi, 7, recv_time,
           vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
      FROM asm_msg_7
"""

# ASM 버스트가 먹은 슬롯 수는 문장 길이에 남는다 (ITU-R M.2092 Table 27/29):
#   1슬롯 352비트 → 59글자 · 2슬롯 864 → 144 · 3슬롯 1376 → 230.
# 정답지의 asm_num_slots 를 쓰면 누설이므로 문장에서 센다 — engines/asm/data.py 와 같은 식.
_ASM_NUM_SLOTS = """
    CASE length(split_part(m.asm_raw, ',', 6))
         WHEN 230 THEN 3 WHEN 144 THEN 2 ELSE 1 END
"""

# 프레임을 계산식으로 걸면 인덱스를 못 타 130만 행을 풀스캔한다. recv_time 에는
# (site_id, recv_time) 인덱스가 있으므로 넉넉한 창을 먼저 씌워 후보를 줄인다.
# 안전 근거: 이 DB 에서 |vsi_time − recv_time| 최대값은 0.004초다(전수 확인).
_FRAME_PAD_MIN = 2

ROW_COLS = ["source_id", "link", "mmsi", "msg_type", "recv_time", "vsi_time",
            "frame", "vsi_slot", "channel", "vsi_rssi", "vsi_snr", "num_slots",
            "lon", "lat", "site_id", "sentence_type", "src_file",
            "ais_raw", "vsi_raw",
            # comm state — 화면이 Table 19 대로 풀어 준다 (attach_comm_state)
            "radio", "cs_sync", "cs_timeout", "cs_sub"]


# ── 접속 ────────────────────────────────────────────────────
def dsn() -> dict:
    """접속정보. 환경변수만 본다 — secrets.toml 은 이 PC 에 없다(macOS 경로).

    `AIS_DB_NAME` 을 주지 않으면 실해역이 아니라 생성 DB 를 기본으로 쓴다.
    """
    name = os.getenv("AIS_DB_NAME", DEFAULT_DB)
    if name == REAL_SEA_DB:
        raise SystemExit(
            f"이 뷰어는 실해역 DB({REAL_SEA_DB})에 붙지 않습니다.\n"
            f"  AIS_DB_NAME 을 생성 데이터 DB 로 지정하세요 (기본 {DEFAULT_DB}).")
    return {
        "host": os.getenv("AIS_DB_HOST", "localhost"),
        "port": os.getenv("AIS_DB_PORT", "5432"),
        "user": os.getenv("AIS_DB_USER", "sim_user"),
        "password": os.getenv("AIS_DB_PASSWORD", ""),
        "dbname": name,
    }


@functools.lru_cache(maxsize=1)
def get_engine():
    """읽기 전용으로만 쓰는 커넥션 풀. 이 모듈에 쓰기 SQL 은 하나도 없다."""
    c = dsn()
    url = (f"postgresql+psycopg2://{c['user']}:{c['password']}"
           f"@{c['host']}:{c['port']}/{c['dbname']}")
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)


def read_sql(sql: str, params: dict | None = None) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


# ── 조회 ────────────────────────────────────────────────────
# ── 수신소 '전체' ────────────────────────────────────────────
# 이 뷰어는 판정을 하지 않으므로 수신소를 합쳐도 안전하다. signal_view 가 수신소를
# SQL 에서 걸러야 했던 이유(구간 파편화)는 여기에 없다 — 여기는 프레임 단위로만 본다.
# 오히려 합쳐 봐야 하는 것이 있다: 해안국 Msg 4 는 3곳 × 6회 = 프레임당 18개인데
# 수신소 하나만 보면 6개만 보여 "데이터가 빠졌다"고 오해하게 된다.
_SITE_ALL = "TRUE"


def _site_clause(alias: str = "m") -> str:
    """site_id 필터. None(전체)이면 항상 참인 절을 준다."""
    return f"({alias}.site_id = CAST(:site AS INTEGER) OR CAST(:site AS INTEGER) IS NULL)"


# ── SOTDMA communication state (ITU-R M.1371-6 §A2-3.3.7.2.2, Table 19) ──
#
# 19비트 = sync state(2) + slot time-out(3) + sub message(14).
# **sub message 의 뜻이 slot time-out 값에 따라 달라진다** — 이 화면이 대신 읽어 준다.
#
#   3,5,7 → received stations  현재 수신 중인 타 국 수 (0~16383) — 검증 대상 아님
#   2,4,6 → slot number        이번 전송에 사용한 슬롯 번호 (0~2249) — 실제 슬롯과 대조
#   1     → UTC hour/minute    bit13~9 = hour(0~23), bit8~2 = minute(0~59) — 프레임 시각과 대조
#   0     → slot offset        다음 프레임 전송 슬롯까지의 오프셋. 0이면 슬롯 해제
#                              slot offset = NTS_new − NTS_current + 2250
#                              → 예고 슬롯 = (현재슬롯 + offset) mod 2250
#
# 근거: 생성기 `ais/comm/SotdmaCommState.java` 의 주석이 Table 19 를 그대로 옮겨 놓았다.
# 여기서는 그 규칙을 **읽는 쪽**으로 구현한다(엔진은 건드리지 않는다).

SOTDMA_MSG_TYPES = (1, 2, 4, 11)
"""SOTDMA comm state 를 싣는 종류. Msg 1·2(선박)와 Msg 4·11(기지국·응답)이 공유한다.

기지국은 접속 방식이 FATDMA 지만 comm state 형식은 SOTDMA 를 쓴다(Annex 7 Table 48 주석).
Msg 3 은 ITDMA 라 형식이 아예 다르고, Msg 18 은 Class B CS 다.
"""

ITDMA_MSG_TYPES = (3,)

# 타입별 테이블에 흩어져 있는 comm state 원본(radio)을 한 장으로 모은다.
# ais_msg_1 만 slot_timeout/sub_message 로 풀려 있고 나머지는 radio 원본뿐이라,
# 화면에서 같은 식으로 읽으려면 radio 를 직접 푸는 편이 일관된다.
# ⚠ 반드시 recv_time 범위를 함께 건다. 안 걸면 이 union 이 타입 테이블 전량(100만+)을
# 훑어 조회 하나가 1.6초씩 걸린다 — 실측으로 확인했다. 타입 테이블마다
# idx_ais_msg_N_recv_time 이 있으므로 범위를 주면 인덱스를 탄다.
# 바깥 쿼리가 이미 :lo / :hi 를 바인딩하고 있어 그대로 쓴다.
_RADIO_UNION = """
    SELECT source_id, radio FROM ais_msg_1  WHERE recv_time >= :lo AND recv_time < :hi
    UNION ALL
    SELECT source_id, radio FROM ais_msg_3  WHERE recv_time >= :lo AND recv_time < :hi
    UNION ALL
    SELECT source_id, radio FROM ais_msg_4  WHERE recv_time >= :lo AND recv_time < :hi
    UNION ALL
    SELECT source_id, radio FROM ais_msg_9  WHERE recv_time >= :lo AND recv_time < :hi
    UNION ALL
    SELECT source_id, radio FROM ais_msg_11 WHERE recv_time >= :lo AND recv_time < :hi
    UNION ALL
    SELECT source_id, radio FROM ais_msg_18 WHERE recv_time >= :lo AND recv_time < :hi
"""


# ── Msg 2(할당 모드 위치 보고) — Msg 1 과 필드·SOTDMA comm state 가 같다 ──────
# ais_msg_2 는 2026-09-29 분기 이후에 적재한 DB 에만 있다. 구 DB(재적재 전)에서도
# 뷰어가 열리도록, 테이블이 있을 때만 union 에 끼운다. 판정이 아니라 표시 경로라
# 없으면 그 열이 비는 것뿐 — 행 자체는 v_vsi 로 이미 보인다.
@functools.lru_cache(maxsize=1)
def _has_msg2() -> bool:
    return bool(read_sql("SELECT to_regclass('ais_msg_2') IS NOT NULL AS b")["b"].iloc[0])


def _pos_union() -> str:
    return _POS + ("    UNION ALL SELECT source_id, lon, lat FROM ais_msg_2\n"
                   if _has_msg2() else "")


def _radio_union() -> str:
    return _RADIO_UNION + (
        "    UNION ALL\n"
        "    SELECT source_id, radio FROM ais_msg_2  WHERE recv_time >= :lo AND recv_time < :hi\n"
        if _has_msg2() else "")

CS_NONE = "해당 없음"
CS_RECEIVED = "수신국 수"
CS_SLOTNUM = "이번 전송 슬롯 번호"
CS_UTC = "UTC 시·분"
CS_OFFSET = "다음 슬롯 오프셋"
CS_RELEASE = "슬롯 해제"


def decode_sotdma(radio) -> dict:
    """radio(19bit) → sync_state · slot_timeout · sub_message.

    `scripts/datagen/parse_by_type.parse_comm_state()` 와 같은 비트 자리다.
    """
    if radio is None or (isinstance(radio, float) and np.isnan(radio)):
        return {"sync_state": None, "slot_timeout": None, "sub_message": None}
    r = int(radio)
    return {"sync_state": (r >> 17) & 0x3,
            "slot_timeout": (r >> 14) & 0x7,
            "sub_message": r & 0x3FFF}


def decode_itdma(radio) -> dict:
    """Msg 3 의 ITDMA comm state. 형식이 달라 따로 푼다."""
    if radio is None or (isinstance(radio, float) and np.isnan(radio)):
        return {"sync_state": None, "slot_increment": None, "num_slots": None,
                "keep_flag": None}
    r = int(radio)
    return {"sync_state": (r >> 17) & 0x3,
            "slot_increment": (r >> 5) & 0x1FFF,
            "num_slots": (r >> 2) & 0x7,
            "keep_flag": bool(r & 0x1)}


def utc_from_sub(sub: int) -> tuple[int, int]:
    """time-out 1 의 sub message → (시, 분). bit13~9 = hour, bit8~2 = minute."""
    s = int(sub)
    return (s >> 9) & 0x1F, (s >> 2) & 0x7F


def next_slot_from_offset(cur_slot: int, offset: int) -> int:
    """time-out 0 의 예고 슬롯 = (현재 슬롯 + offset) mod 2250."""
    return (int(cur_slot) + int(offset)) % SLOTS_PER_FRAME


def interpret_comm_state(link: str, msg_type, slot_timeout, sub_message,
                         cur_slot, frame=None) -> dict:
    """한 메시지의 comm state 를 사람이 읽는 말로 푼다.

    반환 keys: kind(위 CS_* 중 하나) · text(한 줄 설명) · predicted(예고 슬롯 또는 None)
               · verifiable(대조할 수 있는가) · expect(대조 기준값) · detail(부연)
    """
    out = {"kind": CS_NONE, "text": "", "predicted": None, "verifiable": False,
           "expect": None, "detail": ""}
    if link == "ASM":
        out["text"] = "ASM 은 MITDMA comm state 다 — 이 해석 대상이 아니다."
        return out
    mt = None if msg_type is None else int(msg_type)
    if mt in ITDMA_MSG_TYPES:
        out["text"] = ("Msg 3 은 ITDMA 라 SOTDMA Table 19 가 적용되지 않는다 "
                       "(slot_increment · num_slots · keep_flag 를 본다).")
        return out
    if mt not in SOTDMA_MSG_TYPES:
        out["text"] = f"Msg {mt} 은 SOTDMA comm state 를 싣지 않는다."
        return out
    if slot_timeout is None or sub_message is None:
        out["text"] = "comm state 원본(radio)이 없다."
        return out

    to, sub = int(slot_timeout), int(sub_message)
    if to in (3, 5, 7):
        out.update(kind=CS_RECEIVED, verifiable=False,
                   text=f"현재 수신 중인 타 국 수 = **{sub:,}** (0~16,383)",
                   detail="Table 19 — time-out 3·5·7 은 수신국 수다. "
                          "관측만으로 맞는지 알 수 없어 검증 대상이 아니다.")
    elif to in (2, 4, 6):
        out.update(kind=CS_SLOTNUM, verifiable=True, expect=sub,
                   text=f"이번 전송에 사용한 슬롯 번호 = **{sub}**",
                   detail="실제로 실린 슬롯과 같아야 한다 — 다르면 SLOT_NUM_MISMATCH.")
    elif to == 1:
        h, m = utc_from_sub(sub)
        out.update(kind=CS_UTC, verifiable=True, expect=(h, m),
                   text=f"UTC 시·분 = **{h:02d}:{m:02d}** "
                        f"(bit13~9 시, bit8~2 분)",
                   detail="프레임 시각(UTC)과 같아야 한다 — 다르면 SLOT_SYNC_OFFSET.")
    else:                                        # to == 0
        if sub == 0:
            out.update(kind=CS_RELEASE, verifiable=False,
                       text="**슬롯 해제** — 이번 전송을 끝으로 이 슬롯을 놓는다 "
                            "(offset 0).",
                       detail="다음 프레임에 같은 슬롯으로 오지 않는 것이 정상이다.")
        else:
            nxt = next_slot_from_offset(cur_slot, sub)
            out.update(kind=CS_OFFSET, verifiable=True, predicted=nxt, expect=nxt,
                       text=f"다음 슬롯 오프셋 = **{sub}** → 예고 슬롯 "
                            f"**{nxt}**  (({int(cur_slot)} + {sub}) mod "
                            f"{SLOTS_PER_FRAME})",
                       detail="slot offset = NTS_new − NTS_current + 2250. "
                              "다음 프레임에서 실제로 그 슬롯을 썼는지 대조한다.")
    return out


def list_sites() -> pd.DataFrame:
    """수집 장소 목록 + 적재 건수. columns=[site_id, code, name, lat, lon, n_ais, n_asm]"""
    return read_sql("""
        SELECT s.id AS site_id, s.code, s.name, s.lat, s.lon,
               (SELECT count(*) FROM ais_messages a WHERE a.site_id = s.id) AS n_ais,
               (SELECT count(*) FROM asm_messages b WHERE b.site_id = s.id) AS n_asm
        FROM rx_sites s ORDER BY s.id
    """)


# src_file 은 '<장소>/<RUN_ID>_<날짜>_<시>.txt' 꼴이다. 디렉터리와 꼬리를 떼면
# RUN_ID 만 남는다. 날짜를 리터럴로 박지 않는 이유는 벌마다 연도가 다를 수 있어서다.
_RUN_ID_SQL = r"""
    regexp_replace(regexp_replace(src_file, '^.*[\\/]', ''),
                   '_[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}\.txt$', '')
"""


def list_runs(site_id: int | None = None) -> pd.DataFrame:
    """적재된 '벌'(RUN_ID) 목록. `site_id` 를 주면 그 장소만, 없으면 전체.

    AIS 와 ASM 원문 층이 따로라 둘을 합집합으로 본다 — ASM 만 든 벌을 놓치지
    않기 위해서다(`load_ais_raw.py` 가 같은 이유로 두 층을 합쳐 본다).
    columns=[run_id, n_msgs, n_ais, n_asm, lo, hi, n_sites]
    """
    return read_sql(f"""
        WITH u AS (
            SELECT src_file, recv_time, site_id, 'AIS' AS link FROM ais_messages
            UNION ALL
            SELECT src_file, recv_time, site_id, 'ASM' FROM asm_messages
        )
        SELECT {_RUN_ID_SQL} AS run_id,
               count(*) AS n_msgs,
               count(*) FILTER (WHERE link = 'AIS') AS n_ais,
               count(*) FILTER (WHERE link = 'ASM') AS n_asm,
               min(recv_time) AS lo, max(recv_time) AS hi,
               count(DISTINCT site_id) AS n_sites
        FROM u
        WHERE (CAST(:site AS INTEGER) IS NULL OR site_id = CAST(:site AS INTEGER))
        GROUP BY 1 ORDER BY 5
    """, {"site": site_id})


def time_bounds(site_id: int | None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """수신 시각 범위 (AIS·ASM 합집합). `site_id=None` 이면 전체 수신소."""
    w = "(site_id = CAST(:site AS INTEGER) OR CAST(:site AS INTEGER) IS NULL)"
    df = read_sql(f"""
        SELECT min(t) AS lo, max(t) AS hi FROM (
            SELECT recv_time AS t FROM ais_messages WHERE {w}
            UNION ALL
            SELECT recv_time FROM asm_messages WHERE {w}) u
    """, {"site": site_id})
    return df.iloc[0]["lo"], df.iloc[0]["hi"]


def list_frames(site_id: int | None, start, end, links=LINKS) -> pd.DataFrame:
    """이 장소·이 구간의 프레임 목록. columns=[frame, n_msgs, n_slots, n_vessels]

    **장소는 SQL 의 WHERE 절에서 고른다** — 계산이 끝난 뒤에 거르는 것이 아니다.
    (기존 signal_view 는 전량 계산 후 필터라 장소를 골라도 계산이 섞인다.)
    링크 토글도 여기서 걸린다 — 안 볼 링크는 조회하지도 않는다.
    """
    parts = []
    if "AIS" in links:
        parts.append(f"""
            SELECT {_frame('v')} AS frame, v.mmsi, v.channel, v.vsi_slot
            FROM v_vsi v JOIN ais_messages m ON m.id = v.source_id
            WHERE {_site_clause('m')} AND v.recv_time >= :start AND v.recv_time < :end
              AND v.vsi_slot IS NOT NULL""")
    if "ASM" in links:
        parts.append(f"""
            SELECT {_frame('t')} AS frame, t.mmsi,
                   split_part(m.asm_raw, ',', 5) AS channel, t.vsi_slot
            FROM ({_ASM_UNION}) t JOIN asm_messages m ON m.id = t.source_id
            WHERE {_site_clause('m')} AND t.recv_time >= :start AND t.recv_time < :end
              AND t.vsi_slot IS NOT NULL""")
    if not parts:
        return pd.DataFrame(columns=["frame", "n_msgs", "n_slots", "n_vessels"])
    return read_sql(f"""
        WITH u AS ({' UNION ALL '.join(parts)})
        SELECT frame, count(*) AS n_msgs,
               count(DISTINCT (channel, vsi_slot)) AS n_slots,
               count(DISTINCT mmsi) AS n_vessels
        FROM u GROUP BY 1 ORDER BY 1
    """, {"site": site_id, "start": start, "end": end})


def frame_rows(site_id: int | None, frame, links=LINKS) -> pd.DataFrame:
    """한 프레임(1분)의 원문 행 전부. 판정 컬럼은 하나도 붙이지 않는다.

    VDO 는 들어오지 않는다 — `vsi_slot IS NULL` 이라 그릴 좌표가 없다(모듈 docstring).
    링크별 개수는 `frame_link_counts()` 가 VDO 까지 세어 따로 알려준다.
    columns = ROW_COLS
    """
    frame = pd.Timestamp(frame)
    p = {"site": site_id, "frame": frame.to_pydatetime(),
         "lo": (frame - pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime(),
         "hi": (frame + pd.Timedelta(minutes=_FRAME_PAD_MIN + 1)).to_pydatetime()}
    out = []

    if "AIS" in links:
        out.append(read_sql(f"""
            SELECT v.source_id, 'AIS' AS link, v.mmsi, v.msg_type, v.recv_time,
                   {_vsi_time('v')} AS vsi_time, {_frame('v')} AS frame,
                   v.vsi_slot, v.channel, v.vsi_rssi, v.vsi_snr,
                   array_length(string_to_array(m.ais_raw, '|'), 1) AS num_slots,
                   p.lon, p.lat, m.site_id, m.sentence_type, m.src_file,
                   m.ais_raw, m.vsi_raw, rd.radio
            FROM v_vsi v
            JOIN ais_messages m ON m.id = v.source_id
            LEFT JOIN ({_pos_union()}) p ON p.source_id = v.source_id
            LEFT JOIN ({_radio_union()}) rd ON rd.source_id = v.source_id
            WHERE {_site_clause('m')} AND v.recv_time >= :lo AND v.recv_time < :hi
              AND v.vsi_slot IS NOT NULL AND {_frame('v')} = :frame
        """, p))

    if "ASM" in links:
        out.append(read_sql(f"""
            SELECT t.source_id, 'ASM' AS link, t.mmsi, t.msg_type, t.recv_time,
                   {_vsi_time('t')} AS vsi_time, {_frame('t')} AS frame,
                   t.vsi_slot, split_part(m.asm_raw, ',', 5) AS channel,
                   t.vsi_rssi, t.vsi_snr, {_ASM_NUM_SLOTS} AS num_slots,
                   NULL::double precision AS lon, NULL::double precision AS lat,
                   m.site_id, m.sentence_type, m.src_file,
                   m.asm_raw AS ais_raw, m.vsi_raw, NULL::INTEGER AS radio
            FROM ({_ASM_UNION}) t
            JOIN asm_messages m ON m.id = t.source_id
            WHERE {_site_clause('m')} AND t.recv_time >= :lo AND t.recv_time < :hi
              AND t.vsi_slot IS NOT NULL AND {_frame('t')} = :frame
        """, p))

    if not out:
        return pd.DataFrame(columns=ROW_COLS)
    rows = pd.concat(out, ignore_index=True)
    if rows.empty:
        return pd.DataFrame(columns=ROW_COLS)
    rows = attach_comm_state(rows)
    return rows[ROW_COLS].sort_values(["link", "channel", "vsi_slot", "recv_time"]) \
                         .reset_index(drop=True)



def attach_comm_state(rows: pd.DataFrame) -> pd.DataFrame:
    """`radio` 를 Table 19 대로 풀어 cs_sync · cs_timeout · cs_sub 를 붙인다.

    ais_msg_1 만 DB 에 slot_timeout/sub_message 가 풀려 있고 나머지 종류는 radio
    원본뿐이라, 화면에서 같은 식으로 읽으려면 여기서 한 번에 푸는 편이 일관된다.
    Msg 3(ITDMA)·ASM(MITDMA)은 형식이 달라 비운다.
    """
    if rows.empty:
        for c in ("cs_sync", "cs_timeout", "cs_sub"):
            if c not in rows.columns:
                rows[c] = pd.Series(dtype="Int64")
        return rows
    rows = rows.copy()
    is_sotdma = (rows["link"].eq("AIS")
                 & rows["msg_type"].isin(SOTDMA_MSG_TYPES)
                 & rows["radio"].notna())
    r = pd.to_numeric(rows["radio"], errors="coerce")
    rows["cs_sync"] = np.where(is_sotdma, (r // (1 << 17)) % 4, np.nan)
    rows["cs_timeout"] = np.where(is_sotdma, (r // (1 << 14)) % 8, np.nan)
    rows["cs_sub"] = np.where(is_sotdma, r % (1 << 14), np.nan)
    for c in ("cs_sync", "cs_timeout", "cs_sub"):
        rows[c] = pd.to_numeric(rows[c], errors="coerce").astype("Int64")
    return rows


def frame_link_counts(site_id: int | None, frame) -> pd.DataFrame:
    """이 프레임의 링크·문장종류별 개수 — **슬롯이 없는 VDO 도 센다.**

    columns=[link, sentence_type, n, n_with_slot]
    VDO 는 `n_with_slot = 0` 으로 나온다. 있는지 없는지는 봐야 하지만 슬롯 점유로
    세면 안 되기 때문에 두 값을 나란히 낸다.
    """
    frame = pd.Timestamp(frame)
    p = {"site": site_id, "frame": frame.to_pydatetime(),
         "lo": (frame - pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime(),
         "hi": (frame + pd.Timedelta(minutes=_FRAME_PAD_MIN + 1)).to_pydatetime()}
    return read_sql(f"""
        SELECT 'AIS' AS link, m.sentence_type, count(*) AS n,
               count(v.vsi_slot) AS n_with_slot
        FROM v_vsi v JOIN ais_messages m ON m.id = v.source_id
        WHERE {_site_clause('m')} AND v.recv_time >= :lo AND v.recv_time < :hi
          AND {_frame('v')} = :frame
        GROUP BY 1, 2
        UNION ALL
        SELECT 'ASM', m.sentence_type, count(*), count(t.vsi_slot)
        FROM ({_ASM_UNION}) t JOIN asm_messages m ON m.id = t.source_id
        WHERE {_site_clause('m')} AND t.recv_time >= :lo AND t.recv_time < :hi
          AND {_frame('t')} = :frame
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, p)


# ── 프레임 계산 (DB 없이 돌아간다 — 순수 pandas) ──────────────
def duplicate_slots(rows: pd.DataFrame) -> pd.DataFrame:
    """같은 (링크, 채널, 슬롯)에 둘 이상이 들어간 칸. **정합성 확인의 핵심 지표다.**

    한 슬롯은 원래 한 국(局)만 쓴다. 둘 이상이면 셋 중 하나다 —
    실제 슬롯 충돌(생성기가 주입한 침범), 적재 중복, 또는 파싱 오류.
    어느 쪽이든 눈으로 확인해야 할 대상이므로 목록으로 내놓는다.

    **링크를 키에 넣는 이유** — AIS 채널 A(161.975MHz)와 ASM1(161.950MHz)은 다른
    주파수다. 링크를 빼고 세면 서로 다른 링크의 같은 슬롯 번호가 충돌로 잡힌다.

    columns=[link, channel, vsi_slot, n, mmsis, msg_types]
    """
    cols = ["link", "channel", "vsi_slot", "n", "mmsis", "msg_types"]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    g = rows.groupby(["link", "channel", "vsi_slot"], sort=True)
    out = pd.DataFrame({
        "n": g.size(),
        "mmsis": g["mmsi"].apply(lambda s: ", ".join(str(x) for x in s)),
        "msg_types": g["msg_type"].apply(lambda s: ", ".join(str(x) for x in s)),
    }).reset_index()
    return out[out["n"] > 1].sort_values(
        ["n", "link", "channel", "vsi_slot"], ascending=[False, True, True, True])[cols]


# ITU-R M.1371 Class A 의 가장 빠른 보고 주기는 2초다 → 한 채널에서 1분에 30버스트가
# 물리적 상한이다. 이건 판정이 아니라 규격이 정한 산술적 한계선이고, 넘으면 규격을
# 따르는 장비로는 설명이 안 된다. 화면에는 '참고선'으로만 표시한다.
CLASS_A_MAX_BURSTS_PER_MIN = 30


def mmsi_slot_load(rows: pd.DataFrame, top: int = 15) -> pd.DataFrame:
    """한 프레임에서 (링크·채널·MMSI)별로 몇 칸을 먹었나 — 많이 먹은 순.

    정답지 없이도 눈에 잡히는 모순이다. 정상 선박은 1분에 한 채널에서 1~3칸이고,
    난사하는 배는 수십 칸을 먹는다. 분포 자체가 둘을 갈라 준다.

    columns=[link, channel, mmsi, n_slots, over_limit, slots]
    """
    cols = ["link", "channel", "mmsi", "n_slots", "over_limit", "slots"]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    g = rows.groupby(["link", "channel", "mmsi"], sort=False)
    out = pd.DataFrame({
        "n_slots": g["vsi_slot"].nunique(),
        "slots": g["vsi_slot"].apply(
            lambda s: ", ".join(str(x) for x in sorted(set(s))[:12])
            + (" …" if s.nunique() > 12 else "")),
    }).reset_index()
    out["over_limit"] = out["n_slots"] > CLASS_A_MAX_BURSTS_PER_MIN
    return out.sort_values("n_slots", ascending=False).head(top)[cols]


# 슬롯 k 는 그 분(分)의 k × 26.6667ms 지점에서 시작한다. 수신기가 찍은 VSI 초와
# 이 값이 어긋나면 슬롯 번호나 시각 중 하나가 틀린 것이다 — 순수 산술 검사라
# 규칙엔진이 필요 없다. VSI 초는 원문에서 0.01초 단위로 오므로 기본 허용오차를
# 여유 있게 20ms 로 둔다.
SLOT_TIME_TOL_SEC = 0.02


def slot_time_mismatch(rows: pd.DataFrame,
                       tol: float = SLOT_TIME_TOL_SEC) -> pd.DataFrame:
    """슬롯 번호와 VSI 시각이 어긋난 행. columns=[…, slot_sec, obs_sec, resid_sec]

    resid = (관측 초) − (슬롯 × 26.6667ms). 프레임 경계에서 한 바퀴 돈 경우
    (|resid| > 55초)는 ±60 을 더해 되돌린 값으로 본다.
    """
    cols = ["link", "channel", "mmsi", "msg_type", "vsi_slot",
            "slot_sec", "obs_sec", "resid_sec"]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    t = pd.to_datetime(rows["vsi_time"])
    obs = t.dt.second + t.dt.microsecond / 1e6
    slot_sec = rows["vsi_slot"].astype(float) * SLOT_SEC
    resid = obs - slot_sec
    resid = np.where(resid > 55, resid - 60, np.where(resid < -55, resid + 60, resid))
    out = rows.assign(slot_sec=slot_sec.round(4), obs_sec=obs.round(4),
                      resid_sec=np.round(resid, 4))
    return out.loc[out["resid_sec"].abs() > tol, cols] \
              .sort_values("resid_sec", key=lambda s: s.abs(), ascending=False)


def frame_summary(rows: pd.DataFrame) -> dict:
    """프레임 요약. 화면 상단 지표와 스모크 테스트가 같은 값을 본다."""
    base = {"n_msgs": 0, "n_slots": 0, "n_empty": SLOTS_PER_FRAME * 2,
            "n_A": 0, "n_B": 0, "n_vessels": 0, "n_dup_cells": 0, "n_dup_msgs": 0,
            "occupancy_pct": 0.0, "msg_types": {}, "by_link": {},
            "n_heavy": 0, "max_slots_one_mmsi": 0, "n_slot_time_bad": 0,
            "n_no_vsi": 0}
    if rows.empty:
        return base
    dup = duplicate_slots(rows)
    load = mmsi_slot_load(rows, top=10_000)
    bad = slot_time_mismatch(rows)
    n_cells = rows.groupby(["link", "channel", "vsi_slot"]).ngroups
    return {
        "n_msgs": int(len(rows)),
        "n_slots": int(n_cells),
        "n_empty": int(SLOTS_PER_FRAME * 2 - n_cells),
        "n_A": int((rows["channel"] == "A").sum()),
        "n_B": int((rows["channel"] == "B").sum()),
        "n_vessels": int(rows["mmsi"].nunique()),
        "n_dup_cells": int(len(dup)),
        "n_dup_msgs": int(dup["n"].sum()) if len(dup) else 0,
        "occupancy_pct": round(n_cells / (SLOTS_PER_FRAME * 2) * 100, 2),
        "msg_types": rows.groupby(["link", "msg_type"]).size().to_dict(),
        "by_link": rows["link"].value_counts().to_dict(),
        "n_heavy": int(load["over_limit"].sum()),
        "max_slots_one_mmsi": int(load["n_slots"].max()) if len(load) else 0,
        "n_slot_time_bad": int(len(bad)),
        "n_no_vsi": int(rows["vsi_raw"].isna().sum()),
    }


def grid_xy(slot):
    """슬롯 번호 → 격자 좌표 (열, 행). 슬롯 = 행 라벨 + 열 번호."""
    return slot % MAP_COLS, slot // MAP_COLS


def slot_of(col: int, row: int) -> int:
    """격자 좌표 → 슬롯 번호 (grid_xy 의 역함수)."""
    return int(row) * MAP_COLS + int(col)


# ── 정답지 오버레이 ──────────────────────────────────────────
#
# 정답지는 **설계상 DB 에 없다.** 룰베이스나 ML 이 실수로 정답을 feature 로 읽으면
# 그 순간 모든 측정이 무의미해지기 때문이다(docs/datagen/DESIGN.md §0-2).
# `scripts/datagen/to_txt.py` 가 manifest 에서 채점용 열만 뽑아
# `output/datagen/truth/<RUN_ID>.parquet` 으로 격리해 둔다.
#
# 이 PC 에는 그 디렉터리도 생성기 out/ 도 없다. 그래서 여기서는 **파일이 생기면
# 바로 붙는 자리**만 만들어 둔다. 파일을 만들지도, 생성기를 돌리지도 않는다.

TRUTH_COLS = ["run_id", "mmsi", "msg_type", "vsi_time", "frame", "vsi_slot",
              "channel", "sentence_type", "link", "station_role", "vessel_profile",
              "split", "anomaly_types", "vessel_labels",
              "asm_num_slots", "asm_announced_slot", "asm_chain_id",
              "asm_block_index", "asm_comm_state", "peer_mmsi"]
"""`to_txt.py` 의 `TRUTH_COLS` 와 같은 목록. 파일 없이 스키마를 맞추기 위해 옮겨 적었다."""

JOIN_KEYS = ["mmsi", "frame", "vsi_slot", "channel", "sentence_type"]
"""조인 키 다섯.

기존 채점기(`score_threat.py`·`build_ml_table.py`)는 넷(`mmsi·frame·vsi_slot·channel`)
을 쓰고 `sentence_type == 'VDM'` 을 따로 걸러 냈다. 여기서는 AIS(VDM)와 ASM(ADM)을
한 화면에 그리므로 `sentence_type` 을 키에 넣어야 둘이 섞이지 않는다.
"""

TRUTH_UTC_TO_KST_HOURS = 9
"""정답지 시각을 DB 축으로 옮기는 기본 보정.

**근거** — `to_txt.py` 는 TXT 를 쓸 때는 `kst = utc + 9h` 로 옮기지만, 정답지
parquet 에는 manifest 의 `vsi_time`·`frame` 을 **UTC 그대로** 저장한다
(`t["frame"] = pd.to_datetime(t["frame"].str.replace("Z",""))` — 더하는 곳이 없다).
그래서 DB(KST)와 9시간 어긋난다. 기존 코드도 같은 보정을 한다 —
`build_ml_table.attach_truth()` 의 `+ pd.Timedelta(hours=9)  # UTC → KST`,
`score_threat.py` 의 `judged["frame"] -= 9h`.

**매칭률이 0에 가까우면 이 값을 의심하라.** 화면에서 바꿀 수 있게 열어 두었다.
"""


def _norm_keys(d: pd.DataFrame) -> pd.DataFrame:
    """조인 키의 dtype 을 못 박는다.

    parquet 에서 온 문자열은 `ArrowStringArray` 라 같은 값이어도 merge 가 조용히
    일부만 붙는다 — `build_ml_table._norm_key()` 가 같은 이유로 캐스팅한다.
    """
    d = d.copy()
    if "mmsi" in d:
        d["mmsi"] = pd.to_numeric(d["mmsi"], errors="coerce").astype("Int64")
    if "vsi_slot" in d:
        d["vsi_slot"] = pd.to_numeric(d["vsi_slot"], errors="coerce").astype("Int64")
    for c in ("channel", "sentence_type"):
        if c in d:
            d[c] = d[c].astype(str).str.strip()
    if "frame" in d:
        d["frame"] = pd.to_datetime(d["frame"])
    return d


def truth_path_from_env() -> str | None:
    """`AISINT_TRUTH` 환경변수. 파일 하나 또는 디렉터리를 가리킬 수 있다."""
    p = os.getenv("AISINT_TRUTH", "").strip()
    return p or None


def default_truth_dir() -> Path:
    """`to_txt.py` 가 쓰는 자리. 지금 이 PC 에는 없다(있으면 자동으로 잡는다)."""
    return Path(__file__).resolve().parents[4] / "output" / "datagen" / "truth"


# 생성기 `out/` 에는 정답지가 아닌 jsonl 도 산다 — `<RUN>.roster.jsonl` 이 그것이다.
# 로스터는 선박 명부라 조인 키(vsi_slot·channel)가 아예 없다. `*.jsonl` 을 통으로
# 훑으면 그것까지 정답지로 잡혀 "정답지 있는 벌"이 가짜로 늘어난다(실제로 이 PC 에서
# `ds_003.roster` 라는 유령 벌이 만들어졌다). 그래서 jsonl 은 **manifest 만** 받는다.
TRUTH_GLOBS = ("*.parquet", "*.manifest.jsonl", "*.manifest.jsonl.gz")
TRUTH_SKIP = (".roster.", ".seed")


def _truth_files_in(d: Path) -> list[Path]:
    """디렉터리에서 정답지로 인정할 파일만 고른다."""
    out: list[Path] = []
    for pat in TRUTH_GLOBS:
        out += [p for p in sorted(d.glob(pat))
                if not any(k in p.name for k in TRUTH_SKIP)]
    seen, uniq = set(), []
    for p in out:
        if str(p) not in seen:
            seen.add(str(p))
            uniq.append(p)
    return uniq


def find_truth(path: str | None = None) -> list[Path]:
    """정답지 파일을 찾는다. 없으면 빈 목록 — 화면은 그대로 돌아간다.

    받아들이는 것: `.parquet` · `.manifest.jsonl` · `.manifest.jsonl.gz`,
    또는 그것들이 든 디렉터리. `.roster.jsonl` 은 정답지가 아니라 제외한다.
    """
    cand = Path(path) if path else default_truth_dir()
    if not cand.exists():
        return []
    if cand.is_file():
        return [cand]
    return _truth_files_in(cand)


def load_truth(paths, shift_hours: float = TRUTH_UTC_TO_KST_HOURS) -> pd.DataFrame:
    """정답지 parquet 또는 manifest jsonl(.gz) → 조인 가능한 표.

    manifest 를 직접 읽을 때는 `received == True` 인 행만 남긴다 — 유실분은 DB 에
    적재되지 않으므로(`to_txt.py`) 남겨 두면 매칭률이 가짜로 떨어진다.
    """
    if isinstance(paths, (str, Path)):
        paths = [paths]
    frames = []
    for p in paths:
        p = Path(p)
        if p.suffix == ".parquet":
            frames.append(pd.read_parquet(p))
        else:
            frames.append(_read_manifest(p))
    if not frames:
        return pd.DataFrame(columns=TRUTH_COLS)
    t = pd.concat(frames, ignore_index=True)
    for c in TRUTH_COLS:
        if c not in t.columns:
            t[c] = pd.NA
    t = _norm_keys(t)
    t["frame"] = t["frame"] + pd.Timedelta(hours=shift_hours)
    if "vsi_time" in t:
        t["vsi_time"] = pd.to_datetime(t["vsi_time"]) + pd.Timedelta(hours=shift_hours)
    for c in ("anomaly_types", "vessel_labels"):
        t[c] = t[c].fillna("").astype(str)
    return t


def _read_manifest(p: Path) -> pd.DataFrame:
    opener = gzip.open if p.suffix == ".gz" else open
    rows = []
    with opener(p, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if not r.get("received"):
                continue
            d = {k: r.get(k) for k in TRUTH_COLS}
            for c in ("anomaly_types", "vessel_labels"):
                v = d.get(c)
                d[c] = "|".join(v) if isinstance(v, list) else (v or "")
            rows.append(d)
    t = pd.DataFrame(rows, columns=TRUTH_COLS)
    for c in ("vsi_time", "frame"):
        t[c] = pd.to_datetime(t[c].astype(str).str.replace("Z", "", regex=False),
                              errors="coerce")
    return t


TRUTH_INJECTED = "주입 위반"
TRUTH_CLEAN = "정상"
TRUTH_MISSING = "정답지에 없음"


def attach_truth(rows: pd.DataFrame, truth: pd.DataFrame,
                 frame=None) -> tuple[pd.DataFrame, dict]:
    """행에 정답지를 붙이고 세 갈래로 나눈다.

    반환 (rows+[truth_state, anomaly_types, vessel_labels, truth_matched], stats)

      주입 위반    정답지에 있고 anomaly_types 가 비어 있지 않다
      정상         정답지에 있고 anomaly_types 가 비어 있다
      정답지에 없음 조인이 안 붙었다 — 키가 어긋났거나 정답지 범위 밖이다

    **매칭률이 낮은 것 자체가 정합성 신호다.** 시각 보정(9시간)이나 조인 키가
    어긋나면 여기서 바로 드러난다.
    """
    r = _norm_keys(rows)
    if truth is None or truth.empty:
        r["truth_state"] = TRUTH_MISSING
        r["anomaly_types"] = ""
        r["vessel_labels"] = ""
        r["truth_matched"] = False
        return r, {"matched": 0, "total": len(r), "match_pct": 0.0,
                   "injected": 0, "clean": 0, "truth_rows_in_frame": 0}

    t = truth
    if frame is not None:
        t = t[t["frame"] == pd.Timestamp(frame)]
    keep = JOIN_KEYS + ["anomaly_types", "vessel_labels", "station_role",
                        "vessel_profile", "split"]
    t = t[[c for c in keep if c in t.columns]].drop_duplicates(JOIN_KEYS)

    r = r.merge(t, on=JOIN_KEYS, how="left", suffixes=("", "_truth"))
    r["truth_matched"] = r["anomaly_types"].notna()
    r["anomaly_types"] = r["anomaly_types"].fillna("")
    r["vessel_labels"] = r["vessel_labels"].fillna("")
    r["truth_state"] = np.where(
        ~r["truth_matched"], TRUTH_MISSING,
        np.where(r["anomaly_types"].str.len() > 0, TRUTH_INJECTED, TRUTH_CLEAN))

    n = len(r)
    matched = int(r["truth_matched"].sum())
    return r, {
        "matched": matched, "total": n,
        "match_pct": round(matched / n * 100, 2) if n else 0.0,
        "injected": int((r["truth_state"] == TRUTH_INJECTED).sum()),
        "clean": int((r["truth_state"] == TRUTH_CLEAN).sum()),
        "truth_rows_in_frame": int(len(t)),
    }


# ── 정답지 재고 조사 (벌 단위) ───────────────────────────────
#
# 사용자가 "정답지가 있는 벌만 골라 보고 싶다"고 했다. 그러려면 두 목록을 맞대야
# 한다 — **DB 에 적재된 벌**과 **이 PC 에 있는 정답지 파일**. 파일명이 곧 RUN_ID 라
# 그 이름으로 맞춘다(`to_txt.py` 가 `<RUN_ID>.parquet` 로 쓴다).
#
# 정답지가 놓일 수 있는 자리가 둘이다.
#   ① `output/datagen/truth/<RUN_ID>.parquet`      to_txt.py 가 만든 채점용 발췌본
#   ② 생성기 `out/<RUN_ID>.manifest.jsonl[.gz]`     원본 manifest (유실분까지 들어 있다)
# 둘 다 본다. ①이 있으면 그쪽을 먼저 쓴다 — 채점에 쓸 열만 뽑아 둔 것이라 훨씬 작다.

TRUTH_SCAN_ENV = "AISINT_TRUTH_SCAN"
"""스캔 경로를 통째로 갈아끼우는 환경변수. `os.pathsep`(윈도우는 `;`)로 여럿 준다."""

GENERATOR_OUT_ENV = "AISINT_GENERATOR_OUT"
GENERATOR_ROOT_ENV = "AISINT_GENERATOR"
"""생성기 out/ 자리. `scripts/datagen/to_txt.py`·`collect.sh` 가 쓰는 이름을 그대로 따랐다."""

MANIFEST_COUNT_MAX_BYTES = 32 * 1024 * 1024
"""이 크기를 넘는 manifest 는 줄 수를 세지 않는다.

manifest 는 벌당 81MB 라(`to_txt.py`) 줄을 세면 화면이 수십 초 멈춘다. parquet 은
푸터 메타데이터에 행 수가 박혀 있어 공짜지만 jsonl 은 전부 읽어야 한다.
"""


def _run_id_of(p: Path) -> str:
    """정답지 파일 이름 → RUN_ID.

    `fix_v5.parquet` · `fix_v5.manifest.jsonl` · `fix_v5.manifest.jsonl.gz`
    셋 다 `fix_v5` 가 된다.
    """
    name = p.name
    for suf in (".manifest.jsonl.gz", ".manifest.jsonl", ".jsonl.gz", ".jsonl",
                ".parquet"):
        if name.endswith(suf):
            return name[: -len(suf)]
    return p.stem


# 생성기 저장소 이름이 환경마다 다르다. 문서와 `to_txt.py` 는 mac 쪽 체크아웃
# 이름인 `integrity_msg_generator_datagen` 을 쓰는데, 이 Windows PC 의 형제
# 디렉터리는 `integrity_msg_generator` 다. 둘 다 후보로 둔다.
GENERATOR_REPO_NAMES = ("integrity_msg_generator_datagen", "integrity_msg_generator")


def generator_out_candidates() -> list[Path]:
    """생성기 산출물이 놓일 수 있는 자리 전부. `run.sh` 의 `OUT_DIR="out"` 기준."""
    if (p := os.getenv(GENERATOR_OUT_ENV, "").strip()):
        return [Path(p).expanduser()]
    if (r := os.getenv(GENERATOR_ROOT_ENV, "").strip()):
        return [Path(r).expanduser() / "out"]
    parent = Path(__file__).resolve().parents[4].parent
    return [parent / n / "out" for n in GENERATOR_REPO_NAMES]


def generator_out_dir() -> Path:
    """첫 후보. `to_txt.py:65` 와 같은 규약이다."""
    return generator_out_candidates()[0]


def truth_scan_dirs(extra: list[str] | None = None) -> list[Path]:
    """정답지를 찾아볼 디렉터리 목록. 환경변수로 갈아끼울 수 있다.

    우선순위
      1. `extra` 인자 (화면에서 손으로 준 경로)
      2. `AISINT_TRUTH_SCAN` — 이걸 주면 아래 기본값을 **대신한다**
      3. 기본값 셋 — `AISINT_TRUTH`(있으면) · `output/datagen/truth` ·
         생성기 `out`(`AISINT_GENERATOR_OUT` → `AISINT_GENERATOR`/out → 형제 저장소)
    """
    out: list[Path] = []
    for e in (extra or []):
        if e:
            out.append(Path(e).expanduser())

    override = os.getenv(TRUTH_SCAN_ENV, "").strip()
    if override:
        out += [Path(x).expanduser() for x in override.split(os.pathsep) if x.strip()]
    else:
        if (t := truth_path_from_env()):
            out.append(Path(t).expanduser())
        out.append(default_truth_dir())
        out += generator_out_candidates()

    seen, uniq = set(), []
    for p in out:
        key = str(p)
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


TRUTH_FILE_COLS = ["run_id", "kind", "path", "size_bytes", "n_rows",
                   "rows_note", "scan_dir", "exists"]


def scan_truth_files(extra_dirs: list[str] | None = None,
                     count_rows: bool = True) -> pd.DataFrame:
    """이 PC 의 정답지 파일을 훑는다. columns = TRUTH_FILE_COLS

    한 RUN_ID 에 parquet 과 manifest 가 둘 다 있으면 **parquet 을 남긴다** —
    채점용으로 열을 추린 것이라 읽는 비용이 훨씬 싸다.
    """
    rows = []
    for d in truth_scan_dirs(extra_dirs):
        if not d.exists():
            continue
        cands = [d] if d.is_file() else _truth_files_in(d)
        for p in cands:
            kind = "parquet" if p.suffix == ".parquet" else "manifest"
            n, note = (_count_rows(p, kind) if count_rows else (pd.NA, ""))
            rows.append({"run_id": _run_id_of(p), "kind": kind, "path": str(p),
                         "size_bytes": p.stat().st_size, "n_rows": n,
                         "rows_note": note, "scan_dir": str(d), "exists": True})

    df = pd.DataFrame(rows, columns=TRUTH_FILE_COLS)
    if df.empty:
        return df
    # parquet 우선, 같은 종류면 먼저 찾은 디렉터리 우선
    df["_pref"] = (df["kind"] != "parquet").astype(int)
    return (df.sort_values(["run_id", "_pref"])
              .drop_duplicates("run_id", keep="first")
              .drop(columns="_pref").reset_index(drop=True))


def _count_rows(p: Path, kind: str):
    """정답지 행 수. parquet 은 공짜, manifest 는 크면 포기한다."""
    try:
        if kind == "parquet":
            import pyarrow.parquet as pq
            return int(pq.ParquetFile(p).metadata.num_rows), ""
        size = p.stat().st_size
        if size > MANIFEST_COUNT_MAX_BYTES:
            return pd.NA, (f"세지 않음 ({size / 1e6:.0f}MB > "
                           f"{MANIFEST_COUNT_MAX_BYTES / 1e6:.0f}MB)")
        opener = gzip.open if p.suffix == ".gz" else open
        with opener(p, "rt", encoding="utf-8") as f:
            n = sum(1 for _ in f)
        return n, "manifest 전체 줄 수 (유실분 received:false 포함)"
    except Exception as e:                       # 깨진 파일이 화면을 죽이지 않게
        return pd.NA, f"읽기 실패: {type(e).__name__}"


INVENTORY_COLS = ["run_id", "in_db", "has_truth", "n_msgs", "n_ais", "n_asm",
                  "n_sites", "lo", "hi", "truth_kind", "truth_path",
                  "truth_size_bytes", "truth_rows", "truth_note"]


def run_inventory(site_id: int | None = None,
                  extra_dirs: list[str] | None = None,
                  count_rows: bool = True) -> pd.DataFrame:
    """적재된 벌 × 로컬 정답지 대조표. columns = INVENTORY_COLS

    outer 조인이라 양쪽 방향이 다 보인다.
      `in_db=True,  has_truth=False`  적재는 됐는데 정답지가 없다 (지금 이 PC 의 전부)
      `in_db=True,  has_truth=True`   둘 다 있다 — 오버레이가 붙는 벌
      `in_db=False, has_truth=True`   정답지만 있고 DB 에 없다 (적재 누락 신호)
    """
    runs = list_runs(site_id)
    files = scan_truth_files(extra_dirs, count_rows=count_rows)

    if files.empty:
        inv = runs.copy()
        for c in ("truth_kind", "truth_path", "truth_note",
                  "truth_size_bytes", "truth_rows"):
            inv[c] = pd.NA
        inv["has_truth"] = False
        inv["in_db"] = True
    else:
        f = files.rename(columns={"kind": "truth_kind", "path": "truth_path",
                                  "size_bytes": "truth_size_bytes",
                                  "n_rows": "truth_rows", "rows_note": "truth_note"})
        inv = runs.merge(f[["run_id", "truth_kind", "truth_path",
                            "truth_size_bytes", "truth_rows", "truth_note"]],
                         on="run_id", how="outer", indicator=True)
        inv["in_db"] = inv["_merge"].isin(["left_only", "both"])
        inv["has_truth"] = inv["truth_path"].notna()
        inv = inv.drop(columns="_merge")

    for c in INVENTORY_COLS:
        if c not in inv.columns:
            inv[c] = pd.NA
    return inv[INVENTORY_COLS].sort_values(
        ["has_truth", "lo", "run_id"], ascending=[False, True, True]
    ).reset_index(drop=True)


def truth_for_run(inv: pd.DataFrame, run_id: str):
    """그 벌의 정답지 경로. 없으면 None — 화면이 손으로 입력할 필요가 없게 한다."""
    if inv is None or inv.empty or not run_id:
        return None
    hit = inv[(inv["run_id"] == run_id) & inv["has_truth"].fillna(False)]
    return str(hit.iloc[0]["truth_path"]) if len(hit) else None


def human_size(n) -> str:
    if pd.isna(n):
        return "-"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:,.1f} GB"


def _fmt_int(v):
    return "-" if pd.isna(v) else f"{int(v):,}"


def _fmt_ts(v):
    return "-" if pd.isna(v) else f"{pd.Timestamp(v):%Y-%m-%d %H:%M}"


def inventory_table(inv: pd.DataFrame) -> pd.DataFrame:
    """화면·보고서에 그대로 붙일 표. 정답지가 없는 칸은 '없음'으로 비운다."""
    cols = ["벌(RUN_ID)", "정답지", "DB", "행 수", "AIS", "ASM", "장소",
            "시작", "끝", "정답지 파일", "크기", "정답지 행 수"]
    if inv.empty:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame({
        "벌(RUN_ID)": inv["run_id"],
        "정답지": np.where(inv["has_truth"].fillna(False), "있음", "없음"),
        "DB": np.where(inv["in_db"].fillna(False), "적재됨", "없음"),
        "행 수": inv["n_msgs"].map(_fmt_int),
        "AIS": inv["n_ais"].map(_fmt_int),
        "ASM": inv["n_asm"].map(_fmt_int),
        "장소": inv["n_sites"].map(lambda v: "-" if pd.isna(v) else f"{int(v)}곳"),
        "시작": inv["lo"].map(_fmt_ts),
        "끝": inv["hi"].map(_fmt_ts),
        "정답지 파일": inv["truth_path"].fillna("없음"),
        "크기": inv["truth_size_bytes"].map(human_size),
        "정답지 행 수": [
            "없음" if not h else ("-" if pd.isna(r) else f"{int(r):,}")
            for h, r in zip(inv["has_truth"].fillna(False), inv["truth_rows"])],
    })
    return out[cols].reset_index(drop=True)


# ── 구간 통째로 읽기 (프레임 전환을 DB 왕복 없이) ─────────────
#
# 프레임마다 `frame_rows()` + `frame_link_counts()` 를 부르면 프레임을 넘길 때마다
# DB 왕복이 두 번씩 난다. 슬라이더를 드르륵 끄는 순간마다 왕복이 쌓여 화면이 끊긴다.
# 그래서 **고른 시간 구간을 한 번에 읽어 두고 프레임 전환은 pandas 필터로만** 한다.
#
# 크기 감각: 1시간 ≈ 2만 행, 하루 ≈ 50만 행. 한 행이 원문 문자열 두 개를 물고 있어
# 하루치가 대략 300~400MB 다. 그래서 상한을 두고, 넘으면 경고와 함께 시간 단위로
# 쪼개 읽는다(한 번에 다 못 올리는 것이 아니라 쿼리 하나가 너무 길어지는 것을 막는다).

WINDOW_WARN_HOURS = 6.0
"""이 시간을 넘는 구간은 화면이 경고한다. 읽기는 계속하되 나눠 읽는다."""

WINDOW_CHUNK_HOURS = 2.0
"""나눠 읽을 때의 조각 크기. 쿼리 하나가 도는 시간을 예측 가능하게 유지한다."""

WINDOW_MAX_HOURS = 26.0
"""이 이상은 거절한다. 한 벌이 24시간이라 하루치까지는 허용한다."""


def _window_rows_once(site_id: int | None, start, end, links=LINKS) -> pd.DataFrame:
    """[start, end) 구간의 슬롯 행 전부. `frame_rows()` 와 같은 컬럼·같은 규약.

    다른 점은 프레임 등식 대신 시각 범위를 걸었다는 것뿐이다. 프레임 계산식은
    인덱스를 못 타므로 `recv_time` 범위로 후보를 좁히고, 경계 프레임이 잘리지 않게
    양쪽에 여유(_FRAME_PAD_MIN)를 준 뒤 프레임 값으로 다시 자른다.
    """
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    p = {"site": site_id,
         "lo": (start - pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime(),
         "hi": (end + pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime()}
    out = []

    if "AIS" in links:
        out.append(read_sql(f"""
            SELECT v.source_id, 'AIS' AS link, v.mmsi, v.msg_type, v.recv_time,
                   {_vsi_time('v')} AS vsi_time, {_frame('v')} AS frame,
                   v.vsi_slot, v.channel, v.vsi_rssi, v.vsi_snr,
                   array_length(string_to_array(m.ais_raw, '|'), 1) AS num_slots,
                   p.lon, p.lat, m.site_id, m.sentence_type, m.src_file,
                   m.ais_raw, m.vsi_raw, rd.radio
            FROM v_vsi v
            JOIN ais_messages m ON m.id = v.source_id
            LEFT JOIN ({_pos_union()}) p ON p.source_id = v.source_id
            LEFT JOIN ({_radio_union()}) rd ON rd.source_id = v.source_id
            WHERE {_site_clause('m')} AND v.recv_time >= :lo AND v.recv_time < :hi
              AND v.vsi_slot IS NOT NULL
        """, p))

    if "ASM" in links:
        out.append(read_sql(f"""
            SELECT t.source_id, 'ASM' AS link, t.mmsi, t.msg_type, t.recv_time,
                   {_vsi_time('t')} AS vsi_time, {_frame('t')} AS frame,
                   t.vsi_slot, split_part(m.asm_raw, ',', 5) AS channel,
                   t.vsi_rssi, t.vsi_snr, {_ASM_NUM_SLOTS} AS num_slots,
                   NULL::double precision AS lon, NULL::double precision AS lat,
                   m.site_id, m.sentence_type, m.src_file,
                   m.asm_raw AS ais_raw, m.vsi_raw, NULL::INTEGER AS radio
            FROM ({_ASM_UNION}) t
            JOIN asm_messages m ON m.id = t.source_id
            WHERE {_site_clause('m')} AND t.recv_time >= :lo AND t.recv_time < :hi
              AND t.vsi_slot IS NOT NULL
        """, p))

    if not out:
        return pd.DataFrame(columns=ROW_COLS)
    rows = pd.concat(out, ignore_index=True)
    if rows.empty:
        return pd.DataFrame(columns=ROW_COLS)
    rows["frame"] = pd.to_datetime(rows["frame"])
    rows = rows[(rows["frame"] >= start.floor("min")) & (rows["frame"] < end)]
    rows = attach_comm_state(rows)
    return rows[ROW_COLS].sort_values(["frame", "link", "channel", "vsi_slot"]) \
                         .reset_index(drop=True)


def window_span_hours(start, end) -> float:
    return (pd.Timestamp(end) - pd.Timestamp(start)).total_seconds() / 3600.0


def window_rows(site_id: int | None, start, end, links=LINKS) -> pd.DataFrame:
    """구간 전체를 한 번에(또는 조각내어) 읽는다. 프레임 전환은 이 결과를 필터한다."""
    span = window_span_hours(start, end)
    if span > WINDOW_MAX_HOURS:
        raise ValueError(
            f"구간이 너무 큽니다 ({span:.1f}시간 > {WINDOW_MAX_HOURS:.0f}시간). "
            "시간 범위를 좁혀 주세요.")
    if span <= WINDOW_CHUNK_HOURS:
        return _window_rows_once(site_id, start, end, links)

    parts, cur = [], pd.Timestamp(start)
    stop = pd.Timestamp(end)
    while cur < stop:
        nxt = min(cur + pd.Timedelta(hours=WINDOW_CHUNK_HOURS), stop)
        parts.append(_window_rows_once(site_id, cur, nxt, links))
        cur = nxt
    parts = [p for p in parts if len(p)]
    if not parts:
        return pd.DataFrame(columns=ROW_COLS)
    return pd.concat(parts, ignore_index=True)


def window_link_counts(site_id: int | None, start, end) -> pd.DataFrame:
    """구간 전체의 (프레임, 링크, 문장)별 개수 — **슬롯이 없는 VDO 도 센다.**

    columns=[frame, link, sentence_type, n, n_with_slot]
    """
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    p = {"site": site_id,
         "lo": (start - pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime(),
         "hi": (end + pd.Timedelta(minutes=_FRAME_PAD_MIN)).to_pydatetime()}
    df = read_sql(f"""
        SELECT {_frame('v')} AS frame, 'AIS' AS link, m.sentence_type,
               count(*) AS n, count(v.vsi_slot) AS n_with_slot
        FROM v_vsi v JOIN ais_messages m ON m.id = v.source_id
        WHERE {_site_clause('m')} AND v.recv_time >= :lo AND v.recv_time < :hi
        GROUP BY 1, 2, 3
        UNION ALL
        SELECT {_frame('t')}, 'ASM', m.sentence_type, count(*), count(t.vsi_slot)
        FROM ({_ASM_UNION}) t JOIN asm_messages m ON m.id = t.source_id
        WHERE {_site_clause('m')} AND t.recv_time >= :lo AND t.recv_time < :hi
        GROUP BY 1, 2, 3
    """, p)
    if df.empty:
        return pd.DataFrame(columns=["frame", "link", "sentence_type", "n",
                                     "n_with_slot"])
    df["frame"] = pd.to_datetime(df["frame"])
    return df[(df["frame"] >= start.floor("min")) & (df["frame"] < end)] \
        .sort_values(["frame", "link", "sentence_type"]).reset_index(drop=True)


def frames_of_window(win: pd.DataFrame) -> pd.DataFrame:
    """구간 결과에서 프레임 목록을 만든다 — `list_frames()` 의 DB 없는 판.

    columns=[frame, n_msgs, n_slots, n_vessels]
    """
    cols = ["frame", "n_msgs", "n_slots", "n_vessels"]
    if win.empty:
        return pd.DataFrame(columns=cols)
    g = win.groupby("frame")
    out = pd.DataFrame({
        "n_msgs": g.size(),
        "n_slots": g.apply(lambda d: d.groupby(["channel", "vsi_slot"]).ngroups,
                           include_groups=False),
        "n_vessels": g["mmsi"].nunique(),
    }).reset_index()
    return out[cols].sort_values("frame").reset_index(drop=True)


def slice_frame(win: pd.DataFrame, frame) -> pd.DataFrame:
    """구간 결과에서 한 프레임만 — DB 왕복 없음."""
    if win.empty:
        return win
    return win[win["frame"] == pd.Timestamp(frame)].reset_index(drop=True)


def slice_link_counts(counts: pd.DataFrame, frame) -> pd.DataFrame:
    if counts is None or counts.empty:
        return pd.DataFrame(columns=["link", "sentence_type", "n", "n_with_slot"])
    d = counts[counts["frame"] == pd.Timestamp(frame)]
    return d[["link", "sentence_type", "n", "n_with_slot"]].reset_index(drop=True)


# ── 한 칸(슬롯×채널)의 판정 — 겹쳐도 정상인 경우가 있다 ───────
#
# 격자의 한 칸은 (슬롯, 채널)이다. 채널은 이미 칸으로 나뉘어 있으므로 한 칸에 둘 이상이
# 오는 경우는 다음 셋 중 하나면 **정상**이다.
#
#   ① 링크가 다르다 — AIS(161.975/162.025MHz)와 ASM(161.950/162.000MHz)은 다른 주파수라
#      같은 슬롯 번호라도 서로 다른 물리 자원이다
#   ② VDM 과 그 VDO 사본이다 — 같은 송신을 무선으로 받은 것과 해안국이 유선으로 올린
#      사본이라 한 번의 송신이다
#   ③ 한 버스트가 여러 슬롯을 먹는다(num_slots>1) — 지금 격자는 시작 슬롯만 칠하므로
#      여기서는 겹침의 사유가 되지 않는다. 참고용으로만 표시한다
#
# 어느 사유도 아니면 **중복 점유**다 — 실제 슬롯 충돌이거나 적재 중복이거나 파싱 오류다.

CELL_OK_ALONE = "단독 점유"
CELL_OK_LINK = "링크가 다름 (AIS/ASM — 다른 주파수)"
CELL_OK_VDMVDO = "VDM 과 그 VDO 사본 (같은 송신 1건)"
CELL_BAD = "중복 점유"


def cell_verdict(cell: pd.DataFrame) -> tuple[bool, str, str]:
    """한 칸의 메시지들을 보고 (정상인가, 사유, 설명) 을 돌려준다.

    `cell` 은 같은 (vsi_slot, channel) 행들이다.
    """
    n = len(cell)
    if n == 0:
        return True, "빈 칸", "이 칸에는 아무것도 없다."
    if n == 1:
        return True, CELL_OK_ALONE, "이 칸을 쓴 국이 하나다 — 정상."

    if cell["link"].nunique() == n:
        return True, CELL_OK_LINK, (
            "AIS 와 ASM 은 다른 주파수라 같은 슬롯 번호가 겹쳐도 충돌이 아니다.")

    # VDM ↔ VDO: 같은 링크·MMSI·타입인데 문장 종류만 다르다
    keyed = cell.groupby(["link", "mmsi", "msg_type"])["sentence_type"].nunique()
    if len(keyed) == 1 and int(keyed.iloc[0]) == n and \
            set(cell["sentence_type"]) <= {"VDM", "VDO"}:
        return True, CELL_OK_VDMVDO, (
            "무선으로 받은 VDM 과 해안국이 유선으로 올린 VDO 사본이다 — 송신은 한 번이다.")

    # 링크가 섞였는데 링크별로는 하나씩인 경우도 정상 (예: AIS 1건 + ASM 1건)
    per_link = cell.groupby("link").size()
    if (per_link == 1).all():
        return True, CELL_OK_LINK, (
            "링크마다 한 건씩이다 — 다른 주파수라 충돌이 아니다.")

    worst = per_link.idxmax()
    return False, CELL_BAD, (
        f"같은 링크({worst})·같은 채널·같은 슬롯에 {int(per_link.max())}건이 있다. "
        "실제 슬롯 충돌(주입된 침범)이거나 적재 중복이거나 파싱 오류다.")


# ── 타입별 전체 필드 (클릭한 메시지를 펼쳐 본다) ──────────────
#
# 원문 층(ais_messages)에는 NMEA 문자열밖에 없다. 디코딩된 필드는 타입별 테이블
# (ais_msg_1 · ais_msg_5 · asm_msg_1 …)에 이미 다 들어 있으므로 그걸 그대로 읽는다.
# 한 행짜리 조회라 클릭할 때마다 돌아도 부담이 없다.

_ASM_TABLE = {1: "asm_msg_1", 3: "asm_msg_3", 5: "asm_msg_5", 7: "asm_msg_7"}

FIELD_KO = {
    "mmsi": "MMSI", "repeat": "재송신 지시", "status": "항해 상태",
    "turn": "회두율 ROT", "speed": "대지속력 SOG", "accuracy": "위치 정확도",
    "lon": "경도", "lat": "위도", "course": "대지침로 COG", "heading": "선수방위 HDG",
    "second": "UTC 초", "maneuver": "특수기동", "raim": "RAIM", "radio": "통신상태(raw)",
    "sync_state": "동기 상태", "slot_timeout": "slot_timeout", "sub_message": "sub_message",
    "slot_increment": "slot_increment", "num_slots": "num_slots", "keep_flag": "keep_flag",
    "ais_version": "AIS 버전", "imo": "IMO 번호", "callsign": "호출부호",
    "shipname": "선명", "ship_type": "선종", "to_bow": "치수 앞", "to_stern": "치수 뒤",
    "to_port": "치수 좌", "to_starboard": "치수 우", "epfd": "측위 장비",
    "month": "ETA 월", "day": "ETA 일", "hour": "ETA 시", "minute": "ETA 분",
    "draught": "흘수", "destination": "목적지", "dte": "DTE",
    "dest_mmsi": "상대 MMSI", "text": "본문", "data": "데이터",
    "dac": "DAC", "fid": "FID",
    "vsi_slot": "슬롯", "vsi_rssi": "RSSI", "vsi_snr": "SNR",
    "vsi_hour": "VSI 시", "vsi_minute": "VSI 분", "vsi_second": "VSI 초",
    "vsi_ui": "VSI ui", "vsi_link": "VSI link",
    "recv_time": "recv_time(KST)", "source_id": "원문 id", "id": "행 id",
    "block_id": "block_id", "tbc": "TBC", "comm_state": "comm state(38bit)",
    "data_count": "data count", "asm_id": "ASM id", "session_id": "세션 id",
    "retransmit": "재전송", "ack_mask": "ACK 마스크", "channel_quality": "채널 품질",
    "si1": "SI1", "ns1": "NS1", "si2": "SI2", "ns2": "NS2", "si3": "SI3", "ns3": "NS3",
}
"""컬럼 이름을 사람이 읽는 말로. 없는 것은 원래 이름을 그대로 쓴다."""

# 화면에서 먼저 보여줄 순서 (요청 사양: Msg 1 · Msg 5). 나머지는 그 뒤에 붙는다.
FIELD_ORDER = {
    1: ["mmsi", "status", "turn", "speed", "lon", "lat", "course", "heading",
        "second", "slot_timeout", "sub_message", "raim", "radio", "sync_state"],
    3: ["mmsi", "status", "turn", "speed", "lon", "lat", "course", "heading",
        "second", "slot_increment", "num_slots", "keep_flag", "raim", "radio"],
    5: ["mmsi", "shipname", "callsign", "imo", "ship_type",
        "to_bow", "to_stern", "to_port", "to_starboard", "draught",
        "destination", "month", "day", "hour", "minute", "epfd", "dte"],
}


def message_detail(source_id: int, link: str, msg_type: int) -> pd.DataFrame:
    """한 메시지의 타입별 테이블 행 전부. columns=[필드, 값]

    타입 테이블이 없거나(생성기가 안 만드는 타입) 행이 없으면 빈 표를 돌려준다.
    """
    tbl = (_ASM_TABLE.get(int(msg_type)) if link == "ASM"
           else f"ais_msg_{int(msg_type)}")
    if not tbl:
        return pd.DataFrame(columns=["필드", "값"])
    try:
        df = read_sql(f"SELECT * FROM {tbl} WHERE source_id = :sid LIMIT 1",
                      {"sid": int(source_id)})
    except Exception:                      # 없는 테이블 등 — 화면을 죽이지 않는다
        return pd.DataFrame(columns=["필드", "값"])
    if df.empty:
        return pd.DataFrame(columns=["필드", "값"])

    row = df.iloc[0]
    cols = [c for c in df.columns if c not in ("id", "source_id")]
    order = FIELD_ORDER.get(int(msg_type)) if link == "AIS" else None
    if order:
        head = [c for c in order if c in cols]
        cols = head + [c for c in cols if c not in head]
    return pd.DataFrame({
        "필드": [FIELD_KO.get(c, c) for c in cols],
        "값": [row[c] for c in cols],
        "컬럼": cols,
    })


# ── comm state 검증 — 예고와 실제를 대조한다 ─────────────────
#
# 사용자가 슬롯맵을 보는 진짜 목적이 이것이다: **메시지가 slot offset 대로 보내고
# 있는가**. 지금까지는 머릿속으로 (현재슬롯 + offset) mod 2250 을 계산하고 다음
# 프레임을 뒤져 비교해야 했다. 여기서 화면이 대신 한다.

VERDICT_OK = "일치"
VERDICT_BAD = "불일치"
VERDICT_NA = "검증 대상 아님"
VERDICT_UNKNOWN = "대조 불가"


def actual_next_slot(win: pd.DataFrame, mmsi, frame, channel=None,
                     link: str = "AIS"):
    """다음 프레임에서 그 배가 실제로 송신한 슬롯. 여러 개면 전부 돌려준다.

    수신소를 합쳐 보면 같은 송신이 수신소 수만큼 잡히므로 **슬롯 값으로 중복을
    지운다** — 그래야 "예고 1670 · 실제 1708" 같은 대조가 흐려지지 않는다.
    """
    if win is None or win.empty:
        return []
    nxt = pd.Timestamp(frame) + pd.Timedelta(minutes=1)
    d = win[(win["frame"] == nxt) & (win["mmsi"] == mmsi) & (win["link"] == link)]
    if channel is not None:
        d = d[d["channel"] == channel]
    return sorted({int(v) for v in d["vsi_slot"].dropna()})


def verify_comm_state(row, win: pd.DataFrame = None) -> dict:
    """한 행의 comm state 를 풀고 실제와 대조한다.

    반환 keys: interp(interpret_comm_state 결과) · verdict · actual · diff · note
    """
    cur = int(row["vsi_slot"])
    interp = interpret_comm_state(row["link"], row.get("msg_type"),
                                  row.get("cs_timeout"), row.get("cs_sub"),
                                  cur, row.get("frame"))
    out = {"interp": interp, "verdict": VERDICT_NA, "actual": None,
           "diff": None, "note": interp["detail"]}
    if not interp["verifiable"]:
        return out

    kind = interp["kind"]
    if kind == CS_SLOTNUM:
        out["actual"] = cur
        out["diff"] = cur - int(interp["expect"])
        out["verdict"] = VERDICT_OK if out["diff"] == 0 else VERDICT_BAD

    elif kind == CS_UTC:
        f = pd.Timestamp(row["frame"])
        # DB 는 KST naive 다. comm state 의 시·분은 UTC 라 9시간을 빼서 맞춘다.
        utc = f - pd.Timedelta(hours=9)
        out["actual"] = (int(utc.hour), int(utc.minute))
        eh, em = interp["expect"]
        d = (eh * 60 + em) - (utc.hour * 60 + utc.minute)
        d = (d + 720) % 1440 - 720            # ±12시간으로 되감는다
        out["diff"] = d
        out["verdict"] = VERDICT_OK if d == 0 else VERDICT_BAD
        out["note"] = ("프레임 시각(UTC)과 대조. DB 는 KST 라 9시간을 뺐다. "
                       + interp["detail"])

    elif kind == CS_OFFSET:
        acts = actual_next_slot(win, row["mmsi"], row["frame"],
                                channel=row.get("channel"), link=row["link"])
        if not acts:
            out["verdict"] = VERDICT_UNKNOWN
            out["note"] = ("다음 프레임에 이 배의 송신이 없다 — 구간 끝이거나 "
                           "수신이 안 된 것이다. " + interp["detail"])
        else:
            pred = int(interp["predicted"])
            if pred in acts:
                out["verdict"] = VERDICT_OK
                out["actual"] = pred
                out["diff"] = 0
            else:
                near = min(acts, key=lambda a: abs(a - pred))
                out["verdict"] = VERDICT_BAD
                out["actual"] = near
                out["diff"] = near - pred
            out["note"] = (f"다음 프레임 실제 슬롯 {acts} · " + interp["detail"])
    return out


def verdict_mark(v: str) -> str:
    return {VERDICT_OK: "✅ 일치", VERDICT_BAD: "🚨 불일치",
            VERDICT_NA: "— 검증 대상 아님", VERDICT_UNKNOWN: "· 대조 불가"}.get(v, v)


def fmt_diff(d) -> str:
    """차이를 부호와 함께. 예: 예고 1670 · 실제 1708 → '+38'."""
    if d is None or (isinstance(d, float) and np.isnan(d)):
        return ""
    if isinstance(d, tuple):
        return str(d)
    return f"{int(d):+d}"


TRACK_COLS = ["frame", "vsi_slot", "channel", "msg_type", "cs_timeout", "cs_sub",
              "해석", "예고 다음 슬롯", "실제 다음 슬롯", "판정", "차이", "site_id"]


def vessel_track(win: pd.DataFrame, mmsi, frame, span: int = 5,
                 channel=None, link: str = "AIS") -> pd.DataFrame:
    """그 배의 슬롯 궤적 — 앞뒤 `span` 프레임.

    예고(comm state)에서 실제로 이어지는 사슬이 연속으로 맞는지 한 줄씩 본다.
    수신소를 합쳐 보면 같은 송신이 수신소마다 한 행씩이라, **(프레임·슬롯·채널)로
    묶고 site_id 는 목록으로 적는다** — 궤적이 수신소 수만큼 부풀지 않게.
    """
    if win is None or win.empty:
        return pd.DataFrame(columns=TRACK_COLS)
    f0 = pd.Timestamp(frame)
    lo = f0 - pd.Timedelta(minutes=int(span))
    hi = f0 + pd.Timedelta(minutes=int(span))
    d = win[(win["mmsi"] == mmsi) & (win["link"] == link)
            & (win["frame"] >= lo) & (win["frame"] <= hi)]
    if channel is not None:
        d = d[d["channel"] == channel]
    if d.empty:
        return pd.DataFrame(columns=TRACK_COLS)

    rows = []
    grouped = d.groupby(["frame", "channel", "vsi_slot"], sort=True)
    for (fr, ch, slot), sub in grouped:
        r = sub.iloc[0].copy()
        r["frame"], r["channel"], r["vsi_slot"] = fr, ch, slot
        v = verify_comm_state(r, win)
        it = v["interp"]
        rows.append({
            "frame": fr, "vsi_slot": int(slot), "channel": ch,
            "msg_type": None if pd.isna(r["msg_type"]) else int(r["msg_type"]),
            "cs_timeout": (None if pd.isna(r.get("cs_timeout"))
                           else int(r["cs_timeout"])),
            "cs_sub": None if pd.isna(r.get("cs_sub")) else int(r["cs_sub"]),
            "해석": it["kind"],
            "예고 다음 슬롯": it["predicted"],
            "실제 다음 슬롯": v["actual"] if it["kind"] == CS_OFFSET else None,
            "판정": verdict_mark(v["verdict"]),
            "차이": fmt_diff(v["diff"]) if it["kind"] == CS_OFFSET else "",
            "site_id": ",".join(str(x) for x in sorted(set(sub["site_id"]))),
        })
    out = pd.DataFrame(rows, columns=TRACK_COLS)
    return out.sort_values(["frame", "channel", "vsi_slot"]).reset_index(drop=True)


TRACK_KO = {"frame": "프레임", "vsi_slot": "슬롯", "channel": "채널",
            "msg_type": "Msg", "cs_timeout": "slot_timeout",
            "cs_sub": "sub_message", "site_id": "수신소"}
