"""MMSI 단위 분할 (설계서 §7.1).

같은 배가 train/test 를 넘나들면 배를 외운다 — 선박(MMSI) 전체를 한 버킷에.
2장소에 걸친 선박도 MMSI 로 묶이므로 자동으로 같은 폴드에 들어간다.
코드별 양성 선박이 세 버킷 모두에 최소 1척 들어가도록 시드를 재시도한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RATIOS = {"train": 0.60, "valid": 0.15, "test": 0.25}


def _assign(X: pd.DataFrame, seed: int) -> pd.Series:
    """선박을 섞은 뒤, 메시지 수 기준 목표 비율에 가장 목마른 버킷에 순서대로 배정."""
    counts = X.groupby("mmsi").size().sample(frac=1, random_state=seed)
    total = counts.sum()
    filled = {b: 0 for b in RATIOS}
    bucket_of = {}
    for mmsi, n in counts.items():
        b = max(RATIOS, key=lambda b: RATIOS[b] - filled[b] / total)
        bucket_of[mmsi] = b
        filled[b] += n
    return X["mmsi"].map(bucket_of)


def split_by_mmsi(X: pd.DataFrame, label_cols: list[str],
                  seed: int = 42, max_tries: int = 50) -> pd.Series:
    """행별 버킷(train/valid/test) Series. 층화 조건을 만족하는 첫 시드를 쓴다."""
    for s in range(seed, seed + max_tries):
        bucket = _assign(X, s)
        ok = all((X.loc[(bucket == b) & (X[c] == 1), "mmsi"].nunique() > 0)
                 for b in RATIOS for c in label_cols)
        if ok:
            if s != seed:
                print(f"분할 시드 {s} 채택 (양성 선박 층화 재시도 {s - seed}회)")
            return bucket
    raise RuntimeError("코드별 양성 선박을 모든 버킷에 넣는 분할을 찾지 못했다")


def leakage_check(X: pd.DataFrame, bucket: pd.Series) -> None:
    """§8.5 — 같은 MMSI 가 두 버킷에 동시에 있으면 안 된다."""
    dup = pd.crosstab(X["mmsi"], bucket).gt(0).sum(axis=1)
    assert (dup <= 1).all(), "MMSI 누수: 같은 선박이 여러 버킷에 있다"
