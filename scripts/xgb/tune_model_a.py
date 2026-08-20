"""하이퍼파라미터 랜덤 탐색 — valid PR-AUC 기준 (설계서 §6.2 출발점 대비).

원칙 (IMPROVEMENT_PLAN v2 §3·§4):
  · 선택은 전부 valid 에서 — test 는 건드리지 않는다
  · 후보 0번 = 기본값 → 기본값보다 나빠지는 선택은 구조적으로 불가능
  · 대상은 배우고 있는 코드만 — TIMEOUT 2종(표본 한계)·FATDMA(이미 1.0)·
    SLOT 2종(0.89, 나무 0~2그루로 포화)은 탐색해도 의미가 없어 제외

사용:
  ./venv/bin/python scripts/tune_model_a.py                          # 기본 4코드
  ./venv/bin/python scripts/tune_model_a.py --codes RI_TOO_FAST
산출: output/model_a/tuned_params.json — train_model_a.py 가 자동 적용
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np
import pandas as pd
from xgboost import XGBClassifier

from aisint.core.codes import EVENT9
from aisint.core.features import feature_cols_for
from aisint.core.splits import split_by_mmsi
from train_model_a import PARAMS          # 같은 출발점·조기 종료 설정 공유

OUT = ROOT / "output" / "shared"
TUNED = OUT / "model_a" / "tuned_params.json"
DEFAULT_CODES = ["RI_TOO_FAST", "RI_INTERVAL_BAD", "RI_UNDER_REPORT",
                 "INTRUSION_OFFENSE"]

SPACE = {
    "max_depth": [4, 5, 6, 8],
    "learning_rate": [0.05, 0.1, 0.2],
    "min_child_weight": [1.0, 5.0, 10.0, 20.0],
    "reg_lambda": [1.0, 5.0, 10.0],
    "subsample": [0.7, 0.8, 0.9],
    "colsample_bytree": [0.6, 0.8, 1.0],
}
N_SAMPLES = 11                             # + 기본값 1 = 총 12 후보


def sample_configs() -> list[dict]:
    rng = np.random.default_rng(7)
    configs = [{}]                         # 0번 = 기본값
    seen = set()
    while len(configs) < N_SAMPLES + 1:
        c = {k: rng.choice(v).item() for k, v in SPACE.items()}
        key = tuple(sorted(c.items()))
        if key not in seen:
            seen.add(key)
            configs.append(c)
    return configs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",")]

    meta = json.loads((OUT / "train_meta.json").read_text())
    t = pd.read_parquet(OUT / "train_table.parquet")
    bucket = split_by_mmsi(t, EVENT9)
    F = t[meta["feature_cols"]].astype("float32")
    configs = sample_configs()

    tuned = json.loads(TUNED.read_text()) if TUNED.exists() else {}
    for code in codes:
        usable = ~t[f"hold_{meta['code_group'][code]}"]
        tr = (bucket == "train") & usable
        va = (bucket == "valid") & usable
        y_tr, y_va = t.loc[tr, code], t.loc[va, code]
        Fc = F[feature_cols_for(code, meta["feature_cols"])]  # 변경기록 0019
        spw = float((len(y_tr) - y_tr.sum()) / max(y_tr.sum(), 1))

        results = []
        for i, cfg in enumerate(configs):
            t0 = time.time()
            m = XGBClassifier(**(PARAMS | cfg), scale_pos_weight=spw)
            m.fit(Fc[tr], y_tr, eval_set=[(Fc[va], y_va)], verbose=False)
            score = float(m.best_score)              # valid aucpr @ best_iteration
            results.append((score, cfg))
            tag = "기본값" if i == 0 else f"후보{i:2d}"
            print(f"{code:<24} {tag}  valid PR-AUC {score:.4f}  ({time.time()-t0:.0f}s)")

        best_score, best_cfg = max(results, key=lambda r: r[0])
        default_score = results[0][0]
        tuned[code] = {"params": best_cfg, "valid_aucpr": round(best_score, 4),
                       "default_valid_aucpr": round(default_score, 4)}
        gain = best_score - default_score
        print(f"→ {code}: 기본 {default_score:.4f} → 최적 {best_score:.4f} "
              f"({gain:+.4f}) {best_cfg or '(기본값 유지)'}\n")

    TUNED.write_text(json.dumps(tuned, ensure_ascii=False, indent=2))
    print(f"저장 → {TUNED}")


if __name__ == "__main__":
    main()
