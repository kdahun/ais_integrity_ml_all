"""이벤트형 9개 라벨 결합(설계서 §3.2)과 규칙군별 hold 마스크(§3.3).

단순 (mmsi, time) 조인은 침범 2코드를 오라벨한다 — 두 계열을 나눠 조인:
  ① 메시지 시각 기반 7개 : (site_id, mmsi, vsi_time)
  ② 프레임 기반 침범 2개 : (site_id, mmsi, frame, channel, vsi_slot)
validate="one_to_one" 으로 키가 틀리면 조용히 행이 불어나는 대신 에러가 난다.
"""
from __future__ import annotations

import pandas as pd

from .codes import EVENT7, EVENT9, EVENT_INTR, EXPECT, N_MESSAGES

KEY_TIME = ["site_id", "mmsi", "vsi_time"]
KEY_FRAME = ["site_id", "mmsi", "frame", "channel", "vsi_slot"]


def _pivot(events: pd.DataFrame, codes: list[str], key: list[str],
           rename: dict[str, str]) -> pd.DataFrame:
    return (events[events["code"].isin(codes)]
            .rename(columns=rename)
            .assign(v=1)
            .pivot_table(index=key, columns="code", values="v",
                         aggfunc="max", fill_value=0)
            .reindex(columns=codes, fill_value=0)
            .reset_index())


def attach_labels(X: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """X(행별 메시지)에 EVENT9 라벨 컬럼(int8)을 붙인다."""
    # 설계서는 one_to_one 이지만 실데이터에 같은 송신이 A/B 두 채널에서 동시
    # 수신된 중복 키가 극소수 있다(시각 키 1쌍, 프레임 키 16행). 라벨 쪽만
    # 유일하면 행이 불어나지 않으므로 many_to_one 으로 두고, 행 수·양성 수는
    # check_invariants 가 게이트한다.
    a = _pivot(events, EVENT7, KEY_TIME, {"time": "vsi_time"})
    X = X.merge(a, on=KEY_TIME, how="left", validate="many_to_one")

    b = _pivot(events, EVENT_INTR, KEY_FRAME,
               {"time": "frame", "slot": "vsi_slot"})
    X = X.merge(b, on=KEY_FRAME, how="left", validate="many_to_one")

    for c in EVENT9:
        X[c] = X[c].fillna(0).astype("int8")
    return X


def check_invariants(X: pd.DataFrame) -> None:
    """조인 직후 불변식 (§3.2) — 통과 못 하면 진행 금지.

    EXPECT 는 '유일 키 기준'이다. A/B 동시수신으로 한 키가 두 행이 된 경우
    라벨은 두 행에 다 붙지만 키로는 1로 센다.
    """
    assert len(X) == N_MESSAGES, f"행 수가 변했다: {len(X):,} != {N_MESSAGES:,}"
    for c, n in EXPECT.items():
        key = KEY_FRAME if c in EVENT_INTR else KEY_TIME
        got = X.loc[X[c] == 1, key].drop_duplicates().shape[0]
        assert got == n, f"{c}: 유일 키 {got:,} != {n:,}"


def attach_hold_flags(X: pd.DataFrame, events: pd.DataFrame,
                      registry: dict) -> pd.DataFrame:
    """규칙군별 hold 플래그 (§3.3). 행 단위로 빼면 무관한 라벨까지 버린다.

    R1-1·R1-2·R5 hold 는 메시지 시각 키, R1-3(침범) hold 는 프레임 키.
    침범 피해(VICTIM) 이벤트는 충돌로 메시지 자체가 유실된 경우가 많아
    df 에 대응 행이 없을 수 있다 — 매칭되는 행만 마스크하면 된다.
    """
    hold_codes = {c for c, m in registry["codes"].items() if m["kind"] == "hold"}
    h = events[events["code"].isin(hold_codes)].copy()
    h["grp"] = h["code"].map(lambda c: registry["codes"][c]["group"])

    for grp, sub in h.groupby("grp"):
        if grp == "R1-3":
            key, ren = KEY_FRAME, {"time": "frame", "slot": "vsi_slot"}
        else:
            key, ren = KEY_TIME, {"time": "vsi_time"}
        held = pd.MultiIndex.from_frame(sub.rename(columns=ren)[key])
        X[f"hold_{grp}"] = pd.MultiIndex.from_frame(X[key]).isin(held)
    for grp in ("R1-1", "R1-2", "R1-3"):        # 이벤트가 없어도 컬럼은 보장
        if f"hold_{grp}" not in X:
            X[f"hold_{grp}"] = False
    return X
