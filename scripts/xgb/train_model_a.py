"""Phase 2 — 모델 A 4단계 베이스라인 학습·평가 (설계서 §6~§8).

  1. 항상 "정상"          ← 최소 기준선
  2. 단일 임계 규칙 재구현  ← 규칙 로직 근사 (예약 정보 없는 코드는 약한 근사)
  3. 결정 트리 (깊이 5)    ← 해석 가능
  4. GBDT (XGBoost)      ← 3번 대비 크게 좋아져야 쓸 이유가 있다

학습·평가 모두 코드별 hold 마스크 적용 — hold 행은 정답이 없다 (§1.3).
코드별 scale_pos_weight (§7.2), 조기 종료는 valid aucpr (§6.2).

사용 (전체 또는 일부 코드만):
  ./venv/bin/python scripts/train_model_a.py
  ./venv/bin/python scripts/train_model_a.py --codes RI_TOO_FAST,RI_INTERVAL_BAD

산출  output/model_a/xgb_{code}.json, metrics_{code}.json, preds_{code}.parquet
요약은 scripts/summarize_model_a.py 가 만든다.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, precision_recall_curve
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from aisint.core.codes import EVENT9
from aisint.core.features import feature_cols_for
from aisint.core.splits import leakage_check, split_by_mmsi

OUT = ROOT / "output" / "shared"
MODEL_DIR = OUT / "model_a"

# §6.2 하이퍼파라미터 출발점
PARAMS = dict(
    n_estimators=1000,          # 상한. 조기 종료가 실제 개수를 결정
    learning_rate=0.1,
    max_depth=6,
    min_child_weight=1.0,
    reg_lambda=1.0,
    subsample=0.8,
    colsample_bytree=0.8,
    tree_method="hist",
    eval_metric=["logloss", "aucpr"],   # 마지막 지표(aucpr)가 조기 종료 기준 — 불균형 때문
    early_stopping_rounds=50,
    n_jobs=-1,
    random_state=42,
)


def rule_baseline(X: pd.DataFrame, code: str) -> np.ndarray:
    """베이스라인 2 — 단일 임계 규칙 근사 (registry.DEFAULTS 임계 참조).

    규칙엔진 로직의 재현이 아니라 feature 로 표현 가능한 근사다.
    침범 2코드는 예약 정보가 없어 '슬롯 후착 점유'라는 약한 근사만 가능.
    """
    rules = {
        "RI_TOO_FAST": X["dt_ratio"] < 0.5,                       # fast_factor
        "RI_INTERVAL_BAD": X["grid_dev_norm"] > 1.0,              # ±0.2·NI 격자 밖
        "RI_UNDER_REPORT": X["k_multiple"] >= 3,                  # 2건 이상 연속 미수신
        "SLOT_NUM_MISMATCH": X["slot_num_delta"].abs() > 2,       # 주장≠실제 (SYNC_SLOT_TOL)
        "SLOT_NUM_OFFSET_SYNC": (X["snd_med_15m"].abs() > 2) & (X["snd_dom_rate_15m"] >= 0.7),
        "TIMEOUT_NOT_DECREMENTED": X["timeout_chain_err"].abs() > 0,   # 같은 슬롯 감소 위반
        "TIMEOUT_REINIT_OUT_OF_RANGE": (X["timeout_reinit_chain"] == 1) & (X["timeout_in_range"] == 0),
        "INTRUSION_OFFENSE": (X["slot_owned_by_other"] == 1) & (X["owned_dist_km"] < 15),  # INTR_NEAR_KM
        "FATDMA_INTRUSION": X["is_reserved"] == 1,               # 기지국 예약 슬롯 사용
    }
    return rules[code].fillna(False).to_numpy().astype(float)


def tuned_f1(y_true, prob, prob_valid, y_valid) -> tuple[float, float]:
    """valid 에서 F1 최대 임계를 고르고 test F1 을 잰다. (임계, F1) 반환."""
    prec, rec, thr = precision_recall_curve(y_valid, prob_valid)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    best = thr[min(f1[:-1].argmax(), len(thr) - 1)]
    return float(best), float(f1_score(y_true, prob >= best))


def evaluate(name, y_test, prob_test, y_valid=None, prob_valid=None) -> dict:
    m = {"model": name,
         "pr_auc": float(average_precision_score(y_test, prob_test)),
         "f1@0.5": float(f1_score(y_test, prob_test >= 0.5))}
    if prob_valid is not None:
        m["threshold"], m["f1@tuned"] = tuned_f1(y_test, prob_test, prob_valid, y_valid)
    return m


HISTORY = MODEL_DIR / "history.jsonl"
RUNS = OUT / "runs"


def git_short() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True,
                              cwd=ROOT).stdout.strip() or "?"
    except OSError:
        return "?"


def append_history(run_id: str, code: str, n_features: int,
                   results: list[dict]) -> str:
    """실행마다 성적을 누적 기록하고, 직전 기록 대비 변화를 문자열로 돌려준다."""
    xgb_res = [b for b in results if b["model"] == "xgboost"][0]
    prev = None
    if HISTORY.exists():
        for line in HISTORY.read_text().splitlines():
            rec = json.loads(line)
            if rec["code"] == code:
                prev = rec
    rec = {"ts": datetime.now().isoformat(timespec="seconds"),
           "git": run_id.split("_")[-1], "run": run_id,
           "code": code, "n_features": n_features,
           "pr_auc": round(xgb_res["pr_auc"], 4),
           "f1_tuned": round(xgb_res["f1@tuned"], 4)}
    with open(HISTORY, "a") as f:
        f.write(json.dumps(rec) + "\n")
    if prev is None:
        return "(첫 기록)"
    d_auc = rec["pr_auc"] - prev["pr_auc"]
    d_f1 = rec["f1_tuned"] - prev["f1_tuned"]
    return f"Δ PR-AUC {d_auc:+.3f}, ΔF1 {d_f1:+.3f} (직전 {prev['git']})"


def snapshot_run(run_id: str, codes: list[str], feats: list[str],
                 with_preds: bool) -> Path:
    """이번 실행의 산출물을 output/runs/<run_id>/ 에 버전별로 보관한다.

    모델(코드당 ~0.5MB)·성적 json 은 항상, 예측 parquet(총 ~34MB)은 옵션.
    이전 실행으로 되돌아가려면 그 폴더의 xgb_*.json 을 load_model 하면 된다.
    """
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    patterns = ["xgb_*.json", "metrics_*.json"] + \
        (["preds_*.parquet"] if with_preds else [])
    for pat in patterns:
        for f in MODEL_DIR.glob(pat):
            shutil.copy2(f, run_dir / f.name)
    (run_dir / "run_info.json").write_text(json.dumps({
        "run_id": run_id, "codes": codes, "n_features": len(feats),
        "feature_cols": feats, "with_preds": with_preds,
    }, ensure_ascii=False, indent=2))
    return run_dir


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default=",".join(EVENT9))
    ap.add_argument("--snapshot-preds", action="store_true",
                    help="예측 parquet(~34MB)까지 버전 폴더에 보관")
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",")]
    assert set(codes) <= set(EVENT9), f"모르는 코드: {set(codes) - set(EVENT9)}"

    meta = json.loads((OUT / "train_meta.json").read_text())
    table = pd.read_parquet(OUT / "train_table.parquet")
    feats = meta["feature_cols"]

    bucket = split_by_mmsi(table, EVENT9)
    leakage_check(table, bucket)
    assert not set(feats) & {"mmsi", "vsi_time"}, "메타 컬럼이 feature 에 섞였다"
    F = table[feats].astype("float32")

    MODEL_DIR.mkdir(exist_ok=True)
    run_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{git_short()}"
    for code in codes:
        t0 = time.time()
        usable = ~table[f"hold_{meta['code_group'][code]}"]      # §3.3 출력별 마스크
        tr = (bucket == "train") & usable
        va = (bucket == "valid") & usable
        te = (bucket == "test") & usable
        y = table[code]
        y_tr, y_va, y_te = y[tr], y[va], y[te]
        feats_c = feature_cols_for(code, feats)      # 코드별 제외 (변경기록 0019)
        Fc = F[feats_c]

        results = [evaluate("always_normal", y_te, np.zeros(int(te.sum())))]
        results.append(evaluate("rule_reimpl", y_te, rule_baseline(table[te], code)))

        tree = DecisionTreeClassifier(max_depth=5, class_weight="balanced",
                                      random_state=42)
        tree.fit(Fc[tr], y_tr)
        results.append(evaluate("tree_depth5", y_te, tree.predict_proba(Fc[te])[:, 1],
                                y_va, tree.predict_proba(Fc[va])[:, 1]))

        spw = float((len(y_tr) - y_tr.sum()) / max(y_tr.sum(), 1))   # §7.2
        # tune_model_a.py 가 valid 에서 고른 코드별 최적 파라미터가 있으면 적용
        tuned_path = MODEL_DIR / "tuned_params.json"
        tuned = json.loads(tuned_path.read_text()) if tuned_path.exists() else {}
        override = tuned.get(code, {}).get("params", {})
        xgb = XGBClassifier(**(PARAMS | override), scale_pos_weight=spw)
        # eval_set 에 train 도 넣어 학습 곡선을 기록한다 (조기 종료는 마지막=valid 기준)
        xgb.fit(Fc[tr], y_tr, eval_set=[(Fc[tr], y_tr), (Fc[va], y_va)], verbose=False)
        hist = xgb.evals_result()
        curves = {"train": hist["validation_0"], "valid": hist["validation_1"]}
        prob_te = xgb.predict_proba(Fc[te])[:, 1]
        results.append(evaluate("xgboost", y_te, prob_te,
                                y_va, xgb.predict_proba(Fc[va])[:, 1]))

        xgb.save_model(MODEL_DIR / f"xgb_{code}.json")
        (MODEL_DIR / f"metrics_{code}.json").write_text(json.dumps({
            "code": code, "n_train": int(tr.sum()), "n_test": int(te.sum()),
            "pos_train": int(y_tr.sum()), "pos_test": int(y_te.sum()),
            "scale_pos_weight": spw, "best_iteration": int(xgb.best_iteration),
            "feature_cols": feats_c,
            "baselines": results, "curves": curves,
        }, ensure_ascii=False, indent=2))

        pd.DataFrame({
            "mmsi": table.loc[te, "mmsi"], "vsi_time": table.loc[te, "vsi_time"],
            "site_id": table.loc[te, "site_id"],
            "expected_interval": table.loc[te, "expected_interval"],
            "y": y_te, "prob_xgb": prob_te,
        }).to_parquet(MODEL_DIR / f"preds_{code}.parquet")

        best = results[-1]
        delta = append_history(run_id, code, len(feats_c), results)
        print(f"{code:<28} PR-AUC {best['pr_auc']:.4f}  F1@tuned {best['f1@tuned']:.4f}"
              f"  (rounds {xgb.best_iteration}, {time.time()-t0:.0f}s)  {delta}")

    run_dir = snapshot_run(run_id, codes, feats, args.snapshot_preds)
    print(f"\n산출물 보관 → {run_dir}")


if __name__ == "__main__":
    main()
