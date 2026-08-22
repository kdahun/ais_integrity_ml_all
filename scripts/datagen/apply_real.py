#!/usr/bin/env python3
"""생성 데이터로 배운 모델을 <b>실해역</b>에 적용하고 룰베이스와 대조한다.

    ./venv/bin/python scripts/datagen/apply_real.py

## 무엇을 보려는 것인가

두 가지다.

  ① 일반화 — 합성 데이터에서 배운 것이 실장비에서도 통하는가
  ② 미분류 이벤트 — 룰이 아무 코드도 안 붙인 자리에서 ML 이 무엇을 집는가

②는 <b>정량 채점이 안 된다.</b> 실해역에는 정답이 없다. 건수·분포·사례로만 볼 수
있고, 발표·보고에 쓸 때 이 한계를 정확히 써야 한다. 정량은 생성 데이터에서만 난다
(eval_ml.py).

## 입력

실해역 판정은 이미 있다 — `output/shared/{df,events}.parquet`(989,129행). 이 스크립트는
<b>읽기만 한다.</b> 실해역 DB 에도 접속하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen"
SHARED = ROOT / "output" / "shared"

from aisint.core.features import build_features  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_ml_table import add_threat_features  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT / "real_compare.json")
    a = ap.parse_args()

    import xgboost as xgb

    df = pd.read_parquet(SHARED / "df.parquet")
    ev = pd.read_parquet(SHARED / "events.parquet")
    print(f"실해역 {len(df):,}행 · 이벤트 {len(ev):,}건")

    # 판정값 컬럼(actual_gap·ri_reason·is_violation…)은 feature 로 쓰면 안 된다.
    # build_features 는 원자료만 받으므로 여기서 원자료 컬럼만 넘긴다.
    raw = ["mmsi", "msg_type", "vsi_time", "vsi_slot", "slot_timeout", "sub_message",
           "speed", "status", "heading", "course", "vsi_rssi", "vsi_snr",
           "lon", "lat", "site_id", "channel"]
    # enrich 는 다시 돌리지 않는다 — df.parquet 에 frame·segment_id·dist_km·
    # changing_course 가 이미 있고, 그 값이 룰베이스가 실제로 쓴 값이다.
    X = df[raw].copy()
    X["frame"] = X["vsi_time"].dt.floor("min")
    for c in ("segment_id", "dist_km", "changing_course"):
        X[c] = df[c].values
    X = build_features(X)
    n0 = X.shape[1]
    src = X[["mmsi", "vsi_time", "frame", "vsi_slot", "slot_timeout",
             "sub_message", "lat", "lon"]].copy()
    src["vsi_rssi"] = df.sort_values(["site_id", "mmsi", "vsi_time"])["vsi_rssi"].values
    src["vsi_snr"] = df.sort_values(["site_id", "mmsi", "vsi_time"])["vsi_snr"].values
    X = add_threat_features(X, src)
    print(f"  feature {n0}열 + 위협용 {X.shape[1]-n0}열")

    feats = json.loads((OUT / "ml_features.json").read_text())
    missing = [c for c in feats if c not in X.columns]
    if missing:
        print(f"  ⚠ 실해역에 없는 feature {len(missing)}개 — 0 으로 채운다: {missing[:6]}")
        for c in missing:
            X[c] = 0.0

    report = {r["code"]: r for r in json.loads((OUT / "ml_report.json").read_text())}
    dm = xgb.DMatrix(X[feats])

    # 룰베이스가 이 행에 붙인 코드 (violation 만)
    reg = json.loads((SHARED / "registry.json").read_text())
    viol = {c for c, v in reg["codes"].items() if v["kind"] == "violation"}
    ev_v = ev[ev.code.isin(viol)]
    key = ["site_id", "mmsi", "vsi_time"]
    X_key = X[key].copy()

    rows = []
    any_ml = np.zeros(len(X), dtype=bool)
    any_rule = df["is_violation"].to_numpy().astype(bool)
    for code, meta in report.items():
        if not meta.get("trained"):
            continue
        bst = xgb.Booster(); bst.load_model(str(OUT / "models" / f"{code}.json"))
        prob = bst.predict(dm)
        ml = prob >= meta["threshold"]
        any_ml |= ml
        hit = ev_v[ev_v.code == code].rename(columns={"time": "vsi_time"})
        rule = X_key.merge(hit[key].assign(v=1), on=key, how="left").v.notna().to_numpy()
        rows.append({
            "code": code, "ml_pos": int(ml.sum()), "rule_pos": int(rule.sum()),
            "agree": int((ml & rule).sum()),
            "ml_only": int((ml & ~rule).sum()),
            "rule_only": int((~ml & rule).sum()),
        })

    unclassified = ~any_rule
    ml_in_unclassified = int((any_ml & unclassified).sum())
    print(f"\n  {'코드':30s} {'룰':>9s} {'ML':>9s} {'일치':>9s} {'ML만':>9s} {'룰만':>9s}")
    for r in rows:
        print(f"  {r['code']:30s} {r['rule_pos']:>9,} {r['ml_pos']:>9,} "
              f"{r['agree']:>9,} {r['ml_only']:>9,} {r['rule_only']:>9,}")

    print(f"\n  룰이 위반으로 본 행          {int(any_rule.sum()):,} "
          f"({any_rule.mean()*100:.2f}%)")
    print(f"  룰이 아무 코드도 안 붙인 행   {int(unclassified.sum()):,} "
          f"({unclassified.mean()*100:.2f}%)  ← 미분류")
    print(f"  그중 ML 이 집은 행            {ml_in_unclassified:,} "
          f"({ml_in_unclassified/max(int(unclassified.sum()),1)*100:.2f}%)")
    print("\n  ⚠ 실해역에는 정답이 없다 — 위 '미분류에서 ML 이 집은 행'이 발견인지"
          "\n    오탐인지는 이 표만으로 알 수 없다. 정량은 생성 데이터에서만 난다.")

    a.out.write_text(json.dumps({
        "rows": len(X), "by_code": rows,
        "rule_violation_rows": int(any_rule.sum()),
        "unclassified_rows": int(unclassified.sum()),
        "ml_hits_in_unclassified": ml_in_unclassified,
    }, ensure_ascii=False, indent=2))
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
