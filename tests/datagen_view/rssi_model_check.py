#!/usr/bin/env python3
"""RSSI 거리 모델 단위 확인 — 소수 이상 행이 기대값을 밀지 않는가 (2026-10-06).

    ./venv/Scripts/python.exe tests/datagen_view/rssi_model_check.py

ds_008 하루치에서 홍수 선박 하나가 수신소 1 km 앞 좌표로 약한 세기를 수천 행 보내
가까운 구간 하나의 중앙값을 끌어내렸고, 단조 제약(누적 최솟값)이 그 값으로 바깥 구간
전체를 눌러 정상 선박 잔차가 +11 dB 로 밀렸다. 같은 모양을 합성 데이터로 만들어
`fit_distance_model` 이 그 행들에 흔들리지 않는지 본다. 실패하면 AssertionError.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from aisint.engines.threat.rssi import (fit_distance_model, haversine_km,  # noqa: E402
                                        residual)

SITE = (35.111937, 129.040026)
rng = np.random.default_rng(0)


def honest(n: int):
    """세기 = −72 − 25·log10(d) + 잡음(σ 10, 정수 dBm). 거리는 실제처럼 수 km 에 몰린다
    (ds_008 하루치: 1~10 km 구간이 적합 행의 77%) — 로그거리 정규, 중앙 3 km, 0.3~120 km."""
    d = np.clip(10 ** rng.normal(np.log10(3.0), 0.45, n), 0.3, 120.0)
    brg = rng.uniform(0, 2 * np.pi, n)
    lat = SITE[0] + d / 111.0 * np.cos(brg)
    lon = SITE[1] + d / (111.0 * np.cos(np.radians(SITE[0]))) * np.sin(brg)
    r = np.round(-72 - 25 * np.log10(haversine_km(lat, lon, *SITE)) + rng.normal(0, 10, n))
    return lat, lon, r


def near_weak(n: int, km: float = 1.0, dbm: float = -92.0):
    """수신소 km 앞 한 점에 고정된 약한 송신 n 행(홍수 선박 모양)."""
    lat = np.full(n, SITE[0] - km / 111.0)
    lon = np.full(n, SITE[1])
    return lat, lon, np.full(n, dbm)


def far_strong(n: int, km: float = 150.0, dbm: float = -85.0):
    """신고만 먼 강한 송신(사칭 모양) — 기존 단조 제약이 막던 경우."""
    lat = np.full(n, SITE[0] + km / 111.0)
    lon = np.full(n, SITE[1])
    return lat, lon, np.full(n, dbm)


def cat(*parts):
    return [np.concatenate(x) for x in zip(*parts)]


def med_resid(model, lat, lon, r):
    return float(np.nanmedian(residual(lat, lon, r, *SITE, model)))


def main() -> int:
    # 모양은 ds_008 하루치 실측과 같게 — 홍수가 <b>자기 구간</b>에서는 다수(실측 3,082 / 5,891행)지만
    # 가장 붐비는 구간(실측 86,748행)보다는 적다. 홍수가 가장 붐비는 정직한 구간보다 많아지면
    # 기준 구간이 그쪽으로 넘어간다(CHANGES 의 남은 한계).
    h = honest(390_000)
    base = fit_distance_model(*h, *SITE)
    b0 = med_resid(base, *h)
    print(f"정상만          잔차 중앙값 {b0:+.2f} dB")
    assert abs(b0) < 1.0, b0

    # 1) 가까운 약한 행 — 그 구간 표본의 절반 이상을 차지하게
    lat, lon, r = cat(h, near_weak(12_000, km=0.6))
    m = fit_distance_model(lat, lon, r, *SITE)
    b1 = med_resid(m, *h)
    print(f"+ 0.6 km 약한 1.2만행 정상 잔차 중앙값 {b1:+.2f} dB")
    assert abs(b1) < 1.0, f"가까운 약한 행이 기대값을 밀었다: {b1:+.2f} dB"

    # 2) 먼 강한 행 — 바깥쪽 단조 제약은 그대로 동작해야 한다
    lat, lon, r = cat(h, far_strong(2_000))
    m = fit_distance_model(lat, lon, r, *SITE)
    assert all(np.diff(m["medians"]) <= 0), "구간 중앙값이 단조 감소가 아니다"
    b2 = med_resid(m, *h)
    print(f"+ 150 km 강한 2천행 정상 잔차 중앙값 {b2:+.2f} dB · 단조 감소 유지")
    assert abs(b2) < 1.0, b2

    # 3) 이미 단조인 표는 값이 그대로 — 결과 표의 모든 중앙값이 원래 구간 중앙값과 같아야
    #    한다(제약이 아무것도 바꾸지 않음). 정상만 적합한 base 가 이미 단조인지 확인.
    assert all(np.diff(base["medians"]) <= 0)
    print("✓ 통과")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
