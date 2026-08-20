"""DB 원시 메시지 → features.py 가 요구하는 입력 컬럼 보강.

규칙엔진 로더(data.py)·logic.py 의 검증된 계산을 이식했다 (2026-08-18).
만드는 컬럼: frame, segment_id, dist_km, changing_course
(expected_interval 은 features.py 가 직접 계산하므로 여기서 만들지 않는다)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SEGMENT_GAP_SEC = 5.0        # 전 선박 무수신 5초 = 수신 중단 (근거: data.py)
HEADING_NA = 511
COURSE_NA = 360.0
SPEED_NA = 102.3
COURSE_CHANGE_DEG = 5.0
COURSE_AVG_WINDOW = "30s"


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return R * 2 * np.arcsin(np.sqrt(a))


def assign_segments(df: pd.DataFrame, gap_sec: float = SEGMENT_GAP_SEC) -> pd.Series:
    """연속 수신 구간 번호 — 장소가 바뀌거나 전 선박이 gap_sec 이상 조용하면 새 구간."""
    d = df[["site_id", "vsi_time"]].sort_values("vsi_time", kind="mergesort")
    new = ((d["site_id"] != d["site_id"].shift(1))
           | (d["vsi_time"].diff().dt.total_seconds() >= gap_sec))
    new.iloc[0] = True
    return new.cumsum().astype("int32")


def _circular_mean_rolling(series_deg: pd.Series, window: str) -> pd.Series:
    rad = np.radians(series_deg)
    s = pd.DataFrame({"sin": np.sin(rad), "cos": np.cos(rad)}, index=series_deg.index)
    sin_avg = s["sin"].rolling(window, closed="left").mean()
    cos_avg = s["cos"].rolling(window, closed="left").mean()
    out = np.degrees(np.arctan2(sin_avg.values, cos_avg.values)) % 360
    return pd.Series(np.where(np.isnan(sin_avg.values), np.nan, out),
                     index=series_deg.index)


def _circular_diff(a, b):
    return np.abs((a - b + 180) % 360 - 180)


def _changing_course_one(g: pd.DataFrame) -> pd.Series:
    """한 MMSI: 직전 30초 평균 침로 대비 5도 초과 변화 여부 (logic.py 이식)."""
    g = g.sort_values("vsi_time")
    course_proxy = np.where(
        g["heading"].values != HEADING_NA, g["heading"].values,
        np.where((g["course"].values != COURSE_NA)
                 & (g["speed"].values > 2) & (g["speed"].values != SPEED_NA),
                 g["course"].values, np.nan))
    cp = pd.Series(course_proxy, index=pd.DatetimeIndex(g["vsi_time"]))
    hdg_avg = _circular_mean_rolling(cp, COURSE_AVG_WINDOW)
    delta = _circular_diff(cp.values, hdg_avg.values)
    return pd.Series(np.where(np.isnan(delta), False, delta > COURSE_CHANGE_DEG),
                     index=g.index, dtype=bool)


def enrich(df: pd.DataFrame, sites: pd.DataFrame) -> pd.DataFrame:
    """frame·segment_id·dist_km·changing_course 를 붙여 반환."""
    df = df.copy()
    df["frame"] = df["vsi_time"].dt.floor("min")
    df["segment_id"] = assign_segments(df)

    rx_lat = df["site_id"].map(sites.set_index("site_id")["lat"])
    rx_lon = df["site_id"].map(sites.set_index("site_id")["lon"])
    valid_pos = (df["lon"].between(-180, 180) & df["lat"].between(-90, 90)
                 & rx_lat.notna())
    df["dist_km"] = np.where(
        valid_pos, haversine_km(rx_lat, rx_lon, df["lat"], df["lon"]), np.nan)

    # 리뷰 결함 수정(2026-08-18): 원본 규칙엔진은 (segment_id, mmsi) 로 묶어
    # 구간 경계를 넘지 않는다 — mmsi 단독이면 장소 이동·수신 중단 전후 행이
    # 30초 rolling 침로 평균에 섞여 기대주기 분기가 틀어진다.
    df["changing_course"] = (
        df.groupby(["mmsi", "segment_id"], group_keys=False)
        [["vsi_time", "heading", "course", "speed"]]
        .apply(_changing_course_one).astype(bool))
    return df
