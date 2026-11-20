#!/usr/bin/env python3
"""ASM ML 증거용 AIS 자료를 한 번 뽑아 둔다 (A8, 2026-11-18) — DB 읽기만.

    ./venv/Scripts/python.exe scripts/datagen/asm_ais_evidence.py

산출 (output/datagen/asm/)
  _ais_slots.parquet   AIS 가 점유한 (frame, vsi_slot) + 그 칸 AIS 행 수 — 전 수신소, Msg 1·3·4·20
                       (ASM 엔진 `data.load_ais_slots()` 와 같은 메시지·같은 시각 식. SLOT_INTRUSION_AIS 증거)
  _ais_rssi.parquet    site 1 AIS 위치 보고의 (mmsi, vsi_time, vsi_rssi) — Msg 1·2·3·18 (SPOOF_ASM_RSSI 증거)

창 = ds_025~033 (KST 2020-03-31 08:00 ~ 2020-04-09 10:00, 앞뒤 1 시간 여유). 엔진의 전 테이블 조회(약 1 시간)를
되풀이하지 않으려고 recv_time 색인으로 그 창만 읽는다. 엔진 본체는 건드리지 않는다(시각 식만 같은 것을 쓴다).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]), AIS_DB_USER=_dsn["user"],
                  AIS_DB_PASSWORD=_dsn["password"], AIS_DB_NAME=_dsn["dbname"])

from sqlalchemy import text  # noqa: E402

from aisint.engines.asm.data import _VSI_TIME  # noqa: E402  (같은 시각 식)
from aisint.engines.rulebase.db import get_engine  # noqa: E402

OUT = ROOT / "output" / "datagen" / "asm"
SINCE, UNTIL = "2020-03-31 08:00", "2020-04-09 10:00"


def _have(conn, n: str) -> bool:
    return conn.execute(text(f"SELECT to_regclass('{n}')")).scalar() is not None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(f"DB   {dbconf.describe()} · 창 {SINCE} ~ {UNTIL} (KST recv_time)")
    w = "t.recv_time >= :s AND t.recv_time < :u"
    with get_engine().connect() as conn:
        slot_br = " UNION ALL ".join(
            f"SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_{n} t WHERE {w}"
            for n in (1, 3, 4, 20) if _have(conn, f"ais_msg_{n}"))
        q1 = f"""SELECT date_trunc('minute', {_VSI_TIME}) AS frame, t.vsi_slot, count(*) AS n_ais
                 FROM ({slot_br}) t WHERE t.vsi_slot IS NOT NULL GROUP BY 1, 2"""
        slots = pd.read_sql(text(q1), conn, params={"s": SINCE, "u": UNTIL})
        rssi_br = " UNION ALL ".join(
            f"SELECT source_id, mmsi, recv_time, vsi_hour, vsi_minute, vsi_second, vsi_rssi FROM ais_msg_{n} t WHERE {w}"
            for n in (1, 2, 3, 18) if _have(conn, f"ais_msg_{n}"))
        q2 = f"""SELECT t.mmsi, {_VSI_TIME} AS vsi_time, t.vsi_rssi
                 FROM ({rssi_br}) t JOIN ais_messages m ON m.id = t.source_id
                 WHERE m.site_id = 1 AND t.vsi_rssi IS NOT NULL"""
        rssi = pd.read_sql(text(q2), conn, params={"s": SINCE, "u": UNTIL})
    slots["frame"] = pd.to_datetime(slots["frame"])
    rssi["vsi_time"] = pd.to_datetime(rssi["vsi_time"])
    OUT.mkdir(parents=True, exist_ok=True)
    slots.to_parquet(OUT / "_ais_slots.parquet", index=False)
    rssi.sort_values(["mmsi", "vsi_time"]).to_parquet(OUT / "_ais_rssi.parquet", index=False)
    print(f"AIS 점유 칸 {len(slots):,} · site 1 AIS 세기 {len(rssi):,}행 ({rssi.mmsi.nunique():,}척) → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
