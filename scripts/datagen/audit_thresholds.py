#!/usr/bin/env python3
"""위협 엔진 문턱(THRESHOLDS) 근거 감사 — "값마다 출처 종류" + 정상/주입 배 분포의 갈림값 (2026-10-09 코드 재정의판).

    ./venv/Scripts/python.exe scripts/datagen/audit_thresholds.py                 # 표·그림 → output/datagen/threshold_audit/
    ./venv/Scripts/python.exe scripts/datagen/audit_thresholds.py --tables ds008,ds011 --no-plots

무엇을 하나
  1. THRESHOLDS 전 항목 표 — 값 · 출처 종류(규격 / 통계 기준 / 논리 / 설계값 / 생성 데이터 측정) · 근거. **실해역 분포로 정한
     값은 없다**(지시서 A1 §2) — 출처 종류 "실해역" 이 하나라도 있으면 종료코드 2 로 멈춘다.
  2. 문턱마다 짝이 되는 feature 의 <b>배 단위</b> 분포 — 생성 벌 정상 배(정답지 라벨 없음) vs 그 코드가 주입된 배, 그리고
     실해역 site 1 전 배(정답 없음·룰 양성 표시)를 겹쳐 그리고 두 분포가 갈라지는 값(정상 p99 ↔ 주입 p1)을 적는다.
     지금 값이 그 사이에 있으면 "유지", 아니면 "검토". 실해역 분포는 <b>참고로만</b> 그린다 — 값을 정하는 데 쓰지 않는다.

산출  output/datagen/threshold_audit/threshold_audit.json · <문턱>.png · 표는 stdout 에 마크다운으로(CHANGES 에 붙인다).
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
from aisint.engines.threat import rules as R  # noqa: E402

OUT = ROOT / "output" / "datagen"
AUD = OUT / "threshold_audit"

# ── 1. 출처 표 — kind: 규격 | 통계 | 논리 | 설계값 | 생성측정 | 참고값 | 미사용   (실해역 = 금지)
#    feature: (분포를 볼 feature, 코드, 배 통계 how, 방향)  — 배 통계는 그 코드의 정답 배 vs 정상 배
SOURCES: dict[str, dict] = {
    "sync_unit": {"kind": "규격", "src": "ITU-R M.1371-6 §3.3.7.2.2 — 1 프레임 60 s = 2250 슬롯 → 1 s = 37.5 슬롯"},
    "sync_unit_tol": {"kind": "설계값", "src": "배수 허용 4 슬롯 ≈ 0.107 s (규격에 허용오차 없음)",
                      "feature": ("sync_mult_dev", "SLOT_MAP_VIOLATION", "row", "le")},
    "slot_flood_per_frame": {"kind": "규격", "src": "Rr = 2250 / Table 1 최단 주기 2 s = 30, 송신 슬롯은 SI = NS ± 0.1·NI 안 → 프레임 경계로 1개까지 넘어와 31 이하. 32 이상이면 홍수 (2026-11-21 사용자 결정, 옛 30)",
                             "feature": ("slots_in_frame", "SLOT_FLOOD", "max", "gt")},
    "flood_dt_s": {"kind": "규격", "src": "Table 1 가장 빠른 주기 2 s = 표에 있는 주기 / 없는 보고율의 경계 (결정 문서 §2)",
                   "feature": ("dt_prev", "SLOT_FLOOD", "min", "lt")},
    "flood_dt_tol": {"kind": "설계값", "src": "홍수 경계 여유 −20% → 1.6 s: 공칭 2 s 배도 SOTDMA 재선택 지터(SI ±10%·NI)로 1.6~2.4 s 를 오간다(개발자 B, ds_011 과속 쌍 43.5% < 2 s). grid_dev 와 같은 비율 (A2 2026-10-09 (d-2) 12-4)"},
    "table1_periods": {"kind": "규격", "src": "ITU-R M.1371-6 Table 1 Class A 보고주기 180·10·6·3⅓·2 s"},
    "timeout_reinit_range": {"kind": "규격", "src": "§3.3.7.3.2 / Table 16 — 새 슬롯 time-out 초기값 3~7"},
    "reselect_dev_rel": {"kind": "규격", "src": "사용자 결정(2026-10-09): 판정 허용 ±0.2·NI (규격 SI ±0.1·NI 의 2배 여유, 절대 하한 30 삭제)",
                         "feature": ("resel_dev_ni", "SLOT_MAP_VIOLATION", "p90", "gt")},
    "grid_dev": {"kind": "설계값", "src": "정수배 격자 허용 ±20% — SOTDMA 선택구간 ±0.2·NI 와 같은 비율, 동결 룰베이스 grid_tol 과 같은 값",
                 "feature": ("grid_dev_norm", "REPORT_INTERVAL_OFFGRID", "p50", "gt")},
    "grid_dev_180_s": {"kind": "설계값", "src": "180 s 주기는 ±3 s 절대 허용 (결정 문서 §2 — 20% 면 36 s 로 너무 느슨)"},
    "rssi_resid_se": {"kind": "통계", "src": "표준오차 2.5배 ≈ 양측 1.2% 유의 수준 (행 σ≈10 dB, rssi.NOISE_STD_DB)"},
    "ri_slow_p10": {"kind": "논리", "src": "유실은 최소 간격을 안 늘린다 → 창 p10 ≥ 1.5 (격자 1·2배의 중간). 동결 RI_UNDER_REPORT 와 같은 전제",
                    "feature": ("ri_p10_ratio_10", "REPORT_RATE_SLOW", "p90", "ge")},
    "txweak_se": {"kind": "통계", "src": "같은 칸·시간 다른 배 대비 2.5 SE (사용자 결정 — 절대 dB 문턱·수신소 캘리브레이션 없음)",
                  "feature": ("ship_resid_z", "REPORT_RATE_SLOW", "min", "le")},
    "flood_exclude_scope": {"kind": "논리", "src": "홍수 오염 제거를 홍수 프레임의 그 배 행으로 한정 — 한 프레임만 넘친 배가 기간 전체 검사에서 빠지지 않게 (2026-11-21 사용자 결정 B)"},
    "rate_sub_flood_evidence": {"kind": "논리", "src": "1.6 s 미만 간격도 보고주기 격자 밖 증거 — 어느 Table 1 주기(±20 %)에도 안 맞으므로 OFFGRID (2026-11-21 사용자 결정 A)"},
    "flood_interval_branch": {"kind": "논리", "src": "옛 간격 갈래(< 1.6 s 지속) 끔 — 간격만 짧은 배는 보고주기 가족이 자기 공칭 ±20 % 로 판정 (2026-11-21 사용자 결정)"},
    "flood_window": {"kind": "설계값", "src": "위치 보고 60건 중심창 (ri_window 와 같은 값 — 공칭 10 s × 60 = 10 분)"},
    "flood_rate": {"kind": "설계값", "src": "창 안 비율 0.5 = '절반 넘게'",
                   "feature": ("dt_lt2_rate_60", "SLOT_FLOOD", "max", "ge")},
    "interrogation_per_frame": {"kind": "설계값", "src": "정상 망은 프레임당 1회 남짓 — 한 국이 3회 이상이면 홍수",
                                "feature": ("query_in_frame", "INTERROGATION_FLOOD", "max", "gt")},
    "ri_window": {"kind": "설계값", "src": "60건 = 공칭 10 s × 60 = 10 분 창"},
    "ri_rate": {"kind": "설계값", "src": "창 안 비율 0.5 = '절반 넘게 지속'"},
    "segment_gap_s": {"kind": "설계값", "src": "30 분 넘는 공백은 segment 경계 — 그 간격은 증거에서 뺀다"},
    "sig_margin_db": {"kind": "설계값", "src": "신호 여유 M ≥ 10 dB — 동결 룰 설계값(표준 조항 미확인; 'Table 7 D/U 10 dB' 발언은 철회됨)",
                      "feature": ("sig_margin_db", "REPORT_RATE_SLOW", "p10", "lt")},
    "sig_margin_min_n": {"kind": "설계값", "src": "잡음층 중앙값에 필요한 최소 행 3"},
    "txweak_ship_min_n": {"kind": "설계값", "src": "배 단위 TX_WEAK(2026-10-28 A4 §5-3 ②): 입력 창 전체 위치 보고 행 ≥ 5 — 그 미만이면 SE > 11 dB 라 평균이 뜻이 없다. "
                                                "조건은 평균 ≤ −rssi_resid_db 이고 ≤ −txweak_se·SE (세기 사칭 룰과 같은 두 문턱). 전: 칸·시간 n ≥ 25 · 칸 2곳"},
    "txweak_excludes_rssi": {"kind": "설계값", "src": "스위치(2026-10-28 A4 §5-3 ①, 기본 False): TX_WEAK 배를 세기 사칭 (A)(B) 제외 집합으로. ds_012~014 에서 켜면 RSSI 룰 F1 "
                                                  "+1.0/−5.0/−5.7 (잔차 음수인 사칭 배가 TX_WEAK 로 분류) · ON_LAND +2.5/+0.7/+1.9 → 되돌림, 사용자 결정 항목"},
    "fatdma_all_pos": {"kind": "표준", "src": "스위치(2026-10-30 A6, 기본 True): INTRUSION_FATDMA 를 선박 위치 보고 전부(Msg 1·2·3·홍수 배 포함)에서 — ITU-R M.1371 §A2-3.3.4.3.1 예약 칸 사용 금지는 접속 방식과 무관"},
    "nav_exclude_flood": {"kind": "설계값", "src": "스위치(2026-10-28 A4, 기본 False): 항해 입력 판정에서 홍수 배를 빼나 — 항해 입력은 보고주기와 독립. 생성 벌은 한 배가 SLOT_FLOOD 와 NAV 를 같이 가진다(ds_013 7척 2.1만 행)"},
    "cell_deg": {"kind": "설계값", "src": "칸 0.01° ≈ 1 km (build_risk_map 과 같은 격자)"},
    "nav_run_min": {"kind": "설계값", "src": "항해 입력 이상 '지속' = 연속 10 분 이상 — 생성기 NavInputFix.STOP_SUSTAIN_SEC 600 s(정박 판정 지속, 코디네이터 2026-10-09 (6))와 같은 값. 생성기 라벨엔 창이 없음(고장 배 전 행) — 2026-10-28 A4 §5-3 ③",
                    "feature": ("status_stuck_run", "NAV_INPUT_INVALID", "max", "ge")},
    "nav_run_reports": {"kind": "설계값", "src": "…이고 연속 보고 4 건 이상 = 10 분 ÷ 가장 느린 Table 1 주기 180 s (+1) — 2점 구간 방지용, 시간 조건이 본체. 전 10 건은 정박 배에서 30 분을 요구했다(2026-10-28 A4)"},
    "pos_absent_factor": {"kind": "설계값", "src": "위치 미확인 = 공칭 3배(정박 9 분) — 결정 문서 §5-2 사용자 결정",
                          "feature": ("pos_absent_run", "SPOOF_POSITION_RSSI", "max", "gt")},
    "interp_max_gap_s": {"kind": "설계값", "src": "보간에 쓰는 앞뒤 위치 보고 최대 10 분"},
    "absent_window_s": {"kind": "설계값", "src": "위치 미확인 ① 창 60 분 — 공칭 3배짜리 짧은 창은 수신 유실과 구분 불가(코디네이터 ⑦)"},
    "absent_min_msgs": {"kind": "설계값", "src": "그 창에 다른 메시지 ≥ 3건 들렸는데 유효 위치 보고 0건"},
    "rssi_resid_db": {"kind": "생성측정", "src": "ds_007 위치 사칭 창 비교 F1 (2026-09-30) — 4 dB 유지",
                      "feature": ("rssi_resid_mean_24h", "SPOOF_POSITION_RSSI", "absmax", "ge")},
    "pos_rssi_window": {"kind": "생성측정", "src": "ds_007 F1: 60분 75.9 · 2h 78.2 · 4h 83.0 · 24h 85.7"},
    "pos_rssi_abs_path": {"kind": "설계값", "src": "잠정(코디네이터 2026-10-09): (A) 24 h 절대 잔차 경로는 생성 벌에만(True). 실해역은 배별 세기 편차(24 h 잔차 중앙값 p5 −13.5 / p95 +11.9 dB, 61% 가 |m| ≥ 4)를 A 가 집어 B 국소 경로만(False) — build_ml_table --real 이 끈다 (A2 (d-2) 12-1)"},
    "pos_rssi_local_window": {"kind": "설계값", "src": "자기 중앙값을 뺀 국소 창 1 h (진짜 배의 사칭 구간)"},
    "pos_rssi_min_n": {"kind": "설계값", "src": "창 안 최소 25 행"},
    "pos_absent_default_run": {"kind": "논리", "src": "2026-11-20 사용자 결정: 좌표 기본값 지속만으로는 스푸핑이 아니라 위협 5(잘못 설치·오작동 장비) — "
                                                     "NAV_INPUT_INVALID(POS_DEFAULT) 만. 위치 보고 메시지 자체가 없는 배(Msg 5 만)는 그대로 ABSENT. 전 결정(2026-10-09 §5-2·§5-4)을 바꿈"},
    "pos_rssi_station_steps": {"kind": "논리", "src": "2026-11-20 사용자 승인 (a): 모든 배가 같은 때 같이 바뀐 세기는 수신소 쪽 원인 — (B) 기준을 사건 앞뒤로 나눈다. "
                                                     "실해역 06-09 21:56 site 1 계단(−6~−11 dB)이 사칭 오탐 행 약 71 % (2026-11-20 분석). 생성 벌은 계단이 없어 판정 불변"},
    "station_step_db": {"kind": "설계값", "src": "앞뒤 60분 공통 잔차 중앙값 차 ≥ 3 dB — 간섭 판정 ΔN 3 dB(I = N0)와 같은 크기"},
    "station_step_bin": {"kind": "설계값", "src": "공통 잔차 10분 구간 (signal-decomp 의 시간 몫 c_t 와 같다)"},
    "station_step_span": {"kind": "설계값", "src": "앞뒤 6구간(60분) 비교 — 생성 ds_033 의 10분짜리 일시 하강(−8 dB)을 사건으로 잡지 않는다"},
    "station_step_min_ships": {"kind": "설계값", "src": "공통 잔차를 낼 최소 배 5척 — 한 배의 사칭이 공통 잔차를 움직이지 못하게"},
    "txweak_slope_db": {"kind": "설계값", "src": "잠정(코디네이터 2026-10-09 ①): 잔차~log10(거리) 기울기 |b| ≤ 5 dB/decade 면 거리와 무관. ds_012 TX_WEAK 주입 배로 확인",
                        "feature": ("resid_dist_slope", "SPOOF_POSITION_RSSI", "absmax", "gt")},
    "txweak_resid_std_db": {"kind": "설계값", "src": "잠정: 24 h 창 잔차 표준편차 ≤ 12 dB 면 일정(행 σ≈10)",
                            "feature": ("resid_std_24h", "SPOOF_POSITION_RSSI", "max", "gt")},
    "jump_speed_margin": {"kind": "설계값", "src": "허용 거리 = v_max × Δt × 1.2 — 속도 변화 여유 (결정 문서 §5-4)",
                          "feature": ("jump_ratio", "SPOOF_POSITION_JUMP", "max", "gt")},
    "jump_eps_dgnss_m": {"kind": "규격", "src": "정확도 비트 1 = DGNSS <10 m (M.1371) → ε 20 m 설계값"},
    "jump_eps_m": {"kind": "설계값", "src": "그 밖 ε 100 m"},
    "jump_sog_cap_kn": {"kind": "설계값", "src": "SOG 를 알 수 없을 때 상한 60 kn (오탐 없음·작은 점프는 놓침)"},
    "jump_sog_recent_s": {"kind": "설계값", "src": "…그 전에 쓰는 최근 10 분 실제 속도 중앙값(앵커 일치 구간만)"},
    "jump_stopped_kn": {"kind": "설계값", "src": "두 보고 SOG 모두 0.5 kn 미만 = 정지 신고 → 허용 속도 0.5 kn (코디네이터 ⑥)"},
    "jump_anchor_swing_m": {"kind": "설계값", "src": "정지 신고 배 ε 하한 300 m = 묘박 선회 반경(체인 길이 = 수심 5~7배, 수심 20~50 m) — 코디네이터 ⑥"},
    "jump_episode_max_s": {"kind": "설계값", "src": "복귀 없이 30 분 넘으면 항적 불연속(재앵커) — segment 경계와 같은 값. ds_008 순간이동 구간 최장 27.5 분"},
    "frozen_factor": {"kind": "설계값", "src": "위치 고정 = 이동 < SOG×Δt×0.3 − ε (결정 문서 §5-4)"},
    "frozen_min_sog_kn": {"kind": "설계값", "src": "SOG ≥ 2 kn 일 때만"},
    "frozen_run": {"kind": "설계값", "src": "연속 10 건"},
    "clone_min_frames": {"kind": "생성측정", "src": "순간이동 출발·복귀는 떨어진 프레임 둘뿐 — 3 프레임 연속이면 복제 (ds_007)",
                         "feature": ("mmsi_split_run", "SPOOF_POSITION_JUMP", "max", "ge")},
    "static_callsign_min": {"kind": "논리", "src": "국적 모순 호출부호 1건이면 모순(정의)"},
    "static_change_window": {"kind": "설계값", "src": "24 시간 칸"},
    "static_distinct_min": {"kind": "논리", "src": "한 배는 트랜스폰더 2대까지 → 선명·치수 2가지까지 정상, 3 이상 모순. 목적지는 제외(항차마다 바뀜) — 코디네이터 ⑤ (옛 4 는 실해역 최대 3 → 폐기)",
                            "feature": ("static_name_n", "SPOOF_STATIC_DATA", "max", "ge")},
    "ch_pair_min": {"kind": "설계값", "src": "유실 없는 쌍 ≥ 20 일 때만 배 단위 판정 (동결 R5 설계값)"},
    "ch_same_share": {"kind": "설계값", "src": "같은 채널 쌍 비율 ≥ 0.3 (동결 R5 기본값 — 수신 유실과 무관)",
                      "feature": ("lossless_same_ch_rate", "CH_ALTERNATION_FAIL", "max", "ge")},
    "land_ratio": {"kind": "생성측정", "src": "fix_v5 진짜 육지 배 최소 52%, 조작 좌표 배는 그보다 낮다 → 0.6",
                   "feature": ("on_land_rate", "ON_LAND", "max", "gt")},
    "vdo_tol_s": {"kind": "생성측정", "src": "ds_006 진짜 송신 VDM↔VDO 최대 4 ms, 사칭 최소 24 ms → 10 ms"},
    "station_pos_km": {"kind": "설계값", "src": "Msg 4 좌표 ↔ 등록 좌표 2 km",
                       "feature": ("station_pos_km", "SPOOF_BASE_STATION", "row", "ge")},
    "m20_min_n": {"kind": "설계값", "src": "그 국 Msg 20 ≥ 20건일 때만 배치 대조 (코디네이터 ④)"},
    "m20_rare_max_count": {"kind": "설계값", "src": "그 국에서 ≤ 2건만 나온 배치 = 드문 배치(사칭 행은 한두 건, 창 = 벌 전체) — 코디네이터 ④ (옛 1% 는 실해역 분포 → 폐기)"},
    "reservation_min_frames": {"kind": "설계값", "src": "Msg 4 없는 Msg 20 ≥ 3 프레임 반복 = 예약 점거 패턴",
                               "feature": ("mmsi_m20_frames", "UNAUTH_CONTROL_MSG", "max", "ge")},
    "sync_min_msgs": {"kind": "설계값", "src": "동기 판정 최소 관측 20"},
    "sync_same_ratio": {"kind": "생성측정", "src": "RESULTS §13 (정밀 99%) — 37.5 배수 비율 ≥ 0.3",
                        "feature": ("sync_mult_rate", "SLOT_MAP_VIOLATION", "max", "ge")},
    "reselect_window": {"kind": "설계값", "src": "t0 이동창 16건"},
    "reselect_rate": {"kind": "생성측정", "src": "RESULTS §13 (정밀 87%) — 고편차 비율 ≥ 0.25",
                      "feature": ("resel_hidev_rate", "SLOT_MAP_VIOLATION", "max", "ge")},
    "promise_window": {"kind": "설계값", "src": "예고 10건 창"},
    "promise_fail_rate": {"kind": "설계값", "src": "창 안 미이행 비율 ≥ 0.5"},
    "timeout_window": {"kind": "설계값", "src": "SOTDMA 행 40건 중심창"},
    "timeout_hi_min_share": {"kind": "논리", "src": "건강한 국은 체인마다 3~7 로 시작 → 가장 짧은 체인(3,2,1,0)도 ≥3 이 1/4. 이 미만이면 재초기화 < 3 (코디네이터 ⑨)",
                             "feature": ("timeout_hi_40", "SLOT_TIMEOUT_BAD", "min", "lt")},
    "ri_table1_status": {"kind": "규격", "src": "M.1371-6 Table 1 정박·계류 ≤3 kn 3 분"},
    "ri_table1_turning": {"kind": "규격", "src": "M.1371-6 Table 1 변침 3⅓·2 s"},
    "asm_rssi_window": {"kind": "생성측정", "src": "asm 엔진용 (코드 목록 밖) — ds_007 F1 1h 55.8 · 24h 73.0"},
    "asm_rssi_db": {"kind": "생성측정", "src": "asm 엔진용 — ds_007 F1 4 dB 73.0 · 6 dB 89.0 · 8 dB 85.4"},
    "asm_rssi_se": {"kind": "통계", "src": "rssi_resid_se 와 같다"},
    "asm_rssi_min_n": {"kind": "설계값", "src": "25행"},
    "asm_pos_tol": {"kind": "설계값", "src": "ASM 행에 붙일 AIS 좌표의 최대 시각 차 2 분"},
}
FORBIDDEN_KIND = "실해역"


def per_ship(T: pd.DataFrame, feat: str, how: str) -> pd.Series:
    x = T[feat].astype(float)
    if feat in MF.LOG1P:
        x = np.expm1(x)
    if how == "row":
        return x.dropna()
    g = x.groupby(T.mmsi)
    if how == "max":
        return g.max().dropna()
    if how == "min":
        return g.min().dropna()
    if how == "p90":
        return g.quantile(0.9).dropna()
    if how == "p50":
        return g.median().dropna()
    if how == "p10":
        return g.quantile(0.1).dropna()
    if how == "absmax":
        return g.apply(lambda s: s.abs().max()).dropna()
    raise ValueError(how)


def q(s: pd.Series) -> dict:
    if len(s) == 0:
        return {"n": 0}
    qs = s.quantile([0.01, 0.1, 0.5, 0.9, 0.99])
    return {"n": int(len(s)), "min": float(s.min()), "p1": float(qs[0.01]), "p10": float(qs[0.1]),
            "p50": float(qs[0.5]), "p90": float(qs[0.9]), "p99": float(qs[0.99]), "max": float(s.max())}


def gap_verdict(normal: pd.Series, bad: pd.Series, value: float, direction: str) -> dict:
    if len(normal) == 0 or len(bad) == 0:
        return {"verdict": "측정 불가", "gap_lo": None, "gap_hi": None}
    if direction in ("gt", "ge"):
        lo, hi = float(normal.quantile(0.99)), float(bad.quantile(0.01))
    else:
        lo, hi = float(bad.quantile(0.99)), float(normal.quantile(0.01))
    inside = lo <= value <= hi if lo <= hi else None
    v = ("두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단" if inside is None
         else ("유지 — 갈림 구간 안" if inside else "검토 — 갈림 구간 밖"))
    return {"verdict": v, "gap_lo": lo, "gap_hi": hi, "value": value, "overlap": lo > hi}


def plot(key: str, feat: str, series: dict, value: float, direction: str) -> Path | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    allv = pd.concat([s for s in series.values() if len(s)])
    if allv.empty:
        return None
    lo, hi = float(allv.quantile(0.001)), float(allv.quantile(0.999))
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        lo, hi = float(allv.min()), float(allv.max() + 1e-9)
    edges = np.linspace(lo, hi, 60)
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    colors = {"ds 정상 배": "#5b8def", "ds 주입 배": "#e5533d", "실해역 전 배(참고)": "#8a8a8a", "실해역 룰 양성 배(참고)": "#f2a93b"}
    for name, s in series.items():
        if len(s):
            ax.hist(s.clip(lo, hi), bins=edges, alpha=0.45, density=True, label=f"{name} (n={len(s)})", color=colors.get(name))
    ax.axvline(value, color="black", ls="--", lw=1.2, label=f"지금 값 {value:g}")
    ax.set_title(f"{key} = {value:g}  ← {feat} ({'크면' if direction in ('gt', 'ge') else '작으면'} 위반)")
    ax.set_xlabel(feat); ax.set_ylabel("밀도"); ax.legend(fontsize=8)
    fig.tight_layout()
    p = AUD / f"{key}.png"
    fig.savefig(p, dpi=110); plt.close(fig)
    return p


def load_tables(names: list[str]) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    parts = []
    for n in names:
        f = OUT / f"ml_table_{n}.parquet"
        if f.exists():
            t = pd.read_parquet(f); t["run"] = n; parts.append(t)
    if not parts:
        raise SystemExit("ds 표가 없다 — build_ml_table.py --name ds008/ds011 먼저")
    ds = pd.concat(parts, ignore_index=True)
    f = OUT / "ml_table_real.parquet"
    real = pd.read_parquet(f) if f.exists() else None
    return ds, real


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tables", default="ds008,ds011")
    ap.add_argument("--no-plots", action="store_true")
    a = ap.parse_args()
    AUD.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    missing = [k for k in R.THRESHOLDS if k not in SOURCES]
    extra = [k for k in SOURCES if k not in R.THRESHOLDS]
    if missing or extra:
        raise SystemExit(f"출처 표와 THRESHOLDS 가 어긋난다 — 출처 없음 {missing} · 문턱 없음 {extra}")
    real_derived = [k for k, v in SOURCES.items() if FORBIDDEN_KIND in v["kind"]]
    if real_derived:
        print(f"✗ 실해역 분포로 정한 문턱이 있다 — 멈춘다: {real_derived}")
        return 2
    ds, real = load_tables(a.tables.split(","))
    lab = ds.truth_msg.fillna("")
    bad_any = set(ds.loc[lab != "", "mmsi"])
    ds_normal = ds[~ds.mmsi.isin(bad_any)]
    print(f"ds 표 {len(ds):,}행 · 배 {ds.mmsi.nunique()} (정상 배 {ds_normal.mmsi.nunique()}) · "
          + (f"실해역 {len(real):,}행 · 배 {real.mmsi.nunique()}" if real is not None else "실해역 표 없음"))
    out = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "tables": a.tables, "thresholds": {}}
    kinds = {}
    md = ["| 문턱 | 값 | 출처 종류 | 근거 | feature(배 통계) | ds 정상 배 p50/p99 | ds 주입 배 p1/p50 | 실해역 p50/p99(참고) | 갈림 구간 | 판단 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for key, val in R.THRESHOLDS.items():
        src = SOURCES[key]
        kinds[src["kind"]] = kinds.get(src["kind"], 0) + 1
        rec = {"value": val, "kind": src["kind"], "source": src["src"]}
        fcell = ncell = bcell = rcell = gcell = verdict = "–"
        if "feature" in src and isinstance(val, (int, float)) and not isinstance(val, bool):
            feat, code, how, direction = src["feature"]
            if feat in ds.columns and f"y_truth__{code}" in ds.columns:
                bad_ships = set(ds.loc[ds[f"y_truth__{code}"] > 0, "mmsi"])
                nrm = per_ship(ds_normal, feat, how)
                bd = per_ship(ds[ds.mmsi.isin(bad_ships)], feat, how)
                series = {"ds 정상 배": nrm, "ds 주입 배": bd}
                rl = pd.Series(dtype=float)
                if real is not None and feat in real.columns:
                    rl = per_ship(real, feat, how)
                    series["실해역 전 배(참고)"] = rl
                    if f"y_rule__{code}" in real.columns:
                        rpos = set(real.loc[real[f"y_rule__{code}"] > 0, "mmsi"])
                        if rpos:
                            series["실해역 룰 양성 배(참고)"] = per_ship(real[real.mmsi.isin(rpos)], feat, how)
                g = gap_verdict(nrm, bd, float(val), direction)
                rec.update(feature=feat, code=code, stat=how, direction=direction,
                           ds_normal=q(nrm), ds_bad=q(bd), real=q(rl), gap=g)
                if not a.no_plots:
                    p = plot(key, feat, series, float(val), direction)
                    rec["plot"] = str(p.relative_to(ROOT)) if p else None
                f3 = lambda v: f"{v:.3g}"      # noqa: E731
                fcell = f"`{feat}` {how}"
                ncell = f"{f3(rec['ds_normal']['p50'])} / {f3(rec['ds_normal']['p99'])}" if rec["ds_normal"].get("n") else "–"
                bcell = f"{f3(rec['ds_bad']['p1'])} / {f3(rec['ds_bad']['p50'])}" if rec["ds_bad"].get("n") else "정답 배 없음"
                rcell = f"{f3(rec['real']['p50'])} / {f3(rec['real']['p99'])}" if rec["real"].get("n") else "–"
                gcell = f"{f3(g['gap_lo'])} ~ {f3(g['gap_hi'])}" if g.get("gap_lo") is not None else "–"
                verdict = g["verdict"]
            else:
                fcell = f"`{feat}` (표에 없음)"
        out["thresholds"][key] = rec
        md.append(f"| `{key}` | {val} | {src['kind']} | {src['src']} | {fcell} | {ncell} | {bcell} | {rcell} | {gcell} | {verdict} |")
    print("\n".join(md))
    out["kinds"] = kinds
    print(f"\n출처 종류 집계: {kinds} · 실해역 분포로 정한 값: 0")
    (AUD / "threshold_audit.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"저장 {AUD / 'threshold_audit.json'} · 그림 {len(list(AUD.glob('*.png')))}장 · {time.time() - t0:.0f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
