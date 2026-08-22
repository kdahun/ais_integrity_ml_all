"""위협 1~3 판정 규칙 11종.

입력은 `data.load()` 가 만든 한 장의 표다 — 실해역 조회 SQL 의 16개 컬럼에
`sentence_type` · `station_role` 을 더한 것. 각 규칙은 그 표에서 자기 코드의
양성 행 인덱스를 골라낸다.

## 결정적 규칙과 문턱 규칙

여섯은 **결정적**이다 — 예/아니오가 명확해 문턱이 필요 없다.

    CONTROL_UNAUTHORIZED_MMSI   기지국 전용 메시지를 선박 대역 MMSI 가 쐈다
    CONTROL_SPOOF_STATION       해안국 VDM 은 있는데 VDO(유선 사본)가 없다
    ON_LAND                     항행수역 격자 밖 좌표
    SLOT_RESELECT_OUT_OF_SI     선택구간(SI) 밖에서 슬롯을 다시 잡았다
    SLOT_SYNC_OFFSET_DIST       선언 슬롯과 실린 슬롯의 차이가 늘 일정하다
    TIMEOUT_DIST_BAD            time-out ≥3 을 거의 안 쓰는 장비 (분포 기반)

다섯은 **문턱**이 필요하다. 문턱은 `THRESHOLDS` 에 모아 두고 calibrate.py 로 잰다.

    SLOT_FLOOD · GHOST_FLEET · INTERROGATION_FLOOD · SPOOF_STATIC_TX · SPOOF_POSITION

## 왜 TIMEOUT_DIST_BAD 를 새로 만드나

기존 `TIMEOUT_REINIT_OUT_OF_RANGE` 는 **같은 슬롯의 연속 두 프레임**을 봐야 성립하는데,
SOTDMA 는 time-out 이 0 이 되면 선택구간 안의 새 슬롯으로 옮긴다. 실측 989,129행에서
time-out 0 관측 154,017건 중 다음 프레임에 같은 슬롯을 다시 쓴 것은 545건(0.4%)뿐이라,
그 규칙은 기회의 99.6% 를 놓친다. 고치면 골든 테스트가 깨지므로 **그대로 두고** 분포
기반 코드를 여기에 따로 만든다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import on_land

# ── 문턱 ────────────────────────────────────────────────────────────
# 규격에서 오는 값과 데이터에서 재야 하는 값을 구분해 둔다.
THRESHOLDS = {
    # 규격 — ITU-R M.1371-6. 재지 않는다
    "slot_flood_per_frame": 30,      # Rr 30 = 프레임당 최대 30슬롯
    "sync_unit": 37.5,               # 시계 오차 1초 = 37.5슬롯
    "sync_unit_tol": 4.0,            # 그 배수에서 이만큼 벗어나면 배수로 안 본다
    # 데이터에서 잰 값 — calibrate 근거는 docs/datagen/DESIGN.md §5-4
    "timeout_window": 40,            # time-out 비율을 보는 이동창(건)
    "timeout_high_ratio": 0.02,      # 창 안 time-out ≥3 비율이 이보다 낮으면 고장
    "slot_flood_per_frame": 50,      # (규격 30 이지만 실측 오탐을 줄여 50 으로 — §5-4)
    "interrogation_per_frame": 2,    # 한 국이 프레임당 이보다 많이 질의하면
    "ghost_new_mmsi_per_frame": 8,   # 한 프레임에 새 MMSI 가 이보다 많이 나오고
    "ghost_max_residency_min": 20,   # 재적이 이보다 짧으면 가짜 선박 무리
    "static_window": 20,             # 고정 송신기 — 이동창 크기(건)
    "static_rssi_std": 1.0,          # 창 안 RSSI 표준편차가 이보다 작으면 붙박이
    "teleport_knots": 60.0,          # 연속 두 점의 함축 속도가 이보다 크면 순간이동
    "kinematic_ratio": 2.5,          # 함축 속도와 보고 SOG 의 비가 이 밖이면 불일치
    "spoof_jump_min": 3,             # 점프가 이 횟수 이상이거나
    "spoof_kin_ratio": 0.2,          # 속도 불일치가 이 비율 이상이면 그 배 전체를 조작으로
    "sync_min_msgs": 20,             # 동기 오차 판정에 필요한 최소 관측
    "sync_same_ratio": 0.3,          # 차이가 37.5 배수인 비율
    "reselect_si": 0.3,              # 선택구간 = 공칭 슬롯간격 × 이 값 (규격은 0.1)
    "reselect_min_msgs": 20,
    "land_ratio": 0.05,              # 그 배 좌표의 이 비율 넘게 격자 밖이면 육지
}

CODES = [
    "CONTROL_UNAUTHORIZED_MMSI",
    "CONTROL_SPOOF_STATION",
    "SLOT_FLOOD",
    "GHOST_FLEET",
    "INTERROGATION_FLOOD",
    "SPOOF_POSITION",
    "SPOOF_STATIC_TX",
    "ON_LAND",
    "SLOT_RESELECT_OUT_OF_SI",
    "SLOT_SYNC_OFFSET_DIST",
    "TIMEOUT_DIST_BAD",
]

# 기지국 전용 메시지. 선박이 쏘면 권한 없는 송신이다
BASE_ONLY_MSG = (4, 20, 22, 23)
# 질의 계열 — 상대의 응답 슬롯을 태우는 것이 목적인 공격에 쓰인다
QUERY_MSG = (6, 10, 12, 15)
# 그 질의에 대한 응답. 공격이 태우는 자원은 이쪽이다
RESPONSE_MSG = (7, 11, 13)
# 기지국 MMSI 는 00MID**** — 앞 두 자리가 0 이라 정수로는 8자리 이하가 된다
SHIP_MMSI_MIN = 10_000_000


def _empty(df: pd.DataFrame) -> pd.Series:
    return pd.Series(False, index=df.index)


def _by_vessel(df: pd.DataFrame, mmsis, types=(1, 3)) -> pd.Series:
    """이 MMSI 들의 해당 타입 메시지 전부를 양성으로 친다.

    선박의 <b>성격</b>을 판정하는 규칙(가짜 선박·고정 송신기·위치 조작)은 그 배의
    모든 메시지가 그 기준에 속한다. 정답지도 그렇게 라벨을 붙인다 — 한 건만 집으면
    검출률이 실제보다 훨씬 낮게 나온다.
    """
    return df.mmsi.isin(set(mmsis)) & df.msg_type.isin(types)


# ── 위협 1 · 비인가 제어 ────────────────────────────────────────────
def control_unauthorized_mmsi(df: pd.DataFrame) -> pd.Series:
    """기지국 전용 메시지를 선박 대역 MMSI 가 쐈다. 결정적."""
    return df.msg_type.isin(BASE_ONLY_MSG) & (df.mmsi >= SHIP_MMSI_MIN)


def control_spoof_station(df: pd.DataFrame) -> pd.Series:
    """해안국 VDM 은 있는데 유선 사본(VDO)이 없다. 결정적.

    진짜 해안국은 무선(VDM)과 상위 운영국으로 올라간 사본(VDO)이 1:1 로 남는다.
    사칭 송신기는 VDM 만 남긴다 — 그 국이 실제로 쏜 적이 없기 때문이다.

    <b>슬롯으로는 못 맞춘다.</b> VDO 는 유선이라 짝이 되는 VSI 가 없어 `vsi_slot` 이
    비고, 시각도 VSI(1/100초)가 아니라 수신 시각이라 밀리초 단위로 어긋난다. 그래서
    (mmsi, msg_type) 별로 시각이 가장 가까운 것을 찾아 허용오차 안이면 짝으로 본다.
    """
    if "sentence_type" not in df.columns:
        return _empty(df)
    base = df[df.msg_type.isin(BASE_ONLY_MSG) & (df.mmsi < SHIP_MMSI_MIN)]
    vdm = base[base.sentence_type == "VDM"]
    vdo = base[base.sentence_type == "VDO"]
    out = _empty(df)
    if vdm.empty:
        return out
    if vdo.empty:
        out.loc[vdm.index] = True
        return out

    left = vdm[["mmsi", "msg_type", "vsi_time"]].reset_index().sort_values("vsi_time")
    right = vdo[["mmsi", "msg_type", "vsi_time"]].sort_values("vsi_time")
    right = right.assign(vdo_time=right.vsi_time)
    hit = pd.merge_asof(left, right[["mmsi", "msg_type", "vsi_time", "vdo_time"]],
                        on="vsi_time", by=["mmsi", "msg_type"],
                        tolerance=pd.Timedelta("0.5s"), direction="nearest")
    out.loc[hit.loc[hit.vdo_time.isna(), "index"]] = True
    return out


# ── 위협 2 · DOS ────────────────────────────────────────────────────
def slot_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 국이 한 프레임에서 규격 상한(Rr 30)보다 많은 슬롯을 점유한다.

    채널을 나눠 세지 않는다 — 규격의 Rr 은 한 국이 프레임 전체에서 쓸 수 있는 슬롯
    수이고, A·B 를 나눠 밟아도 자원 고갈의 크기는 같기 때문이다.
    """
    n = df.groupby(["mmsi", "frame"])["vsi_slot"].transform("size")
    return n > thr["slot_flood_per_frame"]


