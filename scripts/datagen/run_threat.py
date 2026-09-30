#!/usr/bin/env python3
"""threat 엔진을 생성 데이터에 돌린다 — 위협 1~3 + 룰베이스가 못 잡는 둘.

    ./venv/bin/python scripts/datagen/run_threat.py

산출 (output/datagen/)
  threat_df.parquet      행별 판정 (메타 + 코드별 bool)
  threat_events.parquet  판정 1건 = 1행 (mmsi · vsi_time · code)
"""
from __future__ import annotations

import argparse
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



# ── 판정 구간 ────────────────────────────────────────────────────────
# 벌을 여러 개 쌓은 DB 에서 <b>한 벌만</b> 판정할 때 쓴다.
#
# 왜 필요한가: 규칙 여럿이 선박 단위로 이력을 묶는다(재적 길이·연속 두 점의 함축
# 속도 등). 벌이 섞이면 같은 MMSI 의 서로 다른 벌 행동이 한 지문으로 합쳐지고,
# 벌 사이 시간 간격(수십 일)이 "연속 두 보고" 로 계산돼 판정이 무너진다.
# 실측: 두 벌을 함께 판정하니 SPOOF_STATIC_TX 16.9%→1.7%, ON_LAND 50.6%→0.3%.
# RESULTS.md §8-4 에 적힌 미결이 이것이다.
def add_window_args(ap):
    ap.add_argument("--since", help="이 시각부터 (예: 2020-02-12)")
    ap.add_argument("--until", help="이 시각까지 (예: 2020-02-14)")
    return ap


def apply_window(df, since, until, col="vsi_time"):
    n0 = len(df)
    if since:
        df = df[df[col] >= pd.Timestamp(since)]
    if until:
        df = df[df[col] < pd.Timestamp(until)]
    if len(df) != n0:
        print(f"판정 구간 {since or '처음'} ~ {until or '끝'}  "
              f"{n0:,} → {len(df):,}행")
    return df

def load_context(since, until) -> dict:
    """판정 표 밖의 자료(2026-09-30 사칭·무허가 룰) — 같은 판정 구간으로 자른다.

    msg20 은 기지국 재원 불일치(예약 배치), msg5 는 정적 정보 사칭, sites 는 RSSI
    거리 모델의 기준점(site 1)이다. 없는 것은 None — 그 근거만 꺼진다.
    """
    ctx = {"sites": data.load_sites()}
    m20 = data.load_msg20_blocks()
    ctx["msg20"] = apply_window(m20, since, until) if m20 is not None else None
    m5 = data.load_msg5()
    ctx["msg5"] = apply_window(m5, since, until) if m5 is not None else None
    return ctx


def main() -> int:
    print(f"DB   {_dsn['user']}@{_dsn['host']}/{_dsn['dbname']}")
    a = add_window_args(argparse.ArgumentParser(
        description=__doc__.splitlines()[0])).parse_args()
    df = data.load()
    df = apply_window(df, a.since, a.until)
    print(f"조회 {len(df):,}행 · 타입 {sorted(df.msg_type.unique())}")

    flags = rules.detect_all(df, ctx=load_context(a.since, a.until))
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
