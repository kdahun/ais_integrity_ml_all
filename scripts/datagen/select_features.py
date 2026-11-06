#!/usr/bin/env python3
"""feature 고르기 — 손 목록을 기본으로 두고 SHAP 으로 **더하는** 것만 채택한다 (2026-10-08 A2 §5 메모 2). 옛 "전부 넣고 거르기"는 --mode filter.

    # A2 기본 — 손 목록 + 더하기, 판단은 벌 교차표(다른 벌·다른 배)로
    ./venv/Scripts/python.exe scripts/datagen/select_features.py --table output/datagen/ml_table_train.parquet \
        --xval output/datagen/ml_table_xval.parquet
    ./venv/Scripts/python.exe scripts/datagen/select_features.py ... --target rule --no-write    # 버전 R 비교표만
    # 1단계(ML 통합 1) 방식 재현 — 전부 넣고 거르기(한 표 안의 train/valid 로 판단)
    ./venv/Scripts/python.exe scripts/datagen/select_features.py --mode filter --table output/datagen/ml_table_ds007.parquet

왜 바꿨나 (1단계 결과·코디네이터 메모 2)
  전부 넣고 valid 로 거르면 배 단위 상수 feature(residency_min·rssi_resid_n_24h·mmsi_chA_share·birth_crowd 류)가 **주입된 배를
  외우는 축**으로 SHAP 상위에 올라, 같은 벌의 다른 배(valid)에서는 좋아 보여도 다른 벌(ds_008)에서는 19코드 평균 84→65 로 무너졌다.
  그래서 (1) 후보에서 배 단위 상수·재적 길이·행 수 계열을 뺀다 — `ml_features.SHIP_LEVEL`(이름·이유) + 이 스크립트의 측정
  (학습표에서 배별 표준편차 0 인 배 비율 ≥ 95% 면 상수), (2) 판단은 **벌 교차표**(`merge_ml_tables.py --cross-train/--cross-valid`:
  train = X 가족 ∩ ds_007+009, valid = Y 가족 ∩ ds_008+010 — 다른 벌·다른 배)로 잰다, (3) 기본은 손 목록(XGB_PER_CODE)이고
  SHAP 순위로 더해 본 것이 교차 valid F1 을 +0.5%p 넘게 올릴 때만 더한다.

mode add — 코드마다
  1. 손 목록 H 로 교차표 학습 → F1_H (기준). 2. H ∪ P(P = 후보 − 금지 − 배 단위 − H)로 학습해 SHAP 몫으로 P 를 순위 매김 → F1_all(참고).
  3. H ∪ 상위 k(P), k ∈ {1,2,3,5,8,12,20} 를 차례로 → 가장 좋은 k. F1 ≥ F1_H + 0.5%p 일 때만 채택. 4. 이상치 절단(정상 배 p0.1/p99.9)은
  채택한 목록에서 전/후 비교로. 5. kNN — KNN_COMMON vs KNN_COMMON ∪ (채택한 추가 feature, 총 기여 순, 상한 60) 을 교차표로 비교.
  결과는 설정 JSON 의 selection(kept = H ∪ 채택 추가)과 feature_selection_<버전>.json(전 표·배 단위 feature 측정표).

hold 행은 그 코드의 학습·평가에서 뺀다(버전 R; G 는 포함 — train_ml 과 같은 정책). 금지 검사(check_features)는 후보·결과 모두에.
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
REVERT_DROP = 0.005          # filter: 2차가 1차보다 이만큼(0.5%p) 넘게 떨어지면 거르기 되돌림 (지시서 §2-3)
ADD_GAIN = 0.005             # add: 손 목록보다 이만큼(0.5%p) 넘게 올라야 더한다 (메모 2)
ADD_KS = (1, 2, 3, 5, 8, 12, 20)
WINSOR_Q = (0.001, 0.999)    # 이상치 경계 백분위 (지시서 §2-4)
KNN_CAP = 80                 # kNN 합집합 상한 — 2026-10-09 A2: 손 목록 KNN_COMMON 이 67개라 60 이면 더하기 전에 잘린다 → 80(옛 36+24 와 같은 "손 목록 + 추가" 뜻)
CONST_SHARE = 0.95           # 배별 표준편차 0 인 배 비율이 이 이상이면 "배 단위 상수"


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


def ship_level_audit(T: pd.DataFrame, cands: list[str], unit: str = "mmsi") -> dict:
    """후보마다 "배 안에서 변하는가" — 배별 표준편차 0 인 배 비율(행 ≥2 인 배만), 배별 가짓수 중앙값.

    비율 ≥ CONST_SHARE 면 배 단위 상수(측정). `MF.SHIP_LEVEL`(이름·이유)과 합쳐 더하기 후보에서 뺀다."""
    g = T.groupby(unit)
    n = g.size()
    big = n.index[n >= 2]
    out = {}
    for f in cands:
        s = g[f].std(ddof=0).reindex(big)
        nn_ = g[f].count().reindex(big)
        ok = nn_ >= 2
        const_share = float(((s.fillna(0) == 0) & ok).sum() / max(int(ok.sum()), 1)) if ok.any() else None
        nun = g[f].nunique(dropna=True).reindex(big)
        out[f] = {"const_share": const_share, "nunique_median": float(nun.median()) if len(nun) else None,
                  "ships_measured": int(ok.sum()),
                  "constant": bool(const_share is not None and const_share >= CONST_SHARE),
                  "named": f in MF.SHIP_LEVEL, "reason": MF.SHIP_LEVEL.get(f)}
    return out


def _git() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


# ════════════════════════════════════════════════════════════════════
# mode add (A2 기본)
# ════════════════════════════════════════════════════════════════════
def main_add(a, T: pd.DataFrame, X: pd.DataFrame, cfg: dict) -> int:
    """T = 학습표(배 단위 측정·kNN 참조 아님) · X = 판단표(벌 교차 train/valid). 둘이 같아도 된다(--xval 없을 때)."""
    ver = VERSION_OF[a.target]
    t0 = time.time()
    codes = [c for c in cfg["codes"] if f"y_{a.target}__{c}" in X.columns]
    all_cands = MF.check_features([f for f in cfg["candidates"] if f in X.columns], "candidates")
    tr, va = (X.split == "train").to_numpy(), (X.split == "valid").to_numpy()
    H = TK.held_matrix(X, codes) if a.target == "rule" else np.zeros((len(X), len(codes)), dtype=bool)
    bad_mmsi = set(X.loc[X.truth_msg.fillna("") != "", "mmsi"]) if "truth_msg" in X.columns else set()
    normal = tr & ~X.mmsi.isin(bad_mmsi).to_numpy()

    # 배 단위 feature — 이름(SHIP_LEVEL) + 측정(학습표 배별 표준편차)
    audit = ship_level_audit(T, all_cands)
    excluded = sorted(f for f in all_cands if audit[f]["constant"] or audit[f]["named"])
    pool = [f for f in all_cands if f not in excluded]
    print(f"버전 {ver} · 학습표 {a.table.name} {T.shape} · 판단표 {(a.xval.name if a.xval else a.table.name)} {X.shape} · "
          f"train {tr.sum():,} / valid {va.sum():,} (배 {X.loc[tr, 'mmsi'].nunique()} / {X.loc[va, 'mmsi'].nunique()})")
    print(f"후보 {len(all_cands)} − 배 단위 {len(excluded)}(이름 {sum(audit[f]['named'] for f in excluded)} · "
          f"측정 상수 {sum(audit[f]['constant'] for f in excluded)}) = 더하기 후보 {len(pool)}")
    print("  뺀 것: " + ", ".join(f"{f}({'이름' if audit[f]['named'] else ''}{'+' if audit[f]['named'] and audit[f]['constant'] else ''}"
                                  f"{'상수' + format(audit[f]['const_share'], '.2f') if audit[f]['constant'] else ''})" for f in excluded))

    per: dict[str, dict] = {}
    fs = lambda v: f"{v * 100:5.1f}" if v is not None else "  —  "
    for c in codes:
        y = X[f"y_{a.target}__{c}"].astype(int).to_numpy()
        hj = H[:, codes.index(c)]
        trc, vac = tr & ~hj, va & ~hj
        pos, vpos = int(y[trc].sum()), int(y[vac].sum())
        hand = [f for f in cfg["xgb"][c] if f in X.columns]
        P = [f for f in pool if f not in hand]
        rec = {"code": c, "train_pos": pos, "valid_pos": vpos, "hand": hand, "candidates": hand + P,
               "hold_excluded": int((tr & hj).sum() + (va & hj).sum())}
        if pos < a.min_pos or vpos == 0 or c in MF.RULE_ONLY:
            rec.update(trained=False, reason=(MF.RULE_ONLY[c] if c in MF.RULE_ONLY else
                                              f"train 양성 {pos}행 < {a.min_pos}" if pos < a.min_pos else "valid 양성 0"),
                       kept=hand, added=[], shap_share={}, winsorize={"adopted": False, "bounds": {}}, f1_hand=None)
            per[c] = rec
            print(f"  {c:28s} 학습 불가 — {rec['reason']} (손 목록 {len(hand)}개 그대로)")
            continue
        t1 = time.time()
        _, f1_h, _ = fit_eval(X, y, trc, vac, hand, a.rounds)
        bst, f1_all, _ = fit_eval(X, y, trc, vac, hand + P, a.rounds)
        share = shap_share(bst, X, hand + P, trc, a.sample)
        ranked = [f for f in share.index if f in P and share[f] > 0]
        by_k = {}
        best = (f1_h, 0, [])
        for k in ADD_KS:
            if k > len(ranked):
                break
            add = ranked[:k]
            _, f1_k, _ = fit_eval(X, y, trc, vac, hand + add, a.rounds)
            by_k[k] = {"added": add, "valid_f1": f1_k}
            if f1_k is not None and (best[0] is None or f1_k > best[0] + 1e-12):
                best = (f1_k, k, add)
        adopt = best[1] > 0 and f1_h is not None and best[0] >= f1_h + ADD_GAIN
        kept = hand + (best[2] if adopt else [])
        f1_k = best[0] if adopt else f1_h
        rec.update(trained=True, f1_hand=f1_h, f1_all=f1_all, by_k=by_k, best_k=best[1] if adopt else 0,
                   added=best[2] if adopt else [], kept=kept, f1_kept=f1_k, adopted=bool(adopt),
                   shap_share={f: round(float(v), 6) for f, v in share.items()},
                   hand_share=round(float(sum(share.get(f, 0.0) for f in hand)), 4))
        # 이상치 절단 — 채택한 목록에서 전/후
        bounds = winsor_bounds_from(X, normal, kept)
        _, f1_w, _ = fit_eval(X, y, trc, vac, kept, a.rounds, bounds)
        wadopt = f1_w is not None and f1_k is not None and f1_w > f1_k
        n_clip = {f: int(((X.loc[trc, f] < lo) | (X.loc[trc, f] > hi)).sum()) for f, (lo, hi) in bounds.items()}
        rec["winsorize"] = {"adopted": bool(wadopt), "valid_f1_before": f1_k, "valid_f1_after": f1_w,
                            "bounds": {f: [lo, hi] for f, (lo, hi) in bounds.items()} if wadopt else {},
                            "bounds_measured": {f: [lo, hi] for f, (lo, hi) in bounds.items()},
                            "train_rows_clipped": n_clip, "quantiles": list(WINSOR_Q)}
        rec["f1_final"] = f1_w if wadopt else f1_k
        per[c] = rec
        print(f"  {c:28s} 양성 {pos:>7,}/{vpos:>6,}  손 {len(hand):>2}개 {fs(f1_h)}  전부 {fs(f1_all)}  "
              + " ".join(f"+{k}:{fs(v['valid_f1'])}" for k, v in by_k.items())
              + f"  → {'채택 +' + str(best[1]) + ' ' + ','.join(best[2]) if adopt else '손 목록 유지'}"
              + f"  절단 {fs(f1_w)}{'(채택)' if wadopt else ''}  ({time.time() - t1:.0f}s)")

    # kNN — 지금 공통 vs 공통 ∪ 채택 추가(총 기여 순, 상한)
    knn = {"baseline": list(cfg["knn"]), "kept": None, "adopted": False}
    if not a.no_knn:
        tot = pd.Series(0.0, index=all_cands)
        for c in codes:
            for f in per[c].get("added", []):
                tot[f] += per[c]["shap_share"].get(f, 0.0)
        extra = [f for f in tot.sort_values(ascending=False).index if tot[f] > 0 and f not in cfg["knn"]]
        union = (list(cfg["knn"]) + extra)[:KNN_CAP]
        Y = X[[f"y_{a.target}__{c}" for c in codes]].to_numpy(np.float32)
        t1 = time.time()
        base = knn_valid_f1(X, list(cfg["knn"]), Y, tr, va, codes, H, a.min_pos)
        cand = knn_valid_f1(X, union, Y, tr, va, codes, H, a.min_pos) if extra else base
        adopt = bool(extra) and cand["mean_gated"] is not None and base["mean_gated"] is not None and cand["mean_gated"] > base["mean_gated"]
        knn.update(kept=union, adopted=bool(adopt), baseline_eval=base, union_eval=cand, seconds=round(time.time() - t1, 1))
        print(f"\nkNN  지금 {len(cfg['knn'])}개: gated {fs(base['mean_gated'])} · ungated {fs(base['mean_ungated'])} · "
              f"Unknown {base['unknown_rate'] * 100:.1f}%   |   +추가 {len(union)}개: gated {fs(cand['mean_gated'])} · "
              f"ungated {fs(cand['mean_ungated'])} · Unknown {cand['unknown_rate'] * 100:.1f}%  → {'채택' if adopt else '유지'}")

    meta = {"method": "mode add — hand list base · pool = candidates − SHIP_LEVEL(named) − measured constants(ship std==0 share ≥ "
                      f"{CONST_SHARE}) · TreeSHAP rank of extras on hand∪pool · try top-k {list(ADD_KS)} · adopt if cross-valid F1 ≥ hand + "
                      f"{ADD_GAIN} · winsorize p0.1/p99.9 of normal-ship train rows adopted if F1 improves",
            "mode": "add", "target": a.target, "version": ver, "table": a.table.name,
            "decision_table": (a.xval.name if a.xval else a.table.name), "decision_split": json.loads(
                (a.xval or a.table).with_suffix(".meta.json").read_text(encoding="utf-8")).get("split")
            if (a.xval or a.table).with_suffix(".meta.json").exists() else None,
            "add_gain": ADD_GAIN, "add_ks": list(ADD_KS), "winsor_quantiles": list(WINSOR_Q), "knn_cap": KNN_CAP,
            "const_share": CONST_SHARE, "rounds": a.rounds, "shap_sample": a.sample, "min_pos": a.min_pos,
            "hold_policy": "exclude" if a.target == "rule" else "include",
            "excluded_ship_level": excluded, "pool_size": len(pool),
            "created": datetime.datetime.now().isoformat(timespec="seconds"), "commit": _git(),
            "seconds": round(time.time() - t0, 1)}
    selection = {"meta": meta,
                 "per_code": {c: {k: per[c][k] for k in ("kept", "shap_share", "winsorize", "candidates") if k in per[c]} for c in codes},
                 "knn": {k: knn[k] for k in ("kept", "adopted", "baseline") if k in knn}}
    for c in codes:
        selection["per_code"][c].update({k: per[c].get(k) for k in (
            "hand", "added", "adopted", "best_k", "f1_hand", "f1_all", "f1_kept", "f1_final", "trained", "reason",
            "train_pos", "valid_pos", "hold_excluded", "hand_share")})
        selection["per_code"][c]["cutoff"] = None
        selection["per_code"][c]["reverted"] = not per[c].get("adopted", False)
    report = {"meta": meta, "ship_level_audit": audit, "per_code": per, "knn": knn}
    rp = OUT / f"feature_selection_{ver}.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    n_add = sum(1 for c in codes if per[c].get("adopted"))
    print(f"\n채택 {n_add}/{len(codes)}코드에 추가 · 보고 {rp}")
    if a.write:
        MF.write_config(selection=selection)
        print(f"설정 {MF.CONFIG_JSON} 의 selection 갱신 (버전 {ver}, mode add) — train_ml.py·train_knn.py 가 이 목록을 쓴다")
    else:
        print("설정은 바꾸지 않았다 (--write 로 쓴다)")
    print(f"{time.time() - t0:.0f}초")
    return 0


# ════════════════════════════════════════════════════════════════════
# mode filter (ML 통합 1 방식 — 재현용)
# ════════════════════════════════════════════════════════════════════
def main_filter(a, T: pd.DataFrame, cfg: dict) -> int:
    ver = VERSION_OF[a.target]
    t0 = time.time()
    codes = [c for c in cfg["codes"] if f"y_{a.target}__{c}" in T.columns]
    cands = MF.check_features([f for f in cfg["candidates"] if f in T.columns], "candidates")
    tr, va = (T.split == "train").to_numpy(), (T.split == "valid").to_numpy()
    H = TK.held_matrix(T, codes) if a.target == "rule" else np.zeros((len(T), len(codes)), dtype=bool)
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
        if pos < a.min_pos or c in MF.RULE_ONLY:
            rec.update(trained=False, reason=(MF.RULE_ONLY[c] if c in MF.RULE_ONLY else f"train 양성 {pos}행 < {a.min_pos}"),
                       kept=MF.xgb_features(cfg, c),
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

    meta = {"method": "xgboost pred_contribs(TreeSHAP) · cumulative share cutoff · revert if valid F1 drop > 0.5%p · "
                      "winsorize p0.1/p99.9 of normal-ship train rows adopted per code if valid F1 improves",
            "mode": "filter", "target": a.target, "version": ver, "table": a.table.name, "cutoffs": cutoffs, "cutoff": chosen,
            "cutoff_table": cut_table, "revert_drop": REVERT_DROP, "winsor_quantiles": list(WINSOR_Q),
            "knn_cap": KNN_CAP, "rounds": a.rounds, "shap_sample": a.sample, "min_pos": a.min_pos,
            "hold_policy": "exclude" if a.target == "rule" else "include",
            "created": datetime.datetime.now().isoformat(timespec="seconds"), "commit": _git(),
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


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=("add", "filter"), default="add",
                    help="add(기본, A2) = 손 목록 + SHAP 으로 더하기 · filter = 전부 넣고 거르기(ML 통합 1 재현)")
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_train.parquet", help="학습표(배 단위 측정)")
    ap.add_argument("--xval", type=Path, help="판단표 — 벌 교차 train/valid(merge_ml_tables.py --cross-*). 없으면 --table 의 split")
    ap.add_argument("--target", choices=("truth", "rule"), default="truth",
                    help="어느 정답으로 고르나 (기본 truth = 버전 G). 두 버전은 같은 feature 를 쓴다(원칙)")
    ap.add_argument("--cutoffs", default="0.90,0.95,0.99", help="(filter) 누적 기여 cutoff 후보")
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
    cfg = MF.load_config()
    T = pd.read_parquet(a.table)
    if a.mode == "filter":
        return main_filter(a, T, cfg)
    X = pd.read_parquet(a.xval) if a.xval else T
    return main_add(a, T, X, cfg)


if __name__ == "__main__":
    sys.exit(main())
