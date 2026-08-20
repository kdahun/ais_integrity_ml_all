"""통합 판정 래퍼의 설정(judge_config.json) 생성 — 재설계 §6 (ML_RATIONALE.md).

valid 분할에서 코드별로:
  1. 확률 캘리브레이션 곡선 (isotonic) — scale_pos_weight 로 부풀려진 확률을
     실제 비율에 맞게 보정 (https://scikit-learn.org/stable/modules/calibration.html)
  2. Fβ 최대 임계값 — 놓침/오경보 비대칭을 코드별 β로 반영
     (치명 β=2 재현율 우선, 다발 β=0.5 정밀도 우선)
을 계산해 저장한다. 신뢰도 등급(A/B/C)·치명도 가중(W)은 ML_RATIONALE §4·§6
의 배정을 따른다 — W 와 승격 컷은 관제 도메인 확인 전 잠정값.

사용:  ./venv/bin/python scripts/build_judge_config.py
산출:  output/model_a/judge_config.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import precision_recall_curve
from xgboost import XGBClassifier

from aisint.core.codes import EVENT9
from aisint.core.features import feature_cols_for
from aisint.core.splits import split_by_mmsi

OUT = ROOT / "output" / "shared"
MODEL_DIR = OUT / "model_a"

# 코드별 정책 (ML_RATIONALE §4 등급 배정, §6 β·W) — W 는 잠정
POLICY = {
    #                            tier  beta   W
    "RI_TOO_FAST":              ("A",  0.5,  1.0),
    "RI_INTERVAL_BAD":          ("B",  0.5,  1.0),
    "RI_UNDER_REPORT":          ("B",  0.5,  1.0),
    "SLOT_NUM_MISMATCH":        ("A",  1.0,  2.0),
    "SLOT_NUM_OFFSET_SYNC":     ("A",  1.0,  2.0),
    "TIMEOUT_NOT_DECREMENTED":  ("C",  1.0,  2.0),
    "TIMEOUT_REINIT_OUT_OF_RANGE": ("C", 1.0, 2.0),
    "INTRUSION_OFFENSE":        ("B",  2.0,  3.0),
    "FATDMA_INTRUSION":         ("A",  2.0,  3.0),
}
TIER_COEF = {"A": 1.0, "B": 0.3, "C": 0.0}   # 승격 계산의 신뢰도 계수
VERDICT = {"v_min_msgs": 50,                  # registry DEFAULTS 와 동일
           "score_promote": 1.0,              # 잠정 — eval 분포 보고 조정
           "score_observe": 0.05}


def fbeta_best_threshold(y, prob, beta: float) -> tuple[float, float]:
    """valid 에서 Fβ 최대 임계값과 그때의 Fβ. train_model_a.tuned_f1 의 일반화."""
    prec, rec, thr = precision_recall_curve(y, prob)
    b2 = beta * beta
    f = (1 + b2) * prec * rec / np.maximum(b2 * prec + rec, 1e-12)
    i = min(f[:-1].argmax(), len(thr) - 1)
    return float(thr[i]), float(f[i])


def main() -> None:
    meta = json.loads((OUT / "train_meta.json").read_text())
    table = pd.read_parquet(OUT / "train_table.parquet")
    feats = meta["feature_cols"]
    bucket = split_by_mmsi(table, EVENT9)
    F = table[feats].astype("float32")

    cfg = {"tier_coef": TIER_COEF, "verdict": VERDICT,
           "feature_cols": feats, "codes": {}}
    for code in EVENT9:
        grp = meta["code_group"][code]
        va = ((bucket == "valid") & ~table[f"hold_{grp}"]).to_numpy()
        y_va = table.loc[va, code].to_numpy()
        assert y_va.sum() > 0, f"{code}: hold 제외 후 valid 양성 0 — 임계 탐색 불가"

        feats_c = feature_cols_for(code, feats)      # 코드별 제외 (변경기록 0019)
        xgb = XGBClassifier()
        xgb.load_model(MODEL_DIR / f"xgb_{code}.json")
        p_raw = xgb.predict_proba(F[feats_c][va])[:, 1]

        # 1) isotonic 캘리브레이션 — 곡선 점만 저장 (런타임은 np.interp).
        #    임계 탐색도 "저장될 반올림 곡선"으로 보정한 확률에서 한다 —
        #    적합 곡선과 저장 곡선이 다르면 경계 확률의 판정이 뒤집힐 수 있다.
        ir = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        ir.fit(p_raw, y_va)
        xs = np.round(ir.X_thresholds_, 6)
        ys = np.round(ir.y_thresholds_, 6)
        p_cal = np.interp(p_raw, xs, ys)          # 런타임과 동일한 경로

        # 2) 보정 확률 기준 Fβ 최대 임계
        tier, beta, w = POLICY[code]
        thr, fbeta = fbeta_best_threshold(y_va, p_cal, beta)

        cfg["codes"][code] = {
            "group": grp, "tier": tier, "beta": beta, "weight": w,
            "threshold": float(thr), "valid_fbeta": round(fbeta, 4),
            "feature_cols": feats_c,          # 코드별 목록 — judge 런타임용
            "calibration": {"x": xs.tolist(), "y": ys.tolist()},
            "n_valid": int(va.sum()), "pos_valid": int(y_va.sum()),
        }
        print(f"{code:<28} tier={tier} β={beta:<3} thr={thr:.4f} "
              f"validFβ={fbeta:.3f}  보정점 {len(ir.X_thresholds_)}개 "
              f"(양성 {int(y_va.sum())})")

    path = MODEL_DIR / "judge_config.json"
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
    print(f"\n저장 → {path}")


if __name__ == "__main__":
    main()
