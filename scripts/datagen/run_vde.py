#!/usr/bin/env python3
"""VDE 엔진을 생성 데이터에 돌린다 — VDE-TER 위배 기준 5코드.

    ./venv/Scripts/python.exe scripts/datagen/run_vde.py ds_025 ds_026 …

산출 (output/datagen/vde/<벌>/)
  vde_df.parquet      행별 판정 (메타 + 코드별 bool · _kind · _hold + 증거 측정값)
  vde_events.parquet  판정 1건 = 1행 (mmsi · vsi_time · code · kind)

AIS `run_threat.py`·ASM `run_asm.py` 와 같은 산출 규약이다. 벌마다 따로 두는 이유: VDE 는 벌 9개를
각각 채점·학습표로 쓴다(ASM 은 한 벌만 돌렸다). SHORE_SPOOF:RSSI 문턱은 `output/datagen/vde/rssi_thr.json`
(학습 8벌 잔차 분포로 `vde_rssi_thr.py` 가 정한 값)이 있으면 그것을 쓴다.
"""
from __future__ import annotations

import argparse
import json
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
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

from aisint.engines.vde import data, rules  # noqa: E402

OUT = ROOT / "output" / "datagen" / "vde"
META = ["id", "site_id", "src_file", "recv_time", "vsi_time", "frame", "vsi_slot", "abs_slot", "leg",
        "physical_channel", "lc_sent", "link_id", "vsi_rssi", "vsi_snr", "crc_ok", "decode_error",
        "msg_types", "mmsi", "dest_mmsi"]


def rssi_thr() -> dict:
    p = OUT / "rssi_thr.json"
    if p.exists():
        j = json.loads(p.read_text(encoding="utf-8"))
        return {"spoof_rssi_db": float(j["spoof_rssi_db"]),
                "spoof_rssi_db_by_station": j.get("spoof_rssi_db_by_station")}
    return {}


def run_one(run: str, thr: dict) -> pd.DataFrame:
    src = f"{run}.vde"
    df = data.load([src])
    if df.empty:
        print(f"✖ {run}: VDE 행이 없다 — load_vde_raw.py 로 먼저 적재")
        return df
    ctx = data.load_context([src])
    detail: dict = {}
    flags = rules.detect_all(df, ctx, thr=thr, detail=detail)
    out = pd.concat([df[META], flags], axis=1)
    out["function"] = detail.get("function")
    out["map_lc"] = detail.get("map_lc")
    for k in ("in_txlog", "txlog_gap", "rssi_resid", "shore_rows"):
        if k in detail:
            out[k] = detail[k]
    d = OUT / run
    d.mkdir(parents=True, exist_ok=True)
    out.to_parquet(d / "vde_df.parquet", index=False)
    ev = []
    for c in rules.CODES:
        h = out[out[c]]
        if len(h):
            ev.append(pd.DataFrame({"mmsi": h.mmsi, "vsi_time": h.vsi_time, "frame": h.frame,
                                    "vsi_slot": h.vsi_slot, "leg": h.leg, "code": c, "kind": h[f"{c}_kind"]}))
    events = (pd.concat(ev, ignore_index=True) if ev
              else pd.DataFrame(columns=["mmsi", "vsi_time", "frame", "vsi_slot", "leg", "code", "kind"]))
    events.to_parquet(d / "vde_events.parquet", index=False)
    print(f"\n{run}: {len(df):,}행 · 송신 기록 {len(ctx['txlog']):,} · 빠진 구간 {len(ctx['txlog_gaps']):,}")
    print(f"  {'코드':18s} {'양성':>8s} {'보류':>7s} {'송신국':>6s}  종류")
    for c in rules.CODES:
        n = int(out[c].sum()); h = int(out[f"{c}_hold"].notna().sum())
        v = out.loc[out[c], "mmsi"].nunique()
        kinds = out.loc[out[c], f"{c}_kind"].value_counts().to_dict()
        print(f"  {c:18s} {n:>8,} {h:>7,} {v:>6,}  {kinds}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--rssi-db", type=float, default=None, help="SHORE_SPOOF:RSSI 문턱 덮어쓰기(dB)")
    a = ap.parse_args()
    print(f"DB   {dbconf.describe()}")
    thr = rssi_thr()
    if a.rssi_db is not None:
        thr["spoof_rssi_db"] = a.rssi_db
    print(f"RSSI 문턱 {thr.get('spoof_rssi_db', rules.THRESHOLDS['spoof_rssi_db'])} dB"
          f" ({'rssi_thr.json' if (OUT / 'rssi_thr.json').exists() else '기본 자리값'})")
    for r in a.runs:
        run_one(r, thr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
