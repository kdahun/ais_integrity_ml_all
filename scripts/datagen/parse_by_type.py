"""원문(ais_messages·asm_messages) → 메시지 타입별 테이블(ais_msg_* · asm_msg_*) 파싱.

ais_parse_by_type.ipynb 의 로직을 그대로 옮긴 것으로, load_ais_raw.py 가 적재 직후
같은 트랜잭션 안에서 호출한다. 적재와 파싱이 갈라져 있으면 한쪽만 돌린 채로
분석에 들어가는 사고가 나기 때문이다.

- 대상 20종 (1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,18,19,20,21 + 24는 Part A/B 로 분리)
- radio 필드: sync_state 는 공통 분해. SOTDMA 상세(slot_timeout/sub_message)는 type 1·2,
  ITDMA 상세(slot_increment/num_slots/keep_flag)는 type 3 에서만 분해한다.
- 각 테이블은 source_id 로 ais_messages.id 를 참조한다.

ASM(!ABADM)은 파일 아래쪽 별도 절에 있다. pyais 가 모르는 형식이라 비트를 직접
세고, asm_msg_1·3·5·7 은 asm_messages.id 를 참조한다.
"""
import enum
import time
from collections import defaultdict
from pathlib import Path

from psycopg2.extras import execute_values
from pyais import decode

import rx_sites as S

COMMON_COLS = [
    ("source_id", "BIGINT"),
    ("recv_time", "TIMESTAMP(6)"),
    ("vsi_ui", "SMALLINT"),
    ("vsi_link", "SMALLINT"),
    ("vsi_hour", "SMALLINT"),
    ("vsi_minute", "SMALLINT"),
    ("vsi_second", "NUMERIC(9,6)"),
    ("vsi_slot", "INTEGER"),
    ("vsi_rssi", "SMALLINT"),
    ("vsi_snr", "SMALLINT"),
]

_POS_A = [   # type 1 / 3 공통 베이스 (Position Report Class A)
    ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("status", "SMALLINT"), ("turn", "REAL"),
    ("speed", "REAL"), ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"),
    ("course", "REAL"), ("heading", "SMALLINT"), ("second", "SMALLINT"), ("maneuver", "SMALLINT"),
    ("raim", "BOOLEAN"), ("radio", "INTEGER"),
]
_BASE_TIME = [  # type 4 / 11 공통 (Base Station Report / UTC-date response)
    ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("year", "SMALLINT"), ("month", "SMALLINT"),
    ("day", "SMALLINT"), ("hour", "SMALLINT"), ("minute", "SMALLINT"), ("second", "SMALLINT"),
    ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"),
    ("epfd", "SMALLINT"), ("raim", "BOOLEAN"), ("radio", "INTEGER"),
]
_ADDR_MSG = [   # type 6 / 12 공통 베이스 (addressed message)
    ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("seqno", "SMALLINT"), ("dest_mmsi", "INTEGER"),
    ("retransmit", "BOOLEAN"),
]
_MMSI4 = [  # type 7 / 13 공통 (binary/safety ack)
    ("repeat", "SMALLINT"), ("mmsi", "INTEGER"),
    ("mmsi1", "INTEGER"), ("mmsiseq1", "SMALLINT"), ("mmsi2", "INTEGER"), ("mmsiseq2", "SMALLINT"),
    ("mmsi3", "INTEGER"), ("mmsiseq3", "SMALLINT"), ("mmsi4", "INTEGER"), ("mmsiseq4", "SMALLINT"),
]

# Msg 1 과 Msg 2 가 공유하는 SOTDMA 위치 보고 스키마. Msg 2(할당 모드 위치 보고)는
# 필드가 Msg 1 과 완전히 같고 Message ID 만 2 다 (ITU-R M.1371-5 §3.3.6: 할당 모드의
# Class A 는 Msg 1 대신 2 를 쓴다). comm state 도 같은 SOTDMA 19비트다.
_SOTDMA_POS = _POS_A + [("sync_state", "SMALLINT"), ("slot_timeout", "SMALLINT"),
                        ("sub_message", "INTEGER")]

