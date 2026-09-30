#!/usr/bin/env python3
"""ASM 엔진을 생성 데이터에 돌린다 — VDE-ASM 위배 기준 6종.

    AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_asm.py

산출 (output/datagen/)
  asm_df.parquet      행별 판정 (메타 + 코드별 bool)
  asm_events.parquet  판정 1건 = 1행 (mmsi · vsi_time · code)

AIS 쪽 `run_threat.py` 와 같은 모양·같은 산출 규약이다. 파일을 따로 두는 이유는
읽는 테이블이 다르고(`asm_messages`·`asm_msg_*`), ASM 을 안 켠 벌에서는 그냥
0행으로 끝나야 하기 때문이다 — AIS 판정 경로에 조건을 더하지 않는다.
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
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

from aisint.engines.asm import data, rules  # noqa: E402

OUT = ROOT / "output" / "datagen"
META = ["mmsi", "msg_type", "vsi_time", "frame", "vsi_slot", "channel",
        "site_id", "num_slots", "block_id", "tbc",
        "si1", "ns1", "si2", "ns2", "si3", "ns3",
        "comm_state", "data_count", "dest_mmsi", "vsi_rssi", "vsi_snr"]


def main() -> int:
    import argparse
    from run_threat import add_window_args, apply_window
    a = add_window_args(argparse.ArgumentParser(
        description=__doc__.splitlines()[0])).parse_args()
    print(f"DB   {_dsn['user']}@{_dsn['host']}/{_dsn['dbname']}")
    df = apply_window(data.load(), a.since, a.until)
    if df.empty:
        print("ASM 행이 없다 — ASM 을 켜고 생성한 벌이 적재돼 있는지 확인할 것")
        return 0
    print(f"조회 {len(df):,}행 · 타입 {sorted(df.msg_type.unique())}")

    # 선택 규칙 위반만 다른 링크를 본다. (frame, slot) 두 열이라 가볍다.
    ais_slots = data.load_ais_slots()
    print(f"AIS 슬롯맵 {len(ais_slots):,}칸")

    # AIS↔ASM 세기 불일치(SPOOF_ASM_RSSI) — AIS 위치 보고와 수신소 좌표가 필요하다
    from aisint.engines.threat import data as tdata
    ais = apply_window(tdata.load(), a.since, a.until)
    ctx = {"sites": tdata.load_sites()}
    print(f"AIS 위치 표 {len(ais):,}행 (ASM 세기 대조용)")
    flags = rules.detect_all(df, ais_slots=ais_slots, ais=ais, ctx=ctx)
    out = pd.concat([df[META], flags], axis=1)
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "asm_df.parquet", index=False)

    ev = []
    for c in rules.CODES:
        hit = out[out[c]]
        if len(hit):
            ev.append(pd.DataFrame({"mmsi": hit.mmsi, "vsi_time": hit.vsi_time,
                                    "frame": hit.frame, "vsi_slot": hit.vsi_slot,
                                    "channel": hit.channel, "code": c}))
    events = (pd.concat(ev, ignore_index=True) if ev
              else pd.DataFrame(columns=["mmsi", "vsi_time", "frame",
                                         "vsi_slot", "channel", "code"]))
    events.to_parquet(OUT / "asm_events.parquet", index=False)

    print(f"\n{'코드':30s} {'양성 행':>10s} {'선박':>6s}")
    for c in rules.CODES:
        n = int(out[c].sum())
        v = out.loc[out[c], "mmsi"].nunique()
        print(f"  {c:28s} {n:>10,} {v:>6,}")
    print(f"\n판정 {len(events):,}건 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
