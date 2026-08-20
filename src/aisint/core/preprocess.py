"""거리 계산용 전처리 — kNN·DBSCAN 이 쓰는 공간을 만든다 (DESIGN.md §2).

XGBoost 와 달리 거리 기반 모델은 스케일·결측·순환값에 민감하다:
  · 순환값(course·heading·hour): 359°와 0°가 멀어지는 왜곡 → sin/cos 분해
  · status: 범주 코드를 수치 거리로 재는 왜곡 → 원-핫
  · 결측: 중앙값 대치 + 결측률 1% 초과 컬럼은 '결측 여부' 지표 추가
  · 표준화: train 에만 fit (누수 방지)
(Codex 2026-08-18 리뷰의 3.1 대안 반영)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

CYCLIC = {"course": 360.0, "heading": 360.0, "hour": 24.0}
CATEGORICAL = ["status"]
INDICATOR_MIN_MISS = 0.01


class Preprocessor:
    """fit(train_df) → transform(df) = float32 행렬. joblib 로 저장 가능."""

    def __init__(self, feature_cols: list[str]):
        self.feature_cols = feature_cols

    def _expand(self, df: pd.DataFrame) -> pd.DataFrame:
        Z = {}
        for c in self.feature_cols:
            if c in CYCLIC:
                rad = 2 * np.pi * df[c].astype(float) / CYCLIC[c]
                Z[f"{c}_sin"], Z[f"{c}_cos"] = np.sin(rad), np.cos(rad)
            elif c in CATEGORICAL:
                for v in self.categories_[c]:
                    Z[f"{c}_{v}"] = (df[c] == v).astype(np.float32)
            else:
                Z[c] = df[c].astype(float)
        Z = pd.DataFrame(Z, index=df.index)
        for c in self.indicator_cols_:
            Z[f"{c}_isna"] = df[c].isna().astype(np.float32)
        return Z

    def fit(self, train_df: pd.DataFrame) -> "Preprocessor":
        self.categories_ = {c: sorted(train_df[c].dropna().unique().tolist())
                            for c in CATEGORICAL if c in self.feature_cols}
        miss = train_df[self.feature_cols].isna().mean()
        self.indicator_cols_ = miss[miss > INDICATOR_MIN_MISS].index.tolist()
        Z = self._expand(train_df)
        self.median_ = Z.median(numeric_only=True)
        self.scaler_ = StandardScaler().fit(
            Z.fillna(self.median_).astype(np.float32))
        self.out_cols_ = list(Z.columns)
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        Z = self._expand(df)[self.out_cols_]
        return self.scaler_.transform(
            Z.fillna(self.median_).astype(np.float32)).astype(np.float32)
