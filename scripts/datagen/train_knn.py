#!/usr/bin/env python3
"""생성 데이터용 kNN 두 버전 — 19코드 공통 공간 하나 + PCA 지도 (2026-10-01 지시서 §2 (d)).

    ./venv/Scripts/python.exe scripts/datagen/train_knn.py --target truth   # 버전 G → homes/datagen_G
    ./venv/Scripts/python.exe scripts/datagen/train_knn.py --target rule    # 버전 R → homes/datagen_R
    # 평가표가 있으면 지도까지:  --eval-table output/datagen/ml_table_ds008.parquet

무엇을 만드나 (홈 = output/knn/homes/datagen_G|R — 실해역 홈 `realsea` 와 나란히)
  artifacts/reference.joblib   참조 지도 — 엔진(`engines/knn/classify.Engine`)이 읽는 형식 그대로
  artifacts/thresholds.json    코드별 투표 임계 (valid F1 최대)
  artifacts/gate.json          Unknown 게이트 (valid 정상 행 거리 p99)
  shared/train_meta.json       feature 목록·정답 종류·표
  data/dossiers/dossiers.json  PCA 등 지도 — 점 색 = 이 버전 kNN 의 평가표(ds_008) 판정

엔진 본체(`engines/knn/*`)는 고치지 않는다. 엔진은 EVENT9(룰베이스 9코드)를 곳곳에 박아 둔
학습 경로(reference.build·percode·cluster.fill_warehouse)와, 코드 목록을 `label_cols` 로만
보는 판정 경로(classify.Engine.judge)로 나뉜다. 여기서는 <b>학습 경로만 이 스크립트가 대신</b>하고
(같은 Preprocessor·NearestNeighbors·k=7·거리 가중 투표·p99 게이트), 판정은 엔진 클래스를
그대로 쓴다. 지도는 엔진의 `cluster._build_map` 을 그대로 불러 실해역 지도와 같은 형식이 된다.

실해역 홈(`homes/realsea`)·채점 원장(`output/knn/test_eval_log.jsonl`)은 열지도 않는다.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
from aisint.core.preprocess import Preprocessor  # noqa: E402
from aisint.engines.knn.classify import Engine  # noqa: E402

OUT = ROOT / "output" / "datagen"
HOMES = ROOT / "output" / "knn" / "homes"
DATAGEN_HOMES = ("datagen_G", "datagen_R")       # 콘솔이 여는 홈은 이 둘뿐이다
VERSION_OF = {"truth": "G", "rule": "R"}

SEED = 42
K = 7                      # 특허 도 4 "Nearest 7 Samples" — 실해역 kNN 과 같다
POS_CAP = 5_000            # 코드당 참조 양성 상한 (흔한 코드가 참조를 독차지하지 않게)
NORMAL_CAP = 60_000        # 참조 정상 표본 상한 (config.REFERENCE_NORMAL_CAP 과 같다)
GATE_PCT = 99.0            # Unknown 게이트 = valid 정상 행 평균 거리 p99 (config 와 같다)
CHUNK = 20_000
META_COLS = ["mmsi", "site_id", "vsi_time", "frame", "channel", "vsi_slot"]


def home_dir(name: str) -> Path:
    if name not in DATAGEN_HOMES:
        raise SystemExit(f"생성 데이터 홈은 {DATAGEN_HOMES} 중 하나다 (실해역 홈 보호): {name}")
    return HOMES / name


def load_engine(home: Path) -> Engine:
    """홈 경로를 받아 엔진 객체를 만든다 — `Engine.__init__` 은 config 의 기본 경로만 보므로
    같은 속성을 이 홈에서 채운다(엔진 코드는 그대로). 코드별 엔진(percode)은 없다 — 19코드
    전부 공통 공간 투표다(지시서: kNN = 19코드 공통 하나)."""
    eng = Engine.__new__(Engine)
    art = joblib.load(home / "artifacts" / "reference.joblib")
    eng.pre, eng.nn = art["preprocessor"], art["nn"]
    eng.ref_labels, eng.ref_meta = art["ref_labels"], art["ref_meta"]
    eng.label_cols = art["label_cols"]
    eng.thresholds = json.loads((home / "artifacts" / "thresholds.json").read_text(encoding="utf-8"))
    eng.gate = json.loads((home / "artifacts" / "gate.json").read_text(encoding="utf-8"))
    eng.percode = None
    return eng


def judge(eng: Engine, rows: pd.DataFrame) -> pd.DataFrame:
    """엔진 판정을 덩어리로 — 반환은 rows 와 같은 index, 코드별 0/1·p_·is_unknown.

    홈의 gate.json 에 `per_code`(코드별 관문, 2026-10-09 A2 (b)-5)가 있으면 엔진 판정 뒤 여기서 코드별로 다시 자른다 —
    엔진 본체(`engines/knn/classify.Engine.judge`)는 그대로다(공통 관문만 안다)."""
    parts = [eng.judge(rows.iloc[s:s + CHUNK]) for s in range(0, len(rows), CHUNK)]
    out = pd.concat(parts) if parts else pd.DataFrame()
    return apply_code_gate(out, eng) if len(out) else out


def apply_code_gate(out: pd.DataFrame, eng: Engine) -> pd.DataFrame:
    """코드별 관문 후처리 — gate.json 의 `per_code` {코드: 거리 상한}. 코드 c 의 양성은 `p_c ≥ 임계 & 평균 거리 ≤ 관문_c`.
    관문_c = max(공통 관문, valid 의 그 코드 양성 행 평균 거리 p99) — 참조 정상 구름에서 멀어도 그 코드 참조 가까이면 Unknown 으로 버리지
    않는다(어제 ds_011 SLOT_FLOOD 홍수 배 2척 99% Unknown 의 처방). 행의 is_unknown = 공통 관문 밖이고 어느 코드 양성도 아님."""
    pc = (eng.gate or {}).get("per_code")
    if not pc:
        return out
    score = out["gate_score"].to_numpy()
    base_unk = score > float(eng.gate["threshold"])
    any_pos = np.zeros(len(out), bool)
    for c in eng.label_cols:
        t = eng.thresholds.get(c, {}).get("threshold", 0.5)
        g = float(pc.get(c, eng.gate["threshold"]))
        pred = (out[f"p_{c}"].to_numpy() >= t) & ~(score > g)
        out[c] = pred.astype("int8")
        any_pos |= pred
    out["is_unknown"] = base_unk & ~any_pos
    out["verdict"] = np.where(out["is_unknown"], "UNKNOWN", np.where(any_pos, "VIOLATION", "NORMAL"))
    return out


def code_gates(sv: np.ndarray, yv: np.ndarray, codes: list[str], gate: float, pct: float) -> dict:
    """코드별 관문 = max(공통 관문, valid 양성 행(그 코드) 평균 거리 p{pct}). 양성이 없으면 공통 관문."""
    out = {}
    for j, c in enumerate(codes):
        pos = yv[:, j] > 0
        out[c] = float(max(gate, np.percentile(sv[pos], pct))) if pos.any() else float(gate)
    return out


def _probs(pre, nn, ref_y: np.ndarray, rows: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """거리 가중 투표 확률과 평균 거리 (classify.Engine.query 와 같은 식)."""
    P, S = [], []
    for s in range(0, len(rows), CHUNK):
        X = pre.transform(rows.iloc[s:s + CHUNK])
        dist, idx = nn.kneighbors(X)
        w = 1.0 / np.maximum(dist, 1e-6)
        w /= w.sum(axis=1, keepdims=True)
        P.append(np.einsum("nk,nkc->nc", w, ref_y[idx]))
        S.append(dist.mean(axis=1))
    return np.vstack(P), np.concatenate(S)


def best_threshold(p: np.ndarray, y: np.ndarray) -> tuple[float | None, float]:
    best = (None, 0.5)
    for th in np.arange(0.05, 0.96, 0.05):
        pred = p >= th
        tp = int((pred & (y == 1)).sum())
        if tp == 0:
            continue
        f1 = 2 * tp / (pred.sum() + (y == 1).sum())
        if best[0] is None or f1 > best[0]:
            best = (float(f1), float(round(th, 2)))
    return best


def held_matrix(T: pd.DataFrame, codes: list[str]) -> np.ndarray:
    """코드별 hold 행(그 규칙군을 룰이 판정 보류) — (행 × 코드) bool. 룰베이스 코드만 True 가 있다."""
    H = np.zeros((len(T), len(codes)), dtype=bool)
    for j, c in enumerate(codes):
        hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
        if hc and hc in T.columns:
            H[:, j] = T[hc].astype(bool).to_numpy()
    return H


def select_reference(Y: np.ndarray, tr: np.ndarray, codes: list[str], held: np.ndarray | None = None
                     ) -> tuple[np.ndarray, dict, int, int]:
    """참조 = train 의 코드별 양성(상한 POS_CAP) ∪ 정상 표본(상한 NORMAL_CAP).

    반환 (참조 행 번호, 코드별 train 양성 수, 양성 행 수, 정상 행 수). 거리 공식 비교
    (`compare_knn_metrics.py`)도 이 함수를 그대로 써서 공식마다 같은 참조 행을 본다.
    held(선택, 2026-10-08): 코드별 hold 행 — 그 코드의 양성으로는 넣지 않는다(CLAUDE.md hold 규칙).
    공통 공간이라 행 자체는 정상 표본으로 남을 수 있다(그 코드 라벨은 0 = '증명 안 됨')."""
    rng = np.random.default_rng(SEED)
    ref = set()
    n_pos = {}
    for j, c in enumerate(codes):
        ok = tr if held is None else (tr & ~held[:, j])
        pos = np.flatnonzero(ok & (Y[:, j] > 0))
        n_pos[c] = int(len(pos))
        if len(pos) > POS_CAP:
            pos = rng.choice(pos, POS_CAP, replace=False)
        ref.update(pos.tolist())
    normal = np.flatnonzero(tr & (Y.sum(axis=1) == 0))
    if len(normal) > NORMAL_CAP:
        normal = rng.choice(normal, NORMAL_CAP, replace=False)
    ref_i = np.array(sorted(ref | set(normal.tolist())))
    return ref_i, n_pos, len(ref), len(normal)


def pick_thresholds(pv: np.ndarray, yv: np.ndarray, codes: list[str], n_pos: dict,
                    min_pos: int, held_v: np.ndarray | None = None) -> dict:
    """코드별 투표 임계 — valid F1 최대. train 양성 < min_pos 이면 학습 불가(임계 1.01).
    held_v(선택): valid 의 코드별 hold 행 — 그 코드의 임계 선택에서 뺀다."""
    thresholds = {}
    for j, c in enumerate(codes):
        if held_v is not None and held_v[:, j].any():
            keep = ~held_v[:, j]
            pj, yj = pv[keep, j], yv[keep, j]
        else:
            pj, yj = pv[:, j], yv[:, j]
        vpos = int(yj.sum())
        if c in MF.RULE_ONLY:
            # 룰 전담(사용자 결정 2026-10-30) — 클래스로 쓰지 않는다(참조 양성에서도 뺐다, train() 참고). 임계 1.01 = 판정 0
            thresholds[c] = {"threshold": 1.01, "valid_f1": None, "valid_pos": vpos,
                             "train_pos": n_pos[c], "trained": False, "rule_only": True,
                             "reason": MF.RULE_ONLY[c]}
        elif n_pos[c] < min_pos:
            # XGBoost 와 같은 기준으로 "학습 불가" — 임계 1.01 이라 이 코드는 절대 판정하지 않는다
            thresholds[c] = {"threshold": 1.01, "valid_f1": None, "valid_pos": vpos,
                             "train_pos": n_pos[c], "trained": False,
                             "reason": f"train 양성 {n_pos[c]}행 < {min_pos}"}
        elif vpos == 0:
            thresholds[c] = {"threshold": 0.5, "valid_f1": None, "valid_pos": 0,
                             "train_pos": n_pos[c], "trained": True,
                             "note": "valid 양성 없음 — 임계 0.5 고정"}
        else:
            f1, th = best_threshold(pj, yj)
            thresholds[c] = {"threshold": th, "valid_f1": f1, "valid_pos": vpos,
                             "train_pos": n_pos[c], "trained": True}
        if held_v is not None and held_v[:, j].any():
            thresholds[c]["valid_hold_excluded"] = int(held_v[:, j].sum())
    return thresholds


def pick_gate(sv: np.ndarray, yv: np.ndarray) -> tuple[float, int]:
    """Unknown 게이트 = valid 정상 행 평균 거리 p99. 반환 (게이트, 정상 행 수)."""
    normal_v = yv.sum(axis=1) == 0
    gate = float(np.percentile(sv[normal_v], GATE_PCT)) if normal_v.any() else float("inf")
    return gate, int(normal_v.sum())


def make_nn(metric: str, k: int):
    """거리 공식별 NearestNeighbors — compare_knn_metrics.make_nn 과 같은 설정(코사인은 brute)."""
    from sklearn.neighbors import NearestNeighbors
    if metric == "euclidean":
        return NearestNeighbors(n_neighbors=k, n_jobs=-1)
    if metric == "cosine":
        return NearestNeighbors(n_neighbors=k, metric="cosine", algorithm="brute", n_jobs=-1)
    return NearestNeighbors(n_neighbors=k, metric=metric, n_jobs=-1)


def train(T: pd.DataFrame, target: str, home: Path, cfg: dict, table_name: str,
          min_pos: int = 30, k: int = K, metric: str = "euclidean", gate_pct: float = GATE_PCT,
          refit_all: bool = False, code_gate: bool = False) -> None:
    codes = [c for c in cfg["codes"] if f"y_{target}__{c}" in T.columns]
    if len(codes) < len(cfg["codes"]):
        print(f"  ⚠ 표에 정답 열이 없는 코드 {[c for c in cfg['codes'] if c not in codes]} — 뺀다")
    feats = MF.knn_features(cfg)            # selection.knn 이 채택됐으면 그것, 아니면 KNN_COMMON
    ycols = [f"y_{target}__{c}" for c in codes]
    tr, va = (T.split == "train").to_numpy(), (T.split == "valid").to_numpy()
    if not va.any():
        raise SystemExit("valid 행이 없다 — build_ml_table.py --role train 표인지 확인")
    Y = T[ycols].to_numpy(np.float32, copy=True)
    # 룰 전담 코드(MF.RULE_ONLY)는 클래스로 쓰지 않는다 — 그 라벨을 0 으로 두어 참조 양성·관문·투표에서 빠진다
    # (그 코드만 가진 행은 정상 표본 후보가 된다 — compare_knn_metrics 의 '학습 불가 = NORMAL' 규약과 같다)
    for j, c in enumerate(codes):
        if c in MF.RULE_ONLY:
            Y[:, j] = 0
    # hold 정책(코디네이터 잠정 2026-10-08): 버전 R 만 hold 제외, 버전 G 는 포함(CHANGES §6)
    H = held_matrix(T, codes) if target == "rule" else np.zeros((len(T), len(codes)), dtype=bool)

    ref_i, n_pos, n_ref_pos, n_normal = select_reference(Y, tr, codes, held=H)

    pre = Preprocessor(feats).fit(T[tr])
    Xref = pre.transform(T.iloc[ref_i])
    nn = make_nn(metric, k).fit(Xref)
    ref_y = Y[ref_i]
    print(f"[참조] {len(ref_i):,}행 (양성 행 {n_ref_pos:,} · 정상 {n_normal:,}) · "
          f"feature {len(feats)} → 전처리 {len(pre.out_cols_)}차원")

    # 임계·게이트 — valid (MMSI 가 train 과 다르다)
    V = T[va]
    pv, sv = _probs(pre, nn, ref_y, V)
    yv = Y[va]
    thresholds = pick_thresholds(pv, yv, codes, n_pos, min_pos, held_v=H[va])
    print(f"\n  {'코드':28s} {'train 양성':>10s} {'valid 양성':>10s} {'valid F1':>9s} {'임계':>5s}")
    for c in codes:
        r = thresholds[c]
        f1s = f"{r['valid_f1']:.3f}" if r.get("valid_f1") is not None else "—"
        print(f"  {c:28s} {n_pos[c]:>10,} {r['valid_pos']:>10,} {f1s:>9s} {r['threshold']:>5.2f}"
              + ("  학습 불가" if not r["trained"] else ""))
    normal_v = yv.sum(axis=1) == 0
    gate = float(np.percentile(sv[normal_v], gate_pct)) if normal_v.any() else float("inf")
    n_cal = int(normal_v.sum())
    unk_valid = float((sv > gate).mean())
    per_code = code_gates(sv, yv, codes, gate, gate_pct) if code_gate else None
    if per_code:
        print("  [코드별 관문] " + " · ".join(f"{c} {g:.3f}" for c, g in per_code.items() if g > gate + 1e-9) or "  [코드별 관문] 공통 관문과 같음")
    refit = None
    if refit_all:
        # 코디네이터 2026-10-09: 최종 참조는 824 가족 전부 — 임계·게이트는 위 train/valid 로 정한 값을 그대로 두고 참조만 train+valid 로 다시 만든다
        # (valid 행이 참조에 들어가면 자기 이웃이라 valid 로 다시 재면 안 된다). 참조가 촘촘해져 거리가 조금 줄므로 게이트는 보수 쪽(Unknown 약간 감소).
        allm = tr | va
        ref_i, n_pos, n_ref_pos, n_normal = select_reference(Y, allm, codes, held=H)
        pre = Preprocessor(feats).fit(T[allm])
        Xref = pre.transform(T.iloc[ref_i])
        nn = make_nn(metric, k).fit(Xref)
        ref_y = Y[ref_i]
        refit = {"rows": int(allm.sum()), "n_reference": int(len(ref_i)), "ref_pos_rows": int(n_ref_pos), "ref_normal_rows": int(n_normal),
                 "train_pos": n_pos}
        print(f"[전 가족 재학습] 참조 {len(ref_i):,}행 (양성 행 {n_ref_pos:,} · 정상 {n_normal:,}) — 임계·게이트는 1차(train/valid) 값 유지")
    print(f"\n[게이트] valid 정상 {n_cal:,}행 거리 p{gate_pct:g} = {gate:.3f} · valid Unknown {unk_valid:.1%} · k={k} · 공식 {metric}")

    (home / "artifacts").mkdir(parents=True, exist_ok=True)
    (home / "shared").mkdir(parents=True, exist_ok=True)
    joblib.dump({"preprocessor": pre, "nn": nn, "ref_labels": ref_y,
                 "ref_meta": T.iloc[ref_i][META_COLS].reset_index(drop=True),
                 "label_cols": list(codes), "n_reference": int(len(ref_i)),
                 "extra_ref_rows": {}}, home / "artifacts" / "reference.joblib")
    (home / "artifacts" / "thresholds.json").write_text(
        json.dumps(thresholds, ensure_ascii=False, indent=2), encoding="utf-8")
    (home / "artifacts" / "gate.json").write_text(json.dumps(
        {"threshold": gate, "percentile": gate_pct, "n_calibration": n_cal, "valid_unknown_rate": unk_valid,
         "k": k, "metric": metric, **({"per_code": per_code} if per_code else {})},
        indent=2), encoding="utf-8")
    (home / "artifacts" / "model_version.json").write_text(json.dumps(
        {"version": 1, "kind": "datagen", "target": target}, indent=2), encoding="utf-8")
    (home / "shared" / "train_meta.json").write_text(json.dumps({
        "feature_cols": feats, "target": target, "version": VERSION_OF[target],
        "table": table_name, "codes": list(codes), "k": k, "metric": metric, "gate_pct": gate_pct, "code_gate": bool(per_code), "pos_cap": POS_CAP,
        "normal_cap": NORMAL_CAP, "min_pos": min_pos, "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "feature_selection": (cfg.get("selection") or {}).get("meta"),
        "hold_policy": "exclude" if target == "rule" else "include",
        "hold_excluded_pos": {c: int((tr & H[:, j] & (Y[:, j] > 0)).sum()) for j, c in enumerate(codes) if H[:, j].any()},
        "refit_all": refit,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장 {home}")


def build_map(home: Path, E: pd.DataFrame, eval_name: str) -> dict:
    """평가표 판정으로 지도 데이터를 만든다 — 실해역 지도와 같은 `_build_map` 형식."""
    from aisint.engines.knn.cluster import _auto_dbscan, _build_map

    eng = load_engine(home)
    out = judge(eng, E)
    rng = np.random.default_rng(SEED)
    unk = np.flatnonzero(out["is_unknown"].to_numpy())
    known = np.flatnonzero(~out["is_unknown"].to_numpy())
    print(f"[지도] 평가 {len(E):,}행 판정 — Unknown {len(unk):,}행 ({len(unk) / max(len(E), 1):.1%})")

    # Unknown 창고 → DBSCAN (실해역 run_cluster 와 같은 자동 eps)
    uu = rng.choice(unk, min(3_000, len(unk)), replace=False) if len(unk) else unk
    eps, noise = None, None
    if len(uu) >= 20:
        Xu = eng.pre.transform(E.iloc[uu])
        lab, eps = _auto_dbscan(Xu)
        noise = round(float((lab == -1).mean()), 3)
    else:
        Xu = np.zeros((0, len(eng.pre.out_cols_)), np.float32)
        lab = np.zeros(0, int)
    store = pd.DataFrame({"cluster": lab})

    # kNN 판정 표본 — 점 색 = 판정 코드(label_cols 순서가 우선), 없으면 NORMAL
    js = rng.choice(known, min(6_000, len(known)), replace=False) if len(known) else known
    jo = out.iloc[js]
    label = pd.Series("NORMAL", index=jo.index)
    for c in reversed(eng.label_cols):
        label[jo[c].to_numpy() == 1] = c
    judged_X = eng.pre.transform(E.iloc[js]) if len(js) else None

    Xref = np.asarray(eng.nn._fit_X)
    ref_lab = eng.ref_labels
    centroids = {c: Xref[ref_lab[:, j] == 1].mean(axis=0)
                 for j, c in enumerate(eng.label_cols) if (ref_lab[:, j] == 1).any()}
    nm = ref_lab.sum(axis=1) == 0
    normal_cen = Xref[nm].mean(axis=0) if nm.any() else None
    m = _build_map(Xref, ref_lab, eng.label_cols, Xu, store, centroids, normal_cen,
                   judged_X, label.to_numpy(), feature_names=list(eng.pre.out_cols_))
    counts = {c: int(out[c].sum()) for c in eng.label_cols}
    doc = {"eps": eps, "noise_rate": noise, "pool_cap": None, "map": m, "dossiers": [],
           "datagen": {"eval_table": eval_name, "n_eval": int(len(E)),
                       "n_unknown": int(len(unk)), "pred_counts": counts,
                       "created": datetime.datetime.now().isoformat(timespec="seconds")}}
    (home / "data" / "dossiers").mkdir(parents=True, exist_ok=True)
    (home / "data" / "dossiers" / "dossiers.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[지도] {home / 'data' / 'dossiers' / 'dossiers.json'} — 판정 표본 {len(js):,}점 · "
          f"Unknown 표본 {len(uu):,}점")
    return doc


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", choices=("truth", "rule"), required=True,
                    help="truth = 버전 G(생성기 정답) · rule = 버전 R(위협 엔진 판정)")
    ap.add_argument("--table", type=Path, default=OUT / "ml_table_ds007.parquet",
                    help="학습표 (build_ml_table.py --role train)")
    ap.add_argument("--eval-table", type=Path,
                    help="평가표 (예: ml_table_ds008.parquet). 주면 지도(dossiers.json)까지 만든다")
    ap.add_argument("--home", help="홈 이름 (기본 datagen_G|R)")
    ap.add_argument("--map-only", action="store_true", help="학습은 건너뛰고 지도만 다시 만든다")
    ap.add_argument("--min-pos", type=int, default=30,
                    help="train 양성이 이보다 적은 코드는 학습 불가(판정 안 함) — XGBoost 와 같은 기준")
    # 2026-10-08 A2 §1-4 — 조정 가능 항목. 기본은 실해역 kNN 과 같은 k=7·유클리드·p99.
    ap.add_argument("--k", type=int, default=K)
    ap.add_argument("--metric", default="euclidean", help="euclidean(기본)·cosine·manhattan·chebyshev")
    ap.add_argument("--gate-pct", type=float, default=GATE_PCT, help="Unknown 게이트 백분위(기본 99)")
    ap.add_argument("--refit-all", action="store_true",
                    help="임계·게이트를 train/valid 로 정한 뒤 참조를 train+valid(전 가족)로 다시 만든다 (코디네이터 2026-10-09)")
    ap.add_argument("--code-gate", action="store_true",
                    help="코드별 Unknown 관문(valid 그 코드 양성 행 거리 p99, 공통 관문보다 작지 않게) — 2026-10-09 A2 (b)-5, OOF 로 채택 결정")
    a = ap.parse_args()

    ver = VERSION_OF[a.target]
    home = home_dir(a.home or f"datagen_{ver}")
    cfg = MF.load_config()
    if not a.map_only:
        T = pd.read_parquet(a.table)
        print(f"버전 {ver} · 표 {a.table.name} {T.shape} → 홈 {home}")
        train(T, a.target, home, cfg, a.table.name, a.min_pos, k=a.k, metric=a.metric, gate_pct=a.gate_pct, refit_all=a.refit_all,
              code_gate=a.code_gate)
    if a.eval_table:
        E = pd.read_parquet(a.eval_table)
        build_map(home, E, a.eval_table.name)
    elif a.map_only:
        raise SystemExit("--map-only 에는 --eval-table 이 필요하다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
