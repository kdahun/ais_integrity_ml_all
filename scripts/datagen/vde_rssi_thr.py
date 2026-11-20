#!/usr/bin/env python3
"""SHORE_SPOOF:RSSI 문턱 — 학습 8벌의 <b>진짜 국 송신</b> 잔차 분포에서 정한다 (평가 벌은 보지 않는다).

    ./venv/Scripts/python.exe scripts/datagen/vde_rssi_thr.py            # ds_025~032 → output/datagen/vde/rssi_thr.json

왜 통계로 정하나: 표준(M.2092·IEC 63514)에 "기대 세기보다 몇 dB 세면 사칭"이라는 숫자가 없다(지시서 A7 §1).
그래서 관측자가 정당하게 가진 자료 — 해안국 자기 송신 기록(txlog)으로 <b>진짜임이 확인된</b> 패킷 — 의 잔차
(관측 RSSI − 그 국 기준 세기) 분포를 재고, 그 위쪽 꼬리 밖을 "기대보다 훨씬 셈"으로 본다. 정답지는 쓰지 않는다.

문턱 = <b>국별</b> 진짜 송신 잔차의 p99.9 (정의상 진짜 패킷의 0.1 % 만 넘는다). 국별로 두는 이유: 먼 국(울산·통영)은
감도(−111 dBm) 근처라 아래쪽이 잘려 흩어짐이 작고(로버스트 σ ≈ 6 dB), 가까운 부산은 σ ≈ 10 dB 다 — 한 값을 쓰면
먼 국에선 무르고 부산에선 오경보가 난다. 목록에 없는 국은 합친 분포의 p99.9.
행 하나로는 가짜와 진짜가 겹친다(ds_025 시험: 가짜 잔차 중앙값 +38 dB, 하위 10 % +24) — 넘지 못한 RSSI 사칭은 송신 기록
대조(TXLOG)가 코드 단위로 잡으므로 이 문턱은 오경보와 종류 표시만 정한다.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]), AIS_DB_USER=_dsn["user"],
                  AIS_DB_PASSWORD=_dsn["password"], AIS_DB_NAME=_dsn["dbname"])

from aisint.engines.vde import data, rules  # noqa: E402

OUT = ROOT / "output" / "datagen" / "vde"
TRAIN = [f"ds_0{n}" for n in range(25, 33)]


def main() -> int:
    vals, mms, per_run = [], [], {}
    for run in TRAIN:
        src = f"{run}.vde"
        df = data.load([src])
        if df.empty:
            print(f"✖ {run}: VDE 행이 없다")
            return 1
        ctx = data.load_context([src])
        ok = df.crc_ok.astype(bool) & df.decode_error.isna()
        d = rules.prepare(df[ok])
        rows = rules.shore_only_rows(d)
        in_log = rules.txlog_match(d, ctx)
        base = rules.shore_rssi_baseline(d[rows], in_log[rows])
        r = rules.spoof_residual(d, {"shore_rssi_base": base})
        g = r[rows & in_log].dropna()
        vals.append(g.to_numpy()); mms.append(d.loc[g.index, "mmsi"].to_numpy())
        per_run[run] = {"genuine_rows": int(len(g)), "station_base_dbm": {str(k): round(v, 2) for k, v in base.items()}}
        print(f"  {run}: 진짜 국 패킷 {len(g):,} · 국별 기준 {per_run[run]['station_base_dbm']}")
    x = np.concatenate(vals); mm = np.concatenate(mms)
    by = {}
    for m in sorted(set(mm.tolist())):
        v = x[mm == m]
        med = float(np.median(v)); mad = float(np.median(np.abs(v - med))) * 1.4826
        by[str(int(m))] = {"n": int(len(v)), "median": med, "robust_sigma": mad, "p99": float(np.percentile(v, 99)),
                           "p999": float(np.percentile(v, 99.9)), "max": float(v.max())}
    thr = float(np.percentile(x, 99.9))
    doc = {"spoof_rssi_db": round(thr, 2),
           "spoof_rssi_db_by_station": {k: round(v["p999"], 2) for k, v in by.items()},
           "rule": "국별 진짜 국 송신(txlog 확인) 잔차의 p99.9 · 목록 밖 국은 합친 p99.9 (학습 8벌)",
           "n": int(len(x)), "stations": by, "runs": TRAIN, "per_run": per_run}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rssi_thr.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n진짜 국 잔차 {len(x):,}행 · 합친 p99.9 {thr:+.2f} dB")
    for k, v in by.items():
        print(f"  국 {k}: {v['n']:,}행 · 중앙값 {v['median']:+.1f} · 로버스트 σ {v['robust_sigma']:.2f} · "
              f"p99.9 {v['p999']:+.1f} · 최대 {v['max']:+.1f}")
    print(f"→ {OUT / 'rssi_thr.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