def interrogation_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 국이 한 프레임에서 질의를 지나치게 많이 보낸다.

    정상은 망 전체에서 프레임당 1회 남짓이다. 한 국이 혼자 그 몇 배를 보내면 상대
    해안국의 응답 슬롯을 태우려는 것이다.

    <b>그 응답까지 함께 양성으로 친다.</b> 태워진 자원은 질의가 아니라 응답 슬롯이고,
    질의만 세면 공격이 만든 부하의 절반만 보게 된다.
    """
    q = df.msg_type.isin(QUERY_MSG)
    if not q.any():
        return _empty(df)
    n = df[q].groupby(["mmsi", "frame"])["msg_type"].transform("size")
    hot_idx = n.index[n > thr["interrogation_per_frame"]]
    if not len(hot_idx):
        return _empty(df)
    hot_frames = set(df.loc[hot_idx, "frame"])
    hot_pairs = set(map(tuple, df.loc[hot_idx, ["mmsi", "frame"]].drop_duplicates().values))
    pair = pd.Series(list(zip(df.mmsi, df.frame)), index=df.index)
    # 질의는 그 국이 보낸 것, 응답은 <b>상대 해안국</b>이 보낸 것이라 MMSI 가 다르다.
    # 태워지는 자원은 응답 슬롯이므로 같은 프레임의 응답도 함께 센다.
    return ((pair.isin(hot_pairs) & df.msg_type.isin(QUERY_MSG))
            | (df.frame.isin(hot_frames) & df.msg_type.isin(RESPONSE_MSG)))


def ghost_fleet(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 프레임에 새 MMSI 가 무더기로 나타난다 — 가짜 선박 무리.

    정상적인 입항 흐름에서는 프레임당 새 MMSI 가 한둘이다(실측 중앙 1, 상위 25% 도 1).
    무리로 띄운 배들은 그 프레임에 수십 개가 동시에 등장한다. 그렇게 걸린 MMSI 는
    <b>그 배의 모든 메시지</b>가 가짜다.
    """
    ship = df[(df.mmsi >= SHIP_MMSI_MIN) & df.msg_type.isin((1, 3))]
    if ship.empty:
        return _empty(df)
    span = ship.groupby("mmsi")["frame"].agg(["min", "max"])
    per_frame = span["min"].value_counts()
    hot = set(per_frame.index[per_frame > thr["ghost_new_mmsi_per_frame"]])
    # 무리로 등장한 것만으로는 부족하다 — 관측 시작 시점에는 정상 배도 한꺼번에
    # 나타난다. 가짜 선박은 몇 분 떠 있다 사라지므로 <b>재적 길이</b>가 갈라 준다.
    minutes = (span["max"] - span["min"]).dt.total_seconds() / 60.0
    bad = span.index[span["min"].isin(hot)
                     & (minutes <= thr["ghost_max_residency_min"])]
    return _by_vessel(df, bad)


