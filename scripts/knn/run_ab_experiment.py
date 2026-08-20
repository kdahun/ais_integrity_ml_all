"""kNN 판 A/B 방향 실험 — XGBoost 실험(ais_integrity_ml 변경기록 0021)의 재현.

영향권 5개 코드 × {base, A(라벨 재귀속), B(판정 지연)}:
  base : 기존 라벨 + 후방 feature 만 (시선 방향 어긋난 상태)
  A    : 라벨을 증거 행으로 이동 (RI: 다음 행 shift / TIMEOUT: 매핑) + lag feature
  B    : 라벨 유지 + 전방 feature (현재 v4 채택안)
평가: 코드별 균형 참조 kNN(k=7 거리 가중) → valid F1(최적 임계)·PR-AUC.
산출: output/ab_knn/{results.json, fig_ab.png}
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.neighbors import NearestNeighbors

from aisint.core import config                                   # noqa: E402
from aisint.core.forward import (A_EXTRA, AFFECTED, B_EXTRA, FORWARD_COLS,  # noqa: E402
                          KEY, add_forward_features, compute_label_maps)
from aisint.engines.knn.percode import code_features, FEATURE_EXCLUDE   # noqa: E402
from aisint.core.preprocess import Preprocessor                  # noqa: E402
from aisint.engines.knn.reference import load_table                     # noqa: E402

RI = ("RI_TOO_FAST", "RI_INTERVAL_BAD", "RI_UNDER_REPORT")


def sample(idx, n, rng):
    return idx if len(idx) <= n else pd.Index(rng.choice(idx.to_numpy(), n, replace=False))


def arm(table, maps, code, variant, base_feats):
    """variant 별 (라벨, feature 목록) — XGBoost 실험 arm_spec 의 kNN 판."""
    base_fc = [f for f in base_feats if f not in FEATURE_EXCLUDE.get(code, ())]
    y0 = table[code].astype(int)
    if variant == "base":
        return y0, base_fc
    if variant == "A":
        if code in RI:
            g = table.sort_values(KEY + ["vsi_time"]).groupby(KEY, sort=False)
            yA = g[code].shift(1).fillna(0).astype(int).sort_index()
            return yA, base_fc + A_EXTRA[code]
        mp = (maps["notdec_map"] if code == "TIMEOUT_NOT_DECREMENTED"
              else maps["promise_map"])
        src = y0[y0 == 1].index
        dst = mp.reindex(src).dropna().astype(int)
        yA = pd.Series(0, index=table.index)
        yA.loc[dst.to_numpy()] = 1
        return yA, base_fc
    return y0, base_fc + B_EXTRA[code]      # B


def evaluate(table, bucket, y, fc, group_hold, va_i, rng):
    """리뷰 결함 수정(2026-08-18): 평가 표본(va_i)은 호출자가 base 라벨로
    한 번만 만들어 세 팔에 동일하게 주고, 참조 추출 rng 도 팔마다 같은
    시드에서 새로 시작한다 — 원본 실험의 'fold 는 variant 무관' 공정성 복원."""
    is_tr = bucket == "train"
    ok_tr = is_tr & (table[group_hold] == 0)
    pos = sample(table.index[ok_tr & (y == 1)], 30_000, rng)
    neg = sample(table.index[ok_tr & (y == 0)],
                 min(max(3 * len(pos), 20_000), 60_000), rng)
    ref = pos.union(neg)
    if y[va_i].sum() < 20 or len(pos) == 0:
        return None
    pre = Preprocessor(fc).fit(table[is_tr])
    nn = NearestNeighbors(n_neighbors=config.K_NEIGHBORS, n_jobs=-1).fit(
        pre.transform(table.loc[ref]))
    d, i = nn.kneighbors(pre.transform(table.loc[va_i]))
    w = 1 / np.maximum(d, 1e-6)
    w /= w.sum(1, keepdims=True)
    p = (w * y.loc[ref].to_numpy(np.float32)[i]).sum(1)
    yv = y.loc[va_i].to_numpy()
    prec, rec, _ = precision_recall_curve(yv, p)
    f1 = float((2 * prec * rec / np.maximum(prec + rec, 1e-9))[:-1].max())
    return {"f1": round(f1, 3),
            "pr_auc": round(float(average_precision_score(yv, p)), 3),
            "n_pos_valid": int(yv.sum())}


def main():
    table, bucket = load_table()
    if not all(c in table.columns for c in FORWARD_COLS):
        print("[준비] A팔 lag feature 계산 → table.parquet 갱신 …")
        table = add_forward_features(table)
        table.to_parquet(config.DATA / "table.parquet")
    maps = compute_label_maps(table)
    meta = json.load(open(config.ML_OUTPUT / "train_meta.json"))
    ghold = {c: f"hold_{meta['code_group'][c]}" for c in AFFECTED}

    results = {}
    is_va = bucket == "valid"
    for ci, code in enumerate(AFFECTED):
        results[code] = {}
        # 평가 표본은 base 라벨 기준으로 코드당 1회 고정 — 세 팔 공통
        gh = ghold[code]
        rng_eval = np.random.default_rng([config.SEED, ci])
        y0 = table[code].astype(int)
        va_i = sample(table.index[is_va & (table[gh] == 0)], 40_000, rng_eval) \
            .union(sample(table.index[is_va & (y0 == 1)], 2_000, rng_eval))
        for variant in ("base", "A", "B"):
            y, fc = arm(table, maps, code, variant, meta["feature_cols"])
            rng_ref = np.random.default_rng([config.SEED, ci, 7])
            r = evaluate(table, bucket, y, fc, gh, va_i, rng_ref)
            results[code][variant] = r
            print(f"  {code:28s} [{variant:4s}] "
                  f"F1 {r['f1']:.3f} · PR-AUC {r['pr_auc']:.3f}" if r else
                  f"  {code} [{variant}] 표본 부족")

    out = config.ROOT / "output" / "ab_knn"
    out.mkdir(parents=True, exist_ok=True)
    json.dump(results, open(out / "results.json", "w"), ensure_ascii=False, indent=2)

    import matplotlib
    matplotlib.rcParams["font.family"] = "AppleGothic"
    matplotlib.rcParams["axes.unicode_minus"] = False
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 5))
    W = 0.26
    colors = {"base": "#8a887f", "A": "#1C7293", "B": "#D85A30"}
    for vi, v in enumerate(("base", "A", "B")):
        xs = np.arange(len(AFFECTED)) + (vi - 1) * W
        ys = [results[c][v]["f1"] if results[c][v] else 0 for c in AFFECTED]
        ax.bar(xs, ys, W, label={"base": "base (시선 어긋남)",
                                 "A": "A — 라벨 재귀속",
                                 "B": "B — 판정 지연 (v4 채택)"}[v],
               color=colors[v])
        for x, yv in zip(xs, ys):
            ax.text(x, yv + 0.01, f"{yv:.2f}", ha="center", fontsize=8)
    ax.set_xticks(range(len(AFFECTED)),
                  [c.replace("TIMEOUT_", "TO_").replace("_OUT_OF_RANGE", "")
                   for c in AFFECTED], fontsize=9)
    ax.set_ylabel("valid F1 (최적 임계)")
    ax.set_ylim(0, 1.12)
    ax.set_title("kNN 판 시선 방향 A/B 실험 — 영향권 5개 코드")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "fig_ab.png", dpi=150)
    print(f"[저장] {out}/results.json · fig_ab.png")


if __name__ == "__main__":
    main()