TYPE_SCHEMAS = {
    1: _SOTDMA_POS,
    2: _SOTDMA_POS,
    3: _POS_A + [("sync_state", "SMALLINT"), ("slot_increment", "INTEGER"), ("num_slots", "SMALLINT"), ("keep_flag", "BOOLEAN")],
    4: _BASE_TIME + [("sync_state", "SMALLINT")],
    5: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("ais_version", "SMALLINT"), ("imo", "INTEGER"),
        ("callsign", "TEXT"), ("shipname", "TEXT"), ("ship_type", "SMALLINT"), ("to_bow", "SMALLINT"),
        ("to_stern", "SMALLINT"), ("to_port", "SMALLINT"), ("to_starboard", "SMALLINT"), ("epfd", "SMALLINT"),
        ("month", "SMALLINT"), ("day", "SMALLINT"), ("hour", "SMALLINT"), ("minute", "SMALLINT"),
        ("draught", "REAL"), ("destination", "TEXT"), ("dte", "BOOLEAN"),
    ],
    6: _ADDR_MSG + [("dac", "INTEGER"), ("fid", "INTEGER"), ("data", "BYTEA")],
    7: _MMSI4,
    8: [("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("dac", "INTEGER"), ("fid", "INTEGER"), ("data", "BYTEA")],
    9: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("alt", "INTEGER"), ("speed", "REAL"),
        ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"), ("course", "REAL"),
        ("second", "SMALLINT"), ("reserved_1", "INTEGER"), ("dte", "BOOLEAN"), ("assigned", "BOOLEAN"),
        ("raim", "BOOLEAN"), ("radio", "INTEGER"), ("sync_state", "SMALLINT"),
    ],
    10: [("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("dest_mmsi", "INTEGER")],
    11: _BASE_TIME + [("sync_state", "SMALLINT")],
    12: _ADDR_MSG + [("text", "TEXT")],
    13: _MMSI4,
    14: [("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("text", "TEXT")],
    15: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("mmsi1", "INTEGER"), ("type1_1", "SMALLINT"),
        ("offset1_1", "INTEGER"), ("type1_2", "SMALLINT"), ("offset1_2", "INTEGER"), ("mmsi2", "INTEGER"),
        ("type2_1", "SMALLINT"), ("offset2_1", "INTEGER"),
    ],
    18: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("reserved_1", "INTEGER"), ("speed", "REAL"),
        ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"), ("course", "REAL"),
        ("heading", "SMALLINT"), ("second", "SMALLINT"), ("reserved_2", "INTEGER"), ("cs", "BOOLEAN"),
        ("display", "BOOLEAN"), ("dsc", "BOOLEAN"), ("band", "BOOLEAN"), ("msg22", "BOOLEAN"),
        ("assigned", "BOOLEAN"), ("raim", "BOOLEAN"), ("radio", "INTEGER"), ("sync_state", "SMALLINT"),
    ],
    19: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("reserved_1", "INTEGER"), ("speed", "REAL"),
        ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"), ("course", "REAL"),
        ("heading", "SMALLINT"), ("second", "SMALLINT"), ("reserved_2", "INTEGER"), ("shipname", "TEXT"),
        ("ship_type", "SMALLINT"), ("to_bow", "SMALLINT"), ("to_stern", "SMALLINT"), ("to_port", "SMALLINT"),
        ("to_starboard", "SMALLINT"), ("epfd", "SMALLINT"), ("raim", "BOOLEAN"), ("dte", "BOOLEAN"),
        ("assigned", "BOOLEAN"),
    ],
    20: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"),
        ("offset1", "INTEGER"), ("number1", "INTEGER"), ("timeout1", "INTEGER"), ("increment1", "INTEGER"),
        ("offset2", "INTEGER"), ("number2", "INTEGER"), ("timeout2", "INTEGER"), ("increment2", "INTEGER"),
        ("offset3", "INTEGER"), ("number3", "INTEGER"), ("timeout3", "INTEGER"), ("increment3", "INTEGER"),
        ("offset4", "INTEGER"), ("number4", "INTEGER"), ("timeout4", "INTEGER"), ("increment4", "INTEGER"),
    ],
    # ── 제어 메시지 셋 (16 · 22 · 23) ──────────────────────────────
    # 원본(ais_real_analysis)에는 없다. 실해역 수집분에 이 셋이 안 나와서였는데,
    # 생성 데이터는 위협 1(비인가 제어)을 만들려고 이것들을 방출한다. 없으면
    # parse_row() 가 "미지원 msg_type=22" 로 버리고 요약이 ⚠ 불일치를 찍는다.
    # 컬럼 이름은 pyais 의 decode().asdict() 키와 같아야 한다 — 다르면 조용히 NULL.
    16: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"),
        ("mmsi1", "INTEGER"), ("offset1", "INTEGER"), ("increment1", "INTEGER"),
        ("mmsi2", "INTEGER"), ("offset2", "INTEGER"), ("increment2", "INTEGER"),
    ],
    22: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"),
        ("channel_a", "INTEGER"), ("channel_b", "INTEGER"),
        ("txrx", "SMALLINT"), ("power", "BOOLEAN"),
        ("ne_lon", "DOUBLE PRECISION"), ("ne_lat", "DOUBLE PRECISION"),
        ("sw_lon", "DOUBLE PRECISION"), ("sw_lat", "DOUBLE PRECISION"),
        ("dest1", "INTEGER"), ("dest2", "INTEGER"),
        ("addressed", "BOOLEAN"), ("band_a", "BOOLEAN"), ("band_b", "BOOLEAN"),
        ("zonesize", "SMALLINT"),
    ],
    23: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"),
        ("ne_lon", "DOUBLE PRECISION"), ("ne_lat", "DOUBLE PRECISION"),
        ("sw_lon", "DOUBLE PRECISION"), ("sw_lat", "DOUBLE PRECISION"),
        ("station_type", "SMALLINT"), ("ship_type", "SMALLINT"),
        ("txrx", "SMALLINT"), ("interval", "SMALLINT"), ("quiet", "SMALLINT"),
    ],
    21: [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("aid_type", "SMALLINT"), ("name", "TEXT"),
        ("accuracy", "BOOLEAN"), ("lon", "DOUBLE PRECISION"), ("lat", "DOUBLE PRECISION"),
        ("to_bow", "SMALLINT"), ("to_stern", "SMALLINT"), ("to_port", "SMALLINT"), ("to_starboard", "SMALLINT"),
        ("epfd", "SMALLINT"), ("second", "SMALLINT"), ("off_position", "BOOLEAN"), ("reserved_1", "INTEGER"),
        ("raim", "BOOLEAN"), ("virtual_aid", "BOOLEAN"), ("assigned", "BOOLEAN"),
        ("name_ext", "TEXT"), ("full_name", "TEXT"),
    ],
    "24a": [("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("partno", "SMALLINT"), ("shipname", "TEXT")],
    "24b": [
        ("repeat", "SMALLINT"), ("mmsi", "INTEGER"), ("partno", "SMALLINT"), ("ship_type", "SMALLINT"),
        ("vendorid", "TEXT"), ("model", "SMALLINT"), ("serial", "INTEGER"), ("callsign", "TEXT"),
        ("to_bow", "SMALLINT"), ("to_stern", "SMALLINT"), ("to_port", "SMALLINT"), ("to_starboard", "SMALLINT"),
    ],
}

_VSI_KEYS = ["vsi_ui", "vsi_link", "vsi_hour", "vsi_minute", "vsi_second",
             "vsi_slot", "vsi_rssi", "vsi_snr"]


def table_name(key) -> str:
    return f"ais_msg_{key}"


def all_tables() -> list[str]:
    return [table_name(k) for k in TYPE_SCHEMAS]


# 타입 테이블 20개를 UNION ALL 로 묶은 대시보드용 뷰. 이 뷰가 테이블을 참조하므로
# 테이블을 DROP 하려면 먼저 내려야 하고, 재생성 후 다시 만들어줘야 한다.
VIEW_NAME = "v_vsi"

# 원본은 dashboard/sql/create_vsi_view.sql 을 읽었다. 여기서는 TYPE_SCHEMAS 에서
# 조립한다 — 타입을 추가할 때(16·22·23) 뷰가 자동으로 따라오고, 손으로 고친 SQL 과
# 어긋날 일이 없다.
VIEW_COLS = ["source_id", "recv_time", "mmsi", "vsi_rssi", "vsi_snr",
             "vsi_hour", "vsi_minute", "vsi_second", "vsi_slot"]


# ── DDL ─────────────────────────────────────────────────────────────
def drop_tables(cur) -> None:
    """타입 테이블 전부 DROP. ais_messages 를 향한 FK 도 함께 사라진다.

    v_vsi 뷰가 이 테이블들에 의존하므로 먼저 내린다. CASCADE 로 한 번에 지우지 않는
    이유는, 그러면 뷰가 조용히 사라져 대시보드가 빈 화면을 보게 되기 때문이다.
    아래 create_view() 로 반드시 되살린다.
    """
    cur.execute(f"DROP VIEW IF EXISTS {VIEW_NAME}")
    for tbl in all_tables():
        cur.execute(f"DROP TABLE IF EXISTS {tbl}")


def create_view(cur) -> None:
    """타입별 테이블 전부를 UNION ALL 로 묶은 v_vsi 재생성.

    site_id·sentence_type 은 원문(ais_messages)에만 있으므로 union 을 감싸고 한 번만
    조인한다. msg_type 은 테이블 이름에서 나오므로 리터럴로 박는다("24a"→24).
    """
    parts = []
    for key in TYPE_SCHEMAS:
        num = 24 if str(key).startswith("24") else int(key)
        cols = ", ".join(VIEW_COLS)
        parts.append(f"SELECT {cols}, {num} AS msg_type FROM {table_name(key)}")
    union = "\n  UNION ALL ".join(parts)
    cur.execute(f"""
        CREATE OR REPLACE VIEW {VIEW_NAME} AS
        SELECT u.*, m.site_id, m.sentence_type,
               split_part(m.ais_raw, ',', 5) AS channel
        FROM ({union}) u
        JOIN {S.RAW_TABLE} m ON m.id = u.source_id
    """)
    print(f"  {VIEW_NAME} 뷰 재생성 (타입 {len(parts)}개)")


def _create_one(cur, tbl: str, cols: list, ref: str) -> None:
    """타입 테이블 하나. ref 는 source_id 가 가리키는 원문 층 테이블 이름이다."""
    col_defs = ",\n    ".join(f"{n} {t}" for n, t in (COMMON_COLS + cols))
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {tbl} (
            id BIGSERIAL PRIMARY KEY,
            {col_defs},
            FOREIGN KEY (source_id) REFERENCES {ref}(id)
        );
        CREATE INDEX IF NOT EXISTS idx_{tbl}_recv_time ON {tbl} (recv_time);
        CREATE INDEX IF NOT EXISTS idx_{tbl}_mmsi      ON {tbl} (mmsi);
        -- FK 대상 조회용. 없으면 원문 층에서 DELETE 할 때 FK 검사가 행마다
        -- 이 테이블을 통째로 훑는다 — 실제로 부모 645k행 삭제가 시간 단위로 걸렸다.
        CREATE INDEX IF NOT EXISTS idx_{tbl}_source_id ON {tbl} (source_id);
    """)


def create_tables(cur) -> None:
    for key, cols in TYPE_SCHEMAS.items():
        _create_one(cur, table_name(key), cols, S.RAW_TABLE)


# ── 파싱 ────────────────────────────────────────────────────────────
def parse_vsi_fields(vsi):
    try:
        parts = vsi.split(",")
        toa = parts[3]
        return {
            "vsi_ui": int(parts[1]),
            "vsi_link": int(parts[2]),
            "vsi_hour": int(toa[0:2]),
            "vsi_minute": int(toa[2:4]),
            "vsi_second": float(toa[4:]),
            "vsi_slot": int(parts[4]),
            "vsi_rssi": int(parts[5]),
            "vsi_snr": int(parts[6].split("*")[0]),
        }
    except Exception:
        return {k: None for k in _VSI_KEYS}


def parse_comm_state(radio, msg_type):
    r = int(radio)
    sync_state = (r >> 17) & 0x3
    if msg_type in (1, 2):                 # Msg 2 는 Msg 1 과 같은 SOTDMA comm state
        return {"sync_state": sync_state, "slot_timeout": (r >> 14) & 0x7, "sub_message": r & 0x3FFF}
    if msg_type == 3:
        return {"sync_state": sync_state, "slot_increment": (r >> 5) & 0x1FFF,
                "num_slots": (r >> 2) & 0x7, "keep_flag": bool(r & 0x1)}
    return {"sync_state": sync_state}


def normalize(v):
    """pyais Enum(IntEnum/FloatEnum) 값을 순수 파이썬 primitive 로 변환."""
    return v.value if isinstance(v, enum.Enum) else v


def parse_row(source_id, recv_time, ais_raw, vsi_raw):
    """한 행(ais_messages) → (table_key, row_dict) 또는 실패 시 (None, 에러메시지)."""
    try:
        parts = [p.encode() for p in ais_raw.split("|")]
        decoded = {k: normalize(v) for k, v in decode(*parts).asdict().items()}
    except Exception as e:
        return None, str(e)

    msg_type = decoded.get("msg_type")
    if msg_type == 24:
        table_key = "24a" if decoded.get("partno") == 0 else "24b"
    else:
        table_key = msg_type

    schema = TYPE_SCHEMAS.get(table_key)
    if schema is None:
        return None, f"미지원 msg_type={msg_type}"

    row = {"source_id": source_id, "recv_time": recv_time}
    row.update(parse_vsi_fields(vsi_raw) if vsi_raw else {k: None for k in _VSI_KEYS})
    for col, _ in schema:
        row[col] = decoded.get(col)
    if msg_type in (1, 2, 3, 4, 9, 11, 18) and "radio" in decoded:
        row.update(parse_comm_state(decoded["radio"], msg_type))
    return table_key, row


def parse(conn, src_files: list[str] | None = None) -> dict:
    """ais_messages 를 읽어 타입별 테이블에 적재.

    src_files 를 주면 그 파일들에서 온 행만 파싱한다(업데이트 모드).
    None 이면 전체(재적재 모드). ais_raw 가 없는 행(VSI 단독)은 디코딩 대상이 아니라 건너뛴다.
    """
    where, params = "ais_raw IS NOT NULL", []
    if src_files is not None:
        if not src_files:
            return dict(processed=0, inserted=0, failed=0, counts={})
        where += " AND src_file = ANY(%s)"
        params = [list(src_files)]

    col_order = {k: [c for c, _ in (COMMON_COLS + cols)] for k, cols in TYPE_SCHEMAS.items()}
    buffers, counts, failures = defaultdict(list), defaultdict(int), []
    t0, n = time.time(), 0

    def flush(key):
        if not buffers[key]:
            return
        cols = col_order[key]
        values = [tuple(r.get(c) for c in cols) for r in buffers[key]]
        with conn.cursor() as wcur:
            execute_values(wcur, f"INSERT INTO {table_name(key)} ({', '.join(cols)}) VALUES %s",
                           values, page_size=5000)
        counts[key] += len(buffers[key])
        buffers[key].clear()

    # 서버사이드 커서로 스트리밍 — 93만 행을 한 번에 메모리에 올리지 않는다.
    with conn.cursor(name="ais_reader") as read_cur:
        read_cur.itersize = 20000
        read_cur.execute(
            f"SELECT id, recv_time, ais_raw, vsi_raw FROM ais_messages WHERE {where} ORDER BY id",
            params or None)
        for source_id, recv_time, ais_raw, vsi_raw in read_cur:
            key, result = parse_row(source_id, recv_time, ais_raw, vsi_raw)
            n += 1
            if key is None:
                failures.append((source_id, result))
            else:
                buffers[key].append(result)
                if len(buffers[key]) >= 5000:
                    flush(key)
            if n % 200000 == 0:
                print(f"    파싱 진행 {n:,}행 ({time.time() - t0:.0f}s)")

    for key in list(buffers):
        flush(key)

    print(f"  파싱 {n:,}행 → 적재 {sum(counts.values()):,}행, "
          f"실패 {len(failures)}건 ({time.time() - t0:.0f}s)")
    if failures:
        print("    실패 샘플:", failures[:3])
    return dict(processed=n, inserted=sum(counts.values()),
                failed=len(failures), counts=dict(counts))


# ══════════════════════════════════════════════════════════════════════
#  ASM (!ABADM) — asm_messages → asm_msg_1 · _3 · _5 · _7
# ══════════════════════════════════════════════════════════════════════
# pyais 는 ASM 을 모른다. AIS 와 페이로드 구조가 통째로 다르기 때문이다 —
# Message ID 부터 4비트고(AIS 는 6비트), 뒤따르는 필드도 겹치지 않는다.
# 그래서 비트를 직접 센다. <b>정답은 생성기의 AsmMessages.java 다</b>:
#
#   Msg 1  ID4 · RT1 · SES2 · RSV6 · SRC32 · CNT11 · CS38 · PAD2  [ · ASMID16 ]
#   Msg 3  Msg 1 과 같고 SRC32 뒤에 DEST32 가 더 붙는다 (헤더 128비트)
#   Msg 5  ID4 · RT1 · SES2 · RSV6 · SRC32 · DEST32 · ACK16 · CQ8
#   Msg 7  ID4 · RT1 · SES2 · RSV6 · SRC32 · 4×(OFF12 · NUM4 · TO3 · INC11)
#
# ASM Identifier 16비트는 <b>체인의 첫 블록에만</b> 실린다(Table 27 주석).
# 그래서 comm state 를 먼저 풀어 Block ID 를 얻은 뒤 0 일 때만 읽는다.
# comm state 자체는 ASMID 앞의 고정 위치라 이 분기와 무관하게 항상 읽힌다.

ASM_TABLE_PREFIX = "asm_msg_"

# comm state 38비트를 편 것 (MitdmaCommState, Table 20). 누적 참조 해석
# (SI2 의 기준이 SI1 이 가리킨 자리)은 <b>여기서 하지 않는다</b> — AIS 쪽에서
# slot_timeout·sub_message 를 날것으로만 두는 것과 같은 이유다. 예고 슬롯을
# 풀어 넣으면 판정 로직이 적재기로 새고, 규칙이 바뀔 때 DB 를 다시 만들어야 한다.
_CS_COLS = [
    ("comm_state", "BIGINT"),        # 38비트 날것. manifest 의 asm_comm_state 와 같은 값
    ("tbc", "SMALLINT"),             # Total Blocks in Chain. 0 은 '주기 방송 모드'다
    ("block_id", "SMALLINT"),
    ("si1", "SMALLINT"), ("ns1", "SMALLINT"),
    ("si2", "SMALLINT"), ("ns2", "SMALLINT"),
    ("si3", "SMALLINT"), ("ns3", "SMALLINT"),
]

ASM_SCHEMAS = {
    # Scheduled Broadcast — 체인·침묵시간·예고불일치의 주 무대
    1: [("mmsi", "INTEGER"), ("retransmit", "BOOLEAN"), ("session_id", "SMALLINT"),
        ("data_count", "INTEGER")] + _CS_COLS + [("asm_id", "INTEGER")],
    # Scheduled Individual Addressed — 꼬리에 ACK 슬롯을 예약한다
    3: [("mmsi", "INTEGER"), ("dest_mmsi", "INTEGER"), ("retransmit", "BOOLEAN"),
        ("session_id", "SMALLINT"), ("data_count", "INTEGER")] + _CS_COLS
       + [("asm_id", "INTEGER")],
    # Acknowledgment — comm state 가 없어 스스로 체인을 못 만든다
    5: [("mmsi", "INTEGER"), ("dest_mmsi", "INTEGER"), ("retransmit", "BOOLEAN"),
        ("session_id", "SMALLINT"),
        ("ack_mask", "INTEGER"),          # <b>1 = 실패</b>다. 직관과 반대
        ("channel_quality", "SMALLINT")],
    # ASM Data link management — AIS Msg 20 에 대응. 예약 침범 판정의 기준선
    7: [("mmsi", "INTEGER")] + [
        (f"{name}{i}", typ)
        for i in range(1, 5)
        for name, typ in (("offset", "INTEGER"), ("number", "SMALLINT"),
                          ("timeout", "SMALLINT"), ("increment", "INTEGER"))
    ],
}


def asm_table_name(key) -> str:
    return f"{ASM_TABLE_PREFIX}{key}"


def asm_all_tables() -> list[str]:
    return [asm_table_name(k) for k in ASM_SCHEMAS]


def create_asm_tables(cur) -> None:
    for key, cols in ASM_SCHEMAS.items():
        _create_one(cur, asm_table_name(key), cols, S.ASM_TABLE)


def drop_asm_tables(cur) -> None:
    """ASM 타입 테이블 전부 DROP. asm_messages 를 향한 FK 도 함께 사라진다."""
    for tbl in asm_all_tables():
        cur.execute(f"DROP TABLE IF EXISTS {tbl}")


class _Bits:
    """6-bit armoring 을 푼 페이로드를 MSB 부터 순서대로 읽는다.

    fill 을 빼고 유효 비트만 남긴다 — 안 빼면 마지막 필드에 패딩이 섞여 들어간다.
    """

    def __init__(self, payload: str, fill: int):
        v = 0
        for ch in payload:
            x = ord(ch) - 48
            if x > 39:                    # armoring 이 48–87, 96–119 두 구간을 쓴다
                x -= 8
            v = (v << 6) | (x & 0x3F)
        self.width = len(payload) * 6 - fill
        self.v = v >> fill                # 뒤쪽 패딩 fill 비트를 버린다
        self.pos = 0

    def take(self, n: int) -> int:
        if self.pos + n > self.width:
            raise ValueError(f"비트가 모자란다: {self.pos}+{n} > {self.width}")
        shift = self.width - self.pos - n
        self.pos += n
        return (self.v >> shift) & ((1 << n) - 1)

    def remaining(self) -> int:
        return self.width - self.pos


def asm_payload(asm_raw: str) -> _Bits:
    """'!ABADM,1,1,3,A,<payload>,<fill>*XX' → 비트 리더.

    멀티파트는 '|' 로 이어 붙어 있다. 각 파트의 payload 를 순서대로 잇고 fill 은
    <b>마지막 파트의 것만</b> 쓴다 (앞 파트는 6의 배수로 꽉 차 있다).
    """
    payload, fill = "", 0
    for part in asm_raw.split("|"):
        p = part.split(",")
        payload += p[5]
        fill = int(p[6].split("*")[0])
    return _Bits(payload, fill)


def parse_asm_comm_state(b: _Bits) -> dict:
    """38비트 MITDMA comm state → 컬럼 dict. 날것(comm_state)도 함께 남긴다."""
    raw = b.take(38)
    return {
        "comm_state": raw,
        "tbc":      (raw >> 34) & 0xF,
        "block_id": (raw >> 30) & 0xF,
        "si1":      (raw >> 22) & 0xFF, "ns1": (raw >> 20) & 0x3,
        "si2":      (raw >> 12) & 0xFF, "ns2": (raw >> 10) & 0x3,
        "si3":      (raw >> 2)  & 0xFF, "ns3": raw & 0x3,
    }


def parse_asm_row(source_id, recv_time, asm_raw, vsi_raw):
    """asm_messages 한 행 → (msg_type, row_dict) 또는 실패 시 (None, 에러메시지)."""
    try:
        b = asm_payload(asm_raw)
        msg_type = b.take(4)
        if msg_type not in ASM_SCHEMAS:
            return None, f"미지원 ASM msg_type={msg_type}"

        row = {"source_id": source_id, "recv_time": recv_time}
        row.update(parse_vsi_fields(vsi_raw) if vsi_raw else {k: None for k in _VSI_KEYS})

        # 네 종류가 여기까지는 같은 헤더다. Msg 7 은 이 셋이 규격상 항상 0 이라
        # 컬럼으로 두지 않지만, 비트는 읽어서 위치를 넘겨야 한다.
        row["retransmit"] = bool(b.take(1))
        row["session_id"] = b.take(2)
        b.take(6)                                   # Reserved
        row["mmsi"] = b.take(32)                    # Source ID

        if msg_type == 7:
            # 예약 블록 4개. AIS Msg 20 과 같은 자리지만 폭이 다르다(12/4/3/11).
            for i in range(1, 5):
                row[f"offset{i}"]    = b.take(12)
                row[f"number{i}"]    = b.take(4)
                row[f"timeout{i}"]   = b.take(3)
                row[f"increment{i}"] = b.take(11)
            return msg_type, row

        if msg_type in (3, 5):
            row["dest_mmsi"] = b.take(32)

        if msg_type == 5:
            row["ack_mask"] = b.take(16)
            row["channel_quality"] = b.take(8)
            return msg_type, row

        row["data_count"] = b.take(11)
        row.update(parse_asm_comm_state(b))
        b.take(2)                                   # Padding
        # ASM Identifier 는 첫 블록(Block ID = 0)에만 실린다
        row["asm_id"] = b.take(16) if row["block_id"] == 0 and b.remaining() >= 16 else None
        return msg_type, row
    except Exception as e:
        return None, str(e)


def parse_asm(conn, src_files: list[str] | None = None) -> dict:
    """asm_messages 를 읽어 asm_msg_* 에 적재. parse() 와 같은 구조·같은 규약이다."""
    where, params = "asm_raw IS NOT NULL", []
    if src_files is not None:
        if not src_files:
            return dict(processed=0, inserted=0, failed=0, counts={})
        where += " AND src_file = ANY(%s)"
        params = [list(src_files)]

    col_order = {k: [c for c, _ in (COMMON_COLS + cols)] for k, cols in ASM_SCHEMAS.items()}
    buffers, counts, failures = defaultdict(list), defaultdict(int), []
    t0, n = time.time(), 0

    def flush(key):
        if not buffers[key]:
            return
        cols = col_order[key]
        values = [tuple(r.get(c) for c in cols) for r in buffers[key]]
        with conn.cursor() as wcur:
            execute_values(wcur,
                           f"INSERT INTO {asm_table_name(key)} ({', '.join(cols)}) VALUES %s",
                           values, page_size=5000)
        counts[key] += len(buffers[key])
        buffers[key].clear()

    with conn.cursor(name="asm_reader") as read_cur:
        read_cur.itersize = 20000
        read_cur.execute(
            f"SELECT id, recv_time, asm_raw, vsi_raw FROM {S.ASM_TABLE} "
            f"WHERE {where} ORDER BY id", params or None)
        for source_id, recv_time, asm_raw, vsi_raw in read_cur:
            key, result = parse_asm_row(source_id, recv_time, asm_raw, vsi_raw)
            n += 1
            if key is None:
                failures.append((source_id, result))
            else:
                buffers[key].append(result)
                if len(buffers[key]) >= 5000:
                    flush(key)

    for key in list(buffers):
        flush(key)

    if n:
        print(f"  ASM 파싱 {n:,}행 → 적재 {sum(counts.values()):,}행, "
              f"실패 {len(failures)}건 ({time.time() - t0:.0f}s)")
        if failures:
            print("    실패 샘플:", failures[:3])
    return dict(processed=n, inserted=sum(counts.values()),
                failed=len(failures), counts=dict(counts))
