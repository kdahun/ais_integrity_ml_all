# ⚠ ais_integrity_ml/experiments/ab_direction/common.py 의 B팔(판정 지연) 이식본.
"""전방(다음 메시지) feature — 시선 방향 문제의 해법 B (2026-08-13 A/B 실험 승자).

규칙엔진은 "다음 메시지까지의 간격"을 보고 현재 행에 라벨을 붙이는데,
기존 feature 는 전부 과거만 봤다 → 5개 코드가 구조적으로 실패했다.
B(판정 지연): 행 i 의 판정을 i+1 도착 후 확정하는 것으로 정의를 바꾸면
전방 조회가 합법이 된다. XGBoost 실험 실측: TIMEOUT 0.095→0.99,
INTERVAL_BAD 0.518→1.0 (변경기록 0021·0028).

추가 컬럼:
  공통    ni_rule, tol_rule                (규칙 정합 기대주기·허용오차)
  RI 3종  dt_next, dt_next_ratio, k_next, grid_dev_next, grid_dev_next_norm
  NOT_DEC fwd_exists, fwd_to, fwd_to_err   (다음 프레임·같은 슬롯의 timeout)
  REINIT  fwd_promise_* 4종                (예고 슬롯 matcher)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

KEY = ["mmsi", "site_id", "segment_id"]
SLOTS_PER_FRAME = 2250
ANCHORED_MOORED = (1, 5)

A_EXTRA = {
    "RI_TOO_FAST": ["ni_rule_prev", "tol_rule_prev", "dt_ratio_lag",
                    "k_lag", "grid_dev_lag", "grid_dev_lag_norm"],
    "RI_INTERVAL_BAD": ["ni_rule_prev", "tol_rule_prev", "dt_ratio_lag",
                        "k_lag", "grid_dev_lag", "grid_dev_lag_norm"],
    "RI_UNDER_REPORT": ["ni_rule_prev", "tol_rule_prev", "dt_ratio_lag",
                        "k_lag", "grid_dev_lag", "grid_dev_lag_norm"],
    "TIMEOUT_NOT_DECREMENTED": [],   # 증거 행의 기존 후방 체인 feature 가 신호
    "TIMEOUT_REINIT_OUT_OF_RANGE": [],
}

B_EXTRA = {
    "RI_TOO_FAST": ["ni_rule", "tol_rule", "dt_next", "dt_next_ratio",
                    "k_next", "grid_dev_next", "grid_dev_next_norm"],
    "RI_INTERVAL_BAD": ["ni_rule", "tol_rule", "dt_next", "dt_next_ratio",
                        "k_next", "grid_dev_next", "grid_dev_next_norm"],
    "RI_UNDER_REPORT": ["ni_rule", "tol_rule", "dt_next", "dt_next_ratio",
                        "k_next", "grid_dev_next", "grid_dev_next_norm"],
    "TIMEOUT_NOT_DECREMENTED": ["fwd_exists", "fwd_to", "fwd_to_err"],
    "TIMEOUT_REINIT_OUT_OF_RANGE": ["fwd_promise_exists", "fwd_promise_to",
                                    "fwd_promise_in_range", "fwd_promise_err"],
}
AFFECTED = list(B_EXTRA)
FORWARD_COLS = sorted({c for v in B_EXTRA.values() for c in v}
                      | {c for v in A_EXTRA.values() for c in v})


def _signed_slot_diff(d):
    half = SLOTS_PER_FRAME // 2
    return ((d + half) % SLOTS_PER_FRAME) - half


def _ni_rule(status, sog_valid, speed, turning) -> pd.Series:
    """규칙엔진 expected_interval_sec 의 벡터화 재현 (logic.py:111-121 정합)."""
    anchored = status.isin(ANCHORED_MOORED)
    spd_na = ~sog_valid.astype(bool)
    spd = speed.where(~spd_na)
    turn = turning.fillna(False).astype(bool)
    slow = spd_na | (spd <= 14)
    conds = [anchored & (spd_na | (spd <= 3)), anchored,
             slow & turn, slow, (spd <= 23) & turn, spd <= 23]
    choices = [180.0, 10.0, 3.3333, 10.0, 2.0, 6.0]
    return pd.Series(np.select(conds, choices, default=2.0), index=status.index)


def add_forward_features(t: pd.DataFrame) -> pd.DataFrame:
    """전체 테이블에 전방 feature 를 붙여 반환 (KEY·시간 정렬 기준 계산)."""
    t = t.sort_values(KEY + ["vsi_time"]).copy()
    g = t.groupby(KEY, sort=False)

    ni = _ni_rule(t["status"], t["sog_valid"], t["speed"], t["changing_course"])
    t["ni_rule"] = ni
    t["tol_rule"] = np.where(ni <= 60.0, 0.2 * ni, 3.0)

    t["dt_next"] = g["dt_prev"].shift(-1)
    t["dt_next_ratio"] = t["dt_next"] / ni
    k_next = (t["dt_next"] / ni).round().clip(lower=1)
    t["k_next"] = k_next
    t["grid_dev_next"] = (t["dt_next"] - k_next * ni).abs()
    t["grid_dev_next_norm"] = t["grid_dev_next"] / t["tol_rule"]

    # A팔(라벨 재귀속)용 lag: 증거 행에서 "직전 행의 NI" 기준으로 간격 재해석
    t["ni_rule_prev"] = g["ni_rule"].shift()
    t["tol_rule_prev"] = g["tol_rule"].shift()
    t["dt_ratio_lag"] = t["dt_prev"] / t["ni_rule_prev"]
    k_lag = (t["dt_prev"] / t["ni_rule_prev"]).round().clip(lower=1)
    t["k_lag"] = k_lag
    t["grid_dev_lag"] = (t["dt_prev"] - k_lag * t["ni_rule_prev"]).abs()
    t["grid_dev_lag_norm"] = t["grid_dev_lag"] / t["tol_rule_prev"]

    # NOT_DEC: 다음 프레임·같은 슬롯의 timeout (A/B 동시수신 중복 키는 first)
    kf = ["site_id", "mmsi", "channel", "vsi_slot"]
    right = t[kf + ["frame", "slot_timeout"]].copy()
    right["row_j"] = right.index
    right = right.drop_duplicates(subset=kf + ["frame"], keep="first")
    left = t[kf + ["frame"]].copy()
    left["frame"] = left["frame"] + pd.Timedelta(seconds=60)
    m = left.merge(right.rename(columns={"slot_timeout": "to_next"}),
                   on=kf + ["frame"], how="left")
    m.index = t.index
    t["fwd_exists"] = m["row_j"].notna().astype("float32")
    t["fwd_to"] = m["to_next"]
    t["fwd_to_err"] = (t["slot_timeout"] - 1) - m["to_next"]

    # REINIT: 예고(timeout=0, sub_message=오프셋) 슬롯 matcher
    ann = t.loc[(t["slot_timeout"] == 0) & (t["sub_message"] > 0),
                ["mmsi", "site_id", "segment_id", "channel", "frame",
                 "vsi_slot", "sub_message"]].copy()
    ann = ann.reset_index(names="p_id")
    ann["p_frame"] = ann["frame"] + pd.Timedelta(minutes=1)
    ann["p_slot"] = (ann["vsi_slot"] + ann["sub_message"]) % SLOTS_PER_FRAME
    rows = t[["mmsi", "site_id", "segment_id", "channel", "frame",
              "vsi_slot"]].reset_index(names="_i")
    own = rows.merge(
        ann[["p_id", "mmsi", "site_id", "segment_id", "channel",
             "p_frame", "p_slot"]],
        left_on=["mmsi", "site_id", "segment_id", "channel", "frame"],
        right_on=["mmsi", "site_id", "segment_id", "channel", "p_frame"])
    own["err"] = _signed_slot_diff(own["vsi_slot"] - own["p_slot"])
    best = (own.assign(abs_err=own["err"].abs()).sort_values("abs_err")
            .drop_duplicates("p_id").drop_duplicates("_i"))
    promise_map = best.set_index("p_id")["_i"]

    for c in ("fwd_promise_exists", "fwd_promise_to",
              "fwd_promise_in_range", "fwd_promise_err"):
        t[c] = np.nan
    t.loc[ann["p_id"].to_numpy(), "fwd_promise_exists"] = 0.0
    matched = promise_map.index.to_numpy()
    ev = promise_map.to_numpy()
    t.loc[matched, "fwd_promise_exists"] = 1.0
    t.loc[matched, "fwd_promise_to"] = t.loc[ev, "slot_timeout"].to_numpy()
    t.loc[matched, "fwd_promise_in_range"] = t.loc[ev, "timeout_in_range"].to_numpy()
    t.loc[matched, "fwd_promise_err"] = \
        best.set_index("p_id")["err"].astype(float).to_numpy()

    return t.sort_index()


def compute_label_maps(t: pd.DataFrame) -> dict:
    """A팔 라벨 이동 지도 — 위반 라벨을 '증거가 관측된 행'으로 옮길 목적지.

    notdec_map:  현재 행 → 다음 프레임·같은 슬롯 행 (TIMEOUT_NOT_DECREMENTED)
    promise_map: 예고 행 → 예고된 슬롯의 실제 행    (TIMEOUT_REINIT)
    RI 3종은 지도가 필요 없다 — 같은 배의 바로 다음 행이라 shift(1)로 이동.
    """
    t = t.sort_values(KEY + ["vsi_time"])
    kf = ["site_id", "mmsi", "channel", "vsi_slot"]
    right = t[kf + ["frame"]].copy()
    right["row_j"] = right.index
    right = right.drop_duplicates(subset=kf + ["frame"], keep="first")
    left = t[kf + ["frame"]].copy()
    left["frame"] = left["frame"] + pd.Timedelta(seconds=60)
    m = left.merge(right, on=kf + ["frame"], how="left")
    m.index = t.index
    notdec_map = m["row_j"]

    ann = t.loc[(t["slot_timeout"] == 0) & (t["sub_message"] > 0),
                ["mmsi", "site_id", "segment_id", "channel", "frame",
                 "vsi_slot", "sub_message"]].copy()
    ann = ann.reset_index(names="p_id")
    ann["p_frame"] = ann["frame"] + pd.Timedelta(minutes=1)
    ann["p_slot"] = (ann["vsi_slot"] + ann["sub_message"]) % SLOTS_PER_FRAME
    rows = t[["mmsi", "site_id", "segment_id", "channel", "frame",
              "vsi_slot"]].reset_index(names="_i")
    own = rows.merge(
        ann[["p_id", "mmsi", "site_id", "segment_id", "channel",
             "p_frame", "p_slot"]],
        left_on=["mmsi", "site_id", "segment_id", "channel", "frame"],
        right_on=["mmsi", "site_id", "segment_id", "channel", "p_frame"])
    own["err"] = _signed_slot_diff(own["vsi_slot"] - own["p_slot"])
    best = (own.assign(abs_err=own["err"].abs()).sort_values("abs_err")
            .drop_duplicates("p_id").drop_duplicates("_i"))
    promise_map = best.set_index("p_id")["_i"]
    return {"notdec_map": notdec_map, "promise_map": promise_map}