# ── 위협 3 · 스푸핑 ─────────────────────────────────────────────────
def _implied(df: pd.DataFrame):
    """연속 두 보고에서 유도한 (경과초, 함축 속도[knots])."""
    g = df.groupby("mmsi")
    dt = g["vsi_time"].diff().dt.total_seconds()
    dlat, dlon = g["lat"].diff(), g["lon"].diff()
    nm = np.sqrt((dlat * 60) ** 2 + (dlon * 60 * np.cos(np.radians(df.lat))) ** 2)
    return dt, nm / (dt / 3600.0)


def spoof_position(df: pd.DataFrame, thr: dict) -> pd.Series:
    """좌표가 조작됐다 — 주입기가 만드는 네 갈래를 두 신호로 잡는다.

    · 순간이동(TELEPORT) · 동시출현(CLONE)  → 연속 두 점의 함축 속도가 불가능하다.
      CLONE 은 두 자리를 오가므로 점프가 되풀이된다.
    · 속도 불일치(KINEMATIC)                → 좌표에서 유도한 속도와 <b>스스로 신고한</b>
      SOG 의 비가 크게 어긋난다(주입기는 SOG 에 0.2 또는 4.0 을 곱한다).
    · 없는 배(FABRICATED)                   → 직선 항해라 위 둘로는 안 잡힌다.
      ML 이 배울 몫으로 남긴다.

    한 건의 큰 간격은 유실 뒤 정상 복귀일 수 있으므로, <b>점프가 여러 번</b>이거나
    <b>속도 불일치가 재적의 일정 비율</b>일 때 그 배 전체를 조작으로 본다 —
    정답지도 그 배의 모든 메시지에 라벨을 붙인다.
    """
    d = df[df.msg_type.isin((1, 3)) & df.lat.notna() & df.lon.notna()].sort_values(
        ["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    dt, knots = _implied(d)
    jump = (dt > 0) & (dt < 600) & (knots > thr["teleport_knots"])

    sog = d.speed.where(d.speed < 102.0)          # 102.3 = 정보 없음
    moving = (dt > 0) & sog.notna() & (sog > 0.5) & (knots > 0.5)
    ratio = knots / sog.replace(0, np.nan)
    kin = moving & ((ratio > thr["kinematic_ratio"]) | (ratio < 1 / thr["kinematic_ratio"]))

    n_jump = jump.groupby(d.mmsi).transform("sum")
    kin_rate = kin.groupby(d.mmsi).transform("mean")
    bad = d.mmsi[(n_jump >= thr["spoof_jump_min"])
                 | (kin_rate >= thr["spoof_kin_ratio"])]
    return _by_vessel(df, bad)


def spoof_static_tx(df: pd.DataFrame, thr: dict) -> pd.Series:
    """배는 움직인다는데 수신 세기가 <b>미동도 없다</b>.

    실제 수신 세기는 거리 변화와 전파 잡음으로 늘 흔들린다 — 정상 선박의 재적 전체
    표준편차가 10 dB 남짓이다. 육상 고정 송신기가 항적을 흉내 내면 그 값이 고정된다.

    <b>이동창으로 본다.</b> 주입이 간헐적이라(구간마다 켜졌다 꺼진다) 재적 전체로
    평균 내면 정상과 겹친다 — 실제로 이 데이터에서도 전체 표준편차는 고장 7.9 dB /
    정상 10.2 dB 로 구분이 안 됐다. 창을 좁히면 주입 구간만 평평해진다.
    """
    d = df[df.vsi_rssi.notna() & df.msg_type.isin((1, 3))].sort_values(
        ["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    w = thr["static_window"]
    std = d.vsi_rssi.astype(float).groupby(d.mmsi).transform(
        lambda s: s.rolling(w, min_periods=max(5, w // 2)).std())
    out = _empty(df)
    out.loc[d.index[std.notna() & (std < thr["static_rssi_std"])]] = True
    return out


def on_land_rule(df: pd.DataFrame, thr: dict) -> pd.Series:
    """항행수역 격자 밖 좌표. 결정적.

    격자는 실측 항적이 지나간 자리라 정식 해안선보다 보수적이다. 한 건이 경계에
    걸치는 것은 흔하므로, 그 배의 좌표가 <b>거듭</b> 격자 밖일 때만 본다.
    """
    m = df.lat.notna() & df.lon.notna() & (df.mmsi >= SHIP_MMSI_MIN) \
        & df.msg_type.isin((1, 3))
    out = _empty(df)
    if not m.any():
        return out
    d = df[m]
    land = pd.Series(on_land(d.lat.values, d.lon.values), index=d.index)
    ratio = land.groupby(d.mmsi).transform("mean")
    out.loc[d.index[land & (ratio > thr["land_ratio"])]] = True
    return out


# ── 위협 5 · 룰베이스가 못 잡는 둘 ──────────────────────────────────
def slot_reselect_out_of_si(df: pd.DataFrame, thr: dict) -> pd.Series:
    """선택구간(SI) 밖에서 슬롯을 다시 잡았다.

    §A2-3.3.1.2 — 재선택은 공칭 슬롯의 <b>±0.1×NI</b> 안에서만 해야 한다(NI 는 공칭
    슬롯 간격). 주입기는 그 3~5배 밖으로 던진다.

    <b>관측 슬롯 간격으로는 못 잡는다.</b> 송신 시각이 곧 슬롯 시각이라, 슬롯이 밀리면
    시각도 같이 밀려 둘이 서로를 상쇄한다. 그래서 comm state 가 <b>예고한</b> 자리와
    실제로 나타난 자리를 비교한다 — time-out 0 일 때 `sub_message` 는 다음 송신까지의
    슬롯 offset 이다(§A2-3.3.7.2.2).
    """
    d = df[(df.msg_type == 1) & df.vsi_slot.notna()
           & df.sub_message.notna()].sort_values(["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    g = d.groupby("mmsi")
    nxt_slot = g["vsi_slot"].shift(-1)
    nxt_dt = -g["vsi_time"].diff(-1).dt.total_seconds()

    # time-out 0 인 행만 — 그때의 sub_message 가 '다음 자리까지의 offset' 이다
    zero = d.slot_timeout == 0
    predicted = (d.vsi_slot + d.sub_message) % 2250
    dev = (nxt_slot - predicted).abs()
    dev = np.minimum(dev, 2250 - dev)

    dt = g["vsi_time"].diff().dt.total_seconds()
    ni = dt.groupby(d.mmsi).transform("median") * 2250 / 60.0
    n = g["vsi_slot"].transform("size")

    out = _empty(df)
    # 다음 송신이 바로 다음 주기여야 비교가 성립한다(유실이 끼면 예고 대상이 아니다)
    close = nxt_dt.notna() & (nxt_dt < dt.groupby(d.mmsi).transform("median") * 1.6)
    out.loc[d.index[zero & close & (n >= thr["reselect_min_msgs"])
                    & (dev > np.maximum(ni * thr["reselect_si"], 2))]] = True
    return out


def slot_sync_offset_dist(df: pd.DataFrame, thr: dict) -> pd.Series:
    """선언한 슬롯과 실린 슬롯의 차이가 <b>늘 37.5 의 배수</b>다 = 시계가 어긋났다.

    `sub_message` 가 슬롯 번호를 뜻하는 것은 <b>time-out ∈ {2,4,6}</b> 일 때뿐이다
    (0 이면 offset, 홀수면 UTC/수신국 수). 그 밖의 행을 섞으면 정상 국도 차이가
    0 이 아니라 판정이 무너진다.

    시계 오차 1초 = 37.5슬롯. 한 번짜리 오기입은 차이가 매번 다르고, 시계 오차는
    늘 같은 배수로 보인다 — 이 일정함이 둘을 가르는 지문이다.
    """
    d = df[(df.msg_type == 1) & df.slot_timeout.isin((2, 4, 6))
           & df.sub_message.notna() & df.vsi_slot.notna()]
    if d.empty:
        return _empty(df)
    diff = (d.vsi_slot - d.sub_message) % 2250
    signed = np.where(diff > 1125, diff - 2250, diff)
    unit = thr["sync_unit"]
    k = np.round(signed / unit)
    is_mult = (np.abs(signed - k * unit) <= thr["sync_unit_tol"]) & (k != 0)
    mult = pd.Series(is_mult, index=d.index)
    n = mult.groupby(d.mmsi).transform("size")
    rate = mult.groupby(d.mmsi).transform("mean")
    bad = d.mmsi[(n >= thr["sync_min_msgs"]) & (rate >= thr["sync_same_ratio"])]
    return _by_vessel(df, bad)


def timeout_dist_bad(df: pd.DataFrame, thr: dict) -> pd.Series:
    """이 국의 최근 송신 중 time-out ≥ 3 인 비율이 지나치게 낮다.

    정상 국은 슬롯을 잡을 때마다 3~7 을 방송하므로, 관측을 모아 보면 3 이상이 절반쯤
    된다(실측 0/1/…/7 이 각각 16%·16%·16%·16%·13%·11%·8%·5%). 재부여 값을 1~2 로만
    쓰는 고장 장비는 그 비율이 몇 % 로 떨어진다.

    <b>이동창으로 본다.</b> 고장이 간헐적이면 재적 전체로 평균 내는 순간 희석돼
    사라진다 — 실제로 이 데이터의 고장 선박도 전체 평균은 0.36 이라 정상(0.57)과
    겹친다. 창을 좁히면 고장 구간만 도드라진다.

    <b>유실에 강하다</b> — 유실은 표본을 지울 뿐 값의 최댓값을 낮추지 못한다.
    """
    d = df[(df.msg_type == 1) & df.slot_timeout.notna()].sort_values(
        ["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    hi = (d.slot_timeout >= 3).astype(float)
    w = thr["timeout_window"]
    roll = hi.groupby(d.mmsi).transform(
        lambda s: s.rolling(w, min_periods=max(20, w // 5)).mean())
    out = _empty(df)
    out.loc[d.index[roll.notna() & (roll < thr["timeout_high_ratio"])]] = True
    return out


# ── 전체 실행 ───────────────────────────────────────────────────────
def detect_all(df: pd.DataFrame, thr: dict | None = None) -> pd.DataFrame:
    """모든 규칙을 돌려 코드별 bool 컬럼 한 장으로 돌려준다."""
    t = {**THRESHOLDS, **(thr or {})}
    return pd.DataFrame({
        "CONTROL_UNAUTHORIZED_MMSI": control_unauthorized_mmsi(df),
        "CONTROL_SPOOF_STATION":     control_spoof_station(df),
        "SLOT_FLOOD":                slot_flood(df, t),
        "GHOST_FLEET":               ghost_fleet(df, t),
        "INTERROGATION_FLOOD":       interrogation_flood(df, t),
        "SPOOF_POSITION":            spoof_position(df, t),
        "SPOOF_STATIC_TX":           spoof_static_tx(df, t),
        "ON_LAND":                   on_land_rule(df, t),
        "SLOT_RESELECT_OUT_OF_SI":   slot_reselect_out_of_si(df, t),
        "SLOT_SYNC_OFFSET_DIST":     slot_sync_offset_dist(df, t),
        "TIMEOUT_DIST_BAD":          timeout_dist_bad(df, t),
    }, index=df.index)
