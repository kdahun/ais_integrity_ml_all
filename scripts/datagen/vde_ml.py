#!/usr/bin/env python3
"""VDE 5코드 ML — 가족 4겹 OOF 비교 · 최종 학습(G·R) · ds_033 VDE 층 1회 채점.

    # ① 조정 — 학습 8벌만, 가족 4겹 OOF (평가 벌은 보지 않는다)
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py cv --what rule --tag rule
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py cv --what xgb --tag base
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py cv --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py cv --what knn --tag cos --metric cosine
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py cv --what knn --tag cos_cg --metric cosine --code-gate
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py pick                       # OOF 로 조합 채택 → cv/chosen.json
    # ② 최종 학습(전 학습 가족) → 평가 1회
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py final
    ./venv/Scripts/python.exe scripts/datagen/vde_ml.py score --note "A7 VDE 2026-11-06"

AIS 의 `cv_eval.py`·`train_ml.py`·`train_knn.py` 와 <b>같은 식</b>이다 — 겹 배정(`cv_eval.assign_folds`, 희귀 라벨부터 md5),
XGB 학습·조기 종료·임계 격자(`train_ml.best_threshold`), kNN 참조 선택·투표·임계·Unknown 관문(`train_knn` 의 함수 그대로)을
가져다 쓴다. 파일을 따로 둔 이유: 그 스크립트들은 AIS 15코드 설정(`ml_features` 의 feature 목록·RULE_ONLY·HOLD_GROUP)에 묶여
있어 VDE 표를 넣으려면 AIS 기본 동작을 건드려야 한다(지시서 A7 §2-8 "AIS 경로의 기본 동작은 바꾸지 말 것").

hold: 정답지 hold(그 코드) 행은 그 코드의 학습·평가에서 뺀다(G·R 둘 다). 룰이 스스로 보류한 행은 R 라벨 0(룰 판정
'위반 아님') — 이유는 keep() 설명. 채점은 언제나 정답 라벨, 정답 hold 만 뺀다.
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

from aisint.engines.vde.rules import CODES, KINDS  # noqa: E402

VD = ROOT / "output" / "datagen" / "vde"
CV = VD / "cv"
MODELS = VD / "models"
LEDGER = ROOT / "output" / "datagen" / "eval_scoring_log.jsonl"
VERSIONS = {"truth": "G", "rule": "R"}
META = {"id", "mmsi", "dest_mmsi", "msg_types", "vsi_rssi", "frame", "vsi_slot", "leg", "vsi_time", "function", "anomaly_types", "hold_reasons",
        "truth_station_role", "ship_family", "grp", "run", "split"}
# 송신 국 신원에 가까운 축 — SPOOF 의 "ID 외우기" 위험을 재는 ablation 에서 뺀다(채택 모델에는 들어간다)
IDENTITY_LIKE = ["sender_in_wl", "sender_adjacent", "wl_dist_km", "horizon_margin_km"]


def fix_split(T: pd.DataFrame) -> pd.DataFrame:
    """학습 안 train/valid(조기 종료·임계용) — 배는 표의 가족 md5 그대로, <b>무리 S 는 (벌, 시) md5 로</b>.
    S 를 가족으로 나누면 국 하나가 통째로 valid 로 가 그 국의 정상 게시판·사칭을 학습에서 못 본다(load_folds 와 같은 이유)."""
    T = T.copy()
    s = T.grp == "S"
    hour = pd.to_datetime(T.loc[s, "vsi_time"]).dt.strftime("%H")
    key = "v|" + T.loc[s, "run"] + "|" + hour
    T.loc[s, "split"] = key.map(lambda x: "valid" if int(hashlib.md5(x.encode()).hexdigest()[:8], 16) % 5 == 0 else "train")
    return T


def feature_cols(T: pd.DataFrame) -> list[str]:
    bad = ("y_", "hold_", "rule_kind__", "truth_kind__")
    return [c for c in T.columns if c not in META and not c.startswith(bad) and pd.api.types.is_numeric_dtype(T[c])]


def keep(T: pd.DataFrame, c: str, target: str, training: bool) -> np.ndarray:
    """그 코드의 학습·채점에 쓰는 행 = 정답 hold(생성기 hold_reasons: ALLOC_UNHEARD·TXLOG_GAP) 가 아닌 행 (G·R 같음).

    룰이 스스로 보류한 행(BB_START_UNHEARD 등 — 정답 hold 가 아닌 것)은 R 에서 '룰 판정 0' 으로 둔다.
    처음엔 R 학습에서 뺐는데(가족 4겹 OOF, xgb/base) 그 행들(#20 못 들은 게시판 조각 5.4만)이 채점에는 남아 모델이 본 적 없는
    영역에서 양성을 내 R BB_INVALID 정밀도 47.5 %·F1 62.3 이 됐다 — 룰이 판정하지 않은 행의 룰 판정은 '위반 아님'이 맞다."""
    return T[f"hold_truth__{c}"].to_numpy() == 0


def load_folds(T: pd.DataFrame, k: int) -> np.ndarray:
    """가족 → 겹 (cv_eval.assign_folds 와 같은 규칙). <b>무리 S(정식 해안국 3곳)는 가족으로 나누지 않는다</b> —
    최종 규약에서 S 는 학습·평가 양쪽에 있다(ship_groups --stations both). 가족으로 나누면 한 겹에서 국 하나가 학습에서
    통째로 빠져(그 국 ID 를 쓴 가짜 송신까지) 최종 규약보다 훨씬 어려운 시험이 된다(xgb/base 첫 시험: SHORE_SPOOF 정밀도 33 %).
    S 행은 (벌, 시) md5 로 겹에 나눈다 — 같은 시각 덩어리는 한 겹에."""
    CV.mkdir(parents=True, exist_ok=True)
    f = CV / "folds.json"
    ship = T.grp != "S"
    fams = sorted(int(x) for x in T.ship_family[ship].unique())
    fo = None
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("k") == k and d.get("s_rule") and set(map(int, d["folds"])) == set(fams):
            fo = {int(a): b for a, b in d["folds"].items()}
    if fo is None:
        labs = [f"y_truth__{c}" for c in CODES] + [f"y_rule__{c}" for c in CODES]
        fo = assign_folds(T[ship], labs, k)
        f.write_text(json.dumps({"k": k, "n_families": len(fams),
                                 "rule": "cv_eval.assign_folds — 희귀 라벨부터 md5 순서(가족 단위, 무리 S 제외)",
                                 "s_rule": "무리 S 행은 md5(벌, UTC 시) % k",
                                 "created": datetime.datetime.now().isoformat(timespec="seconds"),
                                 "folds": {str(a): b for a, b in fo.items()}}, ensure_ascii=False), encoding="utf-8")
    out = T.ship_family.map(fo)
    hour = pd.to_datetime(T.vsi_time).dt.strftime("%H")
    s_fold = (T.run + "|" + hour).map(lambda x: int(hashlib.md5(x.encode()).hexdigest()[:8], 16) % k)
    return np.where(ship, out, s_fold).astype(int)


# ════════════════════════════════════════════════════════════════════
# 학습·예측 (겹이든 최종이든 같은 함수)
# ════════════════════════════════════════════════════════════════════
def xgb_fit_predict(T: pd.DataFrame, pool: np.ndarray, E: pd.DataFrame, target: str, feats: list[str], a,
                    refit_all: bool = False, save: Path | None = None) -> tuple[dict, dict]:
    import xgboost as xgb
    tr0 = pool & (T.split == "train").to_numpy()
    va0 = pool & (T.split == "valid").to_numpy()
    preds, info = {}, {}
    for c in CODES:
        kt = keep(T, c, target, training=True)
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
            # 최종 — train+valid 전 행으로 같은 트리 수만큼 다시(train_ml --refit-all 과 같은 규칙: 1차 모델 트리 수)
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


def knn_fit_predict(T: pd.DataFrame, pool: np.ndarray, E: pd.DataFrame, target: str, feats: list[str], a,
                    save: Path | None = None) -> tuple[dict, dict]:
    from aisint.core.preprocess import Preprocessor
    tr = pool & (T.split == "train").to_numpy()
    va = pool & (T.split == "valid").to_numpy()
    Y = T[[f"y_{target}__{c}" for c in CODES]].to_numpy(np.float32, copy=True)
    H = np.column_stack([~keep(T, c, target, training=True) for c in CODES])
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
# cv
# ════════════════════════════════════════════════════════════════════
def cmd_cv(a) -> int:
    t0 = time.time()
    T = fix_split(pd.read_parquet(VD / "ml_table_train.parquet"))
    feats = feature_cols(T)
    if a.drop_identity:
        feats = [f for f in feats if f not in IDENTITY_LIKE]
    fold = load_folds(T, a.folds)
    print(f"학습 표 {T.shape} · 가족 {T.ship_family.nunique()} · feature {len(feats)} · 겹별 가족 "
          f"{[int(T.loc[fold == i, 'ship_family'].nunique()) for i in range(a.folds)]} · {a.what}/{a.tag}")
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
            km = keep(T, c, target, training=False)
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
        print(f"\n[{v}] {a.what}/{a.tag} — 코드별 OOF F1 (겹 평균 ± 표준편차) · 양성 송신원")
        for r in rows:
            print(f"  {r['code']:18s} OOF {pct(r['oof_f1'])}  겹 {pct(r['fold_mean'])} ± {pct(r['fold_std'])}  "
                  f"P {pct(r['precision'])} R {pct(r['recall'])}  송신원 {r['pos_senders']}")
        print(f"  평균 OOF F1 {pct(results[v]['mean_oof_f1'])}")
    doc = {"what": a.what, "tag": a.tag, "folds": a.folds, "min_pos": a.min_pos, "features": feats,
           "drop_identity": a.drop_identity,
           "params": {k: getattr(a, k) for k in ("rounds", "max_depth", "eta", "min_child_weight", "subsample",
                                                 "colsample", "spw", "k", "metric", "gate_pct", "code_gate")},
           "created": datetime.datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0, 1),
           "results": results}
    p = CV / f"{a.what}_{a.tag}.json"
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장 {p} · {time.time() - t0:.0f}초")
    return 0


def cmd_pick(a) -> int:
    """버전(G·R) × 모델(XGB·kNN) 마다 평균 OOF F1 이 가장 큰 조합 → chosen.json. 동률이면 겹 표준편차 작은 쪽."""
    chosen = {}
    for what in ("xgb", "knn"):
        for v in ("G", "R"):
            best = None
            for f in sorted(CV.glob(f"{what}_*.json")):
                d = json.loads(f.read_text(encoding="utf-8"))
                if d.get("drop_identity"):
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


def cmd_final(a) -> int:
    """전 학습 가족으로 G·R × XGB·kNN 학습 → 평가 표 예측 저장(채점은 score 에서 1회)."""
    T = fix_split(pd.read_parquet(VD / "ml_table_train.parquet"))
    E = pd.read_parquet(VD / "ml_table_eval.parquet")
    chosen = json.loads((CV / "chosen.json").read_text(encoding="utf-8"))
    feats = feature_cols(T)
    pool = np.ones(len(T), bool)
    out = E[["id", "mmsi", "dest_mmsi", "msg_types", "frame", "vsi_slot", "leg", "vsi_time", "function", "grp",
             "run"]].copy()
    report = {}
    for target, v in VERSIONS.items():
        cx, ck = chosen[f"{v}_xgb"], chosen[f"{v}_knn"]
        px, ix = xgb_fit_predict(T, pool, E, target, feats, _ns(cx["params"], a), refit_all=True,
                                 save=MODELS / f"{v}_xgb")
        pk, ik = knn_fit_predict(T, pool, E, target, feats, _ns(ck["params"], a), save=MODELS / f"{v}_knn")
        for c in CODES:
            out[f"{v}_xgb__{c}"] = px[c] if px[c] is not None else False
            out[f"{v}_knn__{c}"] = pk[c] if pk[c] is not None else False
        report[v] = {"xgb": {"tag": cx["tag"], "info": ix}, "knn": {"tag": ck["tag"],
                     "info": {k: v2 for k, v2 in ik.items() if k != "thresholds"}, "thresholds": ik["thresholds"]}}
        print(f"  {v}: XGB {cx['tag']} · kNN {ck['tag']} 학습·예측 끝")
    out.to_parquet(VD / "pred_eval.parquet", index=False)
    (VD / "final_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"저장 {VD / 'pred_eval.parquet'} · {VD / 'final_report.json'}")
    return 0


def cmd_score(a) -> int:
    """평가 벌 1회 채점 — 원장에 scope=VDE 한 줄. 이미 있으면 --rescore-note 없이는 거부."""
    lines = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()] if LEDGER.exists() else []
    done = [l for l in lines if l.get("eval_truth") == "ds_033" and l.get("scope") == "VDE"]
    if done and not a.rescore_note:
        print(f"✖ ds_033 VDE 층은 이미 {len(done)}회 채점됐다({done[-1]['created']}). 재채점은 --rescore-note '사유' 로만.")
        return 1
    E = pd.read_parquet(VD / "ml_table_eval.parquet")
    P = pd.read_parquet(VD / "pred_eval.parquet")
    assert (E["id"].to_numpy() == P["id"].to_numpy()).all()
    T = pd.read_parquet(VD / "ml_table_train.parquet")
    seen_ids = set(T.mmsi.unique())
    cols = {"룰": lambda c: E[f"y_rule__{c}"] > 0}
    for v in ("G", "R"):
        for m in ("xgb", "knn"):
            cols[f"{v} {m.upper() if m == 'xgb' else 'kNN'}"] = (lambda c, v=v, m=m: P[f"{v}_{m}__{c}"].astype(bool))
    table, kinds, idsplit = [], [], []
    for c in CODES:
        km = keep(E, c, "truth", training=False)
        act = E[f"y_truth__{c}"].to_numpy() > 0
        row = {"code": c, "actual": int(act[km].sum()), "senders": int(E.loc[act & km, "mmsi"].nunique()),
               "truth_hold": int((~km).sum())}
        for name, fn in cols.items():
            m = metrics(fn(c).to_numpy()[km], act[km])
            row[name] = {"f1": m["f1"], "precision": m["precision"], "recall": m["recall"], "tp": m["tp"],
                         "fp": m["fp"], "fn": m["fn"]}
        table.append(row)
        tk = E[f"truth_kind__{c}"].fillna("")
        for k in KINDS[c]:
            ak = act & km & tk.str.split("|").map(lambda s, k=k: k in s).to_numpy()
            kr = {"code": c, "kind": k, "actual": int(ak.sum()), "senders": int(E.loc[ak, "mmsi"].nunique())}
            for name, fn in cols.items():
                p = fn(c).to_numpy()
                kr[name] = float((p & ak).sum() / ak.sum()) if ak.sum() else None
            kinds.append(kr)
        # 본 적 있는 송신 ID / 처음 보는 ID — ID 를 외웠는지(특히 SPOOF)
        seen = E.mmsi.isin(seen_ids).to_numpy()
        for part, mask in (("seen", seen), ("unseen", ~seen)):
            r = {"code": c, "ids": part, "actual": int((act & km & mask).sum()),
                 "senders": int(E.loc[act & km & mask, "mmsi"].nunique())}
            for name, fn in cols.items():
                r[name] = metrics(fn(c).to_numpy()[km & mask], act[km & mask])["f1"]
            idsplit.append(r)
    pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
    print(f"\nds_033 VDE 층 — 평가 표 {len(E):,}행 (무리 B·F·S), 코드별 F1")
    print(f"  {'코드':18s} {'정답':>7s} {'송신원':>6s} " + " ".join(f"{n:>7s}" for n in cols))
    for r in table:
        print(f"  {r['code']:18s} {r['actual']:>7,} {r['senders']:>6} " + " ".join(f"{pct(r[n]['f1']):>7s}" for n in cols))
    means = {n: float(np.mean([r[n]["f1"] for r in table if r[n]["f1"] is not None])) for n in cols}
    print(f"  {'평균':18s} {'':>7s} {'':>6s} " + " ".join(f"{pct(means[n]):>7s}" for n in cols))
    print("\n  종류별 검출률")
    for k in kinds:
        print(f"  {k['code'] + ':' + k['kind']:30s} {k['actual']:>6,} {k['senders']:>4} " +
              " ".join(f"{pct(k[n]):>7s}" for n in cols))
    print("\n  송신 ID 본 적 있음/처음 (F1)")
    for r in idsplit:
        print(f"  {r['code']:18s} {r['ids']:6s} {r['actual']:>6,} {r['senders']:>4} " +
              " ".join(f"{pct(r[n]):>7s}" for n in cols))
    doc = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "eval_truth": "ds_033", "scope": "VDE",
           "eval_rows": int(len(E)), "groups": E.grp.value_counts().to_dict(), "codes": table, "kinds": kinds,
           "id_split": idsplit, "means": means, "chosen": json.loads((CV / "chosen.json").read_text(encoding="utf-8"))}
    (VD / "model_compare_vde.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    except Exception:  # noqa: BLE001
        commit = None
    entry = {"created": doc["created"], "eval_truth": "ds_033", "scope": "VDE", "eval_table": "vde/ml_table_eval.parquet",
             "train_table": "vde/ml_table_train.parquet", "commit": commit, "out": "vde/model_compare_vde.json",
             "note": a.rescore_note or a.note}
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"\n저장 {VD / 'model_compare_vde.json'} · 원장 {LEDGER.name} 에 scope=VDE 1행")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("cv", "pick", "final", "score"))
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
    ap.add_argument("--drop-identity", action="store_true", help="송신 국 신원에 가까운 축을 빼고(ablation, 채택 후보 아님)")
    ap.add_argument("--note", default="A7 VDE-TER 2026-11-06 (ds_025~032 → ds_033 VDE 층)")
    ap.add_argument("--rescore-note", default=None)
    a = ap.parse_args()
    return {"cv": cmd_cv, "pick": cmd_pick, "final": cmd_final, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
