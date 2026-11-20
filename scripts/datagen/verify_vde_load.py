#!/usr/bin/env python3
"""관문 B (VDE) — DB `vde_messages` 행 = 정답지의 site 1 수신 행, 100 % 일치해야 통과.

    ./venv/Scripts/python.exe scripts/datagen/verify_vde_load.py ds_025 ds_026 …

조인 키 (mmsi, frame, vsi_slot, leg). frame 은 UTC 분(정답지)과 DB vsi_utc 의 분.
키 일치 뒤에 내용도 본다 — 디코드한 메시지 종류·수신 국·Link ID·RSSI·SNR 이 manifest 와 같은가,
CRC 가 전부 통과인가. 하나라도 어긋나면 exit 1.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

TRUTH_DIR = ROOT / "output" / "datagen" / "truth_vde"
KEY = ["mmsi", "frame", "vsi_slot", "leg"]


def check(run: str, conn) -> bool:
    t = pd.read_parquet(TRUTH_DIR / f"{run}.parquet")
    t = t[(t.site_id == 1) & t.received.astype(bool)].copy()
    db = pd.read_sql("SELECT mmsi, date_trunc('minute', vsi_utc) AS frame, vsi_slot, leg, msg_types, dest_mmsi,"
                     " link_id, vsi_rssi, vsi_snr, crc_ok, decode_error FROM vde_messages WHERE src_file = %(s)s",
                     conn, params={"s": f"{run}.vde"})
    db["frame"] = pd.to_datetime(db["frame"])
    t["frame"] = pd.to_datetime(t["frame"])
    for d in (t, db):
        d["mmsi"] = d["mmsi"].astype("int64")
        d["vsi_slot"] = d["vsi_slot"].astype("int64")
    ok = True
    dup_t = int(t.duplicated(KEY).sum()); dup_d = int(db.duplicated(KEY).sum())
    m = db.merge(t, on=KEY, how="outer", suffixes=("_db", "_tr"), indicator=True)
    only_db = int((m._merge == "left_only").sum()); only_tr = int((m._merge == "right_only").sum())
    both = m[m._merge == "both"]
    bad_types = int((both.msg_types_db.fillna("") != both.msg_types_tr.fillna("").astype(str)).sum())
    bad_dst = int((both.dest_mmsi.astype("int64") != both.destination_mmsi.astype("int64")).sum())
    bad_link = int((both.link_id_db.astype(int) != both.link_id_tr.astype(int)).sum())
    def _neq(a, b):
        # ESI 문장은 RSSI·SNR 을 정수로 싣는다(생성기 TempVdeSentenceFormatter.whole = Math.round). manifest 값은
        # 소수 — 문장 값 = round(manifest) 인지 본다(Java Math.round = 반올림, .5 는 위로).
        a = pd.to_numeric(a, errors="coerce"); b = np.floor(pd.to_numeric(b, errors="coerce") + 0.5)
        return int((~(np.isclose(a, b, atol=1e-6) | (a.isna() & b.isna()))).sum())
    bad_rssi = _neq(both.vsi_rssi_db, both.vsi_rssi_tr)
    bad_snr = _neq(both.vsi_snr_db, both.vsi_snr_tr)
    crc = int((~db.crc_ok).sum()); dec = int(db.decode_error.notna().sum())
    rate = len(both) / max(len(t), 1) * 100
    print(f"{run}: 정답지 site1 수신 {len(t):,} · DB {len(db):,} · 키 일치 {len(both):,} ({rate:.3f} %)")
    for name, v in [("DB 에만", only_db), ("정답지에만", only_tr), ("키 중복(정답지)", dup_t), ("키 중복(DB)", dup_d),
                    ("메시지 종류 불일치", bad_types), ("수신 국 불일치", bad_dst), ("Link ID 불일치", bad_link),
                    ("RSSI 불일치", bad_rssi), ("SNR 불일치", bad_snr), ("CRC 실패", crc), ("디코드 실패", dec)]:
        mark = "✓" if v == 0 else "✗"
        if v:
            ok = False
        print(f"   {mark} {name:16s} {v:,}")
    if not ok:
        print(both[both.msg_types_db.fillna("") != both.msg_types_tr.fillna("").astype(str)][
            KEY + ["msg_types_db", "msg_types_tr"]].head(5).to_string())
    return ok


def main() -> int:
    runs = sys.argv[1:]
    if not runs:
        print(__doc__)
        return 2
    conn = dbconf.connect()
    good = all([check(r, conn) for r in runs])
    conn.close()
    print("\n관문 B (VDE)", "통과" if good else "실패")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
