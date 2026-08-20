"""코드별 kNN 엔진 — XGBoost 트랙의 두 가지 개선을 kNN 에 이식.

① 코드별 feature 선택 (ais_integrity_ml features.py FEATURE_EXCLUDE):
   환경 문맥 3종 전 코드 제외 + 암기 3종(heading·dist_km·sub_message)은
   INTERVAL_BAD·UNDER_REPORT 에서 제외 (변경기록 0019·0020)
② B팔 전방 feature (판정 지연 — forward.py): 영향권 5개 코드에 추가

또한 kNN 특유의 불균형 대응: 코드별 참조를 양성 전부 + 음성 3배 표본으로
균형화 (XGBoost 의 scale_pos_weight 에 해당). 왜곡된 사전확률은 코드별
임계 튜닝이 보정한다. 전역 엔진(classify.Engine)은 게이트·근거 담당으로
유지 — 분류 투표만 코드별 공간에서 한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

from ...core import config
from ...core.codes import EVENT9
from ...core.forward import B_EXTRA
from ...core.preprocess import Preprocessor

CONTEXT_FEATURES = ("concurrent_loss_rate", "vessel_loss_rate_hist",
                    "site_sector_loss_rate")
_MEMO = ("heading", "dist_km", "sub_message")
FEATURE_EXCLUDE = {c: CONTEXT_FEATURES for c in EVENT9}
FEATURE_EXCLUDE["RI_INTERVAL_BAD"] = _MEMO + CONTEXT_FEATURES
FEATURE_EXCLUDE["RI_UNDER_REPORT"] = _MEMO + CONTEXT_FEATURES

# SLOT 2종: 전체 40개 공간에서는 무관 feature 가 거리를 희석해 실패한다
# (v3 실측 F1 0.16/0.44 → 슬롯 전용 21개 공간에서 0.60/0.81 — 2026-08-18 실험).
# kNN 판 "코드별 feature 선택"의 강화판.
SLOT_FEATS = ["slot_timeout", "sub_message", "timeout_in_range", "slot_delta",
              "chain_gap_frames", "timeout_chain_err", "timeout_reinit_chain",
              "had_promise_prev_frame", "promise_err", "slot_num_delta",
              "snd_med_15m", "snd_dom_rate_15m", "slot_occupancy_n",
              "first_come_rank", "slot_promised_by_other", "owner_dist_km",
              "slot_owned_by_other", "owned_dist_km", "is_reserved",
              "dt_prev", "expected_interval"]
# RI 3종: 같은 병 — 40+개 공간에서는 선박 암기로 흘러 test 일반화 붕괴
# (v4 실측 TOO_FAST test PR-AUC 0.435 → RI 전용 17개 공간에서 0.990 —
#  2026-08-18 진단 실험). 보고주기 신호(전방+후방 편차)만 남긴다.
RI_FEATS = ["ni_rule", "tol_rule", "dt_next", "dt_next_ratio", "k_next",
            "grid_dev_next", "grid_dev_next_norm", "dt_prev", "dt_ratio",
            "k_multiple", "grid_dev", "grid_dev_norm", "expected_interval",
            "dt_p10_60s", "speed", "sog_valid", "changing_course"]
FEATURE_OVERRIDE = {"SLOT_NUM_MISMATCH": SLOT_FEATS,
                    "SLOT_NUM_OFFSET_SYNC": SLOT_FEATS,
                    "RI_TOO_FAST": RI_FEATS,
                    "RI_INTERVAL_BAD": RI_FEATS,
                    "RI_UNDER_REPORT": RI_FEATS}

# 코드별 k — 관계형·희석 신호는 넓은 이웃이 유리 (k 스윕 실측: INTRUSION +0.08)
PER_CODE_K = {"INTRUSION_OFFENSE": 31}

POS_CAP = 30_000
NEG_RATIO = 3
NEG_MIN, NEG_CAP = 20_000, 60_000


def code_features(code: str, base_feats: list[str]) -> list[str]:
    if code in FEATURE_OVERRIDE:
        fc = list(FEATURE_OVERRIDE[code])
        return fc + [f for f in B_EXTRA.get(code, []) if f not in fc]
    fc = [f for f in base_feats if f not in FEATURE_EXCLUDE.get(code, ())]
    return fc + B_EXTRA.get(code, [])


def build_percode(table: pd.DataFrame, bucket: pd.Series,
                  base_feats: list[str], code_group: dict) -> dict:
    """코드별 (전처리기, 인덱스, 참조 라벨) — run_train 이 저장한다."""
    rng = np.random.default_rng(config.SEED)
    is_tr = bucket == "train"
    engines = {}
    for code in EVENT9:
        ok = is_tr & (table[f"hold_{code_group[code]}"] == 0)
        pos = table.index[ok & (table[code] == 1)]
        neg = table.index[ok & (table[code] == 0)]
        if len(pos) > POS_CAP:
            pos = pd.Index(rng.choice(pos.to_numpy(), POS_CAP, replace=False))
        n_neg = min(max(NEG_RATIO * len(pos), NEG_MIN), NEG_CAP, len(neg))
        neg = pd.Index(rng.choice(neg.to_numpy(), n_neg, replace=False))
        ref_i = pos.union(neg)

        fc = code_features(code, base_feats)
        k = PER_CODE_K.get(code, config.K_NEIGHBORS)
        pre = Preprocessor(fc).fit(table[is_tr])
        X = pre.transform(table.loc[ref_i])
        nn = NearestNeighbors(n_neighbors=k, n_jobs=-1).fit(X)
        engines[code] = {"pre": pre, "nn": nn, "k": k,
                         "ref_y": table.loc[ref_i, code].to_numpy(np.float32),
                         "n_pos": int(len(pos)), "n_ref": int(len(ref_i)),
                         "features": fc}
        print(f"  [{code}] 참조 {len(ref_i):,} (양성 {len(pos):,}) · "
              f"feature {len(fc)}개")
    return engines


def predict_percode(engines: dict, rows: pd.DataFrame) -> pd.DataFrame:
    """코드별 투표 확률 (거리 가중). 반환: (행 × 9코드) 확률 DataFrame."""
    out = {}
    for code, e in engines.items():
        X = e["pre"].transform(rows)
        dist, idx = e["nn"].kneighbors(X, n_neighbors=e.get("k", config.K_NEIGHBORS))
        w = 1.0 / np.maximum(dist, 1e-6)
        w /= w.sum(axis=1, keepdims=True)
        out[code] = (w * e["ref_y"][idx]).sum(axis=1)
    return pd.DataFrame(out, index=rows.index)
