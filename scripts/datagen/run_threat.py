#!/usr/bin/env python3
"""threat 엔진을 생성 데이터에 돌린다 — 위협 1~3 + 룰베이스가 못 잡는 둘.

    ./venv/bin/python scripts/datagen/run_threat.py

산출 (output/datagen/)
  threat_df.parquet      행별 판정 (메타 + 코드별 bool)
  threat_events.parquet  판정 1건 = 1행 (mmsi · vsi_time · code)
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

from aisint.engines.threat import data, rules  # noqa: E402

OUT = ROOT / "output" / "datagen"
# 메타 + 규칙이 쓰는 원자료. 원자료를 함께 남기는 이유는 문턱 보정(calibrate) 때
# DB 를 다시 훑지 않기 위해서다 — 200만 행 조회에 수 분이 걸린다.
META = ["mmsi", "msg_type", "vsi_time", "frame", "vsi_slot", "channel",
        "site_id", "sentence_type", "slot_timeout", "sub_message",
        "speed", "heading", "course", "vsi_rssi", "vsi_snr", "lon", "lat"]


def main() -> int:
    print(f"DB   {_dsn['user']}@{_dsn['host']}/{_dsn['dbname']}")
    df = data.load()
    print(f"조회 {len(df):,}행 · 타입 {sorted(df.msg_type.unique())}")

    flags = rules.detect_all(df)
    out = pd.concat([df[META], flags], axis=1)
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "threat_df.parquet", index=False)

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
    events.to_parquet(OUT / "threat_events.parquet", index=False)

    print(f"\n{'코드':28s} {'양성 행':>10s} {'선박':>6s}")
    for c in rules.CODES:
        n = int(out[c].sum())
        v = out.loc[out[c], "mmsi"].nunique()
        print(f"  {c:26s} {n:>10,} {v:>6,}")
    print(f"\n판정 {len(events):,}건 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
