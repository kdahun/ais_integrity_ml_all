"""M2+ 실행기 — 전방 feature 보강 + 전역 참조(게이트·근거) + 코드별 kNN 학습
+ 임계 튜닝 + 버전별 output 리포트.

valid 버킷만 사용 (test 봉인 유지).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, average_precision_score, f1_score,
                             log_loss, precision_recall_curve, precision_score,
                             recall_score)

from aisint.core import config                              # noqa: E402
from aisint.core.codes import EVENT9                        # noqa: E402
# registry 는 통합(2026-08-20) 때 engines/knn 으로 옮겨졌다 — core 에는 없다.
# 콘솔(apps/console/app.py)과 같은 경로를 쓴다.
from aisint.engines.knn import registry                     # noqa: E402
from aisint.core.forward import FORWARD_COLS, add_forward_features  # noqa: E402
from aisint.engines.knn.percode import build_percode, predict_percode      # noqa: E402
from aisint.engines.knn.reference import build, calibrate_gate, load_table  # noqa: E402
from aisint.engines.knn.report import save_version                 # noqa: E402

GROUP_HOLD = {"R1-1": "hold_R1-1", "R1-2": "hold_R1-2", "R1-3": "hold_R1-3"}
VALID_SAMPLE = 60_000
POS_TOPUP = 2_000

rng = np.random.default_rng(config.SEED)


def sample_idx(idx, n):
    return idx if len(idx) <= n else pd.Index(rng.choice(idx.to_numpy(), n, replace=False))


def ensure_forward(table: pd.DataFrame) -> pd.DataFrame:
    if all(c in table.columns for c in FORWARD_COLS):
        return table
    print("[전방] 판정 지연(B) feature 계산 → table.parquet 갱신 …")
    table = add_forward_features(table)
    table.to_parquet(config.DATA / "table.parquet")
    return table


def main():
    import joblib

    table, bucket = load_table()
    table = ensure_forward(table)
    meta = json.load(open(config.ML_OUTPUT / "train_meta.json"))
    base_feats, code_group = meta["feature_cols"], meta["code_group"]

    # 승격된 신규 카테고리 유지 (재학습과 동일 경로)
    # loop.* 는 통합 이전 패키지명(ais_integrity_loop) — 지금은 engines/knn 이다.
    from aisint.engines.knn import retrain as retrain_mod
    extra = {}
    store_p = config.DATA / "unknown_store.parquet"
    if store_p.exists():
        store = pd.read_parquet(store_p)
        for dossier, rec in registry.latest_decisions().items():
            if rec["decision"] == "promote":
                code = rec["category"].strip().upper().replace(" ", "_")
                extra[code] = retrain_mod._mask_for(table, store, rec)

    print("[1/4] 전역 참조 지도 (게이트·근거·신규 카테고리) …")
    build(table, bucket, extra_labels=extra or None)

    print("[2/4] 코드별 kNN 엔진 (feature 선택 + B팔 전방) …")
    engines = build_percode(table, bucket, base_feats, code_group)
    joblib.dump(engines, config.ARTIFACTS / "percode.joblib")

    print("[3/4] 게이트 보정 + 코드별 임계 튜닝 (valid) …")
    calibrate_gate(table, bucket)
    is_va = bucket == "valid"

    va_i = sample_idx(table.index[is_va], VALID_SAMPLE)
    for c in EVENT9:
        va_i = va_i.union(sample_idx(table.index[is_va & (table[c] == 1)], POS_TOPUP))
    va = table.loc[va_i]
    probs = predict_percode(engines, va)

    thr_p = config.ARTIFACTS / "thresholds.json"
    thresholds = json.load(open(thr_p)) if thr_p.exists() else {}
    metrics = {}
    for c in EVENT9:
        ok = (va[GROUP_HOLD[code_group[c]]] == 0).to_numpy()
        y, p = va[c].to_numpy()[ok], probs[c].to_numpy()[ok]
        if y.sum() == 0:
            continue
        prec, rec, thr = precision_recall_curve(y, p)
        f1c = 2 * prec * rec / np.maximum(prec + rec, 1e-9)
        k = int(np.argmax(f1c[:-1]))
        t = float(thr[k])
        pred = p >= t
        metrics[c] = {
            "threshold": round(t, 4),
            "f1": round(float(f1_score(y, pred)), 3),
            "precision": round(float(precision_score(y, pred, zero_division=0)), 3),
            "recall": round(float(recall_score(y, pred)), 3),
            "accuracy": round(float(accuracy_score(y, pred)), 4),
            "pr_auc": round(float(average_precision_score(y, p)), 3),
            "logloss": round(float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6),
                                            labels=[0, 1])), 4),
            "n_pos": int(y.sum()),
        }
        thresholds[c] = {"threshold": t, "valid_f1": metrics[c]["f1"],
                         "valid_pr_auc": metrics[c]["pr_auc"],
                         "n_pos": metrics[c]["n_pos"]}
    json.dump(thresholds, open(thr_p, "w"), ensure_ascii=False, indent=2)

    print("[4/4] 버전 저장 + 리포트 …")
    v = registry.bump_version()
    save_version(v["version"], metrics,
                 note="코드별 feature 선택 + B팔(판정 지연) 전방 feature + 균형 참조")

    print(f"\n[valid 성적 — 모델 v{v['version']}, 표본 {len(va):,}행]")
    for c, m in sorted(metrics.items(), key=lambda x: -x[1]["f1"]):
        print(f"  {c:28s} F1 {m['f1']:.3f} · P {m['precision']:.3f} · "
              f"R {m['recall']:.3f} · PR-AUC {m['pr_auc']:.3f} · "
              f"loss {m['logloss']:.3f}")


if __name__ == "__main__":
    main()
