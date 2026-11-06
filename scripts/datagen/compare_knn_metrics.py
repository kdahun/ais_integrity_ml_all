#!/usr/bin/env python3
"""kNN 거리 공식 6종 비교 — ds_007 로 학습, ds_008 로 채점, 버전 G·R (2026-10-06 지시서 §3 (a)).

    ./venv/Scripts/python.exe scripts/datagen/compare_knn_metrics.py                 # 6공식 × G·R
    ./venv/Scripts/python.exe scripts/datagen/compare_knn_metrics.py --metrics nca   # 공식 하나만 (결과에 합침)

거리 공식만 바꾼다. k=7 · 1/거리 가중 투표 · 참조 표본(SEED·POS_CAP·NORMAL_CAP) · kNN 공통
feature · Preprocessor · 학습 불가 기준(--min-pos) 은 `train_knn.py` 와 같은 함수를 그대로 쓴다.
공식마다 다시 정하는 것은 거리 단위가 달라지는 둘 — 코드별 투표 임계(ds_007 valid F1 최대)와
Unknown 게이트(ds_007 valid 정상 행 평균 거리 p99) — 뿐이다.

  euclidean    유클리드 (지금 운영 방식 = 기준선. homes/datagen_G·R 과 숫자가 같아야 한다)
  manhattan    맨해튼 (축마다 차이의 합)
  chebyshev    체비쇼프 (가장 크게 다른 축 하나)
  cosine       코사인 (방향만, 크기 무시)
  mahalanobis  마할라노비스 (feature 끼리의 상관을 지운 거리) — LedoitWolf 공분산 → Σ^(-1/2) 화이트닝 + 유클리드
  nca          NCA (라벨이 같은 이웃이 가까워지게 배운 선형 변환) → 변환 공간 유클리드

채점은 두 버전 모두 ds_008 생성기 정답(`y_truth__`). 코드별로 두 벌:
  gated    Unknown 게이트에 걸린 행은 판정 0 — 운영 엔진(classify.Engine.judge)과 같은 판정
  ungated  게이트 없이 투표 임계만 — 거리 공식 자체의 이웃 품질

홈(`homes/*`)을 만들거나 고치지 않는다. 결과는 JSON 하나(`output/datagen/knn_metric_compare.json`).
ds_008 은 학습·임계·게이트·변환 학습 어디에도 쓰지 않는다 — 판정·채점에만.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import time
import warnings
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
from aisint.core.preprocess import Preprocessor  # noqa: E402

OUT = ROOT / "output" / "datagen"
VERSIONS = {"truth": "G", "rule": "R"}
METRICS = ["euclidean", "manhattan", "chebyshev", "cosine", "mahalanobis", "nca"]
METRIC_LABEL = {"euclidean": "유클리드", "manhattan": "맨해튼", "chebyshev": "체비쇼프",
                "cosine": "코사인", "mahalanobis": "마할라노비스", "nca": "NCA"}
MODES = ("gated", "ungated")

EIG_FLOOR_REL = 1e-6       # 마할라노비스: 고유값 하한 = 최대 고유값 × 이 값 (0 나눔 방지)
NCA_CAP = 20_000           # NCA 학습 표본 상한 — 매 반복 n×n 행렬이라 전체 train 은 메모리가 안 된다
NCA_MAX_ITER = 50          # NCA 최적화 반복 상한 (L-BFGS-B). 수렴 여부는 결과에 남긴다


class Space:
    """Preprocessor 출력 X 에 선형 변환 M 을 곱한 공간 (M 이 없으면 X 그대로 = 유클리드 기준선).

    `train_knn._probs(pre, …)` 가 `pre.transform(rows)` 만 부르므로 이 객체를 pre 자리에 넣으면
    투표·평균 거리 계산을 그대로 재사용한다."""

    def __init__(self, pre: Preprocessor, M: np.ndarray | None = None):
        self.pre, self.M = pre, M

    def transform(self, rows: pd.DataFrame) -> np.ndarray:
        X = self.pre.transform(rows)
        return X if self.M is None else (X @ self.M).astype(np.float32)


def whitening(Xref: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
    """참조 행으로 LedoitWolf 공분산 → W = Σ^(-1/2). 반환 (W, VI=Σ^(-1), 기록).

    ‖(x−y)W‖ = sqrt((x−y) Σ⁻¹ (x−y)ᵀ) = 마할라노비스 거리. 0/1 펼침 열 때문에 표본 공분산이
    특이할 수 있어 수축 추정을 쓰고, 그래도 남는 아주 작은 고유값은 하한으로 막는다."""
    from sklearn.covariance import LedoitWolf
    lw = LedoitWolf().fit(Xref.astype(np.float64))
    lam, V = np.linalg.eigh(lw.covariance_)
    floor = float(lam.max() * EIG_FLOOR_REL)
    lam_f = np.maximum(lam, floor)
    W = (V * (1.0 / np.sqrt(lam_f))) @ V.T
    VI = (V * (1.0 / lam_f)) @ V.T
    info = {"shrinkage": float(lw.shrinkage_), "eig_floor": floor,
            "eig_floor_rel": EIG_FLOOR_REL, "n_floored": int((lam < floor).sum()),
            "eig_min": float(lam.min()), "eig_max": float(lam.max()),
            "fit_rows": int(len(Xref))}
    return W.astype(np.float32), VI, info


def nca_classes(Y: np.ndarray, codes: list[str], n_pos: dict, min_pos: int) -> np.ndarray:
    """다중 라벨 → 단일 클래스: 양성 코드가 있으면 train 에서 가장 드문(학습 가능한) 코드, 없으면 NORMAL.
    학습 불가 코드(train 양성 < min_pos)는 클래스로 쓰지 않는다 — 그 코드만 가진 행은 NORMAL."""
    order = sorted((j for j, c in enumerate(codes) if n_pos[c] >= min_pos),
                   key=lambda j: (n_pos[codes[j]], j))
    lab = np.full(len(Y), "NORMAL", dtype=object)
    for j in reversed(order):            # 드문 코드가 마지막에 덮어쓴다
        lab[Y[:, j] > 0] = codes[j]
    return lab


def stratified(lab: np.ndarray, cap: int, rng) -> np.ndarray:
    """클래스별 층화 표본 — 작은 클래스는 전부, 남는 몫을 큰 클래스에 고르게(물 채우기)."""
    groups = {c: np.flatnonzero(lab == c) for c in pd.unique(lab)}
    if sum(len(g) for g in groups.values()) <= cap:
        return np.sort(np.concatenate(list(groups.values())))
    left, quota, take = cap, {}, sorted(groups, key=lambda c: len(groups[c]))
    for i, c in enumerate(take):
        q = left // (len(take) - i)
        quota[c] = min(len(groups[c]), q)
        left -= quota[c]
    pick = [rng.choice(groups[c], quota[c], replace=False) for c in take]
    return np.sort(np.concatenate(pick))


def nca_transform(X: np.ndarray, lab: np.ndarray) -> tuple[np.ndarray, dict]:
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.neighbors import NeighborhoodComponentsAnalysis
    nca = NeighborhoodComponentsAnalysis(n_components=X.shape[1], max_iter=NCA_MAX_ITER,
                                         random_state=TK.SEED)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always", ConvergenceWarning)
        nca.fit(X.astype(np.float64), lab)
    conv = not any(issubclass(x.category, ConvergenceWarning) for x in w)
    info = {"n_samples": int(len(X)), "n_classes": int(len(np.unique(lab))),
            "class_counts": {str(k): int(v) for k, v in zip(*np.unique(lab, return_counts=True))},
            "n_components": int(X.shape[1]), "max_iter": NCA_MAX_ITER,
            "n_iter": int(nca.n_iter_), "converged": bool(conv and nca.n_iter_ < NCA_MAX_ITER),
            "init": "auto (n_components = 입력 차원 → identity, 즉 유클리드에서 출발)"}
    return nca.components_.T.astype(np.float32), info


def make_nn(metric: str):
    from sklearn.neighbors import NearestNeighbors
    if metric in ("euclidean", "mahalanobis", "nca"):
        # 기준선과 똑같이 만든다(train_knn.train) — 마할라노비스·NCA 는 변환 공간의 유클리드
        return NearestNeighbors(n_neighbors=TK.K, n_jobs=-1)
    if metric == "cosine":
        return NearestNeighbors(n_neighbors=TK.K, metric="cosine", algorithm="brute", n_jobs=-1)
    return NearestNeighbors(n_neighbors=TK.K, metric=metric, n_jobs=-1)


def run_metric(metric: str, ctx: dict) -> dict:
    """한 공식 × 한 버전: 변환 학습 → 참조 구축 → valid 임계·게이트 → 평가표 판정."""
    pre, T, E, Y, tr, va, ref_i = (ctx[k] for k in ("pre", "T", "E", "Y", "tr", "va", "ref_i"))
    codes, n_pos, min_pos = ctx["codes"], ctx["n_pos"], ctx["min_pos"]
    sec, detail = {}, {}
    t0 = time.perf_counter()
    Xref0 = pre.transform(T.iloc[ref_i])
    M = None
    if metric == "mahalanobis":
        M, VI, detail = whitening(Xref0)
    elif metric == "nca":
        lab = nca_classes(Y[tr], codes, n_pos, min_pos)
        s = stratified(lab, NCA_CAP, np.random.default_rng(TK.SEED))
        tri = np.flatnonzero(tr)[s]
        M, detail = nca_transform(pre.transform(T.iloc[tri]), lab[s])
        detail["sample_from"] = "ds_007 train 행 (valid·평가표 제외)"
    sec["transform_fit"] = round(time.perf_counter() - t0, 2) if M is not None else 0.0
    space = Space(pre, M)

    t0 = time.perf_counter()
    Xref = Xref0 if M is None else (Xref0 @ M).astype(np.float32)
    nn = make_nn(metric).fit(Xref)
    ref_y = Y[ref_i]
    sec["reference_build"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    pv, sv = TK._probs(space, nn, ref_y, T[va])
    yv = Y[va]
    thresholds = TK.pick_thresholds(pv, yv, codes, n_pos, min_pos)
    gate, n_cal = TK.pick_gate(sv, yv)
    sec["calibrate_valid"] = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    pe, se = TK._probs(space, nn, ref_y, E)
    unknown = se > gate                  # classify.Engine.judge 와 같은 부등호
    sec["judge_eval"] = round(time.perf_counter() - t0, 2)
    sec["total"] = round(sum(sec.values()), 2)

    rows = {m: [] for m in MODES}
    for j, c in enumerate(codes):
        act = ctx["act"][:, j]
        th = thresholds[c]
        if not th["trained"]:
            for m in MODES:
                rows[m].append({"code": c, "trained": False, "reason": th.get("reason", "학습 불가"),
                                "n_true": int(act.sum()), **{k: None for k in (
                                    "n_pred", "tp", "fp", "fn", "tn", "accuracy",
                                    "precision", "recall", "f1")}})
            continue
        vote = pe[:, j] >= th["threshold"]
        rows["ungated"].append({"code": c, "trained": True, **metrics(vote, act)})
        rows["gated"].append({"code": c, "trained": True, **metrics(vote & ~unknown, act)})
    return {"rows": rows, "thresholds": thresholds, "gate": gate, "n_calibration": n_cal,
            "unknown_rate": float(unknown.mean()) if len(unknown) else None,
            "valid_unknown_rate": float((sv > gate).mean()) if len(sv) else None,
            "seconds": sec, "detail": detail,
            "mean_dist_eval_p50": float(np.median(se)) if len(se) else None,
            "mean_dist_valid_normal_p50": float(np.median(sv[yv.sum(axis=1) == 0]))
            if (yv.sum(axis=1) == 0).any() else None}


def macro(rows: list[dict]) -> tuple[float | None, int]:
    f = [r["f1"] for r in rows if r["trained"] and r["f1"] is not None]
    return (float(np.mean(f)) if f else None), len(f)


STATS = ("f1", "precision", "recall", "accuracy", "macro_f1")


def binary_macro_f1(r: dict) -> float | None:
    """한 코드의 macro F1 = (위반 F1 + 정상 F1) / 2 — sklearn `f1_score(average="macro")` 와 같다.

    위반 F1 은 지금 표의 F1(양성 기준), 정상 F1 은 정상 행을 양성으로 본 F1(2·TN / (2·TN + FN + FP)).
    정상 행이 압도적으로 많아 정상 F1 은 거의 1 이므로 값은 대개 50~100% 사이다."""
    if not r.get("trained") or r.get("tn") is None:
        return None
    tp, fp, fn, tn = r["tp"], r["fp"], r["fn"], r["tn"]
    f_pos = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None
    f_neg = 2 * tn / (2 * tn + fn + fp) if (2 * tn + fn + fp) else None
    parts = [x for x in (f_pos, f_neg) if x is not None]
    return float(np.mean(parts)) if parts else None


def add_macro_f1(rows: list[dict]) -> None:
    """rows 각 행에 `macro_f1` 을 채운다(기존 열은 그대로)."""
    for r in rows:
        r["macro_f1"] = binary_macro_f1(r)


def fair_bundle(rows: list[dict], summary: list[dict]) -> dict:
    """공정 묶음 — 버전마다 <b>모든 공식이 학습했고 평가 정답이 있는</b> 코드만으로 평균.

    `macro` 는 공식마다 "학습된 코드"가 달라 분모가 다를 수 있다(2026-10-06 지시서 §7).
    여기서는 그 버전에서 결과가 있는 공식 전부가 `trained` 이고 `n_true > 0` 인 코드만 고른다.
    정답이 있으므로 F1·재현율은 항상 정의된다. 예측이 0 이라 정밀도가 없는 칸은 0 으로 센다.
    summary 각 항목에 `fair_macro{f1,precision,recall,accuracy}` 를 채우고 묶음을 돌려준다.
    """
    out = {}
    for v in sorted({r["version"] for r in rows}):
        mets = sorted({r["metric"] for r in rows if r["version"] == v}, key=METRICS.index)
        by = {(r["metric"], r["mode"], r["code"]): r for r in rows if r["version"] == v}
        codes = list(dict.fromkeys(r["code"] for r in rows if r["version"] == v))
        fair = [c for c in codes
                if all((r := by.get((m, md, c))) and r["trained"] and (r.get("n_true") or 0) > 0
                       for m in mets for md in MODES)]
        out[v] = {"codes": fair, "n": len(fair), "metrics": mets,
                  "excluded": [c for c in codes if c not in fair],
                  "rule": "결과가 있는 모든 공식에서 trained 이고 평가 정답 n_true > 0 인 코드"}
        for s in summary:
            if s["version"] != v:
                continue
            s["fair_macro"] = {st: (float(np.mean([by[(s["metric"], s["mode"], c)][st] or 0.0 for c in fair]))
                                    if fair else None) for st in STATS}
            s["n_codes_fair"] = len(fair)
    return out


def git_state() -> tuple[str, bool | None]:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                                    cwd=ROOT, capture_output=True, text=True).stdout.strip())
        return commit, dirty
    except OSError:
        return "", None


def table_meta(p: Path, n: int) -> dict:
    m = p.with_suffix(".meta.json")
    tm = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    return {"table": p.name, "rows": int(n), "since": tm.get("since"), "until": tm.get("until"),
            "truth": tm.get("truth"), "groups": tm.get("groups_kept")}


def print_tables(doc: dict, codes: list[str]) -> None:
    def pct(x):
        return f"{x * 100:5.1f}" if x is not None else "    —"
    by = {(r["version"], r["metric"], r["mode"], r["code"]): r for r in doc["rows"]}
    sm = {(s["version"], s["metric"], s["mode"]): s for s in doc["summary"]}
    for v in ("G", "R"):
        mets = [m for m in METRICS if (v, m, "gated") in sm]
        if not mets:
            continue
        for mode in MODES:
            print(f"\n버전 {v} · {mode} · F1(%) — 채점 = {doc['meta']['eval']['table']} 생성기 정답")
            print(f"{'코드':28s} {'정답':>7s} │ " + " ".join(f"{METRIC_LABEL[m]:>7s}" for m in mets))
            for c in codes:
                r0 = by.get((v, mets[0], mode, c))
                cells = []
                for m in mets:
                    r = by.get((v, m, mode, c))
                    cells.append(f"{'학습불가' if r and not r['trained'] else pct(r and r['f1']):>7s}")
                print(f"{c:28s} {(r0 or {}).get('n_true') or 0:>7,} │ " + " ".join(cells))
            print(f"{'평균 F1(학습된 코드)':24s} {'':>7s} │ "
                  + " ".join(f"{pct(sm[(v, m, mode)]['macro_f1']):>7s}" for m in mets))
            print(f"{'평균 F1(공정 묶음 ' + str(doc['fair'][v]['n']) + '코드)':22s} {'':>7s} │ "
                  + " ".join(f"{pct(sm[(v, m, mode)]['fair_macro']['f1']):>7s}" for m in mets))
            print(f"{'평균 macro F1(위반·정상)':21s} {'':>7s} │ "
                  + " ".join(f"{pct(sm[(v, m, mode)]['fair_macro'].get('macro_f1')):>7s}" for m in mets))
            print(f"{'Unknown 비율':26s} {'':>7s} │ "
                  + " ".join(f"{pct(sm[(v, m, mode)]['unknown_rate']):>7s}" for m in mets))
        print(f"{'소요(초)':28s} {'':>7s} │ "
              + " ".join(f"{sm[(v, m, 'gated')]['seconds']['total']:>7.0f}" for m in mets))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", choices=("truth", "rule", "both"), default="both",
                    help="truth = 버전 G · rule = 버전 R · both = 둘 다(기본)")
    ap.add_argument("--metrics", default=",".join(METRICS),
                    help=f"쉼표로 — 기본 6종 전부: {','.join(METRICS)}")
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_train.parquet",
                    help="학습표 (train/valid) — 학습·임계·게이트·변환 학습 (기본 5벌 합친 ml_table_train, 2026-10-08 A2)")
    ap.add_argument("--eval-table", type=Path, default=OUT / "ml_table_ds011.parquet",
                    help="평가표 — 판정·채점에만 (기본 ds_011)")
    ap.add_argument("--eval-groups", default=None,
                    help="정식 채점 무리(grp 열, 예 B,F,S). 기본: 표에 A 가 섞여 있으면 B,F,S (compare_models 와 같다 · S = 정식 국)")
    ap.add_argument("--min-pos", type=int, default=30,
                    help="train 양성이 이보다 적은 코드는 학습 불가 — train_knn.py 와 같은 기준")
    ap.add_argument("--out", type=Path, default=OUT / "knn_metric_compare.json")
    ap.add_argument("--fresh", action="store_true",
                    help="기존 결과 파일과 합치지 않고 새로 쓴다")
    ap.add_argument("--add-stats-only", action="store_true",
                    help="학습·판정 없이 기존 결과 파일에 macro F1 등 파생 지표만 덧붙인다")
    a = ap.parse_args()

    if a.add_stats_only:
        if not a.out.exists():
            raise SystemExit(f"결과 파일이 없다: {a.out}")
        doc = json.loads(a.out.read_text(encoding="utf-8"))
        add_macro_f1(doc["rows"])
        doc["fair"] = fair_bundle(doc["rows"], doc["summary"])
        a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"macro F1 추가 — {a.out}")
        print_tables(doc, MF.load_config()["codes"])
        return 0

    mets = [m.strip() for m in a.metrics.split(",") if m.strip()]
    bad = [m for m in mets if m not in METRICS]
    if bad:
        raise SystemExit(f"모르는 공식 {bad} — 쓸 수 있는 것: {METRICS}")
    targets = ["truth", "rule"] if a.target == "both" else [a.target]

    cfg = MF.load_config()
    codes = cfg["codes"]
    feats = MF.check_features(cfg["knn"], "knn")
    T = pd.read_parquet(a.table)
    E = pd.read_parquet(a.eval_table)
    tr, va = (T.split == "train").to_numpy(), (T.split == "valid").to_numpy()
    if not va.any():
        raise SystemExit("valid 행이 없다 — build_ml_table.py --role train 표인지 확인")
    if "split" in E.columns and (E.split != "eval").any():
        print("⚠ 평가표에 eval 이 아닌 split 이 있다 — 표를 확인할 것")
    # 정식 평가 무리 — 학습쪽 가족(A)이 섞인 표면 B+F 만 (2026-10-08 A2; compare_models 와 같은 규칙)
    if "grp" in E.columns:
        present = set(E.grp.unique())
        groups = set(a.eval_groups.split(",")) if a.eval_groups else ({"B", "F", "S"} & present if present - {"B", "F", "S"} else None)
        if groups:
            n0 = len(E)
            E = E[E.grp.isin(groups)].reset_index(drop=True)
            print(f"정식 채점 무리 {sorted(groups)} — 평가표 {n0:,} → {len(E):,}행 (학습쪽 가족 제외)")
    print(f"학습 {a.table.name} {T.shape} · 평가 {a.eval_table.name} {E.shape} · "
          f"공식 {mets} · 버전 {[VERSIONS[t] for t in targets]}")
    pre = Preprocessor(feats).fit(T[tr])          # 정답 종류와 무관 — train 행만으로 fit
    act = E[[f"y_truth__{c}" for c in codes]].to_numpy(np.int8)

    commit, dirty = git_state()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    meta = {
        "created": now, "commit": commit, "dirty": dirty,
        "train": table_meta(a.table, len(T)), "eval": table_meta(a.eval_table, len(E)),
        "criterion": "생성기 정답(y_truth__) · 메시지 단위 · 수신소 1 VDM 행",
        "fixed": {"k": TK.K, "vote": "1/거리 가중 (하한 1e-6)", "seed": TK.SEED,
                  "pos_cap": TK.POS_CAP, "normal_cap": TK.NORMAL_CAP, "gate_pct": TK.GATE_PCT,
                  "min_pos": a.min_pos, "n_features": len(feats),
                  "n_dims": len(pre.out_cols_), "features": feats},
        "per_metric": {"threshold": f"코드별 투표 임계 = 학습표({a.table.name}) valid F1 최대 (0.05~0.95, 0.05 간격)",
                       "gate": f"Unknown 게이트 = 학습표 valid 정상 행 평균 거리 p{TK.GATE_PCT:g}"},
        "modes": {"gated": "운영 판정 — Unknown 게이트에 걸린 행은 판정 0",
                  "ungated": "이웃 품질 — 게이트 없이 투표 임계만"},
        "accuracy_note": "정확도는 참고용 — 위반 행이 드물어 늘 높다. 비교는 F1 로.",
        "metric_labels": METRIC_LABEL, "metrics_order": METRICS,
    }

    # 같은 학습·평가표로 낸 이전 결과가 있으면 이번에 돌리지 않은 (버전, 공식)은 남긴다 (--metrics 나눠 돌리기)
    kept_rows, kept_sum = [], []
    done = {(VERSIONS[t], m) for t in targets for m in mets}
    if a.out.exists() and not a.fresh:
        old = json.loads(a.out.read_text(encoding="utf-8"))
        om = old.get("meta", {})
        same = (om.get("train", {}).get("table") == meta["train"]["table"]
                and om.get("eval", {}).get("table") == meta["eval"]["table"]
                and om.get("train", {}).get("rows") == meta["train"]["rows"]
                and om.get("eval", {}).get("rows") == meta["eval"]["rows"]
                and om.get("fixed", {}).get("min_pos") == a.min_pos)
        if same:
            kept_rows = [r for r in old.get("rows", []) if (r["version"], r["metric"]) not in done]
            kept_sum = [s for s in old.get("summary", []) if (s["version"], s["metric"]) not in done]
            if kept_sum:
                print(f"이전 결과에서 {sorted({(s['version'], s['metric']) for s in kept_sum})} 는 그대로 둔다")
        else:
            print(f"⚠ {a.out.name} 는 다른 표·조건의 결과라 새로 쓴다")

    rows, summary, details = [], [], {}
    for target in targets:
        v = VERSIONS[target]
        Y = T[[f"y_{target}__{c}" for c in codes]].to_numpy(np.float32, copy=True)
        for j, c in enumerate(codes):               # 룰 전담(2026-10-30) — train_knn.train 과 같이 클래스에서 뺀다
            if c in MF.RULE_ONLY:
                Y[:, j] = 0
        ref_i, n_pos, n_ref_pos, n_normal = TK.select_reference(Y, tr, codes)
        print(f"\n━━ 버전 {v} ({target}) — 참조 {len(ref_i):,}행 (양성 행 {n_ref_pos:,} · 정상 {n_normal:,})")
        ctx = {"pre": pre, "T": T, "E": E, "Y": Y, "tr": tr, "va": va, "ref_i": ref_i,
               "codes": codes, "n_pos": n_pos, "min_pos": a.min_pos, "act": act}
        for m in mets:
            print(f"  [{METRIC_LABEL[m]}] …", end="", flush=True)
            res = run_metric(m, ctx)
            untrained = [c for c in codes if not res["thresholds"][c]["trained"]]
            for mode in MODES:
                for r in res["rows"][mode]:
                    rows.append({"version": v, "metric": m, "mode": mode, **r})
                mf, nf = macro(res["rows"][mode])
                notes = []
                if untrained:
                    notes.append(f"학습 불가 {len(untrained)}코드: {', '.join(untrained)}")
                if m == "mahalanobis":
                    d = res["detail"]
                    notes.append(f"LedoitWolf 수축 {d['shrinkage']:.4f} · 고유값 하한 {d['eig_floor']:.3g}"
                                 f"(최대×{EIG_FLOOR_REL:g}) · 하한 적용 {d['n_floored']}개")
                if m == "nca":
                    d = res["detail"]
                    notes.append(f"NCA 표본 {d['n_samples']:,}행 · 클래스 {d['n_classes']} · "
                                 f"반복 {d['n_iter']}/{d['max_iter']} · "
                                 f"{'수렴' if d['converged'] else '반복 상한 도달(미수렴)'}")
                summary.append({"version": v, "metric": m, "mode": mode, "macro_f1": mf,
                                "n_codes_macro": nf,
                                "unknown_rate": res["unknown_rate"],
                                "valid_unknown_rate": res["valid_unknown_rate"],
                                "gate": res["gate"], "n_calibration": res["n_calibration"],
                                "seconds": res["seconds"], "untrained": untrained,
                                "thresholds": {c: res["thresholds"][c]["threshold"] for c in codes},
                                "detail": res["detail"], "computed": now, "commit": commit,
                                "notes": notes})
            g = next(s for s in summary[-2:] if s["mode"] == "gated")
            u = next(s for s in summary[-2:] if s["mode"] == "ungated")
            f = lambda x: f"{x:.3f}" if x is not None else "—"  # noqa: E731
            print(f" 평균 F1 gated {f(g['macro_f1'])} · ungated {f(u['macro_f1'])} · "
                  f"Unknown {res['unknown_rate']:.1%} · 게이트 {res['gate']:.4g} · "
                  f"{res['seconds']['total']:.0f}초")
    order = {m: i for i, m in enumerate(METRICS)}
    key = lambda r: (r["version"], order[r["metric"]], r["mode"])  # noqa: E731
    doc = {"meta": meta,
           "rows": sorted(kept_rows + rows, key=lambda r: (*key(r), codes.index(r["code"]))),
           "summary": sorted(kept_sum + summary, key=key)}
    add_macro_f1(doc["rows"])
    doc["fair"] = fair_bundle(doc["rows"], doc["summary"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print_tables(doc, codes)
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
