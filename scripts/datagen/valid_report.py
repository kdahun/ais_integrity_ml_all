#!/usr/bin/env python3
"""valid 기준 코드별 F1 표 — 룰 · XGBoost · kNN × 버전 G/R (2026-10-08 A2 §1-6 조정 회차 표).

    ./venv/Scripts/python.exe scripts/datagen/valid_report.py --round 1 [--table output/datagen/ml_table_train.parquet]

왜 — ds_011 은 한 번만 채점한다. 문턱·k·관문·feature·하이퍼파라미터의 모든 조정은 학습표의 valid(항적 가족 단위로
train 과 갈라진 배)로 판단하고, 회차마다 이 표를 남긴다(CHANGES 의 회차별 표).

무엇을 재나 (valid 행, 채점 기준 = 생성기 정답 y_truth__)
  룰    y_rule__<코드> (위협 엔진 20 + 동결 룰베이스 9). 룰베이스 코드는 hold 행 제외.
  XGB   models_<v>/report.json 의 모델을 valid 행에 그대로 적용(임계 = report 의 값). G 는 hold 포함, R 은 hold 제외(train_ml 과 같다).
  kNN   homes/datagen_<v> 엔진으로 valid 행을 판정(게이트 적용 = 운영 판정). 같은 hold 정책.
산출 output/datagen/valid_report_r<round>.json + 화면 표. 코드별 valid 양성 배 수도 함께(20척 미만이면 "거칠게 읽힘").
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
import train_knn as TK  # noqa: E402
from compare_models import metrics, predict_knn, predict_xgb  # noqa: E402

OUT = ROOT / "output" / "datagen"
VERSIONS = {"G": "truth", "R": "rule"}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_train.parquet")
    ap.add_argument("--round", type=int, required=True, help="조정 회차 번호 (파일 이름에)")
    ap.add_argument("--note", default="", help="이 회차에서 바꾼 것 한 줄")
    ap.add_argument("--models", default=str(OUT / "models_{v}"))
    ap.add_argument("--homes", default="datagen_{v}")
    ap.add_argument("--no-knn", action="store_true", help="kNN 판정은 건너뛴다(빠르게)")
    a = ap.parse_args()

    T = pd.read_parquet(a.table)
    V = T[T.split == "valid"].reset_index(drop=True)
    cfg = MF.load_config()
    codes = [c for c in cfg["codes"] if f"y_truth__{c}" in V.columns and f"y_rule__{c}" in V.columns]
    print(f"표 {a.table.name} · valid {len(V):,}행 · 배 {V.mmsi.nunique()} · 가족 {V.ship_family.nunique() if 'ship_family' in V else '?'} · 코드 {len(codes)}")

    def keep_mask(c):
        hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        return ~V[hc].astype(bool).to_numpy() if hc and hc in V.columns else np.ones(len(V), dtype=bool)
    KEEP = {c: keep_mask(c) for c in codes}
    rows = []
    ships = {c: int(V.loc[V[f"y_truth__{c}"] > 0, "mmsi"].nunique()) for c in codes}
    for c in codes:
        km = KEEP[c]
        act = V[f"y_truth__{c}"].to_numpy()
        rows.append({"model": "rule", "version": "-", "code": c, "trained": True, **metrics(V[f"y_rule__{c}"].to_numpy()[km], act[km])})
    for v, target in VERSIONS.items():
        models = Path(a.models.format(v=v))
        xp, xi = predict_xgb(models, V) if (models / "report.json").exists() else ({}, {})
        home = TK.home_dir(a.homes.format(v=v))
        if not a.no_knn and (home / "artifacts" / "reference.joblib").exists():
            kp, ki, unk = predict_knn(home, V)
        else:
            kp, ki, unk = {}, {}, None
        for model, preds, info in (("xgb", xp, xi), ("knn", kp, ki)):
            for c in codes:
                act = V[f"y_truth__{c}"].to_numpy()
                sel = KEEP[c] if v == "R" else np.ones(len(V), dtype=bool)
                p = preds.get(c)
                if c not in info or p is None:
                    rows.append({"model": model, "version": v, "code": c, "trained": False,
                                 "reason": (info.get(c) or {}).get("reason", "모델 없음"), "f1": None})
                    continue
                rows.append({"model": model, "version": v, "code": c, "trained": True, **metrics(np.asarray(p)[sel], act[sel]),
                             "threshold": (info[c].get("threshold")), "knn_unknown_rate": unk if model == "knn" else None})
    by = {(r["model"], r["version"], r["code"]): r for r in rows}
    pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
    print(f"\n{'코드':28s} {'valid 배':>7s} │ {'룰':>6s} │ {'G xgb':>6s} {'G knn':>6s} │ {'R xgb':>6s} {'R knn':>6s}  (90 미만 *)")
    low = []
    for c in codes:
        vals = [by[("rule", "-", c)]["f1"], by[("xgb", "G", c)].get("f1"), by[("knn", "G", c)].get("f1"),
                by[("xgb", "R", c)].get("f1"), by[("knn", "R", c)].get("f1")]
        flag = " *" if any(v is not None and v < 0.9 for v in vals) else ""
        rough = " (거칠게 읽힘)" if ships[c] < 20 else ""
        print(f"{c:28s} {ships[c]:>7} │ {pct(vals[0]):>6s} │ {pct(vals[1]):>6s} {pct(vals[2]):>6s} │ {pct(vals[3]):>6s} {pct(vals[4]):>6s}{flag}{rough}")
        if flag:
            low.append(c)
    means = {}
    for key in (("rule", "-"), ("xgb", "G"), ("knn", "G"), ("xgb", "R"), ("knn", "R")):
        vs = [by[(key[0], key[1], c)].get("f1") for c in codes if by[(key[0], key[1], c)].get("f1") is not None]
        means[f"{key[1]}_{key[0]}" if key[1] != "-" else "rule"] = float(np.mean(vs)) if vs else None
    print("\n평균: " + " · ".join(f"{k} {pct(v)}" for k, v in means.items()) + f" · 90 미만 코드 {len(low)}: {', '.join(low)}")
    doc = {"round": a.round, "note": a.note, "table": a.table.name, "valid_rows": int(len(V)), "valid_ships": int(V.mmsi.nunique()),
           "created": datetime.datetime.now().isoformat(timespec="seconds"), "codes": codes, "valid_pos_ships": ships,
           "rows": rows, "means": means, "below_90": low}
    p = OUT / f"valid_report_r{a.round}.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장 {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
