"""수신 세기(RSSI) 거리 모델과 잔차 — 사칭 계열 룰의 공용 물리 축.

원리: 송신 위치가 신고와 같다면 관측 RSSI 는 수신소까지의 거리로 설명돼야 한다.
신고 위치로 계산한 기대 RSSI 와 관측 RSSI 의 차(잔차)가 체계적으로 크면, 실제
송신 지점이 신고와 다르다는 물리적 증거다.

모델은 데이터에서 그때그때 잰다 — 수신소·안테나·계절이 바뀌면 절대값이 함께
움직이므로 상수를 박으면 이식이 안 된다. 방법은 `rulebase/signal_model.build_baseline()`
(ais_signal_validity.ipynb 방법론)과 같은 **로그거리 구간별 관측 중앙값**이고, 기대
RSSI 는 그 중앙값들을 로그거리로 선형 보간한 값이다.

<b>직선 회귀를 쓰지 않는 이유 — 복조 절단.</b> DB 에는 해독에 성공한 메시지만 있다.
10 km 밖에서는 약한 신호가 떨어져 나가 관측 분포가 위로 잘린다(ds_006 site 1:
40~80 km 관측 중앙값 −93 dBm, 경로손실 모델 기대 −114.6 dBm). 직선을 물리면 기울기가
−25.5 → −11.6 dB/decade 로 눕고, 먼 국(울산·통영 50 km)의 정직한 송신이 전부
"세기 불일치"로 걸렸다(SPOOF_BASE_STATION 오탐 9,810행). 구간 중앙값은 "이 거리에서
해독된 메시지가 보통 얼마나 센가"를 그대로 담으므로 정직한 송신의 잔차가 어느
거리에서나 0 근처다. 직선 회귀값(slope·intercept)은 참고용으로만 같이 돌려준다.

관측 잡음은 행당 σ≈10 dB(생성기 명세·실측 회귀 잔차 모두 그 수준)라 **행 하나로는
못 가른다.** 그래서 룰들은 평균 잔차와 표준오차(SE = σ/√n)로 판정한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# 행 단위 관측 잡음의 표준편차(dB). 생성기 명세(σ≈10)와 실측 로그거리 회귀의
# resid_std(≈9~11 dB)가 일치한다. SE 계산에만 쓴다.
NOISE_STD_DB = 10.0

# 회귀 적합 최소 표본 — 이보다 적으면 모델을 만들지 않는다(잔차 기반 룰이 꺼진다)
MIN_FIT_ROWS = 2_000


def haversine_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    """두 좌표 배열 사이 대원거리(km)."""
    lat1, lon1 = np.radians(np.asarray(lat1, float)), np.radians(np.asarray(lon1, float))
    lat2, lon2 = np.radians(np.asarray(lat2, float)), np.radians(np.asarray(lon2, float))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def fit_distance_model(lat, lon, rssi, site_lat: float, site_lon: float,
                       n_bins: int = 25, min_bin: int = 30) -> dict | None:
    """신고 좌표·관측 RSSI → 로그거리 구간 중앙값 표 {centers, medians, …}.

    구간(로그거리 n_bins 칸)마다 관측 중앙값을 낸다 — 중앙값이라 소수의 조작 행에
    둔감하다. 표본이 min_bin 미만인 구간은 버린다. 표본이 부족하면 None.
    """
    lat = np.asarray(lat, float); lon = np.asarray(lon, float)
    rssi = np.asarray(rssi, float)
    d = haversine_km(lat, lon, site_lat, site_lon)
    ok = np.isfinite(d) & np.isfinite(rssi) & (d > 0.1)
    if ok.sum() < MIN_FIT_ROWS:
        return None
    logd = np.log10(d[ok]); r = rssi[ok]
    edges = np.linspace(logd.min(), logd.max(), n_bins + 1)
    idx = np.clip(np.digitize(logd, edges) - 1, 0, n_bins - 1)
    centers, medians, counts = [], [], []
    for k in range(n_bins):
        m = idx == k
        if m.sum() >= min_bin:
            centers.append(float(np.median(logd[m])))
            medians.append(float(np.median(r[m])))
            counts.append(int(m.sum()))
    if len(centers) < 3:
        return None
    medians = list(_monotone_from_anchor(medians, counts))
    model = {"centers": centers, "medians": medians, "n": int(ok.sum())}
    slope, intercept = np.polyfit(logd, r, 1)
    model.update(slope=float(slope), intercept=float(intercept),
                 resid_std=float((r - expected_rssi(10 ** logd, model)).std()))
    return model


def _monotone_from_anchor(medians, counts) -> np.ndarray:
    """구간 중앙값에 단조 감소 제약을 건다 — <b>표본이 가장 많은 구간</b>을 기준으로.

    해독된 신호의 중앙값은 거리와 함께 줄거나 절단 바닥에 머물 뿐 커지지 않는다.
    그런데 먼 구간 표본은 <b>신고 위치만 먼</b> 사칭·순간이동·유령 선박이 차지해(실제
    송신은 가깝다) 중앙값이 오히려 오른다 — ds_006 에서 100~228 km 구간 중앙값이
    −89~−91 dBm 로 35 km 구간(−102)보다 셌다. 그래서 바깥쪽은 누적 최솟값으로 누른다.

    기준 구간을 맨 앞(가장 가까운 구간)으로 두면 안 된다(2026-10-06 수정). ds_008 하루치
    에서 홍수 선박 하나(440056090)가 수신소 1 km 앞 좌표로 −92 dBm 를 3,082행 보내
    0.85~1.08 km 구간 중앙값을 −92 로 만들었고, 누적 최솟값이 그 값으로 1~10 km 구간
    전부(적합 행의 77%)를 눌러 위치 보고 잔차 중앙값이 +11 dB 로 밀렸다. 표본이 가장
    많은 구간은 정직한 통항이 지배하므로 거기서 바깥으로는 누적 최솟값, 안쪽으로는
    누적 최댓값(가까울수록 약하지 않다)을 건다. 이미 단조인 표는 값이 바뀌지 않는다.
    """
    med = np.asarray(medians, float).copy()
    a = int(np.argmax(counts))
    med[a:] = np.minimum.accumulate(med[a:])
    med[:a + 1] = np.maximum.accumulate(med[:a + 1][::-1])[::-1]
    return med


def expected_rssi(dist_km, model: dict) -> np.ndarray:
    """이 거리에서 해독된 메시지의 보통 세기 — 구간 중앙값의 로그거리 보간.

    표 밖(최근·최원 구간 너머)은 끝 구간 값으로 고정한다.
    """
    d = np.clip(np.asarray(dist_km, float), 0.1, None)
    return np.interp(np.log10(d), model["centers"], model["medians"])


def residual(lat, lon, rssi, site_lat: float, site_lon: float,
             model: dict) -> np.ndarray:
    """잔차 = 관측 RSSI − 기대 RSSI(신고 위치). 좌표·세기 없는 행은 NaN."""
    d = haversine_km(lat, lon, site_lat, site_lon)
    out = np.asarray(rssi, float) - expected_rssi(d, model)
    out[~(np.isfinite(d) & (d > 0))] = np.nan
    return out
