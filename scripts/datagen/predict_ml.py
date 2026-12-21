#!/usr/bin/env python3
"""학습된 19코드 모델(XGBoost·kNN, 버전 G|R)로 표 하나를 판정한다 — 학습 없음 (2026-10-08 지시서 §1 (b)).

    ./venv/Scripts/python.exe scripts/datagen/predict_ml.py --table output/datagen/ml_table_real.parquet --version G
    ./venv/Scripts/python.exe scripts/datagen/predict_ml.py --table output/datagen/ml_table_ds008.parquet --version G --verify

무엇을 하나
  compare_models.py 의 `predict_xgb`·`predict_knn` 을 그대로 불러(복사 아님) 행마다
    XGBoost  코드별 확률(`xgb_p__CODE`)과 판정(`xgb__CODE`, 확률 ≥ 그 코드의 학습 임계)
    kNN      코드별 투표(`knn_p__CODE`)와 판정(`knn__CODE`, 투표 ≥ 임계 & Unknown 아님), `knn_unknown`
  을 낸다. 판정식은 채점(compare_models)과 같은 함수이므로 ds_008 에서 돌리면 model_compare.json 과
  코드별 tp/fp/fn/tn 이 같아야 한다 — `--verify` 가 그것을 확인한다(정답 열이 있는 표만).

산출  output/datagen/pred_<x>_<v>.parquet  (행 순서·개수 = 입력 표. `row` 열 = 입력 표의 행 번호)
      output/datagen/pred_<x>_<v>.meta.json (표·모델·학습 불가 코드·코드별 양성 수·Unknown 비율·커밋)

학습 불가 코드(train 양성 < min_pos)는 확률 NaN · 판정 0 으로 두고 meta 의 `untrained` 에 적는다.
실해역 홈(`homes/realsea`)·채점 원장은 열지 않는다(홈은 datagen_G|R 만 — train_knn.home_dir 가 막는다).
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

import compare_models as CM  # noqa: E402
import ml_features as MF  # noqa: E402
import train_knn  # noqa: E402

OUT = ROOT / "output" / "datagen"
VERSIONS = ("G", "R")


def table_key(table: Path) -> str:
    """ml_table_<x>.parquet → x (아니면 파일 이름 그대로)."""
    n = table.stem
    return n[len("ml_table_"):] if n.startswith("ml_table_") else n


def predict(E: pd.DataFrame, version: str, models: Path, home: Path) -> tuple[pd.DataFrame, dict]:
    """표 E → 예측 표(같은 index) + 메타. compare_models 의 함수를 그대로 쓴다."""
    codes = MF.load_config()["codes"]
    P = pd.DataFrame(index=E.index)
    P["row"] = np.arange(len(E), dtype="int64")
    meta: dict = {"version": version, "codes": codes, "untrained": {"xgb": [], "knn": []}}

    t0 = time.time()
    if (models / "report.json").exists():
        probs: dict = {}
        xp, xi = CM.predict_xgb(models, E, probs=probs, pv_stats=meta.setdefault("post_validation", {}))
        for c in codes:
            p = probs.get(c)
            P[f"xgb_p__{c}"] = (p.astype("float32") if p is not None else np.float32(np.nan))
            P[f"xgb__{c}"] = (xp[c].astype("int8") if xp.get(c) is not None else np.int8(0))
            if xp.get(c) is None:
                meta["untrained"]["xgb"].append({"code": c, "reason": xi.get(c, {}).get("reason", "모델 없음")})
        meta["xgb"] = {"models": _rel(models), "thresholds": {c: xi[c].get("threshold") for c in codes if c in xi},
                       "report_commit": _report_commit(models)}
    else:
        meta["xgb_missing"] = str(models)
        for c in codes:
            P[f"xgb_p__{c}"] = np.float32(np.nan)
            P[f"xgb__{c}"] = np.int8(0)
        meta["untrained"]["xgb"] = [{"code": c, "reason": "모델 폴더 없음"} for c in codes]
    meta["seconds_xgb"] = round(time.time() - t0, 1)

    t0 = time.time()
    if (home / "artifacts" / "reference.joblib").exists():
        detail: dict = {}
        kp, ki, unk = CM.predict_knn(home, E, detail=detail, pv_stats=meta.setdefault("post_validation", {}))
        out, eng = detail["judge"], detail["engine"]
        for c in codes:
            if c in out.columns:
                P[f"knn_p__{c}"] = out[f"p_{c}"].to_numpy(np.float32)
                P[f"knn__{c}"] = (kp[c].astype("int8") if kp.get(c) is not None else np.int8(0))
            else:                                   # 홈의 label_cols 에 없는 코드
                P[f"knn_p__{c}"] = np.float32(np.nan)
                P[f"knn__{c}"] = np.int8(0)
            if kp.get(c) is None:
                meta["untrained"]["knn"].append({"code": c, "reason": ki.get(c, {}).get("reason", "모델 없음")})
        P["knn_unknown"] = out["is_unknown"].to_numpy(bool)
        P["knn_gate_score"] = out["gate_score"].to_numpy(np.float32)
        meta["knn"] = {"home": home.name, "unknown_rate": float(unk), "gate": eng.gate,
                       "thresholds": {c: ki[c].get("threshold") for c in codes if c in ki},
                       "n_reference": int(eng.ref_labels.shape[0])}
    else:
        meta["knn_missing"] = str(home)
        for c in codes:
            P[f"knn_p__{c}"] = np.float32(np.nan)
            P[f"knn__{c}"] = np.int8(0)
        P["knn_unknown"] = False
        P["knn_gate_score"] = np.float32(np.nan)
        meta["untrained"]["knn"] = [{"code": c, "reason": "홈 없음"} for c in codes]
    meta["seconds_knn"] = round(time.time() - t0, 1)

    meta["post_validation_note"] = "표준 규격 기반 판정 사후 검증(post_validate.py) — before = 모델 판정, after = 규격 상한 확인 뒤"
    meta["positives"] = {"xgb": {c: int(P[f"xgb__{c}"].sum()) for c in codes},
                         "knn": {c: int(P[f"knn__{c}"].sum()) for c in codes}}
    meta["mmsi_positives"] = {"xgb": {c: int(E.loc[P[f"xgb__{c}"].to_numpy() == 1, "mmsi"].nunique()) for c in codes},
                              "knn": {c: int(E.loc[P[f"knn__{c}"].to_numpy() == 1, "mmsi"].nunique()) for c in codes}}
    meta["knn_unknown_rows"] = int(P["knn_unknown"].sum())
    return P, meta


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


def _report_commit(models: Path) -> str | None:
    try:
        return json.loads((models / "report.json").read_text(encoding="utf-8")).get("commit")
    except (OSError, ValueError):
        return None


def verify(P: pd.DataFrame, E: pd.DataFrame, version: str, compare_json: Path) -> dict:
    """재현 확인 — 정답(y_truth__)으로 채점한 tp/fp/fn/tn 이 model_compare.json 과 같은가(정식 무리 행만, 2026-10-09)."""
    codes = [c for c in MF.load_config()["codes"] if f"y_truth__{c}" in E.columns]
    if not codes:
        return {"skipped": "정답 열(y_truth__) 없음 — 실해역 표"}
    if not compare_json.exists():
        return {"skipped": f"{compare_json.name} 없음"}
    doc = json.loads(compare_json.read_text(encoding="utf-8"))
    ref = {(r["model"], r["code"]): r for r in doc["rows"] if r["version"] == version}
    res = {"compare": compare_json.name, "compare_commit": doc.get("meta", {}).get("commit"),
           "rows_checked": 0, "mismatch": [], "f1_match": 0}
    # 2026-10-09 A2: compare_models 는 정식 무리(meta.eval.groups, 예 B+F)만 채점한다 — 같은 행으로 대조해야 한다
    groups = (doc.get("meta", {}).get("eval") or {}).get("groups")
    primary = E["grp"].isin(groups).to_numpy() if (groups and "grp" in E.columns) else np.ones(len(E), dtype=bool)
    res["primary_rows"] = int(primary.sum())
    for model in ("knn", "xgb"):
        for c in codes:
            r = ref.get((model, c))
            if r is None:
                continue
            res["rows_checked"] += 1
            if not r.get("trained"):
                # 학습 불가 코드 — 판정이 전부 0 이어야 한다 (kNN 은 투표값은 남지만 임계 1.01 이라 판정 0)
                if int(P[f"{model}__{c}"].sum()) != 0:
                    res["mismatch"].append({"model": model, "code": c, "why": "기준은 학습 불가인데 판정 양성이 있음"})
                continue
            # 비교 행이 hold 제외(룰베이스 코드·버전 R)로 채점됐으면 같은 행만 — compare_models 와 같은 정책
            keep = primary.copy()
            hc = f"hold_{MF.HOLD_GROUP[c]}" if c in MF.HOLD_GROUP else None
            if r.get("hold_policy") == "exclude" and hc and hc in E.columns:
                keep &= ~E[hc].astype(bool).to_numpy()
            m = CM.metrics(P[f"{model}__{c}"].to_numpy()[keep], E[f"y_truth__{c}"].to_numpy()[keep])
            diff = {k: (m[k], r[k]) for k in ("tp", "fp", "fn", "tn") if m[k] != r[k]}
            if diff:
                res["mismatch"].append({"model": model, "code": c, "diff": diff})
            elif m["f1"] == r["f1"]:
                res["f1_match"] += 1
    res["ok"] = not res["mismatch"]
    return res


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, required=True, help="판정할 표 (ml_table_<x>.parquet)")
    ap.add_argument("--version", choices=VERSIONS, required=True, help="G(정답 학습) · R(룰 학습)")
    ap.add_argument("--models", help="XGBoost 모델 폴더 (기본 output/datagen/models_<v>)")
    ap.add_argument("--homes", help="kNN 홈 이름 (기본 datagen_<v>; datagen_G|R 만 허용)")
    ap.add_argument("--out", type=Path, help="결과 parquet (기본 output/datagen/pred_<x>_<v>.parquet)")
    ap.add_argument("--verify", action="store_true",
                    help="정답 열이 있는 표면 model_compare.json 의 같은 버전 행과 tp/fp/fn/tn 대조")
    ap.add_argument("--compare-json", type=Path, default=OUT / "model_compare.json")
    a = ap.parse_args()

    v = a.version
    models = Path(a.models) if a.models else OUT / f"models_{v}"
    home = train_knn.home_dir(a.homes or f"datagen_{v}")
    key = table_key(a.table)
    out = a.out or OUT / f"pred_{key}_{v}.parquet"

    E = pd.read_parquet(a.table)
    print(f"표 {a.table.name} {E.shape} · 버전 {v} · XGBoost {_rel(models)} · kNN 홈 {home.name}")
    P, meta = predict(E, v, models, home)
    codes = meta["codes"]
    unk = meta.get("knn", {}).get("unknown_rate")
    print(f"  XGBoost {meta['seconds_xgb']}초 · kNN {meta['seconds_knn']}초 · "
          f"kNN Unknown {f'{unk * 100:.1f}%' if unk is not None else '–'}")
    print(f"\n  {'코드':28s} {'XGB 양성':>9s} {'XGB 척':>7s} {'kNN 양성':>9s} {'kNN 척':>7s}")
    for c in codes:
        ux = any(u["code"] == c for u in meta["untrained"]["xgb"])
        uk = any(u["code"] == c for u in meta["untrained"]["knn"])
        print(f"  {c:28s} {('학습불가' if ux else f'{meta['positives']['xgb'][c]:,}'):>9s} "
              f"{meta['mmsi_positives']['xgb'][c]:>7,} "
              f"{('학습불가' if uk else f'{meta['positives']['knn'][c]:,}'):>9s} "
              f"{meta['mmsi_positives']['knn'][c]:>7,}")

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    tm = a.table.with_suffix(".meta.json")
    meta.update(table=a.table.name, table_meta=json.loads(tm.read_text(encoding="utf-8")) if tm.exists() else None,
                rows=int(len(E)), n_mmsi=int(E["mmsi"].nunique()), commit=commit,
                created=datetime.datetime.now().isoformat(timespec="seconds"))
    if a.verify:
        meta["verify"] = verify(P, E, v, a.compare_json)
        vr = meta["verify"]
        if vr.get("skipped"):
            print(f"\n재현 확인 건너뜀 — {vr['skipped']}")
        else:
            print(f"\n재현 확인 vs {vr['compare']}(커밋 {vr['compare_commit']}): 대조 {vr['rows_checked']}행 · "
                  f"불일치 {len(vr['mismatch'])} · F1 까지 같은 행 {vr['f1_match']}"
                  + (" — 완전 일치" if vr["ok"] else " — ⚠ 불일치 있음"))
            for mm in vr["mismatch"]:
                print(f"   ⚠ {mm}")
    OUT.mkdir(parents=True, exist_ok=True)
    P.to_parquet(out, index=False)
    out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str),
                                             encoding="utf-8")
    print(f"\n저장 {out}  {P.shape}")
    return 0 if not (a.verify and not meta["verify"].get("ok", True)) else 2


if __name__ == "__main__":
    sys.exit(main())
