#!/usr/bin/env python3
"""코드별 XGBoost 하이퍼파라미터 탐색 — 운영 임계(기본 0.85)에서의 F1 을 목표로.

    ./venv/bin/python scripts/datagen/tune_ml.py                                  # AIS
    ./venv/bin/python scripts/datagen/tune_ml.py --table output/datagen/asm_ml_table.parquet \
        --prefix asm_ --min-pos 50                                                # ASM

train_ml.py 와 무엇이 다른가
  ① 하이퍼파라미터를 고정하지 않고 후보 6벌을 코드마다 겨룬다. 기존 설정은
     max_depth 6 · eta 0.1 하나였고, 상당수 코드가 나무 1~3그루에서 일찍 멈췄다.
  ② 선정 기준이 "valid 에서 임계 0.85 로 잘랐을 때의 F1" 이다 — 운영 방침이
     "확신 높은 것만 위반으로 표시" 로 정해졌으므로, 그 지점에서 잘하는 모델을
     뽑는다. (동률이면 PR-AUC 가 높은 쪽 — 확률 순위가 좋은 모델을 선호)
  ③ scale_pos_weight 를 후보에 넣는다. spw 는 확률 눈금을 위로 밀어 올리므로
     고정 임계와 상호작용이 크다 — spw=1(안 씀)이 높은 임계에선 오히려 나은
     코드가 있다. 어느 쪽이 맞는지는 데이터가 정한다.

test 는 여기서 절대 읽지 않는다 — 고르는 데이터(valid)와 검증 데이터(test)의
분리가 이 스크립트의 존재 이유다. test 채점은 eval_ml.py 가 한다.

산출 (기존 train_ml 과 같은 이름 — eval_ml·화면이 그대로 읽는다)
  output/datagen/models/<CODE>.json         이긴 모델
  output/datagen/<prefix>ml_report.json     코드별 선정 결과 (threshold=운영 임계)
  output/datagen/<prefix>ml_features.json   feature 목록
  output/datagen/<prefix>ml_tuning.json     후보별 성적 전체 (재현·감사용)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from aisint.core.features import FEATURE_EXCLUDE  # noqa: E402

OUT = ROOT / "output" / "datagen"
MODEL_DIR = OUT / "models"

# train_ml.py 와 같은 규칙 — 키·시각·정답 컬럼은 feature 가 아니다
DROP_ALWAYS = {"mmsi", "vsi_time", "frame", "site_id", "channel", "vsi_slot",
               "split", "split_gen", "vessel_profile", "truth_msg", "truth_vessel",
               "truth_matched", "sentence_type", "msg_type_str"}


def feature_cols(X: pd.DataFrame, codes: list[str]) -> list[str]:
    bad = DROP_ALWAYS | set(codes) | set(FEATURE_EXCLUDE)
    return [c for c in X.columns if c not in bad and X[c].dtype.kind in "biufc"]


# ── 후보 6벌 ─────────────────────────────────────────────────────────
# spw: "ratio"=음성/양성 그대로(기존), "sqrt"=완화, 1=안 씀.
# 깊이·학습률·잎 최소가 서로 보완되게 골랐다 — 전부 겨루면 코드별 승자가 갈린다.
GRID = [
    dict(max_depth=6, eta=0.10, min_child_weight=1, spw="ratio"),   # ≈ 기존 설정
    dict(max_depth=4, eta=0.10, min_child_weight=5, spw="ratio"),   # 얕게 — 과적합 억제
    dict(max_depth=8, eta=0.05, min_child_weight=5, spw="sqrt"),    # 깊게·천천히
    dict(max_depth=6, eta=0.10, min_child_weight=1, spw=1),         # 불균형 보정 없이
    dict(max_depth=6, eta=0.05, min_child_weight=3, spw="sqrt"),    # 중간
    dict(max_depth=8, eta=0.10, min_child_weight=1, spw=1),         # 깊게·보정 없이
]
ROUNDS, EARLY_STOP = 500, 40


def f1_at(prob: np.ndarray, y: np.ndarray, thr: float) -> tuple[float, float, float]:
    pred = prob >= thr
    tp = int((pred & y).sum())
    if tp == 0:
        return 0.0, 0.0, 0.0
    p, r = tp / pred.sum(), tp / y.sum()
    return 2 * p * r / (p + r), p, r


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", default=str(OUT / "ml_table.parquet"))
    ap.add_argument("--prefix", default="")
    ap.add_argument("--min-pos", type=int, default=200)
    ap.add_argument("--threshold", type=float, default=0.85,
                    help="운영 임계 — 이 지점의 valid F1 로 후보를 겨룬다")
    a = ap.parse_args()

    import xgboost as xgb
    from sklearn.metrics import average_precision_score

    X = pd.read_parquet(a.table)
    meta = json.loads((OUT / f"{a.prefix}ml_codes.json").read_text())
    codes = meta["codes"]
    # 라벨 컬럼은 학습 코드 목록에 없어도 전부 feature 에서 뺀다 — LABEL_EXCLUDE 로
    # 빠진 코드(RI_TOO_FAST 등)의 컬럼이 feature 로 새면 규칙 판정값 금지 위반이다.
    label_cols = set(codes) | set(meta.get("rule_codes", [])) | set(meta.get("threat_codes", []))
    # feature 는 train_ml 이 저장한 목록을 그대로 쓴다 — 여기서 다시 계산하면
    # 제외 규칙이 조금만 달라도 모델·화면·채점이 서로 다른 축을 보게 된다.
    # (표의 feature 구성을 바꿨다면 ml_features.json 을 지우고 돌릴 것.)
    fj = OUT / f"{a.prefix}ml_features.json"
    feats = json.loads(fj.read_text()) if fj.exists() else feature_cols(X, sorted(label_cols))
    tr, va = X.split == "train", X.split == "valid"
    print(f"표 {X.shape} · feature {len(feats)}개 · 코드 {len(codes)}개 · "
          f"운영 임계 {a.threshold}")
    print(f"train {tr.sum():,} / valid {va.sum():,}  (test 는 읽지 않는다)\n")

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    report, audit = [], {}
    for c in codes:
        pos = int(X.loc[tr, c].sum())
        if pos < a.min_pos:
            report.append({"code": c, "trained": False, "train_pos": pos})
            print(f"  {c:30s} 양성 {pos:>7,} — 건너뜀 (< {a.min_pos})")
            continue

        ytr, yva = X.loc[tr, c].to_numpy(), X.loc[va, c].to_numpy().astype(bool)
        dtr = xgb.DMatrix(X.loc[tr, feats], label=ytr)
        dva = xgb.DMatrix(X.loc[va, feats], label=yva)
        ratio = (tr.sum() - pos) / max(pos, 1)

        trials, best = [], None
        for g in GRID:
            if g["spw"] == "ratio":
                spw = max(1.0, ratio)
            elif g["spw"] == "sqrt":
                spw = max(1.0, float(np.sqrt(ratio)))
            else:
                spw = float(g["spw"])
            # early stopping 은 <b>logloss</b> 로 한다. aucpr 은 순위만 보므로
            # 분리가 쉬운 코드에서 나무 1그루 만에 포화해 멈추고, 그러면 확률이
            # 0.5 근처에 머물러 높은 임계(0.85)에 영원히 못 닿는다. logloss 는
            # 확률이 정답 쪽으로 벼려지는 동안 계속 내려가므로 알맞게 더 키운다.
            params = {"objective": "binary:logistic", "eval_metric": "logloss",
                      "tree_method": "hist", "max_depth": g["max_depth"],
                      "eta": g["eta"], "min_child_weight": g["min_child_weight"],
                      "subsample": 0.8, "colsample_bytree": 0.8,
                      "scale_pos_weight": spw, "nthread": 8, "seed": 42}
            bst = xgb.train(params, dtr, ROUNDS, evals=[(dva, "valid")],
                            early_stopping_rounds=EARLY_STOP, verbose_eval=False)
            pv = bst.predict(dva, iteration_range=(0, bst.best_iteration + 1))
            f1, p, r = f1_at(pv, yva, a.threshold)
            ap_ = float(average_precision_score(yva, pv)) if yva.sum() else 0.0
            trials.append({**g, "spw_val": round(float(spw), 1),
                           "trees": int(bst.best_iteration) + 1,
                           "valid_f1@thr": round(f1, 4), "valid_prec": round(p, 4),
                           "valid_rec": round(r, 4), "valid_prauc": round(ap_, 4)})
            # 1순위 임계점 F1, 동률이면 PR-AUC — 확률 순위가 좋은 쪽을 남긴다
            key = (round(f1, 4), round(ap_, 4))
            if best is None or key > best[0]:
                best = (key, bst, trials[-1])

        _, bst, t = best
        bst.save_model(str(MODEL_DIR / f"{c}.json"))
        audit[c] = trials
        report.append({"code": c, "trained": True, "train_pos": pos,
                       "valid_f1": t["valid_f1@thr"], "threshold": a.threshold,
                       "valid_prauc": t["valid_prauc"], "trees": t["trees"],
                       "params": {k: t[k] for k in
                                  ("max_depth", "eta", "min_child_weight", "spw_val")},
                       "best_iteration": t["trees"] - 1})
        print(f"  {c:30s} 양성 {pos:>7,}  F1@{a.threshold} {t['valid_f1@thr']:.3f}  "
              f"PR-AUC {t['valid_prauc']:.3f}  "
              f"(depth{t['max_depth']} eta{t['eta']} spw{t['spw_val']} "
              f"나무{t['trees']})")

    (OUT / f"{a.prefix}ml_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2))
    (OUT / f"{a.prefix}ml_features.json").write_text(
        json.dumps(feats, ensure_ascii=False, indent=2))
    (OUT / f"{a.prefix}ml_tuning.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2))
    print(f"\n모델 {MODEL_DIR} · 보고 {OUT / (a.prefix + 'ml_report.json')} · "
          f"감사 {OUT / (a.prefix + 'ml_tuning.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
