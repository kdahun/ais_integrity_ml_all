#!/usr/bin/env python3
"""모델별 test 지표 — 정확도·정밀도·재현율·F1 (운영 임계 0.85).

    ./venv/bin/python scripts/datagen/compute_test_metrics.py

AIS(ml_*) + ASM(asm_ml_*) 의 학습된 모델 전부를 test 분할에서 채점해
output/datagen/ml_test_metrics.json 을 다시 쓴다. 비교 대상은 <b>룰 라벨</b>
(모델의 학습 목표)이다 — 정답지 기준 채점은 eval_ml.py 가 따로 한다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "datagen"


def metrics(prefix: str, table: str, link: str) -> list[dict]:
    import xgboost as xgb
    from sklearn.metrics import average_precision_score
    X = pd.read_parquet(OUT / table)
    X = X[X.split == "test"].reset_index(drop=True)
    feats = json.loads((OUT / f"{prefix}ml_features.json").read_text())
    report = json.loads((OUT / f"{prefix}ml_report.json").read_text())
    dm = xgb.DMatrix(X[feats])
    rows = []
    for meta in report:
        if not meta.get("trained"):
            continue
        code = meta["code"]
        bst = xgb.Booster(); bst.load_model(str(OUT / "models" / f"{code}.json"))
        proba = bst.predict(dm)
        pred = proba >= meta["threshold"]
        y = X[code].to_numpy().astype(bool)
        tp = int((pred & y).sum()); fp = int((pred & ~y).sum())
        fn = int((~pred & y).sum()); tn = int((~pred & ~y).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        # PR-AUC 는 <b>임계와 무관한</b> 모델의 실력이다. F1 은 그 실력을 임계
        # 하나로 잘라 본 성적이라, 둘을 나란히 놓아야 "모델이 약한가, 임계가
        # 나쁜가"를 가를 수 있다 (chart_f1_vs_prauc 가 이 짝을 그린다).
        prauc = float(average_precision_score(y, proba)) if y.any() else 0.0
        rows.append({
            "code": code, "link": link, "pos": tp + fn,
            # truth 는 pos 의 옛 이름이다 — chart_ml_per_model 이 그 이름으로 읽는다
            "truth": tp + fn,
            "acc": (tp + tn) / len(X) if len(X) else 0.0,
            "prec": prec, "rec": rec,
            "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "prauc": prauc,
            "threshold": meta["threshold"],
        })
    return rows


def main() -> int:
    rows = metrics("", "ml_table.parquet", "AIS")
    try:
        rows += metrics("asm_", "asm_ml_table.parquet", "ASM")
    except FileNotFoundError as e:
        print(f"ASM 생략: {e}")
    rows.sort(key=lambda r: (r["link"], -r["f1"]))
    (OUT / "ml_test_metrics.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"{'코드':30s} {'양성':>7s} {'정확도':>7s} {'정밀도':>7s} {'재현율':>7s} {'F1':>6s}")
    for r in rows:
        print(f"{r['code']:30s} {r['pos']:>7,} {r['acc']*100:6.1f}% {r['prec']*100:6.1f}% "
              f"{r['rec']*100:6.1f}% {r['f1']:.3f}")
    print(f"\n저장 {OUT / 'ml_test_metrics.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
