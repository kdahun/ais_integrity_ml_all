#!/usr/bin/env python3
"""ASM 엔진을 생성 데이터에 돌린다 — VDE-ASM 위배 기준 6종.

    AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_asm.py

산출 (output/datagen/)
  asm_df.parquet      행별 판정 (메타 + 코드별 bool)
  asm_events.parquet  판정 1건 = 1행 (mmsi · vsi_time · code)

AIS 쪽 `run_threat.py` 와 같은 모양·같은 산출 규약이다. 파일을 따로 두는 이유는
읽는 테이블이 다르고(`asm_messages`·`asm_msg_*`), ASM 을 안 켠 벌에서는 그냥
0행으로 끝나야 하기 때문이다 — AIS 판정 경로에 조건을 더하지 않는다.

## 벌별 실행 (2026-11-18 A8 덧붙임 — 인자 없으면 위 동작 그대로)

    ./venv/Scripts/python.exe scripts/datagen/run_asm.py --runs ds_025 … ds_033 --out-dir output/datagen/asm

DB 를 <b>한 번</b> 읽고 벌마다 잘라 판정한다 → `<out-dir>/asm_df_<벌>.parquet`·`asm_events_<벌>.parquet`.
ASM 행은 `asm_messages.src_file` 로 그 벌 것만, AIS 위치 표·AIS 슬롯맵은 그 벌의 하루 창(KST 09:00 ~ 다음 날
09:00 = UTC 하루)으로 자른다. 판정 함수(`rules.detect_all`)·입력 모양은 기존 실행과 같다.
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


def _events(out: pd.DataFrame) -> pd.DataFrame:
    ev = []
    for c in rules.CODES:
        hit = out[out[c]]
        if len(hit):
            ev.append(pd.DataFrame({"mmsi": hit.mmsi, "vsi_time": hit.vsi_time,
                                    "frame": hit.frame, "vsi_slot": hit.vsi_slot,
                                    "channel": hit.channel, "code": c}))
    return (pd.concat(ev, ignore_index=True) if ev
            else pd.DataFrame(columns=["mmsi", "vsi_time", "frame",
                                       "vsi_slot", "channel", "code"]))


def _windowed_ais(since: pd.Timestamp, until: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """AIS 슬롯맵·AIS 위치 표를 recv_time 창으로만 읽는다 (A8 — 엔진 조회와 같은 열·같은 시각 식·같은 메시지).

    엔진 `data.load_ais_slots()`·`threat.data.load()` 는 창 없이 전 테이블(ds_003~033, 약 3천만 행)을 읽어 DISTINCT·정렬이
    디스크로 넘친다(재실행 때 1 시간 35 분째 멈춤). 여기서는 그 조회의 분기 모양을 그대로 쓰고 분기마다
    `recv_time` 색인 조건만 더한다 — 판정에 쓰이는 것은 어차피 벌 하루 창(vsi_time) 안의 행뿐이다."""
    from sqlalchemy import text
    from aisint.engines.asm.data import _VSI_TIME
    from aisint.engines.rulebase.db import get_engine
    from aisint.engines.threat import data as tdata
    w = " WHERE recv_time >= :s AND recv_time < :u"
    prm = {"s": since.to_pydatetime(), "u": until.to_pydatetime()}
    with get_engine().connect() as conn:
        have = tdata._existing(conn, [f"ais_msg_{n}" for n in (1, 3, 4, 20)])
        sb = "  UNION ALL ".join(
            f"SELECT recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot FROM ais_msg_{n}{w}\n"
            for n in (1, 3, 4, 20) if f"ais_msg_{n}" in have)
        # DISTINCT 와 같은 행 집합 — GROUP BY 는 해시 집계라 디스크 정렬로 안 넘친다(창 DISTINCT 도 15 분+ 정렬 대기였다)
        q1 = f"""SELECT date_trunc('minute', {_VSI_TIME}) AS frame, t.vsi_slot
                 FROM ({sb}) t WHERE t.vsi_slot IS NOT NULL GROUP BY 1, 2"""
        slots = pd.read_sql(text(q1), conn, params=prm)
        names = [f"ais_msg_{n}" for n, _ in tdata._TABLES]
        have = tdata._existing(conn, names)
        branches = [tpl.format(n=n) + w for n, tpl in tdata._TABLES if f"ais_msg_{n}" in have]
        sql = tdata._build_sql(conn)
        head, tail = sql.split("FROM (", 1)
        _, rest = tail.split(") t\nJOIN", 1)
        q2 = head + "FROM (\n  " + "  UNION ALL ".join(b + chr(10) for b in branches) + ") t\nJOIN" + rest
        ais = pd.read_sql(text(q2), conn, params=prm)
    slots["frame"] = pd.to_datetime(slots["frame"])
    ais["vsi_time"] = pd.to_datetime(ais["vsi_time"])
    ais["frame"] = pd.to_datetime(ais["frame"])
    return slots, ais


def run_per_dataset(runs: list[str], out_dir: Path, full_scan: bool = False) -> int:
    """벌마다 따로 판정 — DB 는 한 번만 읽는다 (A8, 2026-11-18)."""
    from sqlalchemy import text
    from aisint.engines.rulebase.db import get_engine
    from aisint.engines.threat import data as tdata

    df_all = data.load()
    with get_engine().connect() as conn:
        src = pd.read_sql(text("SELECT id AS source_id, src_file FROM asm_messages"), conn)
    run_of = src.set_index("source_id")["src_file"].str.extract(r"(ds_[0-9a-z]+)")[0]
    df_all["run"] = df_all["source_id"].map(run_of)
    print(f"ASM 조회 {len(df_all):,}행 · 벌 {df_all.run.value_counts().sort_index().to_dict()}", flush=True)
    if full_scan:
        slots_all = data.load_ais_slots()
        ais_all = tdata.load()
    else:
        sel = df_all[df_all.run.isin(runs)]
        lo = (sel.vsi_time.min() - pd.Timedelta(hours=9)).normalize() + pd.Timedelta(hours=8)
        hi = (sel.vsi_time.max() - pd.Timedelta(hours=9)).normalize() + pd.Timedelta(hours=34)
        print(f"AIS 조회 창(recv_time, KST) {lo} ~ {hi}", flush=True)
        slots_all, ais_all = _windowed_ais(lo, hi)
    ctx = {"sites": tdata.load_sites()}
    print(f"AIS 슬롯맵 {len(slots_all):,}칸 · AIS 위치 표 {len(ais_all):,}행")
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in runs:
        df = df_all[df_all.run == r].drop(columns="run").reset_index(drop=True)
        if df.empty:
            print(f"✖ {r}: ASM 행이 없다 — 적재 여부 확인")
            return 1
        # 그 벌의 하루 창 — DB 시간축은 KST, 벌 하루 = UTC 00:00 = KST 09:00
        day = (df.vsi_time.min() - pd.Timedelta(hours=9)).normalize()
        since, until = day + pd.Timedelta(hours=9), day + pd.Timedelta(hours=33)
        out_win = int(((df.vsi_time < since) | (df.vsi_time >= until)).sum())
        ais = ais_all[(ais_all.vsi_time >= since) & (ais_all.vsi_time < until)]
        sl = slots_all[(slots_all.frame >= since) & (slots_all.frame < until)]
        flags = rules.detect_all(df, ais_slots=sl, ais=ais, ctx=ctx)
        out = pd.concat([df[META], flags], axis=1)
        out.to_parquet(out_dir / f"asm_df_{r}.parquet", index=False)
        _events(out).to_parquet(out_dir / f"asm_events_{r}.parquet", index=False)
        print(f"\n{r}: 창 {since} ~ {until} (KST) · ASM {len(df):,}행 (창 밖 {out_win}) · "
              f"AIS {len(ais):,}행 · 슬롯 {len(sl):,}칸")
        for c in rules.CODES:
            print(f"  {c:28s} {int(out[c].sum()):>10,} {out.loc[out[c], 'mmsi'].nunique():>6,}")
    print(f"\n저장 → {out_dir}")
    return 0


def main() -> int:
    import argparse
    from run_threat import add_window_args, apply_window
    ap = add_window_args(argparse.ArgumentParser(description=__doc__.splitlines()[0]))
    ap.add_argument("--runs", nargs="+", help="벌별 실행(A8) — 이 벌들을 각각 판정해 --out-dir 에 저장")
    ap.add_argument("--full-scan", action="store_true",
                    help="--runs 에서 AIS 를 엔진 조회 그대로(창 없이 전 테이블) 읽는다 — 느림, 대조용")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="--runs 의 산출 폴더 (기본 output/datagen/asm). 인자 없으면 기존 asm_df.parquet")
    a = ap.parse_args()
    print(f"DB   {_dsn['user']}@{_dsn['host']}/{_dsn['dbname']}")
    if a.runs:
        return run_per_dataset(a.runs, a.out_dir or (OUT / "asm"), full_scan=a.full_scan)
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
