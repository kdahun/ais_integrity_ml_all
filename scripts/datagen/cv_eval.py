#!/usr/bin/env python3
"""항적 가족 단위 K겹 교차검증 — 조정(하이퍼파라미터·feature·kNN 설정)의 판단 기준 (코디네이터 지시 2026-10-09 00:15).

    ./venv/Scripts/python.exe scripts/datagen/cv_eval.py --what xgb --tag base
    ./venv/Scripts/python.exe scripts/datagen/cv_eval.py --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
    ./venv/Scripts/python.exe scripts/datagen/cv_eval.py --what knn --tag cos --metric cosine
    ./venv/Scripts/python.exe scripts/datagen/cv_eval.py --what rule --tag rule

왜 — 학습표 valid 의 코드별 양성 배가 5~15척이라 단일 valid F1 로 설정을 고르면 잡음(배 1척 = 7~20%p)을 고르는 셈이다.
학습표(ds_007~010)의 항적 가족 824개를 희귀 라벨부터 md5 순서로 K=4 겹에 결정적으로 배정하고, 겹마다 나머지 3겹으로 학습해
(그 안의 기존 train/valid 분할로 조기 종료·문턱·게이트) 그 겹을 채점한다 → 코드별 **OOF F1**(네 겹 예측을 모아 한 번에 계산)과
겹별 F1 의 평균·표준편차. 선택 기준은 OOF F1(겹 간 표준편차 함께). 최종 모델은 824 가족 전부로 학습해 ds_011 에 1회.

학습·판정 식은 train_ml.py(XGB)·train_knn.py(kNN)와 같다 — 같은 feature 목록(설정 selection 또는 --no-selection 손 목록),
같은 hold 정책(G 포함·R 제외), 같은 min_pos·임계 격자·게이트 백분위. 겹 배정은 output/datagen/cv/folds.json 에 남아 조합끼리 같은 겹을 쓴다.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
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
from compare_models import metrics  # noqa: E402
from train_ml import best_threshold  # noqa: E402

OUT = ROOT / "output" / "datagen"
CV = OUT / "cv"
VERSIONS = {"truth": "G", "rule": "R"}


def _h(x) -> str:
    return hashlib.md5(str(x).encode()).hexdigest()


def assign_folds(T: pd.DataFrame, label_cols: list[str], k: int) -> dict[int, int]:
    """가족 → 겹. 희귀 라벨부터, 그 라벨을 가진 가족을 해시 순서로 0..k-1 에 돌아가며(라벨 안에서 균형)."""
    per = T.groupby("ship_family")[label_cols].max()
    out: dict[int, int] = {}
    for c in sorted(label_cols, key=lambda c: int(per[c].sum())):
        cnt = [0] * k
        for u in per.index[per[c] > 0]:
            if u in out:
                cnt[out[u]] += 1
        for u in sorted((int(u) for u in per.index[per[c] > 0] if u not in out), key=_h):
            f = int(np.argmin(cnt))
            out[u] = f
            cnt[f] += 1
    cnt = [sum(1 for v in out.values() if v == i) for i in range(k)]
    for u in sorted((int(u) for u in per.index if u not in out), key=_h):
        f = int(np.argmin(cnt))
        out[u] = f
        cnt[f] += 1
    return out


def load_folds(T: pd.DataFrame, codes: list[str], k: int) -> pd.Series:
    CV.mkdir(parents=True, exist_ok=True)
    f = CV / "folds.json"
    fams = sorted(int(x) for x in T.ship_family.unique())
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("k") == k and d.get("n_families") == len(fams) and set(map(int, d["folds"])) == set(fams):
            return T.ship_family.map({int(a): b for a, b in d["folds"].items()})
    labs = [f"y_truth__{c}" for c in codes] + [f"y_rule__{c}" for c in codes if f"y_rule__{c}" in T.columns]
    fo = assign_folds(T, labs, k)
    f.write_text(json.dumps({"k": k, "n_families": len(fams), "rule": "희귀 라벨부터 md5 순서로 겹에 균등 배정(가족 단위)",
                             "created": datetime.datetime.now().isoformat(timespec="seconds"),
                             "folds": {str(a): b for a, b in fo.items()}}, ensure_ascii=False), encoding="utf-8")
    return T.ship_family.map(fo)


def xgb_fold(T: pd.DataFrame, pool: np.ndarray, test: np.ndarray, target: str, codes: list[str], cfg: dict, a) -> dict:
    import xgboost as xgb
    tr = pool & (T.split == "train").to_numpy()
    va = pool & (T.split == "valid").to_numpy()
    preds = {}
    for c in codes:
        feats = cfg["xgb"][c] if a.no_selection else MF.xgb_features(cfg, c)
        feats = MF.check_features(feats, f"xgb {c}")
        bounds = {} if a.no_selection else MF.winsor_bounds(cfg, c)
        hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        held = T[hc].astype(bool).to_numpy() if (hc and hc in T.columns and target == "rule") else np.zeros(len(T), bool)
        trc, vac = tr & ~held, va & ~held
        y = T[f"y_{target}__{c}"].astype(int).to_numpy()
        pos, vpos = int(y[trc].sum()), int(y[vac].sum())
        if pos < a.min_pos or c in MF.RULE_ONLY:      # 룰 전담(2026-10-30) — train_ml 과 같이 학습하지 않는다
            preds[c] = None
            continue
        spw_auto = max(1.0, (int(trc.sum()) - pos) / max(pos, 1))
        spw = spw_auto if a.spw == "auto" else (min(spw_auto, float(a.spw[4:])) if a.spw.startswith("cap:") else float(a.spw))
        params = {"objective": "binary:logistic", "eval_metric": "aucpr", "max_depth": a.max_depth, "eta": a.eta,
                  "min_child_weight": a.min_child_weight, "subsample": a.subsample, "colsample_bytree": a.colsample,
                  "scale_pos_weight": spw, "nthread": 8, "seed": 42}
        dtr = xgb.DMatrix(MF.apply_winsor(T.loc[trc, feats], bounds), label=y[trc])
        if vpos > 0:
            dva = xgb.DMatrix(MF.apply_winsor(T.loc[vac, feats], bounds), label=y[vac])
            bst = xgb.train(params, dtr, a.rounds, evals=[(dva, "valid")], early_stopping_rounds=20, verbose_eval=False)
            _, th = best_threshold(bst.predict(dva), y[vac])
        else:
            bst = xgb.train(params, dtr, min(a.rounds, 100), verbose_eval=False)
            th = 0.5
        p = bst.predict(xgb.DMatrix(MF.apply_winsor(T.loc[test, feats], bounds)))
        preds[c] = p >= th
    return preds


def knn_fold(T: pd.DataFrame, pool: np.ndarray, test: np.ndarray, target: str, codes: list[str], cfg: dict, a) -> dict:
    from aisint.core.preprocess import Preprocessor
    feats = cfg["knn"] if a.no_selection else MF.knn_features(cfg)
    tr = pool & (T.split == "train").to_numpy()
    va = pool & (T.split == "valid").to_numpy()
    ycols = [f"y_{target}__{c}" for c in codes]
    Y = T[ycols].to_numpy(np.float32, copy=True)
    for j, c in enumerate(codes):                   # 룰 전담(2026-10-30) — train_knn.train 과 같이 클래스에서 뺀다
        if c in MF.RULE_ONLY:
            Y[:, j] = 0
    H = TK.held_matrix(T, codes) if target == "rule" else np.zeros((len(T), len(codes)), dtype=bool)
    ref_i, n_pos, _, _ = TK.select_reference(Y, tr, codes, held=H)
    # 겹의 학습 풀에서 값이 하나도 없는 열(예: vdo_gap_ms — 기지국 행에만 값)은 중앙값 대치가 NaN 이 돼 멈춘다 → 그 열만 0 으로 채운다
    empty = [f for f in feats if T.loc[tr, f].notna().sum() == 0]
    if empty:
        T = T.copy()
        for f in empty:
            T[f] = T[f].fillna(0.0)
        print(f"    (풀에서 전부 결측인 열 {empty} → 0 으로 채움)")
    pre = Preprocessor(feats).fit(T[tr])
    nn = TK.make_nn(a.metric, a.k).fit(pre.transform(T.iloc[ref_i]))
    pv, sv = TK._probs(pre, nn, Y[ref_i], T[va])
    th = TK.pick_thresholds(pv, Y[va], codes, n_pos, a.min_pos, held_v=H[va])
    normal_v = Y[va].sum(axis=1) == 0
    gate = float(np.percentile(sv[normal_v], a.gate_pct)) if normal_v.any() else float("inf")
    pt, st_ = TK._probs(pre, nn, Y[ref_i], T[test])
    unk = st_ > gate
    # 코드별 관문(2026-10-09 A2 (b)-5): 코드 c 의 양성은 그 코드의 관문(≥ 공통 관문)으로 자른다 — train_knn.apply_code_gate 와 같은 식
    pc = TK.code_gates(sv, Y[va], codes, gate, a.gate_pct) if getattr(a, "code_gate", False) else None
    preds = {}
    any_pos = np.zeros(len(st_), bool)
    for j, c in enumerate(codes):
        t = th[c]
        cut = (st_ > pc[c]) if pc else unk
        preds[c] = None if not t["trained"] else ((pt[:, j] >= t["threshold"]) & ~cut)
        if preds[c] is not None:
            any_pos |= preds[c]
    preds["_unknown_rate"] = float((unk & ~any_pos).mean()) if pc else float(unk.mean())
    return preds


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_train.parquet")
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--what", choices=("xgb", "knn", "rule"), required=True)
    ap.add_argument("--target", choices=("truth", "rule", "both"), default="both")
    ap.add_argument("--tag", required=True, help="조합 이름 (결과 파일 cv/<what>_<tag>.json)")
    ap.add_argument("--min-pos", type=int, default=30)
    ap.add_argument("--no-selection", action="store_true", help="손 목록(XGB_PER_CODE·KNN_COMMON)으로")
    # xgb
    ap.add_argument("--rounds", type=int, default=200)
    ap.add_argument("--max-depth", type=int, default=6)
    ap.add_argument("--eta", type=float, default=0.1)
    ap.add_argument("--min-child-weight", type=float, default=1.0)
    ap.add_argument("--subsample", type=float, default=0.8)
    ap.add_argument("--colsample", type=float, default=0.8)
    ap.add_argument("--spw", default="auto")
    # knn
    ap.add_argument("--k", type=int, default=TK.K)
    ap.add_argument("--metric", default="euclidean")
    ap.add_argument("--gate-pct", type=float, default=TK.GATE_PCT)
    ap.add_argument("--code-gate", action="store_true", help="kNN 코드별 Unknown 관문(train_knn --code-gate 와 같은 식)")
    a = ap.parse_args()
    t0 = time.time()

    T = pd.read_parquet(a.table)
    cfg = MF.load_config()
    codes = [c for c in cfg["codes"] if f"y_truth__{c}" in T.columns and f"y_rule__{c}" in T.columns]
    fold = load_folds(T, codes, a.folds).to_numpy()
    print(f"표 {a.table.name} {T.shape} · 가족 {T.ship_family.nunique()} · 겹 {a.folds} · 겹별 가족 "
          f"{[int(T.loc[fold == i, 'ship_family'].nunique()) for i in range(a.folds)]} · 조합 {a.what}/{a.tag}"
          + (f" · selection {'손 목록' if a.no_selection else '설정'}" if a.what != 'rule' else ""))
    targets = ["truth", "rule"] if a.target == "both" else [a.target]
    if a.what == "rule":
        targets = ["rule"]

    def keep_mask(c, target):
        hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        if hc and hc in T.columns and target != "truth":
            return ~T[hc].astype(bool).to_numpy()
        return np.ones(len(T), bool)

    results = {}
    for target in targets:
        v = "-" if a.what == "rule" else VERSIONS[target]
        oof = {c: np.zeros(len(T), bool) for c in codes}
        untrained = {c: 0 for c in codes}
        unk = []
        t1 = time.time()
        for f in range(a.folds):
            test, pool = fold == f, fold != f
            if a.what == "rule":
                preds = {c: T[f"y_rule__{c}"].to_numpy()[test] > 0 for c in codes}
            elif a.what == "xgb":
                preds = xgb_fold(T, pool, test, target, codes, cfg, a)
            else:
                preds = knn_fold(T, pool, test, target, codes, cfg, a)
                unk.append(preds.pop("_unknown_rate"))
            for c in codes:
                if preds[c] is None:
                    untrained[c] += 1
                else:
                    oof[c][test] = np.asarray(preds[c], bool)
            print(f"  [{v}] 겹 {f} 끝 ({time.time() - t1:.0f}s)", flush=True)
        rows = []
        for c in codes:
            km = keep_mask(c, target if a.what != "rule" else "rule")
            act = T[f"y_truth__{c}"].to_numpy() > 0
            m = metrics(oof[c][km], act[km])
            per = []
            for f in range(a.folds):
                sel = km & (fold == f)
                mf = metrics(oof[c][sel], act[sel])
                per.append(mf["f1"])
            vals = [x for x in per if x is not None]
            if untrained[c] >= a.folds:            # 어느 겹에서도 학습 못 함(룰 양성 < min_pos 등) — valid_report 의 "—" 와 같이 평균에서 뺀다
                m["f1"], per, vals = None, [None] * a.folds, []
            rows.append({"version": v, "model": a.what, "code": c, **m, "oof_f1": m["f1"],
                         "fold_f1": per, "fold_mean": float(np.mean(vals)) if vals else None,
                         "fold_std": float(np.std(vals)) if vals else None,
                         "pos_ships": int(T.loc[act & km, "mmsi"].nunique()),
                         "pos_ships_by_fold": [int(T.loc[act & km & (fold == f), "mmsi"].nunique()) for f in range(a.folds)],
                         "untrained_folds": untrained[c]})
        results[v] = {"rows": rows, "seconds": round(time.time() - t1, 1),
                      "knn_unknown_rate_by_fold": unk or None,
                      "mean_oof_f1": float(np.mean([r["oof_f1"] for r in rows if r["oof_f1"] is not None]))}
        pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
        print(f"\n[{v}] {a.what}/{a.tag} — 코드별 OOF F1 (겹 평균 ± 표준편차) · 양성 배")
        for r in rows:
            print(f"  {r['code']:28s} OOF {pct(r['oof_f1'])}  겹 {pct(r['fold_mean'])} ± {pct(r['fold_std'])}  배 {r['pos_ships']:>3} {r['pos_ships_by_fold']}"
                  + (f"  (학습 불가 겹 {r['untrained_folds']})" if r['untrained_folds'] else ""))
        print(f"  평균 OOF F1 {results[v]['mean_oof_f1'] * 100:.2f} · {results[v]['seconds']:.0f}초")

    doc = {"what": a.what, "tag": a.tag, "table": a.table.name, "folds": a.folds, "min_pos": a.min_pos,
           "params": {k: getattr(a, k) for k in ("no_selection", "rounds", "max_depth", "eta", "min_child_weight", "subsample",
                                                 "colsample", "spw", "k", "metric", "gate_pct", "code_gate")},
           "feature_selection": (cfg.get("selection") or {}).get("meta"),
           "created": datetime.datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0, 1),
           "results": results}
    CV.mkdir(parents=True, exist_ok=True)
    p = CV / f"{a.what}_{a.tag}.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장 {p} · {time.time() - t0:.0f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
