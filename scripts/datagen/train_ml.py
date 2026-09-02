#!/usr/bin/env python3
"""코드별 이진 분류기 학습 — 라벨은 룰베이스·threat 판정.

    ./venv/bin/python scripts/datagen/train_ml.py

왜 코드별로 따로 만드나
  기준마다 신호가 다르다. 보고주기 위반은 시간 간격이, 슬롯 침범은 프레임 안의 이웃이,
  고정 송신기는 신호 세기가 결정한다. 하나의 다중분류기로 묶으면 드문 코드가 흔한
  코드에 묻힌다 — 기존 XGBoost 트랙이 코드별 9종을 두는 이유와 같다.

무엇을 배우나
  <b>룰베이스가 붙인 라벨</b>이다. 정답지가 아니다. 그래야 실해역에 그대로 옮길 수
  있다(실측에는 정답이 없다). 대신 채점은 정답지로 한다 — 그 둘을 나눠 두면
  "ML 이 룰보다 더 잡은 것"이 발견인지 오탐인지 가릴 수 있다(설계 §6-1).

분할은 MMSI 단위다(생성기가 정한 split 을 그대로 쓴다). 같은 배가 train 과 test 에
동시에 있으면 안 된다 — CLAUDE.md 불변 규칙.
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
MODEL_DIR = OUT / "models"

from aisint.core.features import FEATURE_EXCLUDE  # noqa: E402

# 학습에서 반드시 빼는 것 — 라벨 자체, 정답지, 메타
DROP_ALWAYS = {"mmsi", "vsi_time", "frame", "site_id", "channel", "vsi_slot",
               "truth_msg", "truth_vessel", "truth_matched", "split", "split_gen", "vessel_profile",
               "msg_type", "segment_id"}
MIN_POSITIVE = 200          # 이보다 적은 양성은 학습하지 않는다


def feature_cols(X: pd.DataFrame, codes: list[str]) -> list[str]:
    bad = DROP_ALWAYS | set(codes) | set(FEATURE_EXCLUDE)
    cols = [c for c in X.columns
            if c not in bad and pd.api.types.is_numeric_dtype(X[c])]
    return cols


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table.parquet")
    ap.add_argument("--rounds", type=int, default=200)
    # ASM 표는 파일 이름 앞에 asm_ 을 붙여 AIS 산출물과 갈라 둔다 (표가 서로 다른
    # 모집단이라 코드·feature 목록도 따로 가야 한다)
    ap.add_argument("--prefix", default="", help="산출물 이름 접두 (예: asm_)")
    ap.add_argument("--min-pos", type=int, default=MIN_POSITIVE,
                    help="이보다 양성이 적은 코드는 건너뛴다 (ASM 표는 작아서 50 권장)")
    a = ap.parse_args()

    import xgboost as xgb

    X = pd.read_parquet(a.table)
    meta = json.loads((OUT / f"{a.prefix}ml_codes.json").read_text())
    codes = meta["codes"]
    # 라벨 컬럼은 학습 코드 목록에 없어도 전부 feature 에서 뺀다 — LABEL_EXCLUDE 로
    # 빠진 코드(RI_TOO_FAST 등)의 컬럼이 feature 로 새면 규칙 판정값 금지 위반이다.
    label_cols = set(codes) | set(meta.get("rule_codes", [])) | set(meta.get("threat_codes", []))
    feats = feature_cols(X, sorted(label_cols))
    print(f"표 {X.shape} · feature {len(feats)}개 · 코드 {len(codes)}개")

    tr = X.split == "train"
    va = X.split == "valid"
    te = X.split == "test"
    print(f"train {tr.sum():,} / valid {va.sum():,} / test {te.sum():,}\n")

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    report = []
    for c in codes:
        pos = int(X.loc[tr, c].sum())
        if pos < a.min_pos:
            print(f"  {c:30s} 양성 {pos:>7,} — 건너뜀 (< {a.min_pos})")
            report.append({"code": c, "trained": False, "train_pos": pos})
            continue

        dtr = xgb.DMatrix(X.loc[tr, feats], label=X.loc[tr, c])
        dva = xgb.DMatrix(X.loc[va, feats], label=X.loc[va, c])
        # 양성이 드문 코드가 많아 scale_pos_weight 로 균형을 맞춘다
        spw = max(1.0, (tr.sum() - pos) / max(pos, 1))
        params = {"objective": "binary:logistic", "eval_metric": "aucpr",
                  "max_depth": 6, "eta": 0.1, "subsample": 0.8,
                  "colsample_bytree": 0.8, "scale_pos_weight": spw,
                  "nthread": 8, "seed": 42}
        bst = xgb.train(params, dtr, a.rounds, evals=[(dva, "valid")],
                        early_stopping_rounds=20, verbose_eval=False)
        bst.save_model(str(MODEL_DIR / f"{c}.json"))

        # 임계는 valid 에서 F1 이 가장 큰 값으로 고정한다 (test 는 만지지 않는다)
        pv = bst.predict(xgb.DMatrix(X.loc[va, feats]))
        yv = X.loc[va, c].to_numpy()
        best = (0.0, 0.5)
        for th in np.arange(0.05, 0.96, 0.05):
            pred = pv >= th
            tp = (pred & (yv == 1)).sum()
            if tp == 0:
                continue
            p = tp / pred.sum(); r = tp / (yv == 1).sum()
            f1 = 2 * p * r / (p + r)
            if f1 > best[0]:
                best = (f1, float(th))
        report.append({"code": c, "trained": True, "train_pos": pos,
                       "valid_f1": best[0], "threshold": best[1],
                       "best_iteration": int(bst.best_iteration)})
        print(f"  {c:30s} 양성 {pos:>7,}  valid F1 {best[0]:.3f}  임계 {best[1]:.2f}")

    (OUT / f"{a.prefix}ml_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (OUT / f"{a.prefix}ml_features.json").write_text(json.dumps(feats, ensure_ascii=False, indent=2))
    print(f"\n모델 {MODEL_DIR} · 보고 {OUT / (a.prefix + 'ml_report.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
