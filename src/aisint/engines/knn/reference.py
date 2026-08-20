"""참조 지도 구축 — 이웃 탐색 1회가 분류·게이트·근거를 모두 공급하는 심장.

참조 집합 = train 버킷의 라벨 행 전부 + 정상 행 표본(상한 config).
MMSI 분리 원칙(Codex 반영): 참조=train / 게이트 보정·임계 튜닝=valid /
평가·신규 탐색=test 또는 라벨 없는 행 — 버킷이 다르면 MMSI 도 다르다.
"""
from __future__ import annotations

import json

import joblib
import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

from ...core import config
from ...core.codes import EVENT9
from ...core.preprocess import Preprocessor
from ...core.splits import split_by_mmsi

META_COLS = ["mmsi", "site_id", "vsi_time", "frame", "channel", "vsi_slot"]


def load_table() -> tuple[pd.DataFrame, pd.Series]:
    table = pd.read_parquet(config.DATA / "table.parquet")
    bucket = split_by_mmsi(table, EVENT9, seed=config.SEED)
    return table, bucket


def build(table: pd.DataFrame, bucket: pd.Series,
          extra_labels: dict[str, pd.Series] | None = None) -> dict:
    """참조 지도 + 전처리기 구축·저장. extra_labels: 승격된 신규 카테고리
    {코드명: 행 마스크} — 재학습(M5) 때 이 인자로 카테고리가 늘어난다."""
    feats = json.load(open(config.ML_OUTPUT / "train_meta.json"))["feature_cols"]
    label_cols = list(EVENT9)
    table = table.copy()
    rng = np.random.default_rng(config.SEED)

    # 신규 카테고리(승격분): 행이 비(非)train 버킷에서 오므로 train 제한을 두면
    # 참조에 못 들어간다 → 절반은 참조로(배우고), 절반은 남겨(검증용) 분리.
    # 리뷰 결함 수정(2026-08-18): 분할은 행이 아니라 **MMSI 단위** — 같은 배가
    # 참조와 검증 양쪽에 들어가면 검증 부여율이 선박 암기로 부풀려진다.
    extra_ref_rows: dict[str, list] = {}
    if extra_labels:
        for code, mask in extra_labels.items():
            table[code] = mask.astype("int8")
            label_cols.append(code)
            sub = table.loc[mask.astype(bool)]
            mmsis = sub["mmsi"].unique()
            if len(mmsis) >= 2:
                half_m = rng.choice(mmsis, size=max(1, len(mmsis) // 2),
                                    replace=False)
                half = sub.index[sub["mmsi"].isin(half_m)].to_numpy()
            else:
                # 단일 MMSI(예: 무효 식별자 0)는 선박 분리가 불가 — 행 분할로
                # 폴백하되 검증치가 암기로 부풀 수 있음을 산출물에 남긴다.
                print(f"[reference] ⚠ {code}: 고유 MMSI 1개 — 행 분할 폴백, "
                      f"검증 부여율은 낙관치로 해석할 것")
                half = rng.choice(sub.index.to_numpy(),
                                  size=max(1, len(sub) // 2), replace=False)
            extra_ref_rows[code] = sorted(int(i) for i in half)

    n_label = table[label_cols].sum(axis=1)
    any_hold = table[[c for c in table.columns if c.startswith("hold_")]].any(axis=1)
    is_tr = bucket == "train"

    labeled_i = table.index[is_tr & (table[list(EVENT9)].sum(axis=1) > 0)]
    for code, rows in extra_ref_rows.items():
        labeled_i = labeled_i.union(pd.Index(rows))
    normal_pool = table.index[is_tr & (n_label == 0) & ~any_hold]
    normal_i = pd.Index(rng.choice(normal_pool.to_numpy(),
                                   min(config.REFERENCE_NORMAL_CAP, len(normal_pool)),
                                   replace=False))
    ref_i = labeled_i.union(normal_i)

    pre = Preprocessor(feats).fit(table[is_tr])
    Xref = pre.transform(table.loc[ref_i])
    nn = NearestNeighbors(n_neighbors=config.K_NEIGHBORS, n_jobs=-1).fit(Xref)

    art = {
        "preprocessor": pre,
        "nn": nn,
        "ref_labels": table.loc[ref_i, label_cols].to_numpy(np.float32),
        "ref_meta": table.loc[ref_i, META_COLS].reset_index(drop=True),
        "label_cols": label_cols,
        "n_reference": int(len(ref_i)),
        "extra_ref_rows": extra_ref_rows,   # 신규 카테고리별 참조 편입 행 (검증 제외용)
    }
    config.ARTIFACTS.mkdir(exist_ok=True)
    joblib.dump(art, config.ARTIFACTS / "reference.joblib")
    bucket.rename("bucket").to_frame().to_parquet(config.ARTIFACTS / "buckets.parquet")
    print(f"[reference] 참조 {len(ref_i):,}행 (라벨 {len(labeled_i):,} + "
          f"정상 {len(normal_i):,}) · 특징 {len(pre.out_cols_)}차원 · "
          f"카테고리 {len(label_cols)}종")
    return art


def calibrate_gate(table: pd.DataFrame, bucket: pd.Series) -> float:
    """Unknown 게이트 임계 = 정상 valid 행 거리의 p(GATE_PERCENTILE).

    참조 지도가 바뀌면 거리 분포가 이동하므로 **build() 후 반드시 재호출**
    (리뷰 결함 수정 2026-08-18: retrain 이 옛 임계를 쓰던 문제).
    """
    from .classify import Engine

    rng = np.random.default_rng(config.SEED)
    n_label = table[EVENT9].sum(axis=1)
    any_hold = table[[c for c in table.columns if c.startswith("hold_")]].any(axis=1)
    pool = table.index[(bucket == "valid") & (n_label == 0) & ~any_hold]
    cal_i = pool if len(pool) <= 20_000 else \
        pd.Index(rng.choice(pool.to_numpy(), 20_000, replace=False))
    eng = Engine()
    _, score, _, _ = eng.query(table.loc[cal_i])
    thr = float(np.percentile(score, config.GATE_PERCENTILE))
    json.dump({"threshold": thr, "percentile": config.GATE_PERCENTILE,
               "n_calibration": int(len(cal_i))},
              open(config.ARTIFACTS / "gate.json", "w"), indent=2)
    print(f"[gate] 임계 재보정 = {thr:.3f} (valid 정상 p{config.GATE_PERCENTILE:g})")
    return thr
