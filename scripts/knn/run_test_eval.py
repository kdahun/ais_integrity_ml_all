"""test 채점 — 사용자 지시(2026-08-18)로 test 개봉. v4 최종 성적표.

원칙: 임계값·모델은 train/valid 산출물 그대로 사용, test 로 아무것도
튜닝하지 않는다. 표본 프로토콜은 valid 평가와 동일(무작위 60k + 코드별
양성 보강)해서 valid↔test 비교가 공정하도록 한다.
산출: output/v{N}/test_metrics.json + fig_valid_vs_test.png
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, average_precision_score, f1_score,
                             log_loss, precision_score, recall_score)

from aisint.core import config                           # noqa: E402
# registry 는 통합(2026-08-20) 때 engines/knn 으로 옮겨졌다 — core 에는 없다.
from aisint.engines.knn import registry                  # noqa: E402
from aisint.core.codes import EVENT9                     # noqa: E402
from aisint.engines.knn.percode import predict_percode          # noqa: E402
from aisint.engines.knn.reference import load_table             # noqa: E402

# XGBoost 본 트랙 test 기록 (docs/NEXT_SESSION.md, 2026-08-12) — 비교 참고용
XGB_TEST_F1 = {"FATDMA_INTRUSION": 1.000, "SLOT_NUM_OFFSET_SYNC": 0.887,
               "RI_UNDER_REPORT": 0.752, "RI_TOO_FAST": 0.697,
               "SLOT_NUM_MISMATCH": 0.690, "RI_INTERVAL_BAD": 0.518,
               "INTRUSION_OFFENSE": 0.360, "TIMEOUT_NOT_DECREMENTED": 0.095,
               "TIMEOUT_REINIT_OUT_OF_RANGE": 0.000}

GROUP_HOLD = {"R1-1": "hold_R1-1", "R1-2": "hold_R1-2", "R1-3": "hold_R1-3"}
SAMPLE, POS_TOPUP = 60_000, 2_000
rng = np.random.default_rng(config.SEED)


def sample_idx(idx, n):
    return idx if len(idx) <= n else pd.Index(rng.choice(idx.to_numpy(), n, replace=False))


def main():
    table, bucket = load_table()
    engines = joblib.load(config.ARTIFACTS / "percode.joblib")
    thresholds = json.load(open(config.ARTIFACTS / "thresholds.json"))
    code_group = json.load(open(config.ML_OUTPUT / "train_meta.json"))["code_group"]
    is_te = bucket == "test"

    te_i = sample_idx(table.index[is_te], SAMPLE)
    for c in EVENT9:
        te_i = te_i.union(sample_idx(table.index[is_te & (table[c] == 1)], POS_TOPUP))
    te = table.loc[te_i]
    probs = predict_percode(engines, te)

    metrics = {}
    for c in EVENT9:
        ok = (te[GROUP_HOLD[code_group[c]]] == 0).to_numpy()
        y, p = te[c].to_numpy()[ok], probs[c].to_numpy()[ok]
        if y.sum() == 0:
            continue
        t = thresholds[c]["threshold"]        # valid 에서 고른 임계 — test 미조정
        pred = p >= t
        metrics[c] = {
            "f1": round(float(f1_score(y, pred)), 3),
            "precision": round(float(precision_score(y, pred, zero_division=0)), 3),
            "recall": round(float(recall_score(y, pred)), 3),
            "accuracy": round(float(accuracy_score(y, pred)), 4),
            "pr_auc": round(float(average_precision_score(y, p)), 3),
            "logloss": round(float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6),
                                            labels=[0, 1])), 4),
            "n_pos": int(y.sum()), "threshold": t,
            "xgb_test_f1": XGB_TEST_F1.get(c),
        }

    v = registry.model_version()["version"]

    # 리뷰 결함 수정(2026-08-18): test 채점 이력 원장 — 같은 버전 재채점이나
    # 잦은 채점은 test 를 두 번째 valid 로 만든다. 흔적을 강제로 남긴다.
    from datetime import datetime, timezone
    ledger = config.ROOT / "output" / "test_eval_log.jsonl"
    prior = [json.loads(line) for line in open(ledger)] if ledger.exists() else []
    n_before = sum(1 for e in prior if e["version"] == v)
    if n_before:
        print(f"⚠ 경고: 모델 v{v} 는 이미 test 채점 {n_before}회 이력 있음 — "
              f"재채점 수치는 낙관 편향, 보고용으로 쓰지 말 것.")
    if len(prior) >= 3:
        print(f"⚠ 경고: 누적 test 채점 {len(prior)}회 — 최종 보고 성적은 "
              f"새 기간 데이터로 확정할 것 (Codex 권고).")
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a") as f:
        f.write(json.dumps({"version": v, "at": datetime.now(timezone.utc)
                            .astimezone().isoformat(timespec="seconds")}) + "\n")

    vdir = config.ROOT / "output" / f"v{v}"
    vdir.mkdir(parents=True, exist_ok=True)
    json.dump(metrics, open(vdir / "test_metrics.json", "w"),
              ensure_ascii=False, indent=2)

    valid = json.load(open(vdir / "metrics.json"))["metrics"] \
        if (vdir / "metrics.json").exists() else {}

    import matplotlib
    matplotlib.rcParams["font.family"] = "AppleGothic"
    matplotlib.rcParams["axes.unicode_minus"] = False
    import matplotlib.pyplot as plt

    codes = list(metrics)
    fig, ax = plt.subplots(figsize=(11, 5))
    W = 0.26
    for off, (label, vals, col) in enumerate([
            ("valid (튜닝용)", [valid.get(c, {}).get("f1", 0) for c in codes], "#8a887f"),
            ("test (최종 채점)", [metrics[c]["f1"] for c in codes], "#1C7293"),
            ("XGBoost test (본 트랙 기록)", [XGB_TEST_F1.get(c, 0) for c in codes], "#D85A30")]):
        xs = np.arange(len(codes)) + (off - 1) * W
        ax.bar(xs, vals, W, label=label, color=col)
        for x, yv in zip(xs, vals):
            ax.text(x, yv + 0.01, f"{yv:.2f}", ha="center", fontsize=7)
    ax.axhline(0.9, color="crimson", ls="--", lw=1, label="목표 90%")
    ax.set_xticks(range(len(codes)),
                  [c.replace("TIMEOUT_", "TO_").replace("_OUT_OF_RANGE", "")
                   .replace("SLOT_NUM_", "SLOT_") for c in codes],
                  rotation=20, ha="right", fontsize=9)
    ax.set_ylabel("F1")
    ax.set_ylim(0, 1.12)
    ax.set_title(f"모델 v{v} — valid vs test vs XGBoost 기록 (F1)")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(vdir / "fig_valid_vs_test.png", dpi=150)

    print(f"[test 채점 — v{v}, 표본 {len(te):,}행, 임계는 valid 고정]")
    for c, m in sorted(metrics.items(), key=lambda x: -x[1]["f1"]):
        d = m["f1"] - valid.get(c, {}).get("f1", 0)
        print(f"  {c:28s} test F1 {m['f1']:.3f} (valid 대비 {d:+.3f}) · "
              f"P {m['precision']:.3f} · R {m['recall']:.3f} · "
              f"acc {m['accuracy']:.4f} · XGB {m['xgb_test_f1']}")


if __name__ == "__main__":
    main()
