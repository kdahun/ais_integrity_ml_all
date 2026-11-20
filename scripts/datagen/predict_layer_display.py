"""화면 표시용 예측 — ds_033 ASM·VDE **전 행**(무리 A 포함)을 저장된 최종 G 모델로 예측한다 (C3 후속, 2026-11-18 코디네이터 결정).

    ./venv/Scripts/python.exe scripts/datagen/predict_layer_display.py --dataset ds_033

**채점이 아니다.** 원장(eval_scoring_log.jsonl)·model_compare_*.json·pred_eval.parquet·모델 파일은 읽기만 한다.
결과는 새 파일 하나씩: output/datagen/asm/pred_display_ds033.parquet · output/datagen/vde/pred_display_ds033.parquet.

왜: AIS risk_map_ds033(781,703행)은 무리 A(학습 쪽 가족)를 포함한 site 1 전 행이다. ASM·VDE 평가 표(pred_eval)는 채점 규약상
무리 B·S 만 담아 화면에서 무리 A 배의 ASM·VDE 판정이 비었다. 같은 기준으로 맞추려고 무리 A 행에 표시용 예측을 붙인다.
무리 A 의 가족은 학습에 쓰였으므로 이 행의 예측은 **학습에 본 배에 대한 예측**이다 — 성능 근거로 쓰면 안 된다(scored=False).

모델 = 각 층 `cv/chosen.json` 의 G 조합으로 `asm_ml.py final`·`vde_ml.py final` 이 저장한 것:
  XGB  models/G_xgb/<코드>.json + final_report.json 의 G.xgb.info[코드].threshold (p ≥ 임계)
  kNN  models/G_knn/knn.joblib (전처리·이웃·참조 라벨·코드 임계·Unknown 관문) — 학습 때 학습 행에서 전부 비어 0 으로 채운
       feature 는 여기서도 0 으로 채운다(학습 표에서 같은 규칙으로 다시 찾음)
feature 행: ASM = asm_ml.prep_run(ds_033) (asm_ml_ds_033.parquet 전 행) · VDE = vde/ml_ds_033.parquet 전 행.

검증(종료코드 1): 무리 B·S 행을 다시 예측한 값이 pred_eval.parquet 의 G_xgb·G_knn 과 **모든 칸 같아야** 한다 — 같은 모델·같은 식임을 보인다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import train_knn as TK  # noqa: E402

DG = ROOT / "output" / "datagen"
SCORED_GRP = ("B", "F", "S")          # 평가 표(채점 대상)에 들어가는 무리 — asm_ml/vde_ml merge 와 같다


def predict_g(layer: str, E: pd.DataFrame, feats: list[str], codes: list[str], train_table: pd.DataFrame, fix_split) -> pd.DataFrame:
    import joblib
    import xgboost as xgb
    D = DG / layer
    rep = json.loads((D / "final_report.json").read_text(encoding="utf-8"))
    out = pd.DataFrame(index=E.index)
    dm = xgb.DMatrix(E[feats])
    for c in codes:
        inf = rep["G"]["xgb"]["info"][c]
        if not inf.get("trained"):
            out[f"G_xgb__{c}"] = False
            continue
        bst = xgb.Booster(); bst.load_model(str(D / "models" / "G_xgb" / f"{c}.json"))
        out[f"G_xgb__{c}"] = bst.predict(dm) >= inf["threshold"]
    K = joblib.load(D / "models" / "G_knn" / "knn.joblib")
    assert list(K["codes"]) == list(codes) and list(K["feats"]) == list(feats), "kNN 모델의 코드·feature 순서가 다르다"
    T = fix_split(train_table)
    tr = (T.split == "train").to_numpy()
    empty = [f for f in feats if T.loc[tr, f].notna().sum() == 0]
    Ef = E[feats].copy()
    for f in empty:
        Ef[f] = Ef[f].fillna(0.0)
    pt, st = TK._probs(K["pre"], K["nn"], K["ref_y"], Ef)
    info = K["info"]; th, gate, pc = info["thresholds"], info["gate"], info["code_gates"]
    for j, c in enumerate(codes):
        cut = (st > pc[c]) if pc else (st > gate)
        out[f"G_knn__{c}"] = False if not th[c]["trained"] else ((pt[:, j] >= th[c]["threshold"]) & ~cut)
    out.attrs["empty_feats"] = empty
    return out


def run_asm(dataset: str) -> tuple[pd.DataFrame, dict]:
    import asm_ml as AM
    G = json.loads(AM.GROUPS.read_text(encoding="utf-8"))
    E = AM.prep_run(dataset, G).reset_index(drop=True)
    feats = json.loads((DG / "asm" / "final_report.json").read_text(encoding="utf-8"))["features"]
    T = pd.read_parquet(DG / "asm" / "ml_table_train.parquet", columns=sorted(set(feats) | {"split", "grp", "run", "vsi_time"}))
    P = predict_g("asm", E, feats, list(AM.CODES), T, AM.fix_split)
    keys = ["mmsi", "frame", "vsi_slot", "channel", "vsi_time"]
    out = pd.concat([E[keys + ["msg_type", "grp", "run"]], P], axis=1)
    out["scored"] = out["grp"].isin(SCORED_GRP)
    ref = pd.read_parquet(DG / "asm" / "pred_eval.parquet")
    return out, verify(out, ref, keys, list(AM.CODES), P.attrs.get("empty_feats", []))


def run_vde(dataset: str) -> tuple[pd.DataFrame, dict]:
    import vde_ml as VM
    E = pd.read_parquet(DG / "vde" / f"ml_{dataset.replace('ds_', 'ds_')}.parquet").reset_index(drop=True)
    T0 = pd.read_parquet(DG / "vde" / "ml_table_train.parquet")
    feats = VM.feature_cols(T0)
    P = predict_g("vde", E, feats, list(VM.CODES), T0, VM.fix_split)
    out = pd.concat([E[["id", "mmsi", "vsi_time", "msg_types", "grp", "run"]], P], axis=1)
    out["scored"] = out["grp"].isin(SCORED_GRP)
    ref = pd.read_parquet(DG / "vde" / "pred_eval.parquet")
    return out, verify(out, ref, ["id"], list(VM.CODES), P.attrs.get("empty_feats", []))


def verify(out: pd.DataFrame, ref: pd.DataFrame, keys: list[str], codes: list[str], empty: list[str]) -> dict:
    """채점 대상 행(무리 B·S)의 다시 예측 = pred_eval (모든 칸)."""
    s = out[out["scored"]]
    m = s.merge(ref, on=keys, how="inner", suffixes=("", "_ref"), validate="one_to_one")
    rep = {"scored_rows": int(len(s)), "pred_eval_rows": int(len(ref)), "matched": int(len(m)), "empty_feats_filled": empty, "diff": {}}
    for c in codes:
        for j in ("G_xgb", "G_knn"):
            d = int((m[f"{j}__{c}"].astype(bool) != m[f"{j}__{c}_ref"].astype(bool)).sum())
            if d:
                rep["diff"][f"{j}__{c}"] = d
    rep["ok"] = rep["matched"] == rep["scored_rows"] == rep["pred_eval_rows"] and not rep["diff"]
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", default="ds_033")
    a = ap.parse_args()
    key = a.dataset.replace("_", "")
    ok = True
    for layer, fn in (("asm", run_asm), ("vde", run_vde)):
        out, rep = fn(a.dataset)
        if not rep["ok"]:
            print(f"[{layer}] ✗ 다시 예측 ≠ pred_eval — 저장하지 않는다: {rep}")
            ok = False
            continue
        f = DG / layer / f"pred_display_{key}.parquet"
        out.to_parquet(f, index=False)
        g = out["grp"].value_counts().to_dict()
        a_rows = out[~out["scored"]]
        pos = {c.split("__")[1]: int(a_rows[c].sum()) for c in out.columns if c.startswith("G_xgb__")}
        print(f"[{layer}] {f.name}  행 {len(out):,} · 무리 {g} · 채점 대상 {int(out['scored'].sum()):,}")
        print(f"        무리 B·S 다시 예측 = pred_eval {rep['matched']:,}행 × {len([c for c in out.columns if c.startswith('G_')])}칸 전부 같음"
              f" · 0 채운 빈 feature {rep['empty_feats_filled']}")
        print(f"        무리 A 행 G XGB 양성: {pos}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
