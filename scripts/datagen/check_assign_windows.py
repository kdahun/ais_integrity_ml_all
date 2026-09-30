#!/usr/bin/env python3
"""할당 구간(Msg 16 → Msg 2 → ITDMA 재진입)에서 규칙이 헛위반을 내는지 센다 — 지시서 §2 (e).

    AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/check_assign_windows.py \
        --since "2020-03-11 09:00" --until "2020-03-12 09:00" --run ds_006

먼저 같은 구간으로 run_rules.py(→ output/datagen/df·events.parquet)와
run_threat.py(→ threat_df.parquet)를 돌려 둔다. 이 스크립트는 DB 에서 Msg 16 만 읽는다.

할당 창 = (대상 MMSI, Msg 16 수신 프레임) ~ (그 뒤 12분 안 마지막 Msg 2 프레임 + 2).
Msg 2 가 없으면 +7 프레임 + 2. 끝의 +2 는 ITDMA 재진입 프레임까지 덮으려는 것이다.

보는 것
  · 룰베이스 TIMEOUT_NOT_DECREMENTED · TIMEOUT_REINIT_OUT_OF_RANGE 가 창 안에서 나는가
  · threat TIMEOUT_DIST_BAD 와 나머지 threat 코드가 창 안에서 정답지 밖(오탐)으로 나는가
  · 룰베이스 위반(is_violation) 행의 창 안·밖 비율과 코드
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import pandas as pd
import psycopg2

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402
from label_alias import canon_str  # noqa: E402

OUT = ROOT / "output" / "datagen"
TO_RULE = ["TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE"]
CRIT = {"SLOT_SYNC_OFFSET_DIST": "SLOT_SYNC_OFFSET", "TIMEOUT_DIST_BAD": "TIMEOUT_OUT_OF_RANGE",
        "RI_DIST_BAD": "RI_TOO_FAST", "RI_TOO_FAST": "RI_TOO_FAST",
        "SLOT_NUM_MISMATCH": "SLOT_OFFSET_MISMATCH",
        "TIMEOUT_NOT_DECREMENTED": "TIMEOUT_NOT_DECREMENTED",
        "TIMEOUT_REINIT_OUT_OF_RANGE": "TIMEOUT_OUT_OF_RANGE"}


def has(lab: pd.Series, code: str) -> pd.Series:
    return lab.str.contains(rf"(?:^|\|){re.escape(code)}(?:\||$)", regex=True)


def truth(df: pd.DataFrame, run: str) -> pd.Series:
    """df 행(KST frame) → 정답 라벨 문자열(별칭 적용)."""
    t = pd.read_parquet(OUT / "truth" / f"{run}.parquet")
    t = t[t.sentence_type == "VDM"].copy()
    t["frame"] = pd.to_datetime(t.frame) + pd.Timedelta(hours=9)
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    for d in (t,):
        d["vsi_slot"] = d.vsi_slot.astype("Int64"); d["channel"] = d.channel.astype(str)
    x = df[key].copy()
    x["vsi_slot"] = x.vsi_slot.astype("Int64"); x["channel"] = x.channel.astype(str)
    x["frame"] = pd.to_datetime(x.frame)
    m = x.merge(t[key + ["anomaly_types"]].drop_duplicates(key), on=key, how="left")
    return pd.Series(m.anomaly_types.fillna("").map(canon_str).to_numpy(), index=df.index)


def windows(since: str, until: str, m2: pd.DataFrame) -> pd.DataFrame:
    with psycopg2.connect(**dbconf.dsn()) as conn:
        m16 = pd.read_sql("SELECT mmsi1, mmsi2, recv_time FROM ais_msg_16 "
                          "WHERE recv_time >= %s AND recv_time < %s", conn, params=(since, until))
    dest = pd.concat([m16[["mmsi1", "recv_time"]].rename(columns={"mmsi1": "mmsi"}),
                      m16[["mmsi2", "recv_time"]].rename(columns={"mmsi2": "mmsi"})]).dropna()
    dest = dest[dest.mmsi > 0].astype({"mmsi": "int64"})
    dest["start"] = pd.to_datetime(dest.recv_time).dt.floor("min")
    x = dest.merge(m2, on="mmsi", how="left")
    x = x[(x.frame >= x.start) & (x.frame <= x.start + pd.Timedelta(minutes=12))]
    last = x.groupby(["mmsi", "start"]).frame.max()
    w = dest[["mmsi", "start"]].drop_duplicates().set_index(["mmsi", "start"])
    w["end"] = last.reindex(w.index)
    w["end"] = w.end.fillna(w.index.get_level_values(1).to_series(index=w.index)
                            + pd.Timedelta(minutes=7)) + pd.Timedelta(minutes=2)
    print(f"Msg 16 {len(m16):,}건 · 대상 {dest.mmsi.nunique()}척 · 창 {len(w):,}개 "
          f"(길이 중앙 {((w.end - w.index.get_level_values(1)).dt.total_seconds() / 60).median():.0f}분)")
    return w.reset_index()


def in_window(df: pd.DataFrame, w: pd.DataFrame) -> pd.Series:
    x = df[["mmsi", "frame"]].reset_index().merge(w, on="mmsi")
    x = x[(x.frame >= x.start) & (x.frame <= x.end)]
    out = pd.Series(False, index=df.index)
    out.loc[x["index"].unique()] = True
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--run", required=True, help="정답지 이름 (output/datagen/truth/<run>.parquet)")
    a = ap.parse_args()

    rb = pd.read_parquet(OUT / "df.parquet").reset_index(drop=True)
    ev = pd.read_parquet(OUT / "events.parquet")
    w = windows(a.since, a.until, rb[rb.msg_type == 2][["mmsi", "frame"]].drop_duplicates())

    iw = in_window(rb, w)
    lab = truth(rb, a.run)
    print(f"\n룰베이스 — 창 안 행 {int(iw.sum()):,} (Msg 2 {int((iw & (rb.msg_type == 2)).sum()):,})")
    n_to = ev.code.isin(TO_RULE).sum()
    print(f"  TIMEOUT 두 코드 이벤트: 전체 {n_to:,}")
    code = rb.ri_reason.where(rb.ri_reason != "", rb.slot_reason)
    for name, m in (("창 안", iw), ("창 밖", ~iw)):
        d = m & rb.msg_type.isin((1, 2))
        print(f"  {name} Msg 1·2 위반율 {rb.is_violation[d].mean() * 100:.1f}%")
    v = rb.is_violation.astype(bool) & iw & rb.msg_type.isin((1, 2))
    for c, n in code[v].value_counts().items():
        m = v & (code == c)
        crit = CRIT.get(c, c)
        print(f"    {c:28s} {n:>6,} · 정답 라벨 있음 {int((m & has(lab, crit)).sum()):>5,} · "
              f"Msg 2 {int((m & (rb.msg_type == 2)).sum()):>5,}")

    t = pd.read_parquet(OUT / "threat_df.parquet")
    t = t[t.sentence_type == "VDM"].reset_index(drop=True)
    tw = in_window(t, w)
    tl = truth(t, a.run)
    from aisint.engines.threat.rules import CODES
    print(f"\nthreat — 창 안 행 {int(tw.sum()):,}")
    for c in CODES:
        h = t[c].astype(bool)
        act = has(tl, CRIT.get(c, c))
        if (h & tw).any() or c == "TIMEOUT_DIST_BAD":
            print(f"  {c:28s} 창 안 {int((h & tw).sum()):>6,} · 정답 {int((h & tw & act).sum()):>5,} · "
                  f"오탐 {int((h & tw & ~act).sum()):>5,} (Msg 2 {int((h & tw & ~act & (t.msg_type == 2)).sum()):,})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
