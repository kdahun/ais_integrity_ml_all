#!/usr/bin/env python3
"""ASM 7코드 — 룰 채점(9벌) · 학습/평가 표 병합 · 가족 4겹 OOF 비교 · 최종 학습(G·R) · ds_033 ASM 층 1회 채점.

    # ⓪ 룰 채점 — 9벌 각각 (run_asm.py --runs 산출을 정답지와 대조)
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py rule
    # ① 표 병합 — build_asm_ml.py --dataset 벌별 표 → 학습(무리 A·S) · 평가(무리 B·F·S)
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py merge
    # ② 조정 — 학습 8벌만, 가족 4겹 OOF (평가 벌은 보지 않는다)
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py cv --what rule --tag rule
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py cv --what xgb --tag base
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py cv --what knn --tag cos_cg --metric cosine --code-gate
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py pick                       # → output/datagen/asm/cv/chosen.json
    # ③ 최종 학습(전 학습 가족) → 평가 1회
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py final
    ./venv/Scripts/python.exe scripts/datagen/asm_ml.py score

VDE `vde_ml.py` 와 <b>같은 모양·같은 식</b>이다(지시서 A8 §2-4 권장). 겹 배정은 `cv_eval.assign_folds`(희귀 라벨부터 md5,
가족 단위), XGB 임계는 `train_ml.best_threshold`, kNN 은 `train_knn` 의 참조 선택·투표·임계·Unknown 관문 함수를 그대로 쓴다.
AIS `cv_eval`·`train_ml`·`train_knn` 본체는 AIS 15코드 설정에 묶여 있어 건드리지 않는다.

## 행·라벨

행 = 부산 수신소(site 1)가 받은 ASM 문장 하나(Msg 1·3·5·7). 정답(G) = 생성기 정답지 `anomaly_types` 의 그 코드,
룰(R) = ASM 엔진 판정(`run_asm.py`). ASM 정답지에는 hold(판정 보류) 사유가 없다 → 모든 코드에서 hold 0 (열은 VDE 와 같은
모양으로 둔다). 정답지 라벨 이름 = 엔진 `CODES` 이름(접두 `ASM_` 포함, `SPOOF_ASM_RSSI` 만 접두 없음) — 1:1.

## 배 무리 — `ship_groups.json` 읽기만

ASM 송신 MMSI → 그 벌 `family_of` → 가족 → 무리 A(학습)·B(평가)·F(평가 벌 고유)·S(정식 국, 양쪽). 없는 MMSI 는 md5 로
A/B(평가 60 %) 결정적 배정 + 경고(VDE 와 같은 규칙). 학습 표 A·S, 평가 표 B·F·S — 같은 가족이 양쪽에 있으면 병합이 멈춘다.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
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

import train_knn as TK  # noqa: E402
from compare_models import metrics  # noqa: E402
from cv_eval import assign_folds  # noqa: E402
from train_ml import best_threshold  # noqa: E402

from aisint.engines.asm.rules import CODES  # noqa: E402

DG = ROOT / "output" / "datagen"
AD = DG / "asm"
CV = AD / "cv"
MODELS = AD / "models"
TRUTH_DIR = DG / "truth"
GROUPS = DG / "ship_groups.json"
LEDGER = DG / "eval_scoring_log.jsonl"
TRAIN_RUNS = [f"ds_0{n}" for n in range(25, 33)]
EVAL_RUN = "ds_033"
ALL_RUNS = TRAIN_RUNS + [EVAL_RUN]
KEY = ["mmsi", "frame", "vsi_slot", "channel"]
EVAL_SHARE = 0.6
VERSIONS = {"truth": "G", "rule": "R"}
# feature 가 아닌 열 — 키·시각·수신소·분할·정답 전용 열. 룰 판정은 y_rule__ 로 이름을 바꿔 두고 접두로 거른다.
META = {"mmsi", "frame", "vsi_slot", "channel", "vsi_time", "site_id", "run", "split", "grp", "ship_family",
        "truth_msg", "truth_matched", "truth_vessel", "vessel_profile", *CODES}


def _h(x) -> str:
    return hashlib.md5(str(x).encode()).hexdigest()


def has_code(lab: pd.Series, c: str) -> np.ndarray:
    return lab.fillna("").str.split("|").map(lambda v, c=c: any(x.split(":", 1)[0] == c for x in v if x)).to_numpy()


# ════════════════════════════════════════════════════════════════════
# ⓪ 룰 채점 (9벌)
# ════════════════════════════════════════════════════════════════════
def _truth(run: str) -> pd.DataFrame:
    t = pd.read_parquet(TRUTH_DIR / f"{run}.parquet")
    t = t[t.link == "ASM"].copy()
    t["frame"] = pd.to_datetime(t["frame"])
    t["vsi_slot"] = t["vsi_slot"].astype("Int64")
    t["mmsi"] = t["mmsi"].astype("int64")
    t["channel"] = t["channel"].astype(str)
    return t


def cmd_rule(a) -> int:
    """run_asm.py --runs 판정 × 정답지 → 코드별 검출률·정밀도·F1 (site 1 행 = 학습·평가 표와 같은 모집단 · 전 수신소 참고)."""
    doc = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "key": KEY,
           "note": "정답지 frame(UTC) ↔ 판정 frame(KST) 은 −9 h 로 맞춤. site1 = 학습·평가 표와 같은 모집단(정식), all = 전 수신소(참고).",
           "runs": {}}
    sums = {s: {c: {"tp": 0, "fp": 0, "fn": 0, "actual": 0, "pred": 0} for c in CODES} for s in ("site1", "all")}
    for run in a.runs or ALL_RUNS:
        j = pd.read_parquet(AD / f"asm_df_{run}.parquet")
        j["frame"] = pd.to_datetime(j["frame"]) - pd.Timedelta(hours=9)
        j["vsi_slot"] = j["vsi_slot"].astype("Int64")
        j["mmsi"] = j["mmsi"].astype("int64")
        j["channel"] = j["channel"].astype(str)
        t = _truth(run)
        m = j.merge(t[KEY + ["anomaly_types"]], on=KEY, how="left", validate="one_to_one")
        matched = float(m.anomaly_types.notna().mean())
        r_doc = {"rows_all": int(len(m)), "rows_site1": int((m.site_id == 1).sum()), "truth_rows": int(len(t)),
                 "matched": matched, "codes": {}}
        for scope, mask in (("site1", (m.site_id == 1).to_numpy()), ("all", np.ones(len(m), bool))):
            rows = []
            for c in CODES:
                act = has_code(m.anomaly_types, c)[mask]
                pred = m[c].fillna(False).to_numpy(bool)[mask]
                x = metrics(pred, act)
                rows.append({"code": c, **x})
                if run in TRAIN_RUNS:
                    for k in ("tp", "fp", "fn"):
                        sums[scope][c][k] += x[k]
                    sums[scope][c]["actual"] += x["n_true"]
                    sums[scope][c]["pred"] += x["n_pred"]
            r_doc["codes"][scope] = rows
        doc["runs"][run] = r_doc
        pct = lambda v: f"{v * 100:5.1f}" if v is not None else "    —"
        print(f"\n{run}: 판정 {len(m):,}행 (site1 {r_doc['rows_site1']:,}) · 정답지 {len(t):,} · 맞은 행 {matched * 100:.2f}%")
        for x in r_doc["codes"]["site1"]:
            ok = "✓" if (x["f1"] or 0) >= 0.85 else "✗"
            print(f"  {ok} {x['code']:24s} 정답 {x['n_true']:>7,} 판정 {x['n_pred']:>7,}  R {pct(x['recall'])} P {pct(x['precision'])} F1 {pct(x['f1'])}")
    train = {}
    for scope in sums:
        train[scope] = []
        for c in CODES:
            s = sums[scope][c]
            d2 = 2 * s["tp"] + s["fp"] + s["fn"]
            train[scope].append({"code": c, **s, "recall": s["tp"] / s["actual"] if s["actual"] else None,
                                 "precision": s["tp"] / s["pred"] if s["pred"] else None,
                                 "f1": 2 * s["tp"] / d2 if d2 else None})
    doc["train_sum"] = train
    print("\n학습 8벌 합계 (site 1)")
    for x in train["site1"]:
        ok = "✓" if (x["f1"] or 0) >= 0.85 else "✗"
        print(f"  {ok} {x['code']:24s} 정답 {x['actual']:>8,} 판정 {x['pred']:>8,}  F1 {(x['f1'] or 0) * 100:5.1f}")
    out = AD / "score_asm_rule.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장 {out}")
    return 0


# ════════════════════════════════════════════════════════════════════
# ① 병합 — 라벨 열 이름 정리 · 무리 · split
# ════════════════════════════════════════════════════════════════════
def group_of(run: str, mmsi: pd.Series, G: dict) -> tuple[pd.Series, pd.Series, list]:
    fam_of = {int(k): int(v) for k, v in (G.get("family_of", {}).get(run) or {}).items()}
    groups = G["groups"]
    fam = mmsi.astype("int64").map(lambda m: fam_of.get(int(m), int(m)))
    unknown = sorted({int(f) for f in fam.unique() if str(f) not in groups})

    def g(f):
        s = groups.get(str(f))
        if s is not None:
            return s
        return "B" if int(_h(f)[:8], 16) / 0xFFFFFFFF < EVAL_SHARE else "A"
    return fam, fam.map(g), unknown


def prep_run(run: str, G: dict) -> pd.DataFrame:
    X = pd.read_parquet(AD / f"asm_ml_{run}.parquet")
    if not X.truth_matched.all():
        print(f"  ⚠ {run}: 정답지와 안 맞은 행 {(~X.truth_matched).sum():,}")
    for c in CODES:
        X[f"y_rule__{c}"] = X.pop(c).astype("int8")
        X[f"y_truth__{c}"] = has_code(X.truth_msg, c).astype("int8")
        X[f"hold_truth__{c}"] = np.zeros(len(X), "int8")          # ASM 정답지에는 hold 사유가 없다
    fam, grp, unknown = group_of(run, X.mmsi, G)
    X["ship_family"] = fam.to_numpy()
    X["grp"] = grp.to_numpy()
    X["run"] = run
    X["split"] = X.ship_family.map(lambda f: "valid" if int(_h(f)[:8], 16) % 5 == 0 else "train")
    if unknown:
        print(f"  ⚠ {run}: ship_groups.json 에 없는 송신 단위 {len(unknown)}개 → md5 로 A/B 배정 (예: {unknown[:5]})")
    print(f"  {run}: {len(X):,}행 · 무리 {X.grp.value_counts().to_dict()}")
    return X


def cmd_merge(a) -> int:
    G = json.loads(GROUPS.read_text(encoding="utf-8"))
    tr = pd.concat([prep_run(r, G) for r in TRAIN_RUNS], ignore_index=True)
    ev = prep_run(EVAL_RUN, G)
    tr = tr[tr.grp.isin(["A", "S"])].reset_index(drop=True)
    ev = ev[ev.grp.isin(["B", "F", "S"])].reset_index(drop=True)
    both = set(tr.ship_family[tr.grp != "S"]) & set(ev.ship_family[ev.grp != "S"])
    if both:
        raise SystemExit(f"학습·평가 양쪽에 있는 단위 {len(both)}개 — 분할 위반 {sorted(both)[:5]}")
    bad = [f for f in feature_cols(tr) if f in {"mmsi", "vsi_slot"} or f.startswith(("y_", "truth_", "hold_"))]
    if bad:
        raise SystemExit(f"금지 feature: {bad}")
    tr.to_parquet(AD / "ml_table_train.parquet", index=False)
    ev.to_parquet(AD / "ml_table_eval.parquet", index=False)
    print(f"\n학습 표 {tr.shape} (가족 {tr.ship_family.nunique()}) · 평가 표 {ev.shape} (가족 {ev.ship_family.nunique()})")
    print(f"feature {len(feature_cols(tr))}개: {feature_cols(tr)}")
    print(f"  {'코드':24s} {'학습 정답':>9s} {'학습 룰':>8s} {'평가 정답':>9s} {'학습 국':>7s} {'평가 국':>7s}")
    for c in CODES:
        print(f"  {c:24s} {int(tr[f'y_truth__{c}'].sum()):>9,} {int(tr[f'y_rule__{c}'].sum()):>8,} "
              f"{int(ev[f'y_truth__{c}'].sum()):>9,} {tr.loc[tr[f'y_truth__{c}'] > 0, 'mmsi'].nunique():>7} "
              f"{ev.loc[ev[f'y_truth__{c}'] > 0, 'mmsi'].nunique():>7}")
    return 0


# ════════════════════════════════════════════════════════════════════
# 공통 (vde_ml.py 와 같은 식)
# ════════════════════════════════════════════════════════════════════
def fix_split(T: pd.DataFrame) -> pd.DataFrame:
    """무리 S(정식 국)는 (벌, 시) md5 로 train/valid — vde_ml.fix_split 과 같은 이유."""
    T = T.copy()
    s = T.grp == "S"
    if s.any():
        hour = pd.to_datetime(T.loc[s, "vsi_time"]).dt.strftime("%H")
        key = "v|" + T.loc[s, "run"] + "|" + hour
        T.loc[s, "split"] = key.map(lambda x: "valid" if int(_h(x)[:8], 16) % 5 == 0 else "train")
    return T


def feature_cols(T: pd.DataFrame) -> list[str]:
    bad = ("y_", "hold_", "truth_")
    return [c for c in T.columns if c not in META and not c.startswith(bad) and pd.api.types.is_numeric_dtype(T[c])]


def keep(T: pd.DataFrame, c: str) -> np.ndarray:
    return T[f"hold_truth__{c}"].to_numpy() == 0


def load_folds(T: pd.DataFrame, k: int) -> np.ndarray:
    CV.mkdir(parents=True, exist_ok=True)
    f = CV / "folds.json"
    ship = (T.grp != "S").to_numpy()
    fams = sorted(int(x) for x in T.ship_family[ship].unique())
    fo = None
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("k") == k and set(map(int, d["folds"])) == set(fams):
            fo = {int(x): y for x, y in d["folds"].items()}
    if fo is None:
        labs = [f"y_truth__{c}" for c in CODES] + [f"y_rule__{c}" for c in CODES]
        fo = assign_folds(T[ship], labs, k)
        f.write_text(json.dumps({"k": k, "n_families": len(fams),
                                 "rule": "cv_eval.assign_folds — 희귀 라벨부터 md5 순서(가족 단위, 무리 S 제외)",
                                 "s_rule": "무리 S 행은 md5(벌, UTC 시) % k",
                                 "created": datetime.datetime.now().isoformat(timespec="seconds"),
                                 "folds": {str(x): y for x, y in fo.items()}}, ensure_ascii=False), encoding="utf-8")
    out = T.ship_family.map(fo)
    hour = pd.to_datetime(T.vsi_time).dt.strftime("%H")
    s_fold = (T.run + "|" + hour).map(lambda x: int(_h(x)[:8], 16) % k)
    return np.where(ship, out, s_fold).astype(int)


def xgb_fit_predict(T, pool, E, target, feats, a, refit_all=False, save=None):
    import xgboost as xgb
    tr0 = pool & (T.split == "train").to_numpy()
    va0 = pool & (T.split == "valid").to_numpy()
    preds, info = {}, {}
    for c in CODES:
        kt = keep(T, c)
        tr, va = tr0 & kt, va0 & kt
        y = T[f"y_{target}__{c}"].astype(int).to_numpy()
        pos, vpos = int(y[tr].sum()), int(y[va].sum())
        if pos < a.min_pos:
            preds[c], info[c] = None, {"trained": False, "train_pos": pos}
            continue
        spw_auto = max(1.0, (int(tr.sum()) - pos) / max(pos, 1))
        spw = spw_auto if a.spw == "auto" else (min(spw_auto, float(a.spw[4:])) if a.spw.startswith("cap:") else float(a.spw))
        params = {"objective": "binary:logistic", "eval_metric": "aucpr", "max_depth": a.max_depth, "eta": a.eta,
                  "min_child_weight": a.min_child_weight, "subsample": a.subsample, "colsample_bytree": a.colsample,
                  "scale_pos_weight": spw, "nthread": 8, "seed": 42}
        dtr = xgb.DMatrix(T.loc[tr, feats], label=y[tr])
        if vpos > 0:
            dva = xgb.DMatrix(T.loc[va, feats], label=y[va])
            bst = xgb.train(params, dtr, a.rounds, evals=[(dva, "valid")], early_stopping_rounds=20, verbose_eval=False)
            vf1, th = best_threshold(bst.predict(dva), y[va])
        else:
            bst = xgb.train(params, dtr, min(a.rounds, 100), verbose_eval=False)
            vf1, th = None, 0.5
        n_trees = bst.num_boosted_rounds()
        if refit_all:
            al = pool & kt
            bst = xgb.train(params, xgb.DMatrix(T.loc[al, feats], label=y[al]), n_trees, verbose_eval=False)
        p = bst.predict(xgb.DMatrix(E[feats]))
        preds[c] = p >= th
        info[c] = {"trained": True, "train_pos": pos, "valid_pos": vpos, "threshold": th, "valid_f1": vf1,
                   "trees": n_trees, "spw": spw}
        if save is not None:
            save.mkdir(parents=True, exist_ok=True)
            bst.save_model(save / f"{c}.json")
            imp = bst.get_score(importance_type="gain")
            info[c]["top_gain"] = sorted(imp.items(), key=lambda kv: -kv[1])[:8]
    return preds, info


def knn_fit_predict(T, pool, E, target, feats, a, save=None):
    from aisint.core.preprocess import Preprocessor
    tr = pool & (T.split == "train").to_numpy()
    va = pool & (T.split == "valid").to_numpy()
    Y = T[[f"y_{target}__{c}" for c in CODES]].to_numpy(np.float32, copy=True)
    H = np.column_stack([~keep(T, c) for c in CODES])
    ref_i, n_pos, _, _ = TK.select_reference(Y, tr, CODES, held=H)
    empty = [f for f in feats if T.loc[tr, f].notna().sum() == 0]
    if empty:
        T = T.copy(); E = E.copy()
        for f in empty:
            T[f] = T[f].fillna(0.0); E[f] = E[f].fillna(0.0)
    pre = Preprocessor(feats).fit(T[tr])
    nn = TK.make_nn(a.metric, a.k).fit(pre.transform(T.iloc[ref_i]))
    pv, sv = TK._probs(pre, nn, Y[ref_i], T[va])
    th = TK.pick_thresholds(pv, Y[va], CODES, n_pos, a.min_pos, held_v=H[va])
    normal_v = Y[va].sum(axis=1) == 0
    gate = float(np.percentile(sv[normal_v], a.gate_pct)) if normal_v.any() else float("inf")
    pc = TK.code_gates(sv, Y[va], CODES, gate, a.gate_pct) if a.code_gate else None
    pt, st = TK._probs(pre, nn, Y[ref_i], E)
    unk = st > gate
    preds, any_pos = {}, np.zeros(len(E), bool)
    for j, c in enumerate(CODES):
        cut = (st > pc[c]) if pc else unk
        preds[c] = None if not th[c]["trained"] else ((pt[:, j] >= th[c]["threshold"]) & ~cut)
        if preds[c] is not None:
            any_pos |= preds[c]
    info = {"thresholds": th, "gate": gate, "code_gates": pc, "ref_rows": int(len(ref_i)),
            "unknown_rate": float((unk & ~any_pos).mean())}
    if save is not None:
        import joblib
        save.mkdir(parents=True, exist_ok=True)
        joblib.dump({"pre": pre, "nn": nn, "ref_y": Y[ref_i], "codes": CODES, "info": info, "feats": feats},
                    save / "knn.joblib")
    return preds, info


# ════════════════════════════════════════════════════════════════════
# ② cv · pick
# ════════════════════════════════════════════════════════════════════
def cmd_cv(a) -> int:
    t0 = time.time()
    T = fix_split(pd.read_parquet(AD / "ml_table_train.parquet"))
    feats = feature_cols(T)
    if a.drop:
        feats = [f for f in feats if f not in set(a.drop.split(","))]
    fold = load_folds(T, a.folds)
    print(f"학습 표 {T.shape} · 가족 {T.ship_family.nunique()} · feature {len(feats)} · 겹별 가족 "
          f"{[int(T.loc[fold == i, 'ship_family'].nunique()) for i in range(a.folds)]} · {a.what}/{a.tag}", flush=True)
    targets = ["rule"] if a.what == "rule" else ["truth", "rule"]
    results = {}
    for target in targets:
        v = "-" if a.what == "rule" else VERSIONS[target]
        oof = {c: np.zeros(len(T), bool) for c in CODES}
        untrained = {c: 0 for c in CODES}
        unk = []
        for f in range(a.folds):
            test, pool = fold == f, fold != f
            if a.what == "rule":
                preds = {c: T[f"y_rule__{c}"].to_numpy()[test] > 0 for c in CODES}
            elif a.what == "xgb":
                preds, _ = xgb_fit_predict(T, pool, T[test], target, feats, a)
            else:
                preds, inf = knn_fit_predict(T, pool, T[test], target, feats, a)
                unk.append(inf["unknown_rate"])
            for c in CODES:
                if preds[c] is None:
                    untrained[c] += 1
                else:
                    oof[c][test] = np.asarray(preds[c], bool)
            print(f"  [{v}] 겹 {f} ({time.time() - t0:.0f}s)", flush=True)
        rows = []
        for c in CODES:
            km = keep(T, c)
            act = T[f"y_truth__{c}"].to_numpy() > 0
            m = metrics(oof[c][km], act[km])
            per = [metrics(oof[c][km & (fold == f)], act[km & (fold == f)])["f1"] for f in range(a.folds)]
            vals = [x for x in per if x is not None]
            if untrained[c] >= a.folds:
                m["f1"], vals = None, []
            rows.append({"version": v, "model": a.what, "code": c, **m, "oof_f1": m["f1"], "fold_f1": per,
                         "fold_mean": float(np.mean(vals)) if vals else None,
                         "fold_std": float(np.std(vals)) if vals else None,
                         "pos_senders": int(T.loc[act & km, "mmsi"].nunique()), "untrained_folds": untrained[c]})
        mean = [r["oof_f1"] for r in rows if r["oof_f1"] is not None]
        results[v] = {"rows": rows, "mean_oof_f1": float(np.mean(mean)) if mean else None, "unknown_by_fold": unk or None}
        pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
        print(f"\n[{v}] {a.what}/{a.tag} — 코드별 OOF F1 (겹 평균 ± 표준편차)")
        for r in rows:
            print(f"  {r['code']:24s} OOF {pct(r['oof_f1'])}  겹 {pct(r['fold_mean'])} ± {pct(r['fold_std'])}  "
                  f"P {pct(r['precision'])} R {pct(r['recall'])}  송신국 {r['pos_senders']}")
        print(f"  평균 OOF F1 {pct(results[v]['mean_oof_f1'])}", flush=True)
    doc = {"what": a.what, "tag": a.tag, "folds": a.folds, "min_pos": a.min_pos, "features": feats, "drop": a.drop,
           "params": {k: getattr(a, k) for k in ("rounds", "max_depth", "eta", "min_child_weight", "subsample",
                                                 "colsample", "spw", "k", "metric", "gate_pct", "code_gate")},
           "created": datetime.datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0, 1),
           "results": results}
    p = CV / f"{a.what}_{a.tag}.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장 {p} · {time.time() - t0:.0f}초")
    return 0


def cmd_pick(a) -> int:
    """버전(G·R) × 모델(XGB·kNN) 마다 평균 OOF F1 최대 → chosen.json (동률이면 겹 표준편차 작은 쪽). 점검용(--drop) 제외."""
    chosen = {}
    for what in ("xgb", "knn"):
        for v in ("G", "R"):
            best = None
            for f in sorted(CV.glob(f"{what}_*.json")):
                d = json.loads(f.read_text(encoding="utf-8"))
                if d.get("drop"):
                    continue
                r = d["results"].get(v)
                if not r or r["mean_oof_f1"] is None:
                    continue
                sd = np.mean([x["fold_std"] or 0 for x in r["rows"]])
                key = (round(r["mean_oof_f1"], 4), -sd)
                if best is None or key > best[0]:
                    best = (key, d["tag"], d["params"], r["mean_oof_f1"])
            if best:
                chosen[f"{v}_{what}"] = {"tag": best[1], "params": best[2], "mean_oof_f1": best[3]}
                print(f"  {v} {what:4s} → {best[1]:10s} 평균 OOF F1 {best[3] * 100:.2f}")
    (CV / "chosen.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장 {CV / 'chosen.json'}")
    return 0


def _ns(params: dict, base) -> argparse.Namespace:
    n = argparse.Namespace(**vars(base))
    for k, v in params.items():
        setattr(n, k, v)
    return n


# ════════════════════════════════════════════════════════════════════
# ③ final · score
# ════════════════════════════════════════════════════════════════════
def cmd_final(a) -> int:
    T = fix_split(pd.read_parquet(AD / "ml_table_train.parquet"))
    E = pd.read_parquet(AD / "ml_table_eval.parquet")
    chosen = json.loads((CV / "chosen.json").read_text(encoding="utf-8"))
    feats = feature_cols(T)
    pool = np.ones(len(T), bool)
    out = E[["mmsi", "frame", "vsi_slot", "channel", "vsi_time", "msg_type", "grp", "run"]].copy()
    report = {"features": feats}
    for target, v in VERSIONS.items():
        cx, ck = chosen[f"{v}_xgb"], chosen[f"{v}_knn"]
        px, ix = xgb_fit_predict(T, pool, E, target, feats, _ns(cx["params"], a), refit_all=True, save=MODELS / f"{v}_xgb")
        pk, ik = knn_fit_predict(T, pool, E, target, feats, _ns(ck["params"], a), save=MODELS / f"{v}_knn")
        for c in CODES:
            out[f"{v}_xgb__{c}"] = px[c] if px[c] is not None else False
            out[f"{v}_knn__{c}"] = pk[c] if pk[c] is not None else False
        report[v] = {"xgb": {"tag": cx["tag"], "info": ix}, "knn": {"tag": ck["tag"],
                     "info": {k: v2 for k, v2 in ik.items() if k != "thresholds"}, "thresholds": ik["thresholds"]}}
        print(f"  {v}: XGB {cx['tag']} · kNN {ck['tag']} 학습·예측 끝", flush=True)
    out.to_parquet(AD / "pred_eval.parquet", index=False)
    (AD / "final_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"저장 {AD / 'pred_eval.parquet'} · {AD / 'final_report.json'}")
    return 0


def cmd_score(a) -> int:
    """평가 벌 1회 채점 — 원장에 scope=ASM 한 줄. 이미 있으면 --rescore-note 없이는 거부."""
    lines = [json.loads(x) for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()] if LEDGER.exists() else []
    done = [x for x in lines if x.get("eval_truth") == EVAL_RUN and x.get("scope") == "ASM"]
    if done and not a.rescore_note:
        print(f"✖ {EVAL_RUN} ASM 층은 이미 {len(done)}회 채점됐다({done[-1]['created']}). 재채점은 --rescore-note '사유' 로만.")
        return 1
    E = pd.read_parquet(AD / "ml_table_eval.parquet")
    P = pd.read_parquet(AD / "pred_eval.parquet")
    for k in ("mmsi", "vsi_slot", "channel"):
        assert (E[k].astype(str).to_numpy() == P[k].astype(str).to_numpy()).all(), k
    cols = {"룰": lambda c: E[f"y_rule__{c}"] > 0}
    for v in ("G", "R"):
        for m in ("xgb", "knn"):
            cols[f"{v} {'XGB' if m == 'xgb' else 'kNN'}"] = (lambda c, v=v, m=m: P[f"{v}_{m}__{c}"].astype(bool))
    table = []
    for c in CODES:
        km = keep(E, c)
        act = E[f"y_truth__{c}"].to_numpy() > 0
        row = {"code": c, "actual": int(act[km].sum()), "senders": int(E.loc[act & km, "mmsi"].nunique()),
               "truth_hold": int((~km).sum()), "rows": int(km.sum())}
        for name, fn in cols.items():
            m = metrics(fn(c).to_numpy()[km], act[km])
            row[name] = {k: m[k] for k in ("accuracy", "precision", "recall", "f1", "tp", "fp", "fn", "tn", "n_pred")}
        table.append(row)
    pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
    print(f"\n{EVAL_RUN} ASM 층 — 평가 표 {len(E):,}행 (무리 {E.grp.value_counts().to_dict()}), 코드별 F1")
    print(f"  {'코드':24s} {'정답':>7s} {'송신국':>6s} " + " ".join(f"{n:>7s}" for n in cols))
    for r in table:
        print(f"  {r['code']:24s} {r['actual']:>7,} {r['senders']:>6} " + " ".join(f"{pct(r[n]['f1']):>7s}" for n in cols))
    means = {n: float(np.mean([r[n]["f1"] for r in table if r[n]["f1"] is not None])) for n in cols}
    print(f"  {'평균':24s} {'':>7s} {'':>6s} " + " ".join(f"{pct(means[n]):>7s}" for n in cols))
    print("\n  정확도·정밀도·재현율")
    for r in table:
        print(f"  {r['code']:24s} " + " | ".join(f"{n} {pct(r[n]['accuracy'])}/{pct(r[n]['precision'])}/{pct(r[n]['recall'])}" for n in cols))
    T = pd.read_parquet(AD / "ml_table_train.parquet", columns=["grp"])
    doc = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "eval_truth": EVAL_RUN, "scope": "ASM",
           "eval_rows": int(len(E)), "train_rows": int(len(T)), "groups": E.grp.value_counts().to_dict(),
           "train_groups": T.grp.value_counts().to_dict(), "codes": table, "means": means,
           "chosen": json.loads((CV / "chosen.json").read_text(encoding="utf-8")),
           "note": "행 = site 1 이 받은 ASM 문장. accuracy = (TP+TN)/행 — 참고용(위반 드묾). ASM 정답지에 hold 없음."}
    (AD / "model_compare_asm.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    except Exception:  # noqa: BLE001
        commit = None
    entry = {"created": doc["created"], "eval_truth": EVAL_RUN, "scope": "ASM", "eval_table": "asm/ml_table_eval.parquet",
             "train_table": "asm/ml_table_train.parquet", "commit": commit, "out": "asm/model_compare_asm.json",
             "note": a.rescore_note or a.note}
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"\n저장 {AD / 'model_compare_asm.json'} · 원장 {LEDGER.name} 에 scope=ASM 1행")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("rule", "merge", "cv", "pick", "final", "score"))
    ap.add_argument("--runs", nargs="*", help="rule: 이 벌만 (기본 ds_025~033)")
    ap.add_argument("--what", choices=("xgb", "knn", "rule"))
    ap.add_argument("--tag")
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--min-pos", type=int, default=30)
    ap.add_argument("--rounds", type=int, default=200)
    ap.add_argument("--max-depth", type=int, default=6)
    ap.add_argument("--eta", type=float, default=0.1)
    ap.add_argument("--min-child-weight", type=float, default=1.0)
    ap.add_argument("--subsample", type=float, default=0.8)
    ap.add_argument("--colsample", type=float, default=0.8)
    ap.add_argument("--spw", default="auto")
    ap.add_argument("--k", type=int, default=TK.K)
    ap.add_argument("--metric", default="cosine")
    ap.add_argument("--gate-pct", type=float, default=TK.GATE_PCT)
    ap.add_argument("--code-gate", action="store_true")
    ap.add_argument("--drop", default=None, help="쉼표로 feature 빼기(점검용 — 채택 후보 아님)")
    ap.add_argument("--note", default="A8 ASM 재학습 2026-11-18 (ds_025~032 → ds_033 ASM 층)")
    ap.add_argument("--rescore-note", default=None)
    a = ap.parse_args()
    return {"rule": cmd_rule, "merge": cmd_merge, "cv": cmd_cv, "pick": cmd_pick, "final": cmd_final,
            "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
