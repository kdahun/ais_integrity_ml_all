"""선박 집계 (설계서 §6.4) — 모델이 아니다. registry.DEFAULTS 임계를 그대로 쓴다."""
from __future__ import annotations

import pandas as pd


def vessel_verdict(n_msgs: int, viol_rate: float, n_events: int,
                   has_stat_code: bool, d: dict) -> str:
    if n_msgs < d["v_min_msgs"]:
        return "표본부족"
    if has_stat_code or (viol_rate >= d["v_viol_rate"] and n_events >= d["v_min_events"]):
        return "위반"
    if viol_rate >= d["v_obs_rate"] or n_events >= 5:
        return "관찰"
    return "정상"


def aggregate_vessels(rows: pd.DataFrame, pred: pd.DataFrame,
                      defaults: dict) -> pd.DataFrame:
    """행별 예측 → 선박 판정.

    viol_rate = 위반 붙은 (mmsi, vsi_time) 유일값 수 / 수신 건수 (§6.4 주석 —
    이벤트 건수로 나누면 한 메시지에 여러 코드가 겹칠 때 100% 를 넘는다).
    hold 구간 출력은 유보(§1.3)이므로 호출 쪽에서 이미 제외하고 넘겨야 한다.
    """
    df = rows[["mmsi", "vsi_time"]].copy()
    df["any_viol"] = pred.any(axis=1).to_numpy()
    df["n_codes"] = pred.sum(axis=1).to_numpy()

    per = df.groupby("mmsi").agg(n_msgs=("vsi_time", "size"),
                                 n_events=("n_codes", "sum"))
    viol_msgs = df[df["any_viol"]].groupby("mmsi")["vsi_time"].nunique()
    per["viol_msgs"] = viol_msgs.reindex(per.index, fill_value=0)
    per["viol_rate"] = per["viol_msgs"] / per["n_msgs"]
    per["verdict"] = [
        vessel_verdict(r.n_msgs, r.viol_rate, r.n_events, False, defaults)
        for r in per.itertuples()
    ]
    return per.reset_index()
