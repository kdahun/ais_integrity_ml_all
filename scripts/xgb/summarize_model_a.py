"""Phase 2 요약 — 4단계 베이스라인 표, RI_TOO_FAST 분해, 선박 편중, 선박 집계.

train_model_a.py 가 저장한 metrics_{code}.json / preds_{code}.parquet 를 모아
설계서 §8 의 평가를 만든다. 산출: output/model_a/report.md (+ 콘솔 출력).

  - §8.1 코드별 PR-AUC / F1 — 매크로 평균만 보지 않는다
  - §8.1 RI_TOO_FAST 를 expected_interval(180s/10s/기타)별로 분해
  - §8.4 선박 편중 — 코드별 선박 단위 F1 중앙값·분산·상위 1척 기여
  - §6.4 선박 집계 (hold 유보 출력 제외) → 규칙엔진 verdict 와 대조 (참고용)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score

from aisint.core.codes import EVENT9
from aisint.engines.xgb.runs import copy_into_latest_run
from aisint.core.splits import split_by_mmsi
from aisint.engines.xgb.verdict import aggregate_vessels

OUT = ROOT / "output" / "shared"
MODEL_DIR = OUT / "model_a"
lines: list[str] = []


def emit(s: str = "") -> None:
    print(s)
    lines.append(s)


def baseline_table(metrics: dict) -> None:
    emit("## 4단계 베이스라인 (test PR-AUC / F1@tuned)\n")
    emit("| 코드 | 양성(test) | 항상정상 | 규칙근사 | 트리d5 | XGBoost | XGB 라운드 |")
    emit("|---|---|---|---|---|---|---|")
    for code in EVENT9:
        m = metrics[code]
        row = {b["model"]: b for b in m["baselines"]}
        cells = [f"{row['always_normal']['pr_auc']:.3f}",
                 f"{row['rule_reimpl']['pr_auc']:.3f}"]
        for name in ("tree_depth5", "xgboost"):
            b = row[name]
            cells.append(f"{b['pr_auc']:.3f} / {b['f1@tuned']:.3f}")
        emit(f"| {code} | {m['pos_test']:,} | " + " | ".join(cells)
             + f" | {m['best_iteration']} |")
    emit()


def ri_too_fast_breakdown(metrics: dict) -> None:
    """§3.4 — 180s(정박 미준수)와 10s(진짜 이상)는 성격이 다른 두 집단이다."""
    p = pd.read_parquet(MODEL_DIR / "preds_RI_TOO_FAST.parquet")
    thr = [b for b in metrics["RI_TOO_FAST"]["baselines"]
           if b["model"] == "xgboost"][0]["threshold"]
    emit("## RI_TOO_FAST 를 expected_interval 별로 분해 (§8.1)\n")
    emit("| expected | n | 양성 | PR-AUC | F1@tuned |")
    emit("|---|---|---|---|---|")
    grp = np.select([p.expected_interval == 180.0, p.expected_interval == 10.0],
                    ["180s (정박 미준수)", "10s (진짜 이상)"], "기타")
    for g, sub in p.groupby(grp):
        if sub.y.sum() == 0:
            emit(f"| {g} | {len(sub):,} | 0 | — | — |")
            continue
        emit(f"| {g} | {len(sub):,} | {int(sub.y.sum()):,} "
             f"| {average_precision_score(sub.y, sub.prob_xgb):.3f} "
             f"| {f1_score(sub.y, sub.prob_xgb >= thr):.3f} |")
    emit()


def ship_dispersion(metrics: dict) -> None:
    emit("## 선박 편중 점검 (§8.4) — XGB, 선박 단위 F1\n")
    emit("| 코드 | 양성 선박 | F1 중앙값 | F1 표준편차 | 상위1척 양성 기여 |")
    emit("|---|---|---|---|---|")
    for code in EVENT9:
        p = pd.read_parquet(MODEL_DIR / f"preds_{code}.parquet")
        thr = [b for b in metrics[code]["baselines"]
               if b["model"] == "xgboost"][0]["threshold"]
        p["pred"] = p.prob_xgb >= thr
        pos = p[p.y == 1]
        share = pos.groupby("mmsi").size().max() / max(len(pos), 1)
        f1s = (p[p.mmsi.isin(pos.mmsi.unique())]
               .groupby("mmsi")
               .apply(lambda g: f1_score(g.y, g.pred), include_groups=False))
        emit(f"| {code} | {pos.mmsi.nunique()} | {f1s.median():.3f} "
             f"| {f1s.std():.3f} | {share:.1%} |")
    emit()


def vessel_aggregation(metrics: dict, meta: dict) -> None:
    """test 선박에 대해 예측 기반 4분류 → 규칙엔진 verdict 와 대조 (참고용)."""
    full = pd.read_parquet(OUT / "train_table.parquet",
                           columns=["mmsi", "vsi_time"] + EVENT9)
    bucket = split_by_mmsi(full, EVENT9)
    test_rows = full[bucket == "test"][["mmsi", "vsi_time"]].copy()

    pred = pd.DataFrame(False, index=test_rows.index, columns=EVENT9)
    for code in EVENT9:
        p = pd.read_parquet(MODEL_DIR / f"preds_{code}.parquet")
        thr = [b for b in metrics[code]["baselines"]
               if b["model"] == "xgboost"][0]["threshold"]
        hit = p[p.prob_xgb >= thr]
        key = pd.MultiIndex.from_frame(test_rows[["mmsi", "vsi_time"]])
        pred[code] = key.isin(pd.MultiIndex.from_frame(hit[["mmsi", "vsi_time"]]))

    per = aggregate_vessels(test_rows, pred, meta["defaults"])

    # 규칙엔진 vessels 는 선박×장소 단위('판정' 컬럼) — MMSI 별 최악 판정으로 축약
    rules = pd.read_parquet(OUT / "vessels.parquet")
    severity = {"위반": 3, "관찰": 2, "정상": 1, "표본부족": 0}
    rules = (rules.assign(_s=rules["판정"].map(severity))
             .sort_values("_s", ascending=False)
             .drop_duplicates("mmsi")
             .rename(columns={"판정": "verdict"}))
    both = per.merge(rules[["mmsi", "verdict"]], on="mmsi",
                     suffixes=("_model", "_rules"))
    emit("## 선박 집계 (§6.4) — 모델 예측 기반 vs 규칙엔진 (test 선박, 참고용)\n")
    emit("모델은 test 구간만 보고, 규칙엔진 verdict 는 전체 기간 기준이라 격자가")
    emit("정확히 일치할 수는 없다. 통계형 4개(모델 B 몫)도 아직 없다.\n")
    ct = pd.crosstab(both.verdict_model, both.verdict_rules)
    emit(ct.to_markdown())
    agree = (both.verdict_model == both.verdict_rules).mean()
    emit(f"\n일치율: {agree:.1%} ({len(both)}척)\n")


def main() -> None:
    meta = json.loads((OUT / "train_meta.json").read_text())
    metrics = {}
    for code in EVENT9:
        f = MODEL_DIR / f"metrics_{code}.json"
        assert f.exists(), f"{code} 미학습 — train_model_a.py 를 먼저 돌릴 것"
        metrics[code] = json.loads(f.read_text())

    emit("# 모델 A — Phase 2 평가 요약\n")
    baseline_table(metrics)
    ri_too_fast_breakdown(metrics)
    ship_dispersion(metrics)
    vessel_aggregation(metrics, meta)

    (MODEL_DIR / "report.md").write_text("\n".join(lines))
    print(f"저장 → {MODEL_DIR/'report.md'}")
    dest = copy_into_latest_run(OUT, [MODEL_DIR / "report.md"])
    if dest:
        print(f"버전 보관 → {dest}")


if __name__ == "__main__":
    main()
