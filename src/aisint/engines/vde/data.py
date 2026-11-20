"""VDE 판정 전용 조회 — `vde_messages` + 해안국 송신 기록(`vde_shore_txlog`·`_gaps`).

AIS 쪽 `threat/data.py`·ASM 쪽 `asm/data.py` 와 갈라 둔다(메시지 번호 체계가 겹친다).
디코드는 적재기(`scripts/datagen/load_vde_raw.py`)가 `aisint.vde.decode` 로 한 번 해서 열·JSON 으로
넣어 두었다 — 여기서는 읽기만 한다. 시각은 둘 다 들고 온다:

- `recv_time` : KST naive (AIS·ASM 표와 같은 축 — 화면·창 자르기용)
- `vsi_time`  : UTC naive (ESI 시각 + 날짜). 판정·정답지 조인은 이 축(정답지 frame 이 UTC)
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from ..rulebase.db import get_engine

TABLE = "vde_messages"
TXLOG = "vde_shore_txlog"
GAPS = "vde_shore_txlog_gaps"

_SQL = f"""
SELECT id, site_id, src_file, recv_time, vsi_utc AS vsi_time,
       date_trunc('minute', vsi_utc) AS frame, vsi_slot, abs_slot, leg, physical_channel,
       lc_sent, link_id, vsi_rssi, vsi_snr, packet_hex, crc_ok, decode_error,
       msg_types, mmsi, dest_mmsi, messages
  FROM {TABLE}
 {{where}}
 ORDER BY abs_slot, leg, mmsi
"""


def _exists(conn, name: str) -> bool:
    return conn.execute(text("SELECT to_regclass(:n)"), {"n": name}).scalar() is not None


def load(src_files: list[str] | None = None, site_id: int | None = 1) -> pd.DataFrame:
    """DB → VDE 판정용 표. src_files 를 주면 그 벌만(예: ["ds_025.vde"]). 테이블이 없으면 빈 표."""
    conds, params = [], {}
    if src_files:
        conds.append("src_file = ANY(:f)")
        params["f"] = list(src_files)
    if site_id is not None:
        conds.append("site_id = :s")
        params["s"] = site_id
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    with get_engine().connect() as conn:
        if not _exists(conn, TABLE):
            return pd.DataFrame()
        df = pd.read_sql(text(_SQL.format(where=where)), conn, params=params)
    for c in ("recv_time", "vsi_time", "frame"):
        df[c] = pd.to_datetime(df[c])
    df["messages"] = df["messages"].map(lambda v: v if isinstance(v, list) else ([] if v is None else v))
    return df


def load_txlog(src_files: list[str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """해안국 송신 기록과 빠진 구간. 없으면 빈 표 둘."""
    where = "WHERE src_file = ANY(:f)" if src_files else ""
    params = {"f": list(src_files)} if src_files else {}
    with get_engine().connect() as conn:
        log = (pd.read_sql(text(f"SELECT station_mmsi, abs_slot, utc, leg, function, msg_types, packet_sha256, "
                                f"src_file FROM {TXLOG} {where}"), conn, params=params)
               if _exists(conn, TXLOG) else pd.DataFrame())
        gaps = (pd.read_sql(text(f"SELECT station_mmsi, start_utc, end_utc, src_file FROM {GAPS} {where}"),
                            conn, params=params)
                if _exists(conn, GAPS) else pd.DataFrame())
    for c in ("start_utc", "end_utc"):
        if c in gaps.columns:
            gaps[c] = pd.to_datetime(gaps[c])
    return log, gaps


def load_context(src_files: list[str] | None = None) -> dict:
    """판정 문맥 — 화이트리스트 · site 1 좌표 · 송신 기록 · 빠진 구간."""
    from ..threat.data import load_sites
    from ..threat.whitelist import load_whitelist
    ctx: dict = {"whitelist": load_whitelist()}
    sites = load_sites()
    if sites is not None and (sites.site_id == 1).any():
        s1 = sites[sites.site_id == 1].iloc[0]
        ctx["site1"] = (float(s1.lat), float(s1.lon))
    ctx["txlog"], ctx["txlog_gaps"] = load_txlog(src_files)
    return ctx
