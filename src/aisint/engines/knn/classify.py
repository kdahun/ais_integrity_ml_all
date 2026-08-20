"""판정 엔진 — 이웃 탐색 1회의 세 출력.

  ① 거리 평균  → Unknown 게이트 (임계 초과 = 창고행)
  ② 코드별 투표 → 멀티라벨 확률 (거리 가중, 코드별 임계로 판정)
  ③ 이웃 명단  → 판정 근거 (어느 배·언제의 사례와 닮았는가)
"""
from __future__ import annotations

import json

import joblib
import numpy as np
import pandas as pd

from ...core import config


class Engine:
    def __init__(self):
        art = joblib.load(config.ARTIFACTS / "reference.joblib")
        self.pre = art["preprocessor"]
        self.nn = art["nn"]
        self.ref_labels = art["ref_labels"]          # (참조행 × 카테고리)
        self.ref_meta = art["ref_meta"]
        self.label_cols = art["label_cols"]
        p = config.ARTIFACTS / "thresholds.json"
        self.thresholds = json.load(open(p)) if p.exists() else {}
        g = config.ARTIFACTS / "gate.json"
        self.gate = json.load(open(g)) if g.exists() else None
        # 코드별 엔진(v3+): 있으면 EVENT9 투표는 코드별 공간에서 한다
        pc = config.ARTIFACTS / "percode.joblib"
        self.percode = joblib.load(pc) if pc.exists() else None

    def query(self, rows: pd.DataFrame):
        """rows(원 특징 컬럼 포함) → (probs, gate_score, nbr_idx, nbr_dist)"""
        X = self.pre.transform(rows)
        dist, idx = self.nn.kneighbors(X)
        w = 1.0 / np.maximum(dist, 1e-6)
        w /= w.sum(axis=1, keepdims=True)
        probs = np.einsum("nk,nkc->nc", w, self.ref_labels[idx])
        return probs, dist.mean(axis=1), idx, dist

    def judge(self, rows: pd.DataFrame) -> pd.DataFrame:
        """운영 판정: 게이트 → 멀티라벨. verdict 컬럼과 코드별 판정을 붙여 반환.

        기본 9코드는 코드별 엔진(feature 선택 + 전방 feature)이 있으면 그
        공간의 투표를 쓰고, 승격된 신규 카테고리는 전역 공간 투표를 쓴다.
        """
        probs, score, idx, dist = self.query(rows)
        pc_probs = None
        if self.percode is not None:
            from .percode import predict_percode
            pc_probs = predict_percode(self.percode, rows)
        out = rows[["mmsi", "site_id", "vsi_time"]].copy()
        out["gate_score"] = score
        thr_gate = self.gate["threshold"] if self.gate else np.inf
        out["is_unknown"] = score > thr_gate
        for j, c in enumerate(self.label_cols):
            t = self.thresholds.get(c, {}).get("threshold", 0.5)
            p = (pc_probs[c].to_numpy()
                 if pc_probs is not None and c in pc_probs else probs[:, j])
            out[f"p_{c}"] = p
            out[c] = ((p >= t) & ~out["is_unknown"]).astype("int8")
        out["verdict"] = np.where(
            out["is_unknown"], "UNKNOWN",
            np.where(out[self.label_cols].sum(axis=1) > 0, "VIOLATION", "NORMAL"))
        return out

    def evidence(self, nbr_idx_row: np.ndarray, nbr_dist_row: np.ndarray) -> pd.DataFrame:
        """한 행의 이웃 7개 근거 — 웹앱 상세 화면용."""
        ev = self.ref_meta.iloc[nbr_idx_row].copy()
        ev["distance"] = nbr_dist_row
        lab = self.ref_labels[nbr_idx_row]
        ev["categories"] = [
            ", ".join(c for c, v in zip(self.label_cols, r) if v) or "NORMAL"
            for r in lab]
        return ev
