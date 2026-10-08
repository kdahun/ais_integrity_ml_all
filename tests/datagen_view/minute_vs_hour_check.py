#!/usr/bin/env python3
"""시간 모드(행 중앙값) vs 분 모드 60분 창(배별 분 중앙값의 중앙값) — 칸 값 차이 분포 (2026-10-08 후속, 코디네이터 조건 ②).

    ./venv/Scripts/python.exe tests/datagen_view/minute_vs_hour_check.py [--dataset real|ds_008] [--grid 1]

시간대마다 서버의 시간 모드 집계(`risk_map`, 행 단위 중앙값)와 같은 60분을 덮는 분 창 집계(`risk_window`,
요약표 기반)를 칸끼리 맞대어 SNR 중앙값·RSSI 잔차 중앙값·SNR 잔차 중앙값의 |차이|(dB) 중앙값·90분위·최대를 낸다.
배 수·위반 비율·영향 점수는 같은 배 집합이면 정확히 같다(max·합이라). 다만 요약표는 배×분마다 <b>분 평균 위치 하나</b>로
칸을 정하므로, 한 분 안에 칸 경계를 넘는 배(실해역 3.3 %)가 있는 칸에서는 배 집합 자체가 달라진다 — 그 몫을 따로 센다.
표는 둘로 낸다: (가) 모든 칸 짝, (나) 배 수·행 수가 같은 칸 짝(= "중앙값의 중앙값" 효과만). 90분위가 1 dB 를 넘으면 가장 큰 칸을 한 줄 적는다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.apps.console import risk as RK  # noqa: E402

FIELDS = (("snr_med", "SNR 중앙값"), ("resid_med", "RSSI 잔차 중앙값"), ("snr_resid_med", "SNR 잔차 중앙값"))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="real", choices=sorted(RK.DATASETS))
    ap.add_argument("--grid", type=float, default=1.0)
    ap.add_argument("--judge", default="rule")
    a = ap.parse_args()
    df, meta = RK.load(a.dataset)
    site = int(meta.get("site", 1))
    A, info = RK._minute_table(a.dataset, site, "all")
    t0 = pd.Timestamp(info["t0"])
    hours = sorted(pd.to_datetime(meta["hours"]))
    rows = []
    diff_set = 0
    n_pairs = 0
    for h in hours:
        m0 = int((h - t0).total_seconds() // 60)
        m1 = m0 + 60
        if m1 <= 0 or m0 >= info["n_minutes"]:
            continue
        H = RK.risk_map(a.dataset, site, h.strftime("%Y-%m-%d"), a.grid, str(h.hour), a.judge, "G", "all")
        W = RK.risk_window(a.dataset, site, "all", a.grid, m0, m1, a.judge, "G", "all")
        hc = {(c["ix"], c["iy"]): c for c in H["cells"]}
        for c in W["cells"]:
            k = (c["ix"], c["iy"])
            if k not in hc:
                continue
            o = hc[k]
            n_pairs += 1
            same = o["n_ships"] == c["n_ships"] and o["n_rows"] == c["n_rows"]
            if not same or abs((o["viol_rate"] or 0) - (c["viol_rate"] or 0)) > 1e-9 or abs((o["impact"] or 0) - (c["impact"] or 0)) > 1e-9:
                diff_set += 1
            if o["thin"] or c["thin"]:
                continue
            for f, _ in FIELDS:
                if o.get(f) is not None and c.get(f) is not None:
                    rows.append({"hour": str(h)[:13], "ix": c["ix"], "iy": c["iy"], "field": f, "hour_v": o[f], "min_v": c[f],
                                 "diff": abs(o[f] - c[f]), "n_ships": c["n_ships"], "same_set": same})
    D = pd.DataFrame(rows)
    # 분 안에 칸 경계를 넘는 배×분 비율(요약표가 위치 하나로 뭉치는 몫)
    mask = RK._subset(df, meta, site, None, None)
    sub = df.loc[mask]
    g = RK.grid_spec(a.grid)
    mn = ((sub["vsi_time"] - t0).dt.total_seconds() // 60).astype(int).to_numpy()
    ix, iy = RK.cell_index(sub["lat"].to_numpy(float), sub["lon"].to_numpy(float), g)
    nc = pd.DataFrame({"m": mn, "mmsi": sub["mmsi"].to_numpy(), "c": ix.astype(np.int64) * 100000 + iy}).groupby(["m", "mmsi"])["c"].nunique()
    print(f"{RK.DATASETS[a.dataset]['label']} · 격자 {a.grid} km · 판정기 {a.judge} · 시간대 {len(hours)}개 · 칸 짝 {n_pairs:,} · "
          f"배 집합이 다른 칸 짝(배 수·행·위반 비율·영향 중 하나라도 다름) {diff_set:,} ({diff_set / max(n_pairs, 1) * 100:.1f}%) · "
          f"분 안에 칸 경계를 넘는 배×분 {(nc > 1).sum():,} / {len(nc):,} ({(nc > 1).mean() * 100:.1f}%)")
    for title, sel in (("(가) 모든 표본 충분 칸 짝", pd.Series(True, index=D.index)),
                       ("(나) 배 수·행 수가 같은 칸 짝 — '중앙값의 중앙값' 효과만", D["same_set"])):
        print(f"\n{title}")
        print("| 층 | 칸 짝 | |차이| 중앙값 (dB) | 90분위 | 최대 | 1 dB 초과 칸 |")
        print("|---|---:|---:|---:|---:|---:|")
        worst = []
        for f, lab in FIELDS:
            d = D[(D["field"] == f) & sel]
            if d.empty:
                continue
            q = d["diff"].quantile([0.5, 0.9]).to_numpy()
            print(f"| {lab} | {len(d):,} | {q[0]:.2f} | {q[1]:.2f} | {d['diff'].max():.2f} | {(d['diff'] > 1).sum():,} ({(d['diff'] > 1).mean() * 100:.1f}%) |")
            w = d.sort_values("diff", ascending=False).iloc[0]
            worst.append(f"{lab}: 칸 ({w.ix},{w.iy}) {w.hour} 배 {w.n_ships}척 — 시간 모드 {w.hour_v:.2f} vs 분 창 {w.min_v:.2f} (차 {w['diff']:.2f} dB)")
        print("가장 큰 차이:")
        for s_ in worst:
            print("  - " + s_)
    return 0


if __name__ == "__main__":
    sys.exit(main())
