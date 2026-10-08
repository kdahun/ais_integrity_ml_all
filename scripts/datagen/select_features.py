#!/usr/bin/env python3
"""feature "전부 넣고 SHAP 으로 거르기" — 코드별 핵심 feature·이상치 절단 경계·kNN 공통 목록을 정한다 (2026-10-08 §2).

    ./venv/Scripts/python.exe scripts/datagen/select_features.py                  # ds_007 표, 버전 G(정답) 기준 → 설정 JSON 의 selection
    ./venv/Scripts/python.exe scripts/datagen/select_features.py --target rule    # 버전 R 로 같은 절차 (보고용, --write 없으면 설정에 안 쓴다)
    ./venv/Scripts/python.exe scripts/datagen/select_features.py --no-knn         # kNN 비교는 건너뛴다(빠르게)

무엇을 하나 (코드마다, 같은 XGBoost 설정으로)
  1. 1차 학습 — 후보 feature <b>전부</b>(ml_features.FEATURES 100개)를 넣고 valid F1 을 잰다.
  2. SHAP — XGBoost 내장 `pred_contribs=True`(정확한 TreeSHAP, shap 패키지 불필요)로 train 행마다 feature 기여를 얻어
     |기여| 평균의 비율(shap_share)로 순위를 매긴다. 누적 비율이 C 에 닿을 때까지가 "핵심", 나머지는 "기여 미미".
     C 는 관례값(95%)을 그냥 박지 않고 90/95/99 세 값을 valid F1 로 비교해 하나를 고른다(코드 전체 평균이 가장 높은 값,
     같으면 작은 쪽) — 표를 남긴다.
  3. 2차 학습 — 핵심만 넣고 valid F1. 1차보다 0.5%p 넘게 떨어지면 그 코드는 거르기를 되돌린다(전부 사용).
     0.5%p 근거: valid 양성 배가 코드당 2~4척이라 배 한 척 수준의 변동이 이 정도다(지시서 §2-3).
  4. 이상치 — train <b>정상 배</b>(정답지 라벨이 하나도 없는 배)의 행에서 feature 마다 p0.1/p99.9 를 재고 그 밖을 경계로
     자른다(winsorize, 행은 버리지 않는다). 자르기 전/후 valid F1 로 코드마다 채택 여부를 정한다(더 좋을 때만 채택).
  5. kNN — 코드별 핵심의 합집합(총 기여 순, 상한 60)과 지금 KNN_COMMON(36)을 같은 참조·같은 k 로 valid F1(gated·ungated)
     비교해 채택 여부를 정한다. 거리 공식은 유클리드 그대로.
  6. 설정 `output/datagen/ml_features_percode.json` 의 `selection` 블록에 코드별 candidates·kept·shap_share·winsorize 를 쓰고
     (`--write`, 버전 truth 가 기본), 전 과정의 표를 `output/datagen/feature_selection_<버전>.json` 에 남긴다.

hold 행(룰이 그 규칙군을 판정 보류)은 그 코드의 학습·평가에서 뺀다 — train_ml.py 와 같은 규칙. 분할은 표의 MMSI 단위 split 그대로.
금지 feature 검사(ml_features.check_features)는 후보·결과 모두에 건다.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
import train_knn as TK  # noqa: E402
from train_ml import best_threshold  # noqa: E402

OUT = ROOT / "output" / "datagen"
VERSION_OF = {"truth": "G", "rule": "R"}
PARAMS = {"objective": "binary:logistic", "eval_metric": "aucpr", "max_depth": 6, "eta": 0.1,
          "subsample": 0.8, "colsample_bytree": 0.8, "nthread": 8, "seed": 42}
REVERT_DROP = 0.005          # 2차가 1차보다 이만큼(0.5%p) 넘게 떨어지면 거르기 되돌림 (지시서 §2-3)
WINSOR_Q = (0.001, 0.999)    # 이상치 경계 백분위 (지시서 §2-4)
KNN_CAP = 60                 # kNN 합집합 상한 (지시서 §2-5)


def fit_eval(X: pd.DataFrame, y: np.ndarray, tr: np.ndarray, va: np.ndarray, feats: list[str],
             rounds: int, bounds: dict | None = None):
    """XGBoost 한 번 — (booster, valid F1, 임계). valid 양성 0 이면 F1 None."""
    import xgboost as xgb
    Xtr = MF.apply_winsor(X.loc[tr, feats], bounds or {})
    Xva = MF.apply_winsor(X.loc[va, feats], bounds or {})
    pos = int(y[tr].sum())
    spw = max(1.0, (int(tr.sum()) - pos) / max(pos, 1))
    dtr = xgb.DMatrix(Xtr, label=y[tr])
    if int(y[va].sum()) > 0:
        dva = xgb.DMatrix(Xva, label=y[va])
        bst = xgb.train({**PARAMS, "scale_pos_weight": spw}, dtr, rounds, evals=[(dva, "valid")],
                        early_stopping_rounds=20, verbose_eval=False)
        f1, th = best_threshold(bst.predict(dva), y[va])
        return bst, f1, th
    bst = xgb.train({**PARAMS, "scale_pos_weight": spw}, dtr, min(rounds, 100), verbose_eval=False)
    return bst, None, 0.5


def shap_share(bst, X: pd.DataFrame, feats: list[str], tr: np.ndarray, sample: int, seed: int = 42) -> pd.Series:
    """train 행(표본)의 pred_contribs |평균| → 비율(합 1). 마지막 열(bias)은 뺀다."""
    import xgboost as xgb
    idx = np.flatnonzero(tr)
    if len(idx) > sample:
        idx = np.random.default_rng(seed).choice(idx, sample, replace=False)
    contrib = bst.predict(xgb.DMatrix(X.iloc[idx][feats]), pred_contribs=True)
    v = np.abs(contrib[:, :-1]).mean(axis=0)
    tot = v.sum()
    return pd.Series(v / tot if tot > 0 else np.zeros(len(feats)), index=feats).sort_values(ascending=False)


def kept_at(share: pd.Series, cutoff: float) -> list[str]:
    """누적 기여가 cutoff 에 처음 닿는 데까지(최소 1개). 기여 0 인 feature 는 어떤 cutoff 에서도 안 들어간다."""
    cum = share.cumsum()
    n = int((cum < cutoff).sum()) + 1
    keep = share.index[:n].tolist()
    return [f for f in keep if share[f] > 0] or share.index[:1].tolist()


def winsor_bounds_from(X: pd.DataFrame, normal: np.ndarray, feats: list[str]) -> dict:
    lo, hi = X.loc[normal, feats].quantile(WINSOR_Q[0]), X.loc[normal, feats].quantile(WINSOR_Q[1])
    out = {}
    for f in feats:
        a, b = float(lo[f]), float(hi[f])
        if np.isfinite(a) and np.isfinite(b) and b > a:
            out[f] = (a, b)
    return out


def knn_valid_f1(T: pd.DataFrame, feats: list[str], Y: np.ndarray, tr: np.ndarray, va: np.ndarray,
                 codes: list[str], H: np.ndarray, min_pos: int) -> dict:
    """train_knn 과 같은 참조·k·투표·게이트로 valid F1(ungated·gated) — 홈을 쓰지 않는다."""
    from sklearn.neighbors import NearestNeighbors
    from aisint.core.preprocess import Preprocessor
    ref_i, n_pos, _, _ = TK.select_reference(Y, tr, codes, held=H)
    pre = Preprocessor(feats).fit(T[tr])
    nn = NearestNeighbors(n_neighbors=TK.K, n_jobs=-1).fit(pre.transform(T.iloc[ref_i]))
    pv, sv = TK._probs(pre, nn, Y[ref_i], T[va])
    yv, hv = Y[va], H[va]
    th = TK.pick_thresholds(pv, yv, codes, n_pos, min_pos, held_v=hv)
    gate, _ = TK.pick_gate(sv, yv)
    unknown = sv > gate
    per = {}
    for j, c in enumerate(codes):
        t = th[c]
        if not t["trained"] or t["valid_pos"] == 0:
            per[c] = {"ungated": None, "gated": None, "valid_pos": t["valid_pos"], "trained": t["trained"]}
            continue
        keep = ~hv[:, j]
        y = yv[keep, j] == 1
        p = pv[keep, j] >= t["threshold"]
        pg = p & ~unknown[keep]
        f = lambda pr: (2 * int((pr & y).sum()) / (int(pr.sum()) + int(y.sum()))) if (pr.sum() + y.sum()) else None
        per[c] = {"ungated": f(p), "gated": f(pg), "valid_pos": int(y.sum()), "trained": True}
    scored = [c for c in codes if per[c]["gated"] is not None]
    return {"per_code": per, "n_features": len(feats), "dim": len(pre.out_cols_),
            "mean_gated": float(np.mean([per[c]["gated"] for c in scored])) if scored else None,
            "mean_ungated": float(np.mean([per[c]["ungated"] for c in scored])) if scored else None,
            "unknown_rate": float(unknown.mean()), "scored_codes": scored}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_ds007.parquet")
    ap.add_argument("--target", choices=("truth", "rule"), default="truth",
                    help="어느 정답으로 거르나 (기본 truth = 버전 G). 두 버전은 같은 feature 를 쓴다(원칙)")
    ap.add_argument("--cutoffs", default="0.90,0.95,0.99")
    ap.add_argument("--rounds", type=int, default=200)
    ap.add_argument("--sample", type=int, default=60_000, help="SHAP 을 재는 train 행 표본 상한")
    ap.add_argument("--min-pos", type=int, default=30)
    ap.add_argument("--no-knn", action="store_true")
    ap.add_argument("--write", dest="write", action="store_true", default=None,
                    help="설정 JSON 의 selection 에 쓴다 (truth 기본 켜짐, rule 기본 꺼짐)")
    ap.add_argument("--no-write", dest="write", action="store_false")
    a = ap.parse_args()
    if a.write is None:
        a.write = a.target == "truth"
    ver = VERSION_OF[a.target]
    t0 = time.time()

    T = pd.read_parquet(a.table)
    cfg = MF.load_config()
    codes = [c for c in cfg["codes"] if f"y_{a.target}__{c}" in T.columns]
    cands = MF.check_features([f for f in cfg["candidates"] if f in T.columns], "candidates")
    tr, va = (T.split == "train").to_numpy(), (T.split == "valid").to_numpy()
    # hold 정책(코디네이터 잠정 2026-10-08): 버전 R 만 hold 제외, 버전 G 는 포함(CHANGES §6)
    H = TK.held_matrix(T, codes) if a.target == "rule" else np.zeros((len(T), len(codes)), dtype=bool)
    # 정상 배 = 정답지 라벨이 하나도 없는 배 (이상치 경계의 모집단)
    bad_mmsi = set(T.loc[T.truth_msg.fillna("") != "", "mmsi"]) if "truth_msg" in T.columns else set()
    normal = tr & ~T.mmsi.isin(bad_mmsi).to_numpy()
    cutoffs = [float(x) for x in a.cutoffs.split(",")]
    print(f"버전 {ver} · 표 {a.table.name} {T.shape} · 후보 {len(cands)} · 코드 {len(codes)} · "
          f"train {tr.sum():,} (정상 배 행 {normal.sum():,}) / valid {va.sum():,} · cutoff {cutoffs}")

    per: dict[str, dict] = {}
    for c in codes:
        y = T[f"y_{a.target}__{c}"].astype(int).to_numpy()
        hj = H[:, codes.index(c)]
        trc, vac = tr & ~hj, va & ~hj
        pos, vpos = int(y[trc].sum()), int(y[vac].sum())
        rec = {"code": c, "train_pos": pos, "valid_pos": vpos, "candidates": cands,
               "hold_excluded": int((tr & hj).sum() + (va & hj).sum())}
        if pos < a.min_pos:
            rec.update(trained=False, reason=f"train 양성 {pos}행 < {a.min_pos}", kept=MF.xgb_features(cfg, c),
                       shap_share={}, cutoff=None, winsorize={"adopted": False, "bounds": {}})
            per[c] = rec
            print(f"  {c:28s} 학습 불가 — {rec['reason']}")
            continue
        t1 = time.time()
        bst, f1_all, th_all = fit_eval(T, y, trc, vac, cands, a.rounds)
        share = shap_share(bst, T, cands, trc, a.sample)
        rec["shap_share"] = {f: round(float(v), 6) for f, v in share.items()}
        rec["trained"] = True
        rec["f1_all"] = f1_all
        rec["by_cutoff"] = {}
        for cut in cutoffs:
            kept = kept_at(share, cut)
            _, f1_k, _ = fit_eval(T, y, trc, vac, kept, a.rounds)
            rec["by_cutoff"][f"{cut:g}"] = {"n": len(kept), "kept": kept, "valid_f1": f1_k}
        per[c] = rec
        fs = lambda v: f"{v * 100:5.1f}" if v is not None else "  —  "
        print(f"  {c:28s} 양성 {pos:>7,}/{vpos:>6,}  전부 {fs(f1_all)}  "
              + "  ".join(f"C{k} n={v['n']:>3} {fs(v['valid_f1'])}" for k, v in rec["by_cutoff"].items())
              + f"  상위 {', '.join(share.index[:3])}  ({time.time() - t1:.0f}s)")

    # ── cutoff 하나 고르기 — 학습된 코드 전체의 (거른 F1 − 전부 F1) 평균이 가장 높은 값, 같으면 작은 cutoff
    trained = [c for c in codes if per[c].get("trained", True) and per[c].get("f1_all") is not None]
    cut_table = []
    for cut in cutoffs:
        k = f"{cut:g}"
        d = [per[c]["by_cutoff"][k]["valid_f1"] - per[c]["f1_all"] for c in trained
             if per[c]["by_cutoff"][k]["valid_f1"] is not None]
        cut_table.append({"cutoff": cut, "mean_delta": float(np.mean(d)) if d else None,
                          "mean_f1": float(np.mean([per[c]["by_cutoff"][k]["valid_f1"] for c in trained
                                                    if per[c]["by_cutoff"][k]["valid_f1"] is not None])) if d else None,
                          "mean_n": float(np.mean([per[c]["by_cutoff"][k]["n"] for c in trained])) if trained else None,
                          "n_worse": int(sum(1 for x in d if x < -REVERT_DROP))})
    best = sorted([r for r in cut_table if r["mean_delta"] is not None],
                  key=lambda r: (-round(r["mean_delta"], 4), r["cutoff"]))
    chosen = best[0]["cutoff"] if best else cutoffs[-1]
    print(f"\ncutoff 비교 (학습된 {len(trained)}코드 평균): " + " · ".join(
        f"{r['cutoff']:g}: ΔF1 {r['mean_delta'] * 100:+.2f}%p · feature {r['mean_n']:.1f}개 · 0.5%p 넘게 나빠진 코드 {r['n_worse']}"
        for r in cut_table if r["mean_delta"] is not None) + f"  → 채택 {chosen:g}")

    # ── 2차(거른 뒤) 확정 + 되돌리기 + 이상치
    for c in trained:
        rec = per[c]
        k = f"{chosen:g}"
        kept, f1_k = rec["by_cutoff"][k]["kept"], rec["by_cutoff"][k]["valid_f1"]
        reverted = f1_k is None or (rec["f1_all"] is not None and f1_k < rec["f1_all"] - REVERT_DROP)
        if reverted:
            kept, f1_k = list(cands), rec["f1_all"]
        rec.update(cutoff=chosen, kept=kept, f1_kept=f1_k, reverted=bool(reverted))
        y = T[f"y_{a.target}__{c}"].astype(int).to_numpy()
        hj = H[:, codes.index(c)]
        trc, vac = tr & ~hj, va & ~hj
        bounds = winsor_bounds_from(T, normal, kept)
        _, f1_w, _ = fit_eval(T, y, trc, vac, kept, a.rounds, bounds)
        adopt = f1_w is not None and f1_k is not None and f1_w > f1_k
        n_clip = {f: int(((T.loc[trc, f] < lo) | (T.loc[trc, f] > hi)).sum()) for f, (lo, hi) in bounds.items()}
        rec["winsorize"] = {"adopted": bool(adopt), "valid_f1_before": f1_k, "valid_f1_after": f1_w,
                            "bounds": {f: [lo, hi] for f, (lo, hi) in bounds.items()} if adopt else {},
                            "bounds_measured": {f: [lo, hi] for f, (lo, hi) in bounds.items()},
                            "train_rows_clipped": n_clip, "quantiles": list(WINSOR_Q)}
        rec["f1_final"] = f1_w if adopt else f1_k
        fs = lambda v: f"{v * 100:5.1f}" if v is not None else "  —  "
        print(f"  {c:28s} 핵심 {len(kept):>3}개 {fs(f1_k)}{' (되돌림)' if reverted else ''}  "
              f"이상치 절단 {fs(f1_w)} → {'채택' if adopt else '미채택'}")
    for c in codes:
        per[c].setdefault("kept", MF.xgb_features(cfg, c))
        per[c].setdefault("winsorize", {"adopted": False, "bounds": {}})

    # ── kNN 합집합 vs 지금 36개
    knn = {"baseline": list(cfg["knn"]), "kept": None, "adopted": False}
    if not a.no_knn:
        tot = pd.Series(0.0, index=cands)
        for c in trained:
            for f in per[c]["kept"]:
                tot[f] += per[c]["shap_share"].get(f, 0.0)
        union = [f for f in tot.sort_values(ascending=False).index if tot[f] > 0][:KNN_CAP]
        Y = T[[f"y_{a.target}__{c}" for c in codes]].to_numpy(np.float32)
        t1 = time.time()
        base = knn_valid_f1(T, list(cfg["knn"]), Y, tr, va, codes, H, a.min_pos)
        cand = knn_valid_f1(T, union, Y, tr, va, codes, H, a.min_pos)
        adopt = (cand["mean_gated"] is not None and base["mean_gated"] is not None
                 and cand["mean_gated"] > base["mean_gated"])
        knn.update(kept=union, adopted=bool(adopt), baseline_eval=base, union_eval=cand,
                   seconds=round(time.time() - t1, 1))
        fs = lambda v: f"{v * 100:5.1f}" if v is not None else "  —  "
        print(f"\nkNN  지금 {len(cfg['knn'])}개: gated {fs(base['mean_gated'])} · ungated {fs(base['mean_ungated'])} · "
              f"Unknown {base['unknown_rate'] * 100:.1f}%   |   합집합 {len(union)}개: gated {fs(cand['mean_gated'])} · "
              f"ungated {fs(cand['mean_ungated'])} · Unknown {cand['unknown_rate'] * 100:.1f}%  → {'채택' if adopt else '유지'}")

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    meta = {"method": "xgboost pred_contribs(TreeSHAP) · cumulative share cutoff · revert if valid F1 drop > 0.5%p · "
                      "winsorize p0.1/p99.9 of normal-ship train rows adopted per code if valid F1 improves",
            "target": a.target, "version": ver, "table": a.table.name, "cutoffs": cutoffs, "cutoff": chosen,
            "cutoff_table": cut_table, "revert_drop": REVERT_DROP, "winsor_quantiles": list(WINSOR_Q),
            "knn_cap": KNN_CAP, "rounds": a.rounds, "shap_sample": a.sample, "min_pos": a.min_pos,
            "hold_policy": "exclude" if a.target == "rule" else "include",
            "created": datetime.datetime.now().isoformat(timespec="seconds"), "commit": commit,
            "seconds": round(time.time() - t0, 1)}
    selection = {"meta": meta, "per_code": {c: {k: per[c][k] for k in ("kept", "shap_share", "winsorize", "cutoff",
                                                                        "candidates") if k in per[c]} for c in codes},
                 "knn": {k: knn[k] for k in ("kept", "adopted", "baseline") if k in knn}}
    for c in codes:
        selection["per_code"][c].update(
            {k: per[c].get(k) for k in ("f1_all", "f1_kept", "f1_final", "reverted", "trained", "reason",
                                        "train_pos", "valid_pos", "hold_excluded")})
    report = {"meta": meta, "per_code": per, "knn": knn}
    rp = OUT / f"feature_selection_{ver}.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n보고 {rp}")
    if a.write:
        MF.write_config(selection=selection)
        print(f"설정 {MF.CONFIG_JSON} 의 selection 갱신 (버전 {ver} 기준) — 이제 train_ml.py·train_knn.py 가 이 목록을 쓴다")
    else:
        print("설정은 바꾸지 않았다 (--write 로 쓴다)")
    print(f"{time.time() - t0:.0f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
