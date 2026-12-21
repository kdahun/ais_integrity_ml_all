"""위협 엔진 — 15코드 판정 규칙 (2026-10-09 코드 재정의, 29 → 15).

입력은 `data.load()` 가 만든 한 장의 표다 — 실해역 조회 SQL 의 16개 컬럼에
`sentence_type` · `station_role` 을 더한 것. 호출자가 `status`(항해 상태)·`accuracy`(위치 정확도
비트)를 붙여 주면 쓰고, 없으면 그 근거만 꺼진다(엔진 조회 `data.py` 는 그대로 둔다).
각 규칙은 그 표에서 자기 코드의 양성 행 인덱스를 골라내고, 코드에 딸린 **속성 열**(kind)을 같이 낸다.

## 15코드 (결정 문서 `docs/datagen/2026-10-09-feature-review-decisions.md` §7)

    UNAUTH_CONTROL_MSG       기지국 전용 메시지(4/16/20/22/23)의 주체가 정당하지 않음을 MMSI·등록 목록만으로 아는 경우
                             sender_kind{SHIP_MMSI, UNLISTED_STATION} · ctrl_msg_type · ctrl_pattern{RESERVATION_SQUAT}
    SPOOF_BASE_STATION       등록된 정식 국 MMSI 를 쓴 사칭 — VDO 대조·Msg 4 좌표·Msg 20 배치 (sbs_basis). VDO 없으면 "대조 불가"
    SLOT_FLOOD               프레임당 위치 보고 > 31 (Rr 30 + SI 지터로 넘어오는 1) — SOG·상태 무관 (2026-11-21 사용자 결정, 간격 조건 삭제)
    INTERROGATION_FLOOD      한 국의 프레임당 질의 상한 초과 — 질의 행만(응답 행 라벨 없음)
    REPORT_RATE_FAST         간격이 자기 공칭이 아닌 다른 Table 1 주기(±20%)에 맞음이 창에서 지속
    REPORT_INTERVAL_OFFGRID  간격이 어느 표 주기의 정수배에도 안 맞음(±20%, 180 s 는 ±3 s)
    REPORT_RATE_SLOW         격자 위 정수배 k≥2 — slow_kind{ENV_LOSS, TX_WEAK, CONFIRMED, UNKNOWN}. 위반은 CONFIRMED·TX_WEAK 만
    NAV_INPUT_INVALID        nav_input_kind{STATUS_STUCK, STATUS_UNDEFINED, SOG_NA, POS_DEFAULT} 지속
    SPOOF_POSITION_RSSI      모든 메시지의 (보간) 위치 → 기대 세기 → 잔차, 창 유의성. pos_kind{REPORT, INTERP, ABSENT}
    SPOOF_POSITION_JUMP      실제 이동 거리 > 허용 거리(v_max×Δt×1.2+ε). jump_kind{CLONE, TELEPORT, FROZEN}
    SPOOF_STATIC_DATA        정적 정보 모순 (그대로)
    ON_LAND                  항행수역 격자 밖 (그대로)
    CH_ALTERNATION_FAIL      유실 없는 연속 쌍이 같은 채널 — 배 단위 쌍 ≥ 20·비율 ≥ 0.3
    SLOT_MAP_VIOLATION       slot_map_kind{UTC_SYNC_OFFSET, NUM_MISMATCH, OFFSET_NOT_KEPT, RESELECT_OUT_OF_SI, INTRUSION_VESSEL, INTRUSION_FATDMA}
    SLOT_TIMEOUT_BAD         slot_timeout_kind{NOT_DECREMENTED, REINIT_OUT_OF_RANGE} — 다음 프레임에 배가 들렸을 때만

## 오염 제거 · 우선순위

홍수(SLOT_FLOOD) 배는 초 단위 연사가 붙어 ① 연속 두 점의 함축 속도 폭발 ② 세기 이동창이 몇 초로 좁아져 평평
③ time-out 분포 붕괴 — 이력 기반 규칙은 홍수를 빼고 본다(2026-08-26 라벨 수리 정례, fix_v5 측정으로 리콜 손실 0).
2026-11-21 부터 빼는 범위는 **홍수 프레임의 그 배 행**(flood_exclude_scope="frame") — 옛 방식은 배 전체("ship").
유령(GHOST_FLEET)은 코드에서 빠졌다(결정 문서 §2 — 단일 송신기 지문은 SPOOF_POSITION_RSSI 집단판 feature 로).

"모든 행은 코드 하나"는 **가족 안**에서 배타다(코디네이터 확인 2026-10-09): 보고주기 5코드(FLOOD > 질의 홍수 > 과속 > 격자 밖 > 과소) ·
기지국 메시지 2코드(주체 → 사칭) · 스푸핑(점프 행은 세기 판정에서 뺌, 스푸핑 배는 육지 판정에서 뺌) · 한 코드 안의 kind.
가족이 다른 코드는 한 행에 함께 둘 수 있고, 전역 우선순위(PRIMARY_ORDER)로 `code_primary` 열을 따로 낸다 — 콘솔·지도·집계의 기본 열.

## 문턱

`THRESHOLDS` 에 모아 두고 출처 종류를 `scripts/datagen/audit_thresholds.py` 의 SOURCES 표에 적는다 — 규격 / 통계 기준 /
논리 / 설계값 / 생성 데이터 측정. **실해역 분포로 정한 값은 없다**(지시서 §2).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import on_land

# ── 문턱 ────────────────────────────────────────────────────────────
THRESHOLDS = {
    # ── 규격(ITU-R M.1371-6) — 재지 않는다
    "sync_unit": 37.5,               # 시계 오차 1 s = 37.5 슬롯 (1 프레임 60 s = 2250 슬롯)
    "sync_unit_tol": 4.0,            # 그 배수에서 이만큼 벗어나면 배수로 안 본다 (설계값 ≈ 0.1 s)
    "slot_flood_per_frame": 31,      # 규격 상한: Table 1 최단 2 s → Rr 30, 송신 슬롯은 NS ± 0.1·NI(SI) 안이라 프레임 경계로 1개까지만
                                     #   넘어옴 → 어느 프레임이든 31 이하. 32 이상이면 홍수(DOS). 2026-11-21 사용자 결정(옛 값 30 — 실해역
                                     #   2 s 배가 지터로 31 을 내 거짓 DOS 6척). 실해역 32 이상 3척은 모두 0 kn 에서 2 s 로 보내는 오작동 배
    "flood_exclude_scope": "frame",  # 홍수 오염 제거 범위. "frame" = 홍수 프레임(> 31)의 그 배 행만 이력 규칙에서 뺌 / "ship" = 옛 방식(배 전체).
                                     #   2026-11-21 사용자 결정(B): 한 프레임만 넘친 실해역 오작동 배가 기간 전체 보고주기·점프 검사에서 빠지던 것 해소
    "rate_sub_flood_evidence": True, # 보고주기 가족이 1.6 s 미만 간격도 격자 밖 증거로 셈(어느 Table 1 주기에도 안 맞음 → OFFGRID).
                                     #   2026-11-21 사용자 결정(A): 홍수 간격 갈래를 지운 뒤 '간격만 짧은 배'가 어디에도 안 걸리던 것 해소. False = 옛 방식
    "flood_interval_branch": False,  # 옛 ② "간격 < 1.6 s 가 60건 창의 50 % 이상" 갈래. 2026-11-21 사용자 결정으로 끔 — 간격만 짧은 배
                                     #   (프레임 31 이하)는 DOS 가 아니라 보고주기 가족(FAST/OFFGRID, 위협 5)이 자기 공칭 ±20 % 로 판정
    "flood_dt_s": 2.0,               # Table 1 의 가장 빠른 주기 — 이보다 짧으면 표에 없는 보고율(DOS)
    "flood_dt_tol": 0.2,             # 홍수 경계 여유: 공칭 2 s 배도 SOTDMA 재선택 지터(SI ±10%·NI)로 1.6~2.4 s 를 오간다 → 홍수 증거는
                                     #   2 s × (1 − 0.2) = 1.6 s 미만만 (설계값 = grid_dev 와 같은 비율, 2026-10-09 A2 (d-2) 12-4)
    "table1_periods": (180.0, 10.0, 6.0, 10.0 / 3, 2.0),   # Table 1 Class A 주기(s)
    "timeout_reinit_range": (3, 7),  # 새 슬롯의 time-out 초기값 범위 (§3.3.7.3.2 / Table 16)
    "timeout_window": 40,            # time-out ≥3 비율을 보는 SOTDMA 행 중심창(건, 설계값)
    "timeout_hi_min_share": 0.25,    # 논리: 건강한 국은 체인마다 3~7 로 시작 → 가장 짧은 체인(3,2,1,0)도 ≥3 이 1/4. 이 미만이면 재초기화가 3 미만
    "reselect_dev_rel": 0.2,         # 재선택 허용 = ±0.2·NI (사용자 결정 2026-10-09 — 규격 SI ±0.1·NI 의 2배 여유)
    "grid_dev": 0.2,                 # 정수배 격자 허용 ±20% (SOTDMA 선택구간 ±0.2·NI 와 같은 비율 — 설계값)
    "grid_dev_180_s": 3.0,           # 180 s 주기는 ±3 s 절대 허용 (결정 문서 §2 — 설계값)
    # ── 통계 기준·논리
    "rssi_resid_se": 2.5,            # 평균 잔차가 표준오차의 이 배 이상일 때만 (행 σ≈10 dB, 양측 ≈1.2%)
    "ri_slow_p10": 1.5,              # 창 안 (간격/공칭) p10 ≥ 1.5 — 유실은 최소 간격을 안 늘린다(논리, 격자 1·2배의 중간)
    "txweak_se": 2.5,                # 송신기 약함: 같은 칸·시간 다른 배 대비 이 배 평균 잔차가 SE 의 이 배 이상 낮음(통계 기준)
    # ── 설계값 (창·최소 표본·여유 — 근거는 CHANGES 문턱 표)
    "flood_window": 60,              # 간격 < 2 s 비율을 보는 위치 보고 중심창(건)
    "flood_rate": 0.5,               # …창 안 비율이 이 이상이면 "지속"
    "interrogation_per_frame": 2,    # 한 국이 프레임당 이보다 많이 질의하면 (정상 망은 프레임당 1회 남짓)
    "ri_window": 60,                 # 보고주기 가족의 중심창(건) = 공칭 10 s × 60 = 10 분
    "ri_rate": 0.5,                  # 창 안 해당 비율이 이 이상이면 "지속"
    "segment_gap_s": 1800.0,         # 이보다 긴 공백은 구간(segment) 경계 — 그 간격은 증거에서 뺀다
    "sig_margin_db": 10.0,           # 신호 여유 M = RSSI − 잡음층. 이 미만이면 수신 한계 (동결 룰 설계값, 표준 조항 미확인)
    "sig_margin_min_n": 3,           # 잡음층(같은 수신소·채널·프레임 RSSI−SNR 중앙값)에 필요한 최소 행
    "txweak_ship_min_n": 5,          # 송신기 약함(배 단위) 판정에 필요한 그 배 위치 보고 행 수 — 설계값(2026-10-28 A4 §5-3 ②: 칸·시간 n ≥ 25·칸 2곳을
                                     #   배 전체 잔차 평균 기준으로 바꿈. 약한 배는 수신 자체가 드물어 칸 조건을 못 채웠다. 5 미만이면 SE 가 11 dB 를 넘어 평균이 뜻이 없다)
    "txweak_excludes_rssi": False,   # §5-3 ① 스위치: TX_WEAK 배를 세기 사칭 (A)(B) 경로의 제외 집합으로 먼저 떼나. 2026-10-28 A4 측정(ds_012~014):
                                     #   켜면 RSSI 룰 F1 54.5→55.5 / 48.4→43.4 / 54.2→48.5 (잔차가 음수인 사칭 배 9~17척이 TX_WEAK 로 분류돼 빠짐 —
                                     #   수신소 1곳에서 "약한 송신기"와 "신고보다 먼 곳의 송신기"는 세기만으로 못 가른다), ON_LAND +0.7~2.5.
                                     #   지시서 규칙("나빠지는 코드가 있으면 되돌린다")대로 기본 False — 코디네이터·사용자 결정 항목(잠정)
    "nav_exclude_flood": False,      # 항해 입력 판정에서 홍수 배를 빼나. 2026-10-28 A4: 생성 벌은 한 배가 SLOT_FLOOD 와 NAV_* 를 같이 가질 수 있고
                                     #   (ds_013 7척 2.1만 행) 항해 입력(status·SOG·좌표)은 보고주기와 독립이라 빼지 않는다 — 전(True)엔 NAV 룰 F1 82.5~94.3
    "fatdma_all_pos": True,          # INTRUSION_FATDMA 를 선박 위치 보고 전부(Msg 1·2·3, 홍수 배 포함)에서 보나. 2026-10-30 A6: 예약 칸 송신은 접속 방식·
                                     #   홍수와 무관한 물리적 사실(§A2-3.3.4.3.1) — 전(False = SOTDMA·홍수 제외)엔 ds_016 정답 509행 중 445행이 예약 칸 안인데 60행만 적중
    "cell_deg": 0.01,                # 칸 크기(도) ≈ 1 km
    "nav_run_min": 10.0,             # 항해 입력 이상 "지속" = 연속 이 분 이상 — 생성기 NavInputFix.STOP_SUSTAIN_SEC = 600 s(정박 판정 지속, 코디네이터 2026-10-09 (6))와
                                     #   같은 값: 정상 배도 이 안에서는 상태 0·SOG < 0.5 가 정당하다(§5-3 ③ 2026-10-28 A4 확인 — 생성기 라벨 자체엔 창이 없고 고장 배 전 행)
    "nav_run_reports": 4,            # …이고 연속 보고 이 건 이상 — 10 분을 가장 느린 Table 1 주기 180 s 로 나눈 수(+1). 전 10 건은 정박(180 s) 배에서 30 분을
                                     #   요구해 시간 조건을 덮었다(2026-10-28 A4 §5-3 ③, 설계값: 건수 조건은 2점 구간 방지용이고 시간 조건이 본체)
    "pos_absent_factor": 3.0,        # 위치 미확인 = 공칭 주기의 이 배 동안 위치 보고 0건인데 다른 메시지 송신
    "interp_max_gap_s": 600.0,       # 보간 위치에 쓰는 앞뒤 위치 보고의 최대 시간차(s)
    "absent_window_s": 3600.0,       # 위치 미확인 ①: 이 창(중심 60 분, 설계값) 안에 다른 메시지 ≥ absent_min_msgs 건인데 유효 위치 보고 0건
    "absent_min_msgs": 3,
    "pos_absent_default_run": False, # 좌표 기본값(181/91) 위치 보고 지속을 ABSENT(스푸핑)로 보나 — 2026-11-20 사용자 결정으로 끔(위협 5 NAV_INPUT_INVALID 만).
                                     #   ① 도 위치 보고 메시지(기본값 포함)가 창 안에 0건일 때만. 생성 정답 보정(build_ml_table._add_absent_for_pos_default)도 이 값을 따른다
    "rssi_resid_db": 4.0,            # 평균 잔차 이 dB 이상 (생성 데이터 ds_007 창 비교로 유지)
    "pos_rssi_window": "24h",        # 절대 잔차 창(배 단위 — 가짜 배는 생애 전체가 사칭)
    "pos_rssi_local_window": "1h",   # 자기 중앙값을 뺀 국소 창(진짜 배의 사칭 구간)
    "pos_rssi_abs_path": True,       # (A) 절대 잔차 24 h 경로를 쓰나 — 생성 벌 True. 실해역은 배별 세기 편차(24 h 잔차 중앙값 p5 −13.5 /
                                     #   p95 +11.9 dB)를 A 가 집어 False(B 국소 경로만) — 잠정(코디네이터 2026-10-09, A2 (d-2) 12-1)
    "pos_rssi_min_n": 25,            # 창 안 최소 행 수
    "pos_rssi_station_steps": True,  # (B) 의 "자기 중앙값"·국소 창을 수신소 사건(모든 배 공통 세기 계단) 앞뒤로 따로 — 2026-11-20 사용자 승인 (a).
                                     #   실해역 2026-06-09 21:56 site 1 전 선박 −6~−11 dB 계단이 사칭 오탐 행의 약 71 % 를 만들었다. 계단이 없으면 전과 같다
    "station_step_db": 3.0,          # 수신소 사건 문턱: 10분 공통 잔차의 앞뒤 60분 중앙값 차 (설계값 — 간섭 판정 ΔN 3 dB 와 같은 크기)
    "station_step_bin": "10min",     # 공통 잔차(배별 중앙값 → 배 사이 중앙값) 구간
    "station_step_span": 6,          # 앞뒤 비교 구간 수(6 × 10분 = 60분) — 10분짜리 일시 하강은 사건이 아니다
    "station_step_min_ships": 5,     # 공통 잔차를 낼 최소 배 수
    "txweak_slope_db": 5.0,          # 잠정 설계값(코디네이터 2026-10-09): 잔차~log10(거리) 기울기 |b| ≤ 이 값이면 "거리와 무관"
    "txweak_resid_std_db": 12.0,     # 잠정 설계값: 24 h 창 잔차 표준편차 ≤ 이 값이면 "일정" (행 σ≈10)
    "jump_speed_margin": 1.2,        # 허용 거리 = v_max × Δt × 1.2 + ε (속도 변화·0.1 kn 반올림 여유)
    "jump_eps_dgnss_m": 20.0,        # 두 점 모두 정확도 비트 1(DGNSS <10 m) 이면 ε = 20 m
    "jump_eps_m": 100.0,             # 그 밖 ε = 100 m
    "jump_sog_cap_kn": 60.0,         # SOG 를 알 수 없을 때의 상한 속도
    "jump_sog_recent_s": 600.0,      # …그 전에 쓰는 "최근 실제 속도 중앙값" 창(s) — SOG 가 둘 다 없을 때만
    "jump_stopped_kn": 0.5,          # 두 보고 SOG 가 모두 이 미만이면 "정지 신고" — 허용 속도는 이 값으로
    "jump_anchor_swing_m": 300.0,    # 정지 신고 배의 ε 하한 = 묘박 선회 반경(체인 길이 = 수심 5~7배, 수심 20~50 m) — 설계값, 코디네이터 2026-10-09
    "jump_episode_max_s": 1800.0,    # 먼 행이 복귀(가까운 행) 없이 이 시간을 넘기면 순간이동이 아니라 항적 불연속 — 재앵커, 라벨 없음(설계값 = segment 경계와 같은 30 분)
    "frozen_factor": 0.3,            # 위치 고정 = SOG ≥ 2 kn 인데 이동 < SOG×Δt×0.3 − ε
    "frozen_min_sog_kn": 2.0,
    "frozen_run": 10,                # …연속 보고 이 건 이상
    "clone_min_frames": 3,           # 먼 자리·가까운 자리가 한 프레임에 같이 들리는 프레임이 이 수 이상 연속이면 복제 (ds_007 측정)
    "static_callsign_min": 1,        # 국적이 다른 호출부호 Msg 5 가 이 건수 이상 (정의)
    "static_change_window": "24h",   # Msg 5 내용 가짓수를 세는 칸
    "static_distinct_min": 3,        # …선명·치수가 이 가짓수 이상이면 모순 (논리: 트랜스폰더 2대까지 → 2가지까지 정상. 목적지 제외 — 코디네이터 2026-10-09)
    "ch_pair_min": 20,               # 유실 없는 쌍이 이 수 이상일 때만 배 단위 판정 (동결 R5 설계값)
    "ch_same_share": 0.3,            # …그중 같은 채널 쌍 비율 (동결 R5 기본값)
    "land_ratio": 0.6,               # 그 배 좌표의 이 비율 넘게 격자 밖이면 육지 (fix_v5 생성 데이터 측정)
    "vdo_tol_s": 0.01,               # VDM↔VDO 짝 허용오차(s) — ds_006 진짜 송신 최대 4 ms, 사칭 최소 24 ms
    "station_pos_km": 2.0,           # Msg 4 좌표가 등록 좌표에서 이만큼 벗어나면 재원 불일치
    "m20_min_n": 20,                 # 그 국 Msg 20 이 이 수 이상일 때만 배치 대조
    "m20_rare_max_count": 2,         # …그 국에서 이 건수 이하로만 나온 배치 = 드문 배치(사칭 행은 한두 건, 창 = 벌 전체) — 코디네이터 승인 2026-10-09
    "reservation_min_frames": 3,     # Msg 4 없는 Msg 20 이 이 프레임 수 이상 반복되면 예약 점거 패턴
    "sync_min_msgs": 20,             # 동기 오차 판정에 필요한 최소 관측
    "sync_same_ratio": 0.3,          # 차이가 37.5 배수인 비율 (RESULTS §13 생성 데이터)
    "reselect_window": 16,           # 고편차 비율을 보는 t0 이동창(건)
    "reselect_rate": 0.25,           # 창 안 고편차 비율
    "promise_window": 10,            # 예고 이행 비율을 보는 예고 창(건)
    "promise_fail_rate": 0.5,        # …창 안 미이행 비율
    # ── 공칭 주기 해석 스위치
    "ri_table1_status": True,        # 정박·계류(status 1·5) & SOG ≤ 3 kn → 공칭 180 s
    "ri_table1_turning": True,       # 변침(선수 30 s 원형 평균에서 5° 초과) → 공칭 3⅓·2 s
    # ── ASM 사칭(asm 엔진이 호출, SPOOF_ASM_RSSI 는 코드 목록 밖 — SPOOF_POSITION_RSSI 에 흡수)
    "asm_rssi_window": "24h", "asm_rssi_db": 6.0, "asm_rssi_se": 2.5, "asm_rssi_min_n": 25, "asm_pos_tol": "2min",
}

# 15코드 — 결정 문서 §7 표 순서. 이 순서가 콘솔·표의 기본 순서다.
CODES = [
    "UNAUTH_CONTROL_MSG",
    "SPOOF_BASE_STATION",
    "SLOT_FLOOD",
    "INTERROGATION_FLOOD",
    "REPORT_RATE_FAST",
    "REPORT_INTERVAL_OFFGRID",
    "REPORT_RATE_SLOW",
    "NAV_INPUT_INVALID",
    "SPOOF_POSITION_RSSI",
    "SPOOF_POSITION_JUMP",
    "SPOOF_STATIC_DATA",
    "ON_LAND",
    "CH_ALTERNATION_FAIL",
    "SLOT_MAP_VIOLATION",
    "SLOT_TIMEOUT_BAD",
]
# 코드에 딸린 속성 열 — 판정 표에 같이 나온다 (학습 feature 금지 — 정답 유도 열)
ATTR_COLS = ["sender_kind", "ctrl_msg_type", "ctrl_pattern", "sbs_basis", "slow_kind", "nav_input_kind",
             "pos_kind", "group_kind", "jump_kind", "slot_map_kind", "slot_timeout_kind", "slot_timeout_basis"]
ATTR_OF_CODE = {
    "UNAUTH_CONTROL_MSG": ("sender_kind", "ctrl_msg_type", "ctrl_pattern"),
    "SPOOF_BASE_STATION": ("sbs_basis",),
    "REPORT_RATE_SLOW": ("slow_kind",),
    "NAV_INPUT_INVALID": ("nav_input_kind",),
    "SPOOF_POSITION_RSSI": ("pos_kind", "group_kind"),
    "SPOOF_POSITION_JUMP": ("jump_kind",),
    "SLOT_MAP_VIOLATION": ("slot_map_kind",),
    "SLOT_TIMEOUT_BAD": ("slot_timeout_kind", "slot_timeout_basis"),
}
# REPORT_RATE_SLOW 의 네 갈래 중 위반인 것
SLOW_VIOLATION_KINDS = ("CONFIRMED", "TX_WEAK")
# 전역 우선순위 — 한 행에 코드가 여럿이면 code_primary 는 이 순서의 첫 코드 (영향 H → M → L, 같은 등급 안은 §7 순서)
PRIMARY_ORDER = [
    "UNAUTH_CONTROL_MSG", "SLOT_FLOOD", "INTERROGATION_FLOOD",                       # H
    "SPOOF_BASE_STATION", "SPOOF_POSITION_JUMP", "SPOOF_POSITION_RSSI", "SPOOF_STATIC_DATA",
    "ON_LAND",                                                                     # M
    "SLOT_MAP_VIOLATION", "SLOT_TIMEOUT_BAD", "CH_ALTERNATION_FAIL",               # L ㉠ (CH 는 2026-10-12 사용자 확정으로 3→5)
    "REPORT_RATE_FAST", "REPORT_INTERVAL_OFFGRID", "REPORT_RATE_SLOW", "NAV_INPUT_INVALID",   # L ㉡
]
assert sorted(PRIMARY_ORDER) == sorted(CODES)

# 기지국 전용 메시지. 선박이 쏘면 권한 없는 송신이다 (16 = 할당 명령)
BASE_ONLY_MSG = (4, 16, 20, 22, 23)
# 질의 계열 — 상대의 응답 슬롯을 태우는 것이 목적인 공격에 쓰인다
QUERY_MSG = (6, 10, 12, 15)
# 그 질의에 대한 응답 (라벨하지 않는다 — 피해자 국의 행. feature 참고용)
RESPONSE_MSG = (7, 11, 13)
# 기지국 MMSI 는 00MID**** — 앞 두 자리가 0 이라 정수로는 8자리 이하가 된다
SHIP_MMSI_MIN = 10_000_000
POS_MSG = (1, 2, 3)
SOTDMA_MSG = (1, 2)
KOREA_MID = (440, 441)


def is_base_format(mmsi: pd.Series) -> pd.Series:
    """해안국 형식 MMSI(00 + MID 201~775 + 4자리)인가. MMSI 0(무효)은 MID 범위로 걸러진다."""
    mid = mmsi // 10_000
    return (mmsi < SHIP_MMSI_MIN) & mid.between(201, 775)


def _empty(df: pd.DataFrame) -> pd.Series:
    return pd.Series(False, index=df.index)


def _attr(df: pd.DataFrame) -> pd.Series:
    return pd.Series(pd.NA, index=df.index, dtype="object")


def _vdm(df: pd.DataFrame) -> pd.Series:
    """무선 수신본만. VDO 는 유선 사본이라 "무선으로 관측된 송신"이 아니다."""
    if "sentence_type" not in df.columns:
        return pd.Series(True, index=df.index)
    return df.sentence_type.fillna("VDM") == "VDM"


def _valid_coord(df: pd.DataFrame) -> pd.Series:
    """좌표가 있고 기본값(181/91)이 아니다."""
    return df.lat.between(-90, 90) & df.lon.between(-180, 180)


def _pos_rows(df: pd.DataFrame) -> pd.Series:
    """선박 위치 보고(1/2/3) 중 좌표가 있는 VDM 행."""
    return df.msg_type.isin(POS_MSG) & _valid_coord(df) & _vdm(df)


def _ship_pos(df: pd.DataFrame) -> pd.Series:
    """선박 형식 MMSI 의 위치 보고 VDM 행(좌표 유무 무관)."""
    return df.msg_type.isin(POS_MSG) & (df.mmsi >= SHIP_MMSI_MIN) & _vdm(df)


def _roll(s: pd.Series, key: pd.Series, w: int, fn: str = "mean", min_periods: int | None = None,
          q: float | None = None) -> pd.Series:
    """키별 건수 중심 이동창."""
    mp = min_periods if min_periods is not None else max(2, w // 2)

    def f(x):
        r = x.rolling(w, min_periods=mp, center=True)
        return r.quantile(q) if fn == "quantile" else getattr(r, fn)()
    return s.groupby(key, sort=False).transform(f)


def _runs(flag: pd.Series, key: pd.Series) -> pd.Series:
    """키 안에서 flag 가 True 로 이어진 구간의 id (False 행은 -1). 입력은 키·시간 정렬."""
    brk = (key != key.shift()) | (flag != flag.shift())
    rid = brk.cumsum()
    return rid.where(flag, -1)


# ════════════════════════════════════════════════════════════════════
# 위협 2 · DOS — 홍수 (가장 먼저 — 다른 규칙의 제외 집합)
# ════════════════════════════════════════════════════════════════════
def flood_dt_lo(thr: dict) -> float:
    """홍수 간격 경계 = Table 1 최단 주기 2 s 에서 지터 여유(flood_dt_tol)를 뺀 값(1.6 s). 보고주기 가족도 같은 경계를 쓴다 —
    [1.6, 2.0) s 는 홍수 증거가 아니라 '2 s 표 주기에 맞음'(공칭 2 s 배는 정상, 그 밖은 REPORT_RATE_FAST)."""
    return float(thr["flood_dt_s"]) * (1.0 - float(thr["flood_dt_tol"]))


def slot_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """프레임당 위치 보고 > 31 — SOG·상태 무관 (2026-11-21 사용자 결정. 옛 정의: 간격 < 2 s 지속 **또는** > Rr 30, 결정 문서 §2).

    ① 프레임당: 그 국이 그 프레임에서 낸 <b>위치 보고</b> 수가 Rr 30 을 넘으면 그 프레임의 행 전부(전 메시지).
       채널을 나눠 세지 않는다 — 규격의 Rr 은 한 국이 프레임 전체에서 쓸 수 있는 슬롯 수다. 질의·기지국 메시지는
       세지 않는다(질의 홍수·가짜 국은 각자 코드).
    ② (flood_interval_branch=True 일 때만, 기본 끔) 지속: 위치 보고 간격 < 2 s × (1 − flood_dt_tol) = 1.6 s 인 비율이 60건 중심창에서 0.5 이상이면 그 창의 위치 보고 행.
       공칭 2 s 배(SOG > 23 kn)도 SOTDMA 재선택 지터로 간격이 1.6~2.4 s 를 오가므로 2 s 를 글자대로 쓰면 정상 고속 배가 걸린다
       (개발자 B 발견, 2026-10-09 A2 (d-2) 12-4). ±20% 는 격자 허용(grid_dev)과 같은 비율.
    25 kn 배의 2 s 는 정상, 1 s 는 홍수. 정박 배의 2 s 는 홍수가 아니라 과속(REPORT_RATE_FAST).
    """
    isp = df.msg_type.isin(POS_MSG).astype(int)
    n = isp.groupby([df.mmsi, df.frame]).transform("sum")
    out = n > thr["slot_flood_per_frame"]
    m = _ship_pos(df)
    d = df[m].sort_values(["mmsi", "vsi_time"])
    if len(d) and thr.get("flood_interval_branch", False):
        dt = d.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
        fast = pd.Series(np.where(dt.notna(), (dt < flood_dt_lo(thr)).astype(float), np.nan), index=d.index)
        rate = _roll(fast, d.mmsi, thr["flood_window"])
        out.loc[d.index[rate.notna() & (rate >= thr["flood_rate"])]] = True
    return out


def interrogation_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 국이 한 프레임에서 질의(6/10/12/15)를 상한 넘게 보낸다 — 질의 행만 (응답 행은 피해자 국의 것, 라벨 없음)."""
    q = df.msg_type.isin(QUERY_MSG) & _vdm(df)
    out = _empty(df)
    if not q.any():
        return out
    n = df[q].groupby(["mmsi", "frame"])["msg_type"].transform("size")
    out.loc[n.index[n > thr["interrogation_per_frame"]]] = True
    return out


# ════════════════════════════════════════════════════════════════════
# 위협 1 · 비인가 제어  /  위협 3 · 정식 국 사칭
# ════════════════════════════════════════════════════════════════════
def unauth_control_msg(df: pd.DataFrame, thr: dict, wl: pd.DataFrame | None) -> tuple[pd.Series, dict]:
    """기지국 전용 메시지의 주체가 정당하지 않음을 MMSI·등록 목록만으로 아는 경우 — 결정적 (결정 문서 §1·§4).

        SHIP_MMSI          선박 형식 MMSI(≥ 1천만)의 Msg 4/16/20/22/23
        UNLISTED_STATION   기지국 형식 MMSI 인데 화이트리스트에 없거나 adjacent=0 — 관할 밖 국의 전파는 이 수신소에
                           닿지 않으므로 들리는 것 자체가 증거(사용자 결정 2026-09-30). 화이트리스트가 없으면 끈다.
                           실해역 덕팅으로 깨질 수 있어 세기·SNR 을 보조 근거(feature)로 같이 기록한다.
        ctrl_pattern       RESERVATION_SQUAT = Msg 4 없이 Msg 20 을 ≥ N 프레임 반복(예약 점거 — 승격 규칙으로 DOS 로 올릴 자리)

    VDO 없이 판정할 수 있어 실해역에서도 판정한다.
    """
    base_msg = df.msg_type.isin(BASE_ONLY_MSG) & _vdm(df)
    ship = base_msg & (df.mmsi >= SHIP_MMSI_MIN)
    unlisted = _empty(df)
    if wl is not None:
        ok = set(wl.mmsi[wl.adjacent == 1])
        unlisted = base_msg & is_base_format(df.mmsi) & ~df.mmsi.isin(ok)
    hit = ship | unlisted
    sender = _attr(df)
    sender[ship] = "SHIP_MMSI"
    sender[unlisted] = "UNLISTED_STATION"
    mtype = _attr(df)
    mtype[hit] = [str(int(x)) for x in df.loc[hit, "msg_type"]]      # 속성은 전부 문자열(parquet 왕복에서 16.0 이 되지 않게)
    pattern = _attr(df)
    if hit.any():
        h = df[hit]
        n4 = h[h.msg_type == 4].groupby("mmsi").size()
        f20 = h[h.msg_type == 20].groupby("mmsi")["frame"].nunique()
        squat = set(f20.index[(f20 >= thr["reservation_min_frames"]) & (n4.reindex(f20.index).fillna(0) == 0)])
        if squat:
            r = hit & (df.msg_type == 20) & df.mmsi.isin(squat)
            pattern[r] = "RESERVATION_SQUAT"
    return hit, {"sender_kind": sender, "ctrl_msg_type": mtype, "ctrl_pattern": pattern}


def _vdo_match(df: pd.DataFrame, thr: dict) -> pd.Series:
    """기지국 메시지 VDM 행의 VDO 대조 — 1 짝 있음 / 0 그 국 VDO 는 있는데 짝 없음 / NaN 그 국 VDO 없음(대조 불가).

    진짜 해안국은 무선(VDM)과 운영국 사본(VDO)이 1:1 로 남는다. 사칭 송신기는 VDM 만 남긴다.
    VDO 는 유선이라 VSI 가 없어 슬롯으로는 못 맞춘다 — (mmsi, msg_type) 별로 시각이 가장 가까운 것을 허용오차 안에서 짝짓는다.
    실해역 수집에는 VDO 가 아예 없다 → 전부 NaN(대조 불가), 사칭이 아니다.
    """
    out = pd.Series(np.nan, index=df.index)
    if "sentence_type" not in df.columns:
        return out
    base = df[(df.mmsi < SHIP_MMSI_MIN) & df.msg_type.isin(BASE_ONLY_MSG)]
    vdo = base[base.sentence_type == "VDO"]
    if vdo.empty:
        return out
    vdm = base[(base.sentence_type == "VDM") & base.mmsi.isin(set(vdo.mmsi))]
    if vdm.empty:
        return out
    left = vdm[["mmsi", "msg_type", "vsi_time"]].reset_index().sort_values("vsi_time")
    right = vdo[["mmsi", "msg_type", "vsi_time"]].sort_values("vsi_time").assign(vdo_time=lambda x: x.vsi_time)
    for c in ("mmsi", "msg_type"):
        left[c] = left[c].astype("int64"); right[c] = right[c].astype("int64")
    hit = pd.merge_asof(left, right[["mmsi", "msg_type", "vsi_time", "vdo_time"]], on="vsi_time",
                        by=["mmsi", "msg_type"], tolerance=pd.Timedelta(seconds=thr["vdo_tol_s"]), direction="nearest")
    out.loc[hit["index"].to_numpy()] = hit.vdo_time.notna().astype(float).to_numpy()
    return out


def _station_pos_mismatch(df: pd.DataFrame, wl: pd.DataFrame, thr: dict) -> pd.Series:
    """Msg 4 가 방송한 국 좌표가 화이트리스트 좌표에서 `station_pos_km` 이상 벗어났다."""
    from .rssi import haversine_km
    ref = wl.dropna(subset=["lat", "lon"]).set_index("mmsi")[["lat", "lon"]]
    m = (df.msg_type == 4) & df.mmsi.isin(ref.index) & _vdm(df) & _valid_coord(df)
    out = _empty(df)
    if not m.any():
        return out
    d = df[m]
    r = ref.reindex(d.mmsi)
    km = haversine_km(d.lat.values, d.lon.values, r.lat.values, r.lon.values)
    out.loc[d.index[km >= thr["station_pos_km"]]] = True
    return out


def _m20_layout_key(m20: pd.DataFrame) -> pd.Series:
    """Msg 20 한 건의 예약 배치 = 예약된 <b>절대 슬롯 집합</b>(펼친 것). offset 은 송신 슬롯 기준 상대값."""
    cols = [f"{c}{i}" for i in (1, 2, 3, 4) for c in ("offset", "number", "increment")]
    vals = m20[["vsi_slot"] + cols].to_numpy(dtype=float)

    def one(row):
        slot = row[0]
        if np.isnan(slot):
            return ""
        got = set()
        for i in range(4):
            o, n, inc = row[1 + 3 * i: 4 + 3 * i]
            if np.isnan(o) or np.isnan(n) or n <= 0:
                continue
            start = int(slot + o) % 2250
            inc = 0 if np.isnan(inc) else int(inc)
            reps = range(0, 2250, inc) if inc > 0 else (0,)
            for k in reps:
                for j in range(int(n)):
                    got.add((start + k + j) % 2250)
        return ",".join(map(str, sorted(got)))

    return pd.Series([one(r) for r in vals], index=m20.index)


def _m20_layout_mismatch(df: pd.DataFrame, m20: pd.DataFrame | None, wl: pd.DataFrame, thr: dict) -> pd.Series:
    """이 국의 Msg 20 예약 배치가 그 국에서 드물게(≤ `m20_rare_max_count` 건)만 나온다 — 재원 불일치.

    실해역 기지국은 예약 배치를 여럿 돌려 쓴다("최빈 배치와 다르면 사칭"이면 통째로 걸린다). 사칭 행은 한 국의
    한두 건이므로, 그 국의 Msg 20 이 `m20_min_n` 건 이상일 때 건수가 아주 적은 배치만 본다(설계값 — 실해역 분포 아님).
    """
    out = _empty(df)
    if m20 is None or m20.empty:
        return out
    ok_mmsi = set(wl.mmsi[wl.adjacent == 1])
    m = m20[m20.mmsi.isin(ok_mmsi)].copy()
    if m.empty:
        return out
    m["key"] = _m20_layout_key(m)
    cnt = m.groupby(["mmsi", "key"])["key"].transform("size")
    tot = m.groupby("mmsi")["key"].transform("size")
    rare = m[(cnt <= thr["m20_rare_max_count"]) & (tot >= thr["m20_min_n"])]
    if rare.empty:
        return out
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    bad = set(map(tuple, rare[key].astype(object).values))
    rows = df[(df.msg_type == 20) & df.mmsi.isin(set(rare.mmsi))]
    tup = pd.Series(list(map(tuple, rows[key].astype(object).values)), index=rows.index)
    out.loc[tup.index[tup.isin(bad)]] = True
    return out


def spoof_base_station(df: pd.DataFrame, thr: dict, wl: pd.DataFrame | None,
                       ctx: dict) -> tuple[pd.Series, dict, dict]:
    """등록된 정식 국(adjacent=1) MMSI 를 쓴 사칭 — 세 근거 중 하나면 위반 (결정 문서 §4).

        VDO   같은 국의 VDO 에 짝이 없는 VDM (VDO 로그가 있는 국만 — 없으면 "대조 불가" VDO_NA)
        POS   Msg 4 좌표가 화이트리스트에서 ≥ 2 km
        M20   Msg 20 배치가 그 국에서 드문 배치

    세기 근거(RSSI 잔차)는 룰에서 뺀다 — ML 입력(rssi_resid·snr_resid 등)으로만(결정 문서 §1-1 3~6).
    반환: (판정, 속성 {sbs_basis}, 근거별 판정 dict). 목록 밖 국은 UNAUTH_CONTROL_MSG 몫이다.
    """
    vm = _vdo_match(df, thr)
    parts = {"VDO": vm == 0}
    if wl is not None:
        parts["POS"] = _station_pos_mismatch(df, wl, thr)
        parts["M20"] = _m20_layout_mismatch(df, ctx.get("msg20"), wl, thr)
    target = is_base_format(df.mmsi) & df.msg_type.isin(BASE_ONLY_MSG) & _vdm(df)
    if wl is not None:
        target &= df.mmsi.isin(set(wl.mmsi[wl.adjacent == 1]))
    hit = _empty(df)
    basis = _attr(df)
    for name, p in parts.items():
        p = p & target
        hit |= p
        basis[p] = basis[p].fillna("").astype(str).map(lambda s, n=name: (s + "+" + n) if s else n)
    # 대조 불가 — 정식 국 행인데 그 국 VDO 가 없다(실해역 전부). 위반이 아니라 "VDO 근거 없음" 표시
    na = target & vm.isna() & ~hit
    basis[na] = "VDO_NA"
    return hit, {"sbs_basis": basis}, parts


# ════════════════════════════════════════════════════════════════════
# 위협 5 · 보고주기 가족 (Table 1 을 지키는가) — 공칭·변침
# ════════════════════════════════════════════════════════════════════
def _turning_flag(d: pd.DataFrame) -> pd.Series:
    """변침 중 — 동결 룰베이스 `logic.enrich_vessel` 과 같은 식. 선수(511=없음)가 있으면 선수, 없으면
    SOG > 2 kn 일 때 침로(360=없음). 30 s 원형 평균(closed=left)과 5° 넘게 다르면 변침. d 는 (mmsi, vsi_time) 정렬."""
    hdg = d.heading.astype(float) if "heading" in d.columns else pd.Series(np.nan, index=d.index)
    cog = d.course.astype(float) if "course" in d.columns else pd.Series(np.nan, index=d.index)
    spd = d.speed.astype(float)
    proxy = np.where(hdg.notna() & (hdg != 511), hdg,
                     np.where(cog.notna() & (cog != 360.0) & (spd > 2) & (spd < 102.0), cog, np.nan))
    out = pd.Series(False, index=d.index)
    rad = np.radians(proxy)
    sn, cs = pd.Series(np.sin(rad), index=d.index), pd.Series(np.cos(rad), index=d.index)
    pos_of = {ix: i for i, ix in enumerate(d.index)}
    gkey = ["site_id", "mmsi"] if "site_id" in d.columns else ["mmsi"]      # 수신소가 여럿이면 수신소마다 시간순
    for _, g in d.groupby(gkey, sort=False):
        g = g.sort_values("vsi_time", kind="stable")
        t = pd.DatetimeIndex(g.vsi_time.to_numpy())
        ss = pd.Series(sn.loc[g.index].to_numpy(), index=t).rolling("30s", closed="left").mean().to_numpy()
        cc = pd.Series(cs.loc[g.index].to_numpy(), index=t).rolling("30s", closed="left").mean().to_numpy()
        avg = np.degrees(np.arctan2(ss, cc)) % 360
        pv = proxy[[pos_of[ix] for ix in g.index]]
        dd = np.abs((pv - avg + 180) % 360 - 180)
        out.loc[g.index] = np.where(np.isnan(dd), False, dd > 5.0)
    return out


def table1_nominal(d: pd.DataFrame, thr: dict) -> np.ndarray:
    """ITU-R M.1371-6 Table 1 (Class A) 공칭 보고주기(s). d 는 (mmsi, vsi_time) 정렬 위치 보고 행.

        정박·계류(status 1·5) & (SOG ≤ 3 kn 또는 속도 없음) → 180
        정박·계류 & SOG > 3                                  → 10
        SOG ≤ 14 (또는 속도 없음)                            → 10, 변침 3⅓
        SOG ≤ 23                                             → 6,  변침 2
        > 23                                                 → 2
    장비가 <b>보고한</b> status·SOG 로 판정한다(트랜스폰더는 자기 입력값으로 Table 1 을 적용 — 결정 문서 §3).
    SOG 미상(102.3) → 10 s(동결 룰 둘 다 같은 해석, 표준 조항 미확인). 상태 15(미정의) → 항행 중.
    """
    sog = d.speed.astype(float)
    no_speed = sog.isna() | (sog >= 102.0) | (sog < 0)
    use_status = bool(thr.get("ri_table1_status", True)) and "status" in d.columns
    anchored = d.status.isin((1, 5)) if use_status else pd.Series(False, index=d.index)
    turning = _turning_flag(d) if thr.get("ri_table1_turning", True) else pd.Series(False, index=d.index)
    conds = [anchored & (no_speed | (sog <= 3)), anchored,
             (no_speed | (sog <= 14)) & turning, no_speed | (sog <= 14),
             (sog <= 23) & turning, sog <= 23]
    choices = [180.0, 10.0, 10.0 / 3, 10.0, 2.0, 6.0]
    return np.select(conds, choices, default=2.0)


def rate_inputs(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None) -> pd.DataFrame:
    """보고주기 가족의 공통 입력 — 선박 형식 위치 보고 VDM 행(수신소별), (mmsi, vsi_time) 정렬.

    열: dt(직전 간격) · nominal · ratio · k(반올림 배수) · on_grid(자기 공칭 정수배 ±20%, 180 s 는 ±3 s) ·
        alt_match(자기 공칭보다 빠른 다른 Table 1 주기 ±20% 에 맞음, dt ≥ 2 s) · exempt(증거에서 빼는 행:
        Msg 2 할당 구간·그 다음 행·segment 경계·첫 행) · pos_default(좌표 기본값)
    """
    m = _ship_pos(df)
    if exclude_mmsi:
        m &= ~df.mmsi.isin(exclude_mmsi)
    cols = ["mmsi", "msg_type", "vsi_time", "frame", "speed", "heading", "course", "lat", "lon",
            "vsi_rssi", "vsi_snr", "channel", "site_id"] + (["status"] if "status" in df.columns else [])
    d = df.loc[m, cols].copy()
    # 수신소가 여럿이면 수신소마다 따로 — 같은 송신을 두 수신소가 들으면 간격이 0 이 된다
    key = ["site_id", "mmsi"] if "site_id" in d.columns else ["mmsi"]
    d = d.sort_values(key + ["vsi_time"], kind="stable")
    d["_key"] = d[key].astype(str).agg("/".join, axis=1) if len(key) > 1 else d.mmsi.astype(str)
    if d.empty:
        return d
    d["dt"] = d.groupby("_key")["vsi_time"].diff().dt.total_seconds()
    d["nominal"] = table1_nominal(d, thr)
    d["ratio"] = d.dt / d.nominal
    d["k"] = np.round(d.ratio)
    tol = np.where(d.nominal >= 180.0, thr["grid_dev_180_s"] / d.nominal, thr["grid_dev"])
    d["grid_dev"] = (d.ratio - d.k).abs()
    d["on_grid"] = (d.k >= 1) & (d.grid_dev <= tol)
    # 자기 공칭보다 빠른 다른 표 주기에 맞음(±20%) — 1.6 s(= 2 s − 지터 여유) 미만은 홍수 영역
    alt = pd.Series(False, index=d.index)
    step = pd.Series(0, index=d.index, dtype="int64")
    periods = sorted(thr["table1_periods"], reverse=True)
    for p in periods:
        hitp = (d.dt >= flood_dt_lo(thr)) & ((d.dt - p).abs() <= thr["grid_dev"] * p) & (p < d.nominal * (1 - thr["grid_dev"]))
        alt |= hitp
        # 몇 단계 빠른가 — 공칭에서 p 까지 표 주기 수
        nstep = pd.Series([sum(1 for q in periods if p < q <= n) for n in d.nominal.to_numpy()], index=d.index)
        step = step.where(~hitp, nstep)
    d["alt_match"] = alt
    d["fast_step"] = step
    prev_msg2 = d.groupby("_key")["msg_type"].shift() == 2
    d["exempt"] = (d.dt.isna() | (d.msg_type == 2) | prev_msg2 | (d.dt > thr["segment_gap_s"]) | (d.dt <= 0))
    d["pos_default"] = ~_valid_coord(d)
    return d


def _offgrid_window(d: pd.DataFrame, thr: dict) -> pd.Series:
    """자기 공칭 격자 밖(k≥1 정수배 ±20% 가 아님)인 간격의 비율이 60건 창에서 ≥ 0.5 — "표를 안 지키는 창".
    1.6 s 미만 간격도 증거(rate_sub_flood_evidence, 2026-11-21 — 옛: dt ≥ 1.6 s 만, 그 아래는 홍수 몫이었다).

    FAST 와 OFFGRID 는 같은 창을 나눠 갖는다 — 창 안에서 행마다 다른 표 주기에 맞으면 FAST, 아니면 OFFGRID
    (옛 벌의 0.2~0.4배 주입은 절반이 표 주기 밖이라 둘로 갈려 떨어진다 — 2026-10-09 코디네이터 ⑧).
    """
    bad = ~d.on_grid & ((d.dt >= flood_dt_lo(thr)) | bool(thr.get("rate_sub_flood_evidence", True)))
    x = pd.Series(np.where(d.exempt, np.nan, bad.astype(float)), index=d.index)
    rate = _roll(x, d._key, thr["ri_window"])
    return rate.notna() & (rate >= thr["ri_rate"]) & bad & ~d.exempt


def report_rate_fast(d: pd.DataFrame, thr: dict) -> pd.Series:
    """표를 안 지키는 창 안에서 간격이 자기 공칭이 아닌 <b>다른 Table 1 주기</b>(±20%)에 맞는 행 — 과속 설정.

    "공칭×0.5 미만"(옛 RI_DIST_BAD)은 두 단계 이상 빠름만 잡고 10→6 s, 6→3⅓ s 를 놓쳤다(결정 문서 §2).
    변침(공칭이 3⅓·2 로 바뀜)·Msg 16 할당 구간(Msg 2 행)·segment 경계는 증거에서 뺀다.
    """
    return _offgrid_window(d, thr) & d.alt_match


def report_interval_offgrid(d: pd.DataFrame, thr: dict) -> pd.Series:
    """표를 안 지키는 창 안에서 간격이 자기 공칭 정수배에도 다른 표 주기에도 안 맞는 행(±20%, 180 s 는 ±3 s) — 보고주기 부적합."""
    return _offgrid_window(d, thr) & ~d.alt_match


def _noise_floor(df: pd.DataFrame, thr: dict) -> pd.Series:
    """같은 수신소·채널·프레임의 잡음층 = 다른 배들 (RSSI − SNR) 중앙값 (동결 룰 `_signal_margin` 과 같은 식)."""
    keys = [c for c in ("site_id", "channel", "frame") if c in df.columns]
    nf = (df.vsi_rssi.astype(float) - df.vsi_snr.astype(float))
    g = nf.groupby([df[k] for k in keys])
    med = g.transform("median")
    n = g.transform("count")
    return med.where(n >= thr["sig_margin_min_n"])


def _cell(lat: pd.Series, lon: pd.Series, deg: float) -> pd.Series:
    return (np.floor(lat / deg).astype("Int64").astype(str) + "," + np.floor(lon / deg).astype("Int64").astype(str))


def txweak_ships(d: pd.DataFrame, thr: dict, ctx: dict) -> set:
    """송신기 약함 배(TX_WEAK, 배 단위 판정) — 2026-10-28 A4 §5-3 후보 ②(코디네이터 채택, 잠정).

    잔차 r = 관측 RSSI − 기대 RSSI(site 1 거리 모델; 모델은 전 배 보고의 로그거리 구간 중앙값이라 정상 배 기준선이다).
    같은 칸(0.01°)·시간에 다른 배가 3척 이상 있으면 그 칸·시간의 배별 평균 중앙값(환경 기준선)을 뺀다 — 전과 같은 "다른 배 대비".
    배(MMSI)마다 <b>입력 창 전체</b>(생성 벌 = 24 h)의 위치 보고 행 평균 m, 행 수 n 으로
        m ≤ −rssi_resid_db(4 dB)  이고  m ≤ −txweak_se(2.5) × σ/√n (σ = rssi.NOISE_STD_DB 10 dB)  이고  n ≥ txweak_ship_min_n(5)
    이면 그 배. 전(2026-10-09): 칸·시간마다 n ≥ 25 · 2.5 SE · 서로 다른 칸 2곳 — 약한 배는 수신이 드물어(배당 7~300행) 조건을 못 채워
    ds_015 룰 TX_WEAK F1 2.6 이었다(A2 CHANGES §5-1). 4 dB·2.5 SE 는 세기 사칭 룰(spoof_position_rssi)과 같은 두 문턱(설계값).
    반환: MMSI(int) 집합. 거리 모델이 없으면 빈 집합.
    """
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if d.empty or model is None or site is None:
        return set()
    from .rssi import NOISE_STD_DB, residual
    ok = _valid_coord(d) & d.vsi_rssi.notna() & ((d.site_id == 1) if "site_id" in d.columns else True)
    if not ok.any():
        return set()
    r = pd.Series(np.nan, index=d.index)
    r.loc[ok] = residual(d.loc[ok, "lat"], d.loc[ok, "lon"], d.loc[ok, "vsi_rssi"], site[0], site[1], model)
    cell = _cell(d.lat.astype(float), d.lon.astype(float), thr["cell_deg"]).where(_valid_coord(d))
    hour = d.vsi_time.dt.floor("h")
    rr = pd.DataFrame({"cell": cell, "hour": hour, "mmsi": d.mmsi, "r": r}).dropna(subset=["cell", "r"])
    if rr.empty:
        return set()
    per = rr.groupby(["cell", "hour", "mmsi"])["r"].mean().reset_index()
    env = per.groupby(["cell", "hour"])["r"].agg(["median", "size"]).reset_index()
    env = env[env["size"] >= 3].rename(columns={"median": "env_med"})
    rr = rr.merge(env[["cell", "hour", "env_med"]], on=["cell", "hour"], how="left")
    rr["r_adj"] = rr["r"] - rr["env_med"].fillna(0.0)
    ship = rr.groupby("mmsi")["r_adj"].agg(["mean", "size"])
    se = NOISE_STD_DB / np.sqrt(ship["size"])
    weak = ship[(ship["size"] >= thr["txweak_ship_min_n"]) & (ship["mean"] <= -thr["rssi_resid_db"])
                & (ship["mean"] <= -thr["txweak_se"] * se)]
    return {int(m) for m in weak.index}


def report_rate_slow(d: pd.DataFrame, df: pd.DataFrame, thr: dict, ctx: dict,
                     txweak_mmsi: set | None = None) -> tuple[pd.Series, pd.Series]:
    """격자 위 정수배 k ≥ 2 가 창에서 지속 → 네 갈래(slow_kind) (결정 문서 §2-1). 위반은 CONFIRMED·TX_WEAK 만.

        값: 신호 여유 M = 행 RSSI − 같은 수신소·채널·프레임 잡음층(다른 배들 RSSI−SNR 중앙값) · 습성 p10 = 창 안 (간격/공칭) p10 ·
            창 = 60건 중심 · 칸 = 0.01°(≈1 km) × 1 시간.
        ENV_LOSS    창 평균 M < 10 dB 이고 같은 칸·시간 다른 배들의 M 중앙값도 < 10 dB      — 위반 아님(지도 환경 지표)
        TX_WEAK     배 단위 — `txweak_ships`(입력 창 전체 잔차 평균 ≤ −4 dB · ≤ −2.5 SE · n ≥ 5, 칸·시간 환경 기준선 뺌)   — 위협 5 ㉠
                    (2026-10-28 A4 §5-3 ②로 칸·시간 n ≥ 25·칸 2곳 조건을 교체. 그 전 정의는 txweak_ships docstring)
                    <b>배의 속성</b>이라 조건을 만족한 배의 위치 보고 행 전부에 붙인다(창 안 행만이 아니라 — 코디네이터 2026-10-09 저녁,
                    UTC_SYNC_OFFSET 과 같은 배 단위. 정답(생성기 TX_WEAK = 그 배 전 행)과 입도가 같다)
        CONFIRMED   창 평균 M ≥ 10 dB 이고 p10 ≥ 1.5                                            — 위협 5 ㉡ 설정
        UNKNOWN     그 밖(M ≥ 10 인데 p10 < 1.5, 잡음층·표본 없음)                              — 보류
    지배 배수 몫·창 SNR 15 는 생성 데이터 분포라 룰 조건에서 뺐다(ML 입력으로만).
    txweak_mmsi: detect_all 이 미리 구한 TX_WEAK 배 집합(세기 사칭 룰과 공유). None 이면 여기서 구한다.
    """
    kind = pd.Series(pd.NA, index=d.index, dtype="object")
    hit = pd.Series(False, index=d.index)
    if d.empty:
        return hit, kind
    slow = (d.k >= 2) & d.on_grid
    x = pd.Series(np.where(d.exempt, np.nan, slow.astype(float)), index=d.index)
    rate = _roll(x, d._key, thr["ri_window"])
    ratio = d.ratio.where(~d.exempt & d.dt.notna())
    p10 = _roll(ratio, d._key, thr["ri_window"], "quantile", min_periods=10, q=0.10)
    win = rate.notna() & (rate >= thr["ri_rate"])
    # (win 이 비어도 TX_WEAK 는 배 단위라 계속 — 아래 txweak_ships)
    # 신호 여유 M — 잡음층은 수신소 전체 행(전 배)에서
    nf = _noise_floor(df, thr).reindex(d.index)
    M = d.vsi_rssi.astype(float) - nf
    Mw = _roll(M, d._key, thr["ri_window"], min_periods=10)
    # 칸·시간 환경 — 같은 칸·시간 다른 배들의 M 중앙값(배별 평균의 중앙값, 다른 배 ≥ 2)
    cell = _cell(d.lat.astype(float), d.lon.astype(float), thr["cell_deg"]).where(_valid_coord(d))
    hour = d.vsi_time.dt.floor("h")
    ch = pd.DataFrame({"cell": cell, "hour": hour, "mmsi": d.mmsi, "M": M}).dropna(subset=["cell", "M"])
    ship_m = ch.groupby(["cell", "hour", "mmsi"])["M"].mean().reset_index()
    env = ship_m.groupby(["cell", "hour"])["M"].agg(["median", "size"]).reset_index()
    env = env[env["size"] >= 2].rename(columns={"median": "env_M"})      # 다른 배가 있어야 환경을 말할 수 있다
    cm = pd.DataFrame({"cell": cell, "hour": hour}).merge(env[["cell", "hour", "env_M"]], on=["cell", "hour"], how="left")
    env_M = pd.Series(cm.env_M.to_numpy(), index=d.index)
    # 송신기 약함 — 배 단위(txweak_ships). detect_all 이 넘겨주면 그대로(세기 사칭 룰의 제외 집합과 같은 집합)
    tx = txweak_ships(d, thr, ctx) if txweak_mmsi is None else txweak_mmsi
    m_lo = Mw < thr["sig_margin_db"]
    env_lo = env_M < thr["sig_margin_db"]
    k_tx = d.mmsi.isin(tx)                                # 배 단위 — 그 배의 위치 보고 행 전부(창 무관)
    k_env = win & m_lo & env_lo & ~k_tx
    k_conf = win & (Mw >= thr["sig_margin_db"]) & (p10 >= thr["ri_slow_p10"]) & ~k_tx
    k_unk = win & ~k_env & ~k_tx & ~k_conf
    kind[k_env] = "ENV_LOSS"
    kind[k_tx] = "TX_WEAK"
    kind[k_conf] = "CONFIRMED"
    kind[k_unk] = "UNKNOWN"
    hit = kind.isin(SLOW_VIOLATION_KINDS).fillna(False).astype(bool)
    return hit, kind


# ════════════════════════════════════════════════════════════════════
# 위협 5 ㉡ · 항해 입력 이상
# ════════════════════════════════════════════════════════════════════
def nav_input_invalid(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None) -> tuple[pd.Series, pd.Series]:
    """입력 자체가 실제와 다른 것 — 네 종류가 "지속"(연속 ≥ nav_run_min 10 분이고 ≥ nav_run_reports 4 건, 설계값)될 때 (결정 문서 §3).

    10 분은 생성기 NavInputFix.STOP_SUSTAIN_SEC(600 s — 정상 배가 정박 1 로 바뀌기까지 상태 0·SOG<0.5 가 정당한 시간)와 같은 값이고,
    생성기 라벨 자체에는 창이 없다(고장 배의 전 행 · STATUS_STUCK 은 그중 상태 0 ∧ SOG<0.5 행) — 2026-10-28 A4 §5-3 ③ 확인.
    홍수 배를 빼지 않는다(thr["nav_exclude_flood"]=False, 2026-10-28 A4): 항해 입력은 보고주기와 독립이고 생성 벌은 한 배가 둘을 같이 가진다.

        POS_DEFAULT       좌표 기본값(181/91) 지속
        SOG_NA            SOG 미상(102.3) 지속
        STATUS_UNDEFINED  상태 15(미정의) 지속
        STATUS_STUCK      상태 0(항행 중)인데 SOG < 0.5 지속
    우선순위는 위 순서. 보고주기 판정은 장비가 보고한 값으로 하므로 이 코드와 겹치지 않는다.
    """
    hit, kind = _empty(df), _attr(df)
    m = _ship_pos(df)
    if exclude_mmsi:
        m &= ~df.mmsi.isin(exclude_mmsi)
    if "status" not in df.columns or not m.any():
        return hit, kind
    d = df.loc[m, ["mmsi", "vsi_time", "speed", "status", "lat", "lon"] + (["site_id"] if "site_id" in df.columns else [])]
    key = ["site_id", "mmsi"] if "site_id" in d.columns else ["mmsi"]
    d = d.sort_values(key + ["vsi_time"], kind="stable")
    k = d[key].astype(str).agg("/".join, axis=1) if len(key) > 1 else d.mmsi.astype(str)
    sog = d.speed.astype(float)
    conds = {
        "POS_DEFAULT": ~_valid_coord(d),
        "SOG_NA": sog.isna() | (sog >= 102.0),
        "STATUS_UNDEFINED": d.status == 15,
        "STATUS_STUCK": (d.status == 0) & (sog < 0.5),
    }
    for name, c in conds.items():
        c = c.fillna(False).astype(bool)
        rid = _runs(c, k)
        g = d.vsi_time.groupby(rid)
        span = (g.transform("max") - g.transform("min")).dt.total_seconds() / 60.0
        n = g.transform("size")
        ok = (rid >= 0) & (span >= thr["nav_run_min"]) & (n >= thr["nav_run_reports"])
        idx = d.index[ok]
        new = idx[kind.loc[idx].isna()]
        kind.loc[new] = name
        hit.loc[idx] = True
    return hit, kind


# ════════════════════════════════════════════════════════════════════
# 위협 3 · 위치 점프 (허용 거리식)
# ════════════════════════════════════════════════════════════════════
def jump_metrics(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None,
                 flood_mmsi: set | None = None) -> pd.DataFrame:
    """선박 위치 보고(좌표 있는 VDM)마다 허용 거리·실제 이동 거리·앵커 판정 (결정 문서 §5-4). 룰과 feature 가 같이 쓴다.

        허용 거리 = v_max × Δt × 1.2 + ε_pos   v_max = 두 보고 SOG 중 큰 값(m/s), ε = 20 m(둘 다 정확도 1) / 100 m
        SOG 없음 → ① 짝의 다른 쪽 SOG ② 그 배 최근 10 분 실제 속도 중앙값(앵커 일치 구간만) ③ 60 kn(상한)
        v_max 에는 0.1 kn 반올림의 반값(0.05 kn)을 더한다. 두 보고가 모두 정지 신고(SOG < 0.5 kn)면
        허용 거리 = 0.5 kn × Δt × 1.2 + max(ε, 300 m) — 300 m 는 묘박 선회 반경(설계값, 코디네이터 2026-10-09 ⑥).
        "SOG 0 인데 그 이상 움직임"은 feature(anchor_drift_m)로만 두고 NAV_INPUT_INVALID 후보로 메모.
        좌표 없음(181/91) → 그 보고는 건너뛰고 다음 좌표 있는 보고와 짝. 홍수 배는 프레임당 한 점.
        앵커 = 마지막으로 "원래 배"로 본 행. 앵커에서 허용 거리 넘게 떨어진 행이 far(라벨 쪽), 앵커는 안 옮긴다.
        공백이 segment 경계(30 분)를 넘으면 앵커를 버리고 다음 좌표 행은 "재출현"(점프 아님, reappear).
        먼 행이 복귀(가까운 행) 없이 `jump_episode_max_s`(30 분)를 넘기면 순간이동(튀고 복귀)이 아니라 항적 불연속이다 —
        그 구간의 far 를 거두고 거기서 재앵커(실해역 항적 재생의 GPS 끊김이 영영 '먼 행'으로 남지 않게).
    반환(index = 그 행): actual_m(직전 좌표 행 대비) · allowed_m · anchor_dist_m · anchor_allowed_m · far · reappear · frozen_pair
    """
    from .rssi import haversine_km
    m = _pos_rows(df) & (df.mmsi >= SHIP_MMSI_MIN)
    if exclude_mmsi:
        m &= ~df.mmsi.isin(exclude_mmsi)
    cols = ["mmsi", "vsi_time", "frame", "lat", "lon", "speed"] + [c for c in ("accuracy", "status", "site_id") if c in df.columns]
    d = df.loc[m, cols].copy()
    key = ["site_id", "mmsi"] if "site_id" in d.columns else ["mmsi"]
    d = d.sort_values(key + ["vsi_time"], kind="stable")
    if flood_mmsi:
        fl = d.mmsi.isin(flood_mmsi)
        d = pd.concat([d[~fl], d[fl].drop_duplicates(subset=key + ["frame"])]).sort_values(key + ["vsi_time"], kind="stable")
    out = pd.DataFrame(index=d.index)
    for c in ("actual_m", "allowed_m", "anchor_dist_m", "anchor_allowed_m"):
        out[c] = np.nan
    out["far"] = False
    out["reappear"] = False
    out["frozen_pair"] = False
    if d.empty:
        return out
    kn2ms = 1852.0 / 3600.0
    lat, lon = d.lat.to_numpy(float), d.lon.to_numpy(float)
    t = d.vsi_time.to_numpy("datetime64[ns]").astype("int64") / 1e9
    sog = d.speed.astype(float).to_numpy()
    sog = np.where((sog >= 102.0) | (sog < 0), np.nan, sog)
    acc = d.accuracy.astype(float).to_numpy() if "accuracy" in d.columns else np.full(len(d), np.nan)
    nominal = table1_nominal(d, thr) if "status" in d.columns else np.full(len(d), 10.0)
    kk = (d[key].astype(str).agg("/".join, axis=1) if len(key) > 1 else d.mmsi.astype(str)).to_numpy()
    starts = np.r_[0, np.flatnonzero(kk[1:] != kk[:-1]) + 1, len(d)]
    actual = np.full(len(d), np.nan); allowed = np.full(len(d), np.nan)
    adist = np.full(len(d), np.nan); aallow = np.full(len(d), np.nan)
    far = np.zeros(len(d), bool); reap = np.zeros(len(d), bool); frz = np.zeros(len(d), bool)
    cap = thr["jump_sog_cap_kn"]

    half_lsb = 0.05                                  # SOG 는 0.1 kn 단위 — 반올림 반값

    def vmax(i, j, hist_v):
        a, b = sog[i], sog[j]
        if np.isnan(a) and np.isnan(b):
            return (hist_v if hist_v is not None else cap) + half_lsb
        v = max(x for x in (a, b) if not np.isnan(x))
        if v < thr["jump_stopped_kn"]:                # 정지 신고 — 허용 속도는 0.5 kn
            v = thr["jump_stopped_kn"]
        return v + half_lsb

    def eps(i, j):
        e = thr["jump_eps_dgnss_m"] if (acc[i] == 1 and acc[j] == 1) else thr["jump_eps_m"]
        a, b = sog[i], sog[j]
        known = [x for x in (a, b) if not np.isnan(x)]
        stopped = bool(known) and all(x < thr["jump_stopped_kn"] for x in known)
        return max(e, thr["jump_anchor_swing_m"]) if stopped else e

    for s, e in zip(starts[:-1], starts[1:]):
        a = s                                   # 앵커 행
        recent: list[tuple[float, float]] = []  # (시각, 실제 속도 kn) — SOG 없을 때의 대체
        episode: list[int] = []                 # 지금 열린 먼 구간의 행들
        for i in range(s + 1, e):
            dt_prev = t[i] - t[i - 1]
            dist_prev = haversine_km(lat[i], lon[i], lat[i - 1], lon[i - 1]) * 1000.0
            actual[i] = dist_prev
            hv = None
            recent = [(tt, v) for tt, v in recent if t[i] - tt <= thr["jump_sog_recent_s"]]
            if recent:
                hv = float(np.median([v for _, v in recent]))
            v = vmax(i, i - 1, hv)
            allowed[i] = v * kn2ms * max(dt_prev, 0.0) * thr["jump_speed_margin"] + eps(i, i - 1)
            # 위치 고정 쌍 — SOG ≥ 2 kn 인데 거의 안 움직임
            if not np.isnan(sog[i]) and sog[i] >= thr["frozen_min_sog_kn"] and dt_prev > 0:
                frz[i] = dist_prev < sog[i] * kn2ms * dt_prev * thr["frozen_factor"] - eps(i, i - 1)
            # 앵커 대비
            dt_a = t[i] - t[a]
            if dt_a > thr["segment_gap_s"] and not episode:
                # 오래 안 보이다 나타남(구간 경계) — 앵커를 버린다(재출현, 점프 아님)
                reap[i] = True
                a = i
                recent = []
                continue
            da = haversine_km(lat[i], lon[i], lat[a], lon[a]) * 1000.0
            va = vmax(i, a, hv)
            al = va * kn2ms * max(dt_a, 0.0) * thr["jump_speed_margin"] + eps(i, a)
            adist[i] = da; aallow[i] = al
            if da > al:
                far[i] = True
                episode.append(i)
                if t[i] - t[episode[0]] > thr["jump_episode_max_s"]:
                    # 복귀 없이 너무 오래 — 항적 불연속. 구간의 far 를 거두고 여기서 재앵커
                    for j in episode:
                        far[j] = False
                    reap[episode[0]] = True
                    episode = []
                    a = i
                    recent = []
            else:
                a = i
                episode = []
                if dt_prev >= 1.0:                    # 앵커 일치 행만 "실제 속도" 이력에 넣는다(복제·순간이동 행 제외)
                    recent.append((t[i], dist_prev / dt_prev / kn2ms))
    out["actual_m"] = actual; out["allowed_m"] = allowed
    out["anchor_dist_m"] = adist; out["anchor_allowed_m"] = aallow
    out["far"] = far; out["reappear"] = reap; out["frozen_pair"] = frz
    out["mmsi"] = d.mmsi.to_numpy(); out["frame"] = d.frame.to_numpy()
    out["_key"] = kk
    return out


def spoof_position_jump(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None,
                        flood_mmsi: set | None = None) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """실제 이동 거리 > 허용 거리 — jump_kind {CLONE 두 자리 교대 / TELEPORT 튀고 복귀 / FROZEN 위치 고정} (결정 문서 §5-4).

    라벨은 원래 궤적(앵커)에서 벗어난 행에만 — 복제에서 진짜 배 행까지 걸리지 않게. 복귀 행은 원래 궤적 위라 라벨하지 않는다.
    CLONE = 먼 행과 가까운 행이 같은 프레임에 함께 들리는 프레임이 ≥ 3 연속인 배의 먼 행. 그 밖의 먼 행은 TELEPORT.
    FROZEN = SOG ≥ 2 kn 인데 이동 < SOG×Δt×0.3 − ε 인 쌍이 ≥ 10 건 연속(설계값).
    반환: (판정, jump_kind, jump_metrics 표)
    """
    hit, kind = _empty(df), _attr(df)
    J = jump_metrics(df, thr, exclude_mmsi, flood_mmsi)
    if J.empty:
        return hit, kind, J
    far = J[J.far]
    if len(far):
        both = J.groupby(["_key", "frame"])["far"].agg(["any", "all"])
        split = both[both["any"] & ~both["all"]].reset_index().sort_values(["_key", "frame"])
        clone_keys: set = set()
        if len(split):
            brk = (split._key != split._key.shift()) | (split.frame - split.frame.shift() != pd.Timedelta(minutes=1))
            run = split.groupby(brk.cumsum())["frame"].transform("size")
            clone_keys = set(split._key[run >= thr["clone_min_frames"]])
        is_clone = far._key.isin(clone_keys)
        kind.loc[far.index[is_clone]] = "CLONE"
        kind.loc[far.index[~is_clone]] = "TELEPORT"
        hit.loc[far.index] = True
    # 위치 고정 — 먼 행이 아닌 행에서 연속 쌍
    fz = J.frozen_pair & ~J.far
    if fz.any():
        rid = _runs(fz, J._key)
        n = rid.groupby(rid).transform("size")
        idx = J.index[(rid >= 0) & (n >= thr["frozen_run"])]
        kind.loc[idx] = "FROZEN"
        hit.loc[idx] = True
    return hit, kind, J


# ════════════════════════════════════════════════════════════════════
# 위협 3 · 위치 사칭(세기) — 모든 메시지
# ════════════════════════════════════════════════════════════════════
def interp_positions(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None) -> pd.DataFrame:
    """선박 형식 MMSI 의 모든 VDM 행에 위치를 붙인다 — 위치 보고는 자기 좌표, 그 밖은 앞뒤 위치 보고의 시간 보간.

    반환(index = 행): lat_i · lon_i · pos_kind{REPORT, INTERP, ABSENT} · pos_gap_s(가장 가까운 유효 위치 보고와의 시간차) ·
    nominal(그 배의 마지막 상태로 본 공칭). ABSENT = 그 배의 <b>송신 자체</b>가 위치를 숨긴 경우만 —
    ① 60 분 중심창(설계값; 공칭 3배짜리 짧은 창은 수신 유실과 구분이 안 된다) 안에 다른 메시지가 ≥ 3건 들렸는데 유효 위치 보고가
    0건인 그 메시지들 ② 좌표 기본값(181/91) 위치 보고가 공칭 3배(상태 모르면 180 s × 3) 넘게 이어지는 구간의 모든 행.
    짧은 수신 공백은 단일 수신소에서 유실과 못 가르므로 ABSENT 로 보지 않는다(2026-10-09 코디네이터 ⑦ — 글자대로면 정상 배
    Msg 5 의 10% 가 걸렸다).
    보간은 앞뒤 둘 다 `interp_max_gap_s` 안일 때, 한쪽만 있으면 그 쪽 좌표.
    """
    m = (df.mmsi >= SHIP_MMSI_MIN) & _vdm(df)
    if exclude_mmsi:
        m &= ~df.mmsi.isin(exclude_mmsi)
    cols = ["mmsi", "msg_type", "vsi_time", "lat", "lon", "speed"] + [c for c in ("status", "site_id") if c in df.columns]
    d = df.loc[m, cols].copy()
    key = ["site_id", "mmsi"] if "site_id" in d.columns else ["mmsi"]
    d = d.sort_values(key + ["vsi_time"], kind="stable")
    out = pd.DataFrame(index=d.index)
    out["lat_i"] = np.nan; out["lon_i"] = np.nan
    out["pos_kind"] = pd.Series(pd.NA, index=d.index, dtype="object")
    out["pos_gap_s"] = np.nan
    if d.empty:
        return out
    k = d[key].astype(str).agg("/".join, axis=1) if len(key) > 1 else d.mmsi.astype(str)
    isrep = d.msg_type.isin(POS_MSG) & _valid_coord(d)
    tsec = d.vsi_time.to_numpy("datetime64[ns]").astype("int64") / 1e9
    # 위치 보고 행의 공칭(상태·SOG) → 그 배의 마지막 위치 보고 공칭을 다른 행에 전파
    nom = pd.Series(np.nan, index=d.index)
    P = d[isrep]
    if len(P):
        nom.loc[P.index] = table1_nominal(P, thr) if "status" in P.columns else 10.0
    nom = nom.groupby(k).ffill().groupby(k).bfill().fillna(180.0)
    rep_t = pd.Series(np.where(isrep, tsec, np.nan), index=d.index)
    rep_lat = d.lat.where(isrep).astype(float); rep_lon = d.lon.where(isrep).astype(float)
    g = lambda s: s.groupby(k)      # noqa: E731
    pt, plat, plon = g(rep_t).ffill(), g(rep_lat).ffill(), g(rep_lon).ffill()
    nt, nlat, nlon = g(rep_t).bfill(), g(rep_lat).bfill(), g(rep_lon).bfill()
    gp = tsec - pt.to_numpy(); gn = nt.to_numpy() - tsec
    gap = np.fmin(np.where(np.isnan(gp), np.inf, gp), np.where(np.isnan(gn), np.inf, gn))
    out.loc[isrep, "lat_i"] = d.lat[isrep].astype(float); out.loc[isrep, "lon_i"] = d.lon[isrep].astype(float)
    out.loc[isrep, "pos_kind"] = "REPORT"
    out.loc[isrep, "pos_gap_s"] = 0.0
    other = ~isrep
    out.loc[other, "pos_gap_s"] = np.where(np.isinf(gap[other.to_numpy()]), np.nan, gap[other.to_numpy()])
    # ① 60 분 중심창에 다른 메시지 ≥3건·유효 위치 보고 0건 ② 좌표 기본값 위치 보고가 공칭 3배 넘게 이어진 구간(그 사이 다른 메시지 포함)
    half = thr["absent_window_s"] / 2.0
    n_rep_w = np.zeros(len(d)); n_oth_w = np.zeros(len(d))
    kk = k.to_numpy(); starts = np.r_[0, np.flatnonzero(kk[1:] != kk[:-1]) + 1, len(d)]
    old_absent = thr.get("pos_absent_default_run", True)
    # 2026-11-20 사용자 결정: 좌표 기본값 위치 보고는 "위치를 보낸 것"으로 센다 — ① 은 위치 보고 메시지 자체가 없을 때만.
    # (전: 기본값 위치 보고도 '유효 위치 보고 아님'으로 세어 GPS 미연결 배가 ① 로도 ABSENT 가 됐다)
    rep_cnt = isrep if old_absent else d.msg_type.isin(POS_MSG)
    rep_arr = rep_cnt.to_numpy(); oth_arr = (~rep_cnt).to_numpy()
    for s0, e0 in zip(starts[:-1], starts[1:]):
        tt = tsec[s0:e0]
        lo = np.searchsorted(tt, tt - half, side="left"); hi = np.searchsorted(tt, tt + half, side="right")
        cr = np.concatenate([[0], np.cumsum(rep_arr[s0:e0])]); co = np.concatenate([[0], np.cumsum(oth_arr[s0:e0])])
        n_rep_w[s0:e0] = cr[hi] - cr[lo]; n_oth_w[s0:e0] = co[hi] - co[lo]
    n_rep = pd.Series(n_rep_w, index=d.index); n_oth = pd.Series(n_oth_w, index=d.index)
    pos_default = d.msg_type.isin(POS_MSG) & ~_valid_coord(d)
    run_flag = pos_default | other                       # 유효 위치 보고가 아닌 행이 이어지는 구간
    rid = _runs(run_flag, k)
    span = pd.Series(tsec, index=d.index).groupby(rid).transform(lambda x: x.max() - x.min())
    has_default = pos_default.groupby(rid).transform("any")
    absent_run = (rid >= 0) & has_default & (span > thr["pos_absent_factor"] * nom)
    if old_absent:
        absent = (other & (n_rep == 0) & (n_oth >= thr["absent_min_msgs"])) | absent_run
    else:
        # ② 끔: 좌표 기본값 지속은 위치 미확인(스푸핑)이 아니라 위협 5 장비 설정·오작동 — NAV_INPUT_INVALID(POS_DEFAULT) 만 남는다
        absent = (~rep_cnt) & (n_rep == 0) & (n_oth >= thr["absent_min_msgs"])
    out.loc[absent, "pos_kind"] = "ABSENT"
    inter = other & ~absent
    if inter.any():
        gpi, gni = gp[inter.to_numpy()], gn[inter.to_numpy()]
        okp = ~np.isnan(gpi) & (gpi <= thr["interp_max_gap_s"])
        okn = ~np.isnan(gni) & (gni <= thr["interp_max_gap_s"])
        w = np.where(okp & okn, gpi / np.maximum(gpi + gni, 1e-9), np.where(okp, 0.0, np.where(okn, 1.0, np.nan)))
        la = (1 - w) * plat[inter].to_numpy() + w * nlat[inter].to_numpy()
        lo = (1 - w) * plon[inter].to_numpy() + w * nlon[inter].to_numpy()
        # 한쪽만 있을 때 nan 과의 곱을 피한다
        la = np.where(okp & okn, la, np.where(okp, plat[inter].to_numpy(), nlat[inter].to_numpy()))
        lo = np.where(okp & okn, lo, np.where(okp, plon[inter].to_numpy(), nlon[inter].to_numpy()))
        out.loc[inter, "lat_i"] = la; out.loc[inter, "lon_i"] = lo
        out.loc[inter, "pos_kind"] = np.where(np.isnan(la), pd.NA, "INTERP")
    out["nominal"] = nom
    out["_key"] = k
    return out


def _window_offset(r: pd.Series, key: pd.Series, t: pd.Series, window: str, min_n: int, thr: dict,
                   sigma: float) -> pd.Series:
    """키별 시간 중심 이동창의 평균 잔차가 문턱·유의성을 넘는 행."""
    res = []
    for _, g in r.groupby(key, sort=False):
        s = pd.Series(g.to_numpy(), index=pd.DatetimeIndex(t.loc[g.index].to_numpy()))
        roll = s.rolling(window, center=True)
        mean, n = roll.mean(), roll.count()
        se = sigma / np.sqrt(n)
        bad = ((mean.abs() >= thr["rssi_resid_db"]) & (mean.abs() >= thr["rssi_resid_se"] * se) & (n >= min_n))
        res.append(pd.Series(bad.to_numpy(), index=g.index))
    return pd.concat(res) if res else pd.Series(dtype=bool)


def station_segments(rc: pd.Series, key: pd.Series, t: pd.Series, thr: dict) -> tuple[pd.Series, list]:
    """수신소 사건(모든 배가 같이 세지거나 약해진 계단)으로 시간을 나눈 구간 번호 — 2026-11-20 사용자 승인 (a).

    공통 잔차 c(10분) = 배별(자기 중앙값을 뺀 잔차의) 중앙값 → 배 사이 중앙값 (배 수 ≥ station_step_min_ships).
    경계 i 의 크기 = median(c[i : i+span]) − median(c[i−span : i]). |크기| ≥ station_step_db 이고 앞뒤 60분 안에서 가장 큰 곳을
    사건으로 본다. 한 배의 사칭은 배 하나만 움직이므로 배 사이 중앙값에 남지 않는다. 반환 (구간 번호, 사건 목록) — 사건이 없으면 전부 0.
    """
    seg = pd.Series(0, index=rc.index, dtype="int64")
    if rc.empty:
        return seg, []
    tb = pd.DatetimeIndex(t.to_numpy()).floor(thr["station_step_bin"])
    per = pd.DataFrame({"v": rc.to_numpy(), "k": key.to_numpy(), "tb": tb}).groupby(["tb", "k"]).v.median()
    g = per.groupby(level=0)
    c = g.median()[g.size() >= thr["station_step_min_ships"]].sort_index()
    span = int(thr["station_step_span"])
    if len(c) < 2 * span:
        return seg, []
    v = c.to_numpy()
    size = np.full(len(v), np.nan)
    for i in range(span, len(v) - span + 1):
        size[i] = np.median(v[i:i + span]) - np.median(v[i - span:i])
    cand = np.flatnonzero(np.abs(np.nan_to_num(size)) >= thr["station_step_db"])
    steps = []
    for i in cand:
        lo, hi = max(span, i - span), min(len(v) - span, i + span)
        if np.abs(size[i]) >= np.nanmax(np.abs(size[lo:hi + 1])) and (not steps or i - steps[-1][0] > span):
            steps.append((i, float(size[i])))
    if not steps:
        return seg, []
    cuts = np.array([c.index[i] for i, _ in steps], dtype="datetime64[ns]")
    seg[:] = np.searchsorted(cuts, tb.to_numpy().astype("datetime64[ns]"), side="right")
    return seg, [{"time": str(c.index[i]), "step_db": round(s, 2)} for i, s in steps]


def txweak_profile(r: pd.Series, dist_km: pd.Series, key: pd.Series) -> pd.DataFrame:
    """배(키)별 잔차 요약 — 평균·표준편차·잔차~log10(거리) 기울기. 송신기 약함(거리와 무관하게 일정·음수) 가르기용."""
    rows = []
    for kk, g in r.groupby(key, sort=False):
        x = np.log10(np.clip(dist_km.loc[g.index].to_numpy(float), 0.1, None))
        y = g.to_numpy(float)
        ok = np.isfinite(x) & np.isfinite(y)
        slope = float(np.polyfit(x[ok], y[ok], 1)[0]) if ok.sum() >= 10 and np.ptp(x[ok]) > 0.05 else np.nan
        rows.append({"key": kk, "mean": float(np.nanmean(y)), "std": float(np.nanstd(y)), "slope": slope, "n": int(ok.sum())})
    return pd.DataFrame(rows).set_index("key") if rows else pd.DataFrame(columns=["mean", "std", "slope", "n"])


def spoof_position_rssi(df: pd.DataFrame, thr: dict, ctx: dict, exclude_mmsi: set | None = None,
                        drop: pd.Series | None = None, txweak_mmsi: set | None = None) -> tuple[pd.Series, dict]:
    """모든 메시지의 (보간) 위치로 기대 세기를 내고 잔차가 체계적으로 어긋나면 위치 사칭 (결정 문서 §5-2).

        잔차 = 관측 RSSI − 기대 RSSI(위치, site 1 거리 모델). 행 σ≈10 dB 라 창 유의성으로 본다.
        (A) 절대 잔차 24 h 중심창 평균 |m| ≥ 4 dB · ≥ 2.5 SE · n ≥ 25   — 가짜 배(생애 전체가 사칭)
        (B) 그 배의 평소 잔차 중앙값을 뺀 1 h 국소창 — 같은 문턱             — 진짜 배의 사칭 구간
        A ∪ B 가 위반(코디네이터 확인 2026-10-09). pos_kind ABSENT(공칭 3배 동안 위치 보고 0건인데 다른 메시지)는 확정.
        thr["pos_rssi_abs_path"]=False 면 (B) 만 — 실해역(배별 세기 편차가 커서 A 가 정상 배 418척을 집는다, A2 (d-2) 12-1).
        txweak_mmsi(thr["txweak_excludes_rssi"] 가 켜졌을 때 detect_all 이 넘김): <b>TX_WEAK 배(`txweak_ships`, 배 단위 판정)를 세기 경로
        (A)(B) 의 제외 집합으로 먼저 뗀다</b> — 2026-10-28 A4 §5-3 ①. 송신기가 약한 배는 잔차가 늘 음수라 (A) 가 사칭으로 집었다(ds_015 룰
        FP 1.9만 행 전부 TX_WEAK 배, A2 CHANGES §5-1). 그러나 수신소 1곳에서는 "약한 송신기"와 "신고보다 먼 곳의 송신기(잔차 음수인 사칭)"를
        세기만으로 가를 수 없어(ds_012~014 사칭 배 32척 중 9~17척이 잔차 음수) 켜면 RSSI 룰 F1 이 2벌에서 5 p 내린다 → 기본은 끔(THRESHOLDS).
        ABSENT(위치 미확인)는 세기와 무관하므로 그대로 본다. 남는 송신기 약함 후보(24 h 잔차 평균 < 0 · 거리 기울기 |b| ≤ 5 dB/decade ·
        표준편차 ≤ 12 dB — 잠정 설계값)는 전처럼 빼고 REPORT_RATE_SLOW(TX_WEAK) 쪽으로 넘긴다. group_kind 는 feature 로만.
    """
    from .rssi import NOISE_STD_DB, expected_rssi, haversine_km
    hit, kind = _empty(df), _attr(df)
    P = interp_positions(df, thr, exclude_mmsi)
    if P.empty:
        return hit, {"pos_kind": kind, "group_kind": _attr(df), "txweak_candidates": set()}
    kind.loc[P.index] = P.pos_kind
    hit.loc[P.index[P.pos_kind == "ABSENT"]] = True
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if model is None or site is None:
        return hit, {"pos_kind": kind, "group_kind": _attr(df), "txweak_candidates": set()}
    m = P.lat_i.notna() & df.loc[P.index, "vsi_rssi"].notna() & (df.loc[P.index, "site_id"] == 1)
    if drop is not None:
        m &= ~drop.reindex(P.index, fill_value=False)
    if txweak_mmsi:
        m &= ~df.loc[P.index, "mmsi"].isin(txweak_mmsi)       # ① TX_WEAK 배 선제외(세기 경로만)
    Q = P[m]
    txweak: set = set()
    station_steps: list = []
    if len(Q) >= thr["pos_rssi_min_n"]:
        dist = pd.Series(haversine_km(Q.lat_i, Q.lon_i, site[0], site[1]), index=Q.index)
        r = pd.Series(df.loc[Q.index, "vsi_rssi"].astype(float).to_numpy() - expected_rssi(dist, model), index=Q.index)
        t = df.loc[Q.index, "vsi_time"]
        prof = txweak_profile(r, dist, Q._key)
        weak = prof[(prof["mean"] < 0) & (prof["slope"].abs() <= thr["txweak_slope_db"])
                    & (prof["std"] <= thr["txweak_resid_std_db"]) & (prof["n"] >= thr["pos_rssi_min_n"])]
        txweak = set(weak.index)
        keep = ~Q._key.isin(txweak)
        r2, k2, t2 = r[keep], Q._key[keep], t[keep]
        if len(r2):
            if thr.get("pos_rssi_abs_path", True):
                a = _window_offset(r2, k2, t2, thr["pos_rssi_window"], thr["pos_rssi_min_n"], thr, NOISE_STD_DB)
                hit.loc[a.index[a]] = True
            rc = r2 - r2.groupby(k2).transform("median")
            if thr.get("pos_rssi_station_steps", False):
                seg, steps = station_segments(rc, k2, t2, thr)
                if steps:      # 사건이 있을 때만 키를 나눈다 — 없으면 전과 같은 계산
                    k2 = k2 + "#" + seg.astype(str)
                    rc = r2 - r2.groupby(k2).transform("median")
                station_steps = steps
            b = _window_offset(rc, k2, t2, thr["pos_rssi_local_window"], thr["pos_rssi_min_n"], thr, NOISE_STD_DB)
            hit.loc[b.index[b]] = True
    tw_mmsi = {int(k.split("/")[-1]) for k in txweak}
    return hit, {"pos_kind": kind, "group_kind": _attr(df), "txweak_candidates": tw_mmsi, "station_steps": station_steps}


# ════════════════════════════════════════════════════════════════════
# 위협 3 · 정적 정보 · 육지 · 채널 교대
# ════════════════════════════════════════════════════════════════════
# 한국(MID 440·441) 선박인데 호출부호가 <b>다른 나라의 ITU 접두</b>로 시작한다 — 국적 모순.
# 비정규 문자열("300KORE" 등)을 호출부호 칸에 넣는 소형선이 많아, 주요 선적국의 배정 접두(ITU 호출부호 배정표)로
# 시작하는 정규 형식(4~7자)만 본다.
FOREIGN_CALLSIGN_PREFIX = {
    "일본":     tuple(f"J{c}" for c in "ABCDEFGHIJKLMNOPQRS") + ("7J", "7K", "7L", "7M", "7N",
                                                             "8J", "8K", "8L", "8M", "8N"),
    "파나마":   ("H3", "H8", "H9", "HO", "HP", "3E", "3F"),
    "라이베리아": ("A8", "D5", "EL", "5L", "5M", "6Z"),
    "마셜제도": ("V7",),
    "싱가포르": ("9V", "S6"),
    "홍콩":     ("VR",),
    "몰타":     ("9H",),
    "바하마":   ("C6",),
    "그리스":   ("SV", "SW", "SX", "SY", "SZ", "J4"),
    "러시아":   tuple(f"U{c}" for c in "ABCDEFGHI"),
    "중국":     tuple(f"B{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
}


def _norm_text(s: pd.Series) -> pd.Series:
    return (s.fillna("").astype(str).str.upper().str.replace("@", "", regex=False)
            .str.replace(" ", "", regex=False))


def spoof_static_data(df: pd.DataFrame, thr: dict, ctx: dict) -> pd.Series:
    """정적 정보(Msg 5)가 모순된다 — 정적 정보 사칭 (그대로, 결정 문서 §5-3).

        (i)  한국 MID(440·441) 선박의 호출부호가 다른 나라 ITU 접두로 시작한다(정규 형식 4~7자만)
        (ii) 선명·치수(정적 신원 필드) 중 하나가 24시간 안에 `static_distinct_min`(3) 가지 이상의 값을 가진다 —
             한 배는 트랜스폰더 2대까지라 2가지까지 정상, 3 이상 모순(논리). 목적지는 항차마다 바뀌는 운영 정보라
             가짓수 검사에서 뺀다(코디네이터 2026-10-09, feature 로만). 변동 <b>횟수</b>로 세면 두 값을 수백 번 오가는
             배가 걸려 가짓수로 센다. 빈 값·치수 0 은 "정보 없음"
    양성은 그 MMSI 의 위치 보고·Msg 5 전부(배 단위 성격 판정).
    """
    out = _empty(df)
    m5 = ctx.get("msg5")
    if m5 is None or m5.empty:
        return out
    m5 = m5[m5.mmsi >= SHIP_MMSI_MIN].sort_values(["mmsi", "vsi_time"])
    bad = set()
    cs = _norm_text(m5.callsign)
    form = cs.str.match(r"^[A-Z0-9]{4,7}$") & cs.str.match(r"^([A-Z]{2}|[A-Z][0-9]|[0-9][A-Z])")
    prefixes = tuple(p for v in FOREIGN_CALLSIGN_PREFIX.values() for p in v)
    wrong = form & (m5.mmsi // 1_000_000).isin(KOREA_MID) & cs.str.startswith(prefixes)
    cnt = wrong.groupby(m5.mmsi).sum()
    bad |= set(cnt.index[cnt >= thr["static_callsign_min"]])
    first = m5.groupby("mmsi")["vsi_time"].transform("min")
    day = ((m5.vsi_time - first) // pd.Timedelta(thr["static_change_window"])).astype(int)
    dims = m5[["to_bow", "to_stern", "to_port", "to_starboard"]].fillna(0).astype(int)
    fields = {
        "name": _norm_text(m5.shipname),
        "dims": dims.astype(str).agg(",".join, axis=1).where(dims.sum(axis=1) > 0, ""),
    }
    for sig in fields.values():
        v = sig.where(sig != "")
        nd = v.groupby([m5.mmsi, day]).nunique()
        bad |= set(nd.index.get_level_values(0)[nd >= thr["static_distinct_min"]])
    if not bad:
        return out
    return df.mmsi.isin(bad) & df.msg_type.isin((1, 2, 3, 5)) & _vdm(df)


def on_land_rule(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None) -> pd.Series:
    """항행수역 격자 밖 좌표가 그 배 좌표의 `land_ratio` 넘게 거듭될 때 (그대로). 스푸핑 판정 배는 뺀다."""
    m = _pos_rows(df) & (df.mmsi >= SHIP_MMSI_MIN)
    out = _empty(df)
    if not m.any():
        return out
    d = df[m]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
        if d.empty:
            return out
    land = pd.Series(on_land(d.lat.values, d.lon.values), index=d.index)
    ratio = land.groupby(d.mmsi).transform("mean")
    out.loc[d.index[land & (ratio > thr["land_ratio"])]] = True
    return out


def msg22_single_channel_ships(df: pd.DataFrame, m22: pd.DataFrame | None) -> set:
    """수신된 Msg 22 로 한 채널만 지정받은 배 — 교대 면제. txrx 1(A 만)·2(B 만): addressed 면 dest1·dest2, 아니면 구역 안 배."""
    if m22 is None or m22.empty or "txrx" not in m22.columns:
        return set()
    one = m22[m22.txrx.isin((1, 2))]
    out: set = set()
    if one.empty:
        return out
    addr = one[one.get("addressed", 0) == 1]
    for c in ("dest1", "dest2"):
        if c in addr.columns:
            out |= set(addr[c].dropna().astype("int64"))
    region = one[one.get("addressed", 0) != 1].dropna(subset=["ne_lat", "ne_lon", "sw_lat", "sw_lon"])
    if len(region):
        P = df[_pos_rows(df)]
        for r in region.itertuples(index=False):
            inside = P.lat.between(r.sw_lat, r.ne_lat) & P.lon.between(r.sw_lon, r.ne_lon)
            out |= set(P.mmsi[inside].astype("int64"))
    return out


def ch_alternation_fail(df: pd.DataFrame, thr: dict, ctx: dict, exclude_mmsi: set | None = None,
                        d_rate: pd.DataFrame | None = None) -> pd.Series:
    """유실 없는 연속 쌍(간격 = 공칭 ±20%)이 같은 채널이면 확정 위반 — 배 단위 쌍 ≥ 20 중 비율 ≥ 0.3 (결정 문서 §5-1).

    SOTDMA 는 송신마다 A·B 를 번갈아 쓴다(§A2-3.1.4). 간격이 공칭과 같으면 사이에 놓친 송신이 없으므로 채널이 달라야 한다.
    간격이 공칭의 2배 이상(놓친 보고 있음)인 쌍은 증거에서 뺀다. 수신된 Msg 22 로 한 채널 지정받은 배는 면제.
    라벨은 같은 채널 쌍의 두 행. 옛 "6 프레임 연속" 문턱은 없앴다(실해역에 기댄 값).
    """
    out = _empty(df)
    d = d_rate if d_rate is not None else rate_inputs(df, thr, exclude_mmsi)
    if d is None or d.empty:
        return out
    d = d[d.channel.isin(("A", "B"))]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    exempt = msg22_single_channel_ships(df, ctx.get("msg22") if ctx else None)
    if exempt:
        d = d[~d.mmsi.isin(exempt)]
    if d.empty:
        return out
    same_key = d._key.eq(d._key.shift())
    lossless = same_key & (d.k == 1) & d.on_grid & ~d.exempt
    same_ch = lossless & d.channel.eq(d.channel.shift())
    n = lossless.groupby(d._key).transform("sum")
    share = same_ch.groupby(d._key).transform("sum") / n.replace(0, np.nan)
    bad = same_ch & (n >= thr["ch_pair_min"]) & (share >= thr["ch_same_share"])
    idx = d.index[bad]
    prev_idx = pd.Series(d.index, index=d.index).shift()[bad].dropna().astype(d.index.dtype)
    out.loc[idx] = True
    out.loc[prev_idx.to_numpy()] = True
    return out


# ════════════════════════════════════════════════════════════════════
# 위협 5 ㉠ · 슬롯 점유표 · 통신상태
# ════════════════════════════════════════════════════════════════════
def _sotdma_rows(df: pd.DataFrame, exclude_mmsi: set | None) -> pd.DataFrame:
    m = (df.msg_type.isin(SOTDMA_MSG) & df.slot_timeout.notna() & df.vsi_slot.notna() & df.channel.isin(("A", "B"))
         & (df.mmsi >= SHIP_MMSI_MIN) & _vdm(df))
    if exclude_mmsi:
        m &= ~df.mmsi.isin(exclude_mmsi)
    cols = ["mmsi", "vsi_time", "frame", "channel", "vsi_slot", "slot_timeout", "sub_message"] + (["site_id"] if "site_id" in df.columns else [])
    S = df.loc[m, cols].copy()
    if "site_id" not in S.columns:
        S["site_id"] = 1
    S["to"] = S.slot_timeout.astype(int)
    S["slot"] = S.vsi_slot.astype(int)
    return S.sort_values(["site_id", "mmsi", "vsi_time"], kind="stable")


def _heard(df: pd.DataFrame) -> pd.MultiIndex:
    """(site, mmsi, channel, frame) — 그 배가 그 수신소·채널·프레임에 들렸다(위치 보고 기준)."""
    P = df[df.msg_type.isin(POS_MSG) & df.channel.isin(("A", "B")) & _vdm(df)]
    site = P.site_id if "site_id" in P.columns else pd.Series(1, index=P.index)
    return pd.MultiIndex.from_arrays([site.astype(int), P.mmsi.astype("int64"), P.channel.astype(str), P.frame]).drop_duplicates()


def promised_slots(S: pd.DataFrame, ann: pd.DataFrame) -> pd.DataFrame:
    """time-out 0 의 예고(offset) → 다음 프레임 예고 슬롯과 "그 배가 실제로 쓴 가장 가까운 슬롯"의 차.

    예고 슬롯 = (현재 슬롯 + offset) mod 2250, 다음 프레임. 한 프레임에 여러 번 보고하는 배는 새 NS 에서 NI 간격으로 반복
    송신하므로 예고 슬롯에서 그 배의 슬롯 간격(같은 채널 다음 프레임 슬롯들의 최소 간격)의 정수배 떨어진 자리도 같은 할당으로
    본다(§3.3.7.2.2 — offset 은 새 NS 를 가리킨다). 반환(index = ann): p_frame · p_slot · err(슬롯, NI 배수 접은 절댓값;
    다음 프레임에 그 채널로 안 들렸으면 NaN) · heard_next.
    """
    out = pd.DataFrame(index=ann.index)
    out["p_frame"] = ann.frame + pd.Timedelta(minutes=1)
    out["p_slot"] = (ann.slot + ann.sub_message.astype(int)) % 2250
    nxt = S[["site_id", "mmsi", "channel", "frame", "slot"]].copy()
    nxt["site_id"] = nxt.site_id.astype(int); nxt["mmsi"] = nxt.mmsi.astype("int64"); nxt["channel"] = nxt.channel.astype(str)
    grp = nxt.groupby(["site_id", "mmsi", "channel", "frame"])["slot"].apply(lambda x: np.sort(x.unique()))
    keys = list(zip(ann.site_id.astype(int), ann.mmsi.astype("int64"), ann.channel.astype(str), out.p_frame))
    err = np.full(len(ann), np.nan); heard = np.zeros(len(ann), bool)
    pslot = out.p_slot.to_numpy()
    for n, key in enumerate(keys):
        sl = grp.get(key)
        if sl is None:
            continue
        heard[n] = True
        d = np.abs((sl - pslot[n] + 1125) % 2250 - 1125)
        e = float(d.min())
        if len(sl) >= 2:
            ni = int(np.diff(sl).min())
            if ni > 0:
                e = min(e, float(np.min(np.minimum(d % ni, ni - d % ni))))
        err[n] = e
    out["err"] = err
    out["heard_next"] = heard
    return out


def slot_map_violation(df: pd.DataFrame, thr: dict, ctx: dict, wl: pd.DataFrame | None,
                       exclude_mmsi: set | None = None) -> tuple[pd.Series, pd.Series]:
    """프레임×채널×슬롯 점유표 + 자기 통신상태로 보는 슬롯 위반 — slot_map_kind 6종 (결정 문서 §6).

        UTC_SYNC_OFFSET     time-out 2·4·6 의 sub message(슬롯 번호) ≠ 실제 슬롯인데 그 차이가 늘 37.5 의 배수(장치 시계) —
                            그 배의 2·4·6 행 ≥ 20 중 배수 비율 ≥ 0.3 이면 배 단위(그 배의 위치 보고 전부 — 시계 오차는 모든
                            송신의 슬롯 시각에 걸린다, 정답지도 전 행)
        NUM_MISMATCH        sub message ≠ 실제 슬롯 (위가 설명하지 못하는 행)
        OFFSET_NOT_KEPT     time-out 0 이 예고한 offset 자리에 다음 프레임에 안 왔다 — 단 그 프레임에 배는 들림.
                            예고 10건 창에서 미이행 비율 ≥ 0.5 인 미이행 행
        RESELECT_OUT_OF_SI  time-out 0 의 재선택 편차 |offset − 2250| > 0.2·NI 인 비율이 t0 16건 창에서 ≥ 0.25 인 창의 t0 행
                            (절대 하한 30 슬롯 삭제; 위반 배는 NS 를 사이에 두고 큰 값·작은 값을 오가므로 창으로 본다)
        INTRUSION_VESSEL    다른 배가 time-out T ≥ 1 로 점유를 선언한 (채널, 슬롯)을 그 T 프레임 안에 썼다(같은 수신소에 들린 선언).
                            둘 다 선언했으면 늦게 점유를 시작한 쪽이 침범(2026-10-30 A6 — 사용자 정의 "이전 프레임에 다른 배가
                            이미 예약해 둔 슬롯에 끼어든 배")
        INTRUSION_FATDMA    정식 국 Msg 20 이 예약한 (채널, 슬롯, 프레임) — 송신 슬롯 기준 상대 offset, timeout 분 동안 유효.
                            선박 위치 보고 전부(Msg 1·2·3, 홍수 배 포함 — 2026-10-30 A6, 스위치 fatdma_all_pos)
    홍수 배는 뺀다(FATDMA 만 예외). 우선순위는 위 순서.
    """
    hit, kind = _empty(df), _attr(df)
    S = _sotdma_rows(df, exclude_mmsi)
    if S.empty:
        return hit, kind

    def put(idx, name):
        new = idx[kind.loc[idx].isna()]
        kind.loc[new] = name
        hit.loc[idx] = True

    # ── NUM_MISMATCH · UTC_SYNC_OFFSET
    m246 = S.to.isin((2, 4, 6)) & S.sub_message.notna()
    A = S[m246]
    if len(A):
        diff = (A.slot - A.sub_message.astype(int)) % 2250
        signed = np.where(diff > 1125, diff - 2250, diff)
        mism = pd.Series(signed != 0, index=A.index)
        kmul = np.round(signed / thr["sync_unit"])
        is_mult = pd.Series((np.abs(signed - kmul * thr["sync_unit"]) <= thr["sync_unit_tol"]) & (kmul != 0), index=A.index)
        n = mism.groupby(A.mmsi).transform("size")
        rate = is_mult.groupby(A.mmsi).transform("mean")
        sync_ship = (n >= thr["sync_min_msgs"]) & (rate >= thr["sync_same_ratio"])
        bad_ships = set(A.mmsi[sync_ship])
        if bad_ships:
            allpos = df[df.msg_type.isin(POS_MSG) & df.mmsi.isin(bad_ships) & _vdm(df)]
            put(allpos.index, "UTC_SYNC_OFFSET")
        put(A.index[mism], "NUM_MISMATCH")

    # ── OFFSET_NOT_KEPT — 다음 프레임에 그 채널로 들렸는데 예고 자리(NS + k·NI 포함)에 안 왔다
    ann = S[(S.to == 0) & S.sub_message.notna() & (S.sub_message > 0)]
    if len(ann):
        pr = promised_slots(S, ann)
        hn = pr.heard_next
        kept = pr.err.fillna(np.inf) <= 1.0
        fail = pd.Series(np.where(hn, (~kept).astype(float), np.nan), index=ann.index)
        rate = _roll(fail, ann.mmsi, thr["promise_window"], min_periods=3)
        put(ann.index[hn & ~kept & rate.notna() & (rate >= thr["promise_fail_rate"])], "OFFSET_NOT_KEPT")
    # ── RESELECT_OUT_OF_SI
    Z = S[(S.to == 0) & S.sub_message.notna()]
    if len(Z):
        spf = df[df.msg_type.isin(POS_MSG)].groupby(["mmsi", "frame"])["vsi_slot"].nunique().groupby("mmsi").median()
        ni = 2250.0 / Z.mmsi.map(spf).fillna(1).clip(lower=1)
        dev = (Z.sub_message.astype(float) - 2250).abs()
        hidev = pd.Series((dev > ni * thr["reselect_dev_rel"]).astype(float), index=Z.index)
        rate = _roll(hidev, Z.mmsi, thr["reselect_window"], min_periods=max(4, thr["reselect_window"] // 3))
        put(Z.index[rate.notna() & (rate >= thr["reselect_rate"])], "RESELECT_OUT_OF_SI")
    # ── INTRUSION_VESSEL — 남이 선언한 점유
    # 사용자 정의(2026-10-30): "이전 프레임에 다른 배가 이미 예약해 둔 슬롯에 끼어든 배". 예약 = SOTDMA 통신상태 time-out T ≥ 1
    # (§A2-3.3.7.2.2 — T 는 이 슬롯을 앞으로 더 쓸 프레임 수, 0 이면 이번이 마지막) → 선언 프레임 f 의 다음 f+1 … f+T 가 살아 있는 프레임.
    # 같은 수신소에 들린 선언만 본다(들리는 배 — 생성기 지시서 B §2 ④-1 과 같은 조건).
    src = S[S.to >= 1]
    if len(src):
        T = src.to.to_numpy()
        rep_ = src.loc[src.index.repeat(T)]
        offs = np.arange(T.sum()) - np.repeat(np.cumsum(T) - T, T) + 1
        own = pd.DataFrame({"site_id": rep_.site_id.astype(int).to_numpy(), "owner": rep_.mmsi.to_numpy(),
                            "channel": rep_.channel.astype(str).to_numpy(), "slot": rep_.slot.to_numpy(),
                            "frame": rep_.frame.to_numpy() + pd.to_timedelta(offs, unit="m"),
                            "decl": rep_.frame.to_numpy()})
        # 한 (국·채널·슬롯·살아 있는 프레임)에 같은 주인의 선언이 여럿이면(매 프레임 T−1 로 다시 선언) 가장 이른 선언 = 그 점유의 시작
        own = own.groupby(["site_id", "owner", "channel", "slot", "frame"], as_index=False)["decl"].min()
        rows = S[["site_id", "mmsi", "channel", "slot", "frame"]].reset_index(names="r_i")
        rows["site_id"] = rows.site_id.astype(int); rows["channel"] = rows.channel.astype(str)
        mm = rows.merge(own, on=["site_id", "channel", "slot", "frame"])
        mm = mm[mm.owner != mm.mmsi]
        # 자기도 그 자리를 선언해 두었으면(두 선언이 겹침) 침범자는 <b>늦게 선언한 쪽</b>이다. 2026-10-30 A6 전에는 자기 선언이 있으면
        # 무조건 침범이 아니라고 봐, 끼어든 배가 다음 프레임부터 자기 time-out 을 실으면(정상 SOTDMA 동작) 피해 배의 선언이 살아 있는
        # 동안에도 놓쳤다. 이제 자기 점유 시작(decl)이 남의 점유 시작보다 늦으면 침범, 같거나 이르면(자기가 먼저 임자) 아니다.
        if len(mm):
            self_own = own.rename(columns={"owner": "mmsi", "decl": "self_decl"})
            mm = mm.merge(self_own, on=["site_id", "mmsi", "channel", "slot", "frame"], how="left")
            first_other = mm.groupby("r_i")["decl"].transform("min")
            mm = mm[mm.self_decl.isna() | (mm.self_decl > first_other)]
            if len(mm):
                put(pd.Index(mm.r_i.unique()), "INTRUSION_VESSEL")
    # ── INTRUSION_FATDMA — 정식 국 Msg 20 예약
    m20 = ctx.get("msg20") if ctx else None
    if m20 is not None and len(m20) and all(f"timeout{i}" in m20.columns for i in (1, 2, 3, 4)):
        if wl is not None:
            legit = set(int(x) for x in wl.mmsi)
        else:
            legit = set(df.mmsi[(df.msg_type == 4) & is_base_format(df.mmsi)].astype("int64"))
        m20 = m20[m20.mmsi.isin(legit) & m20.channel.isin(("A", "B"))]
        res = []
        for r in m20.itertuples(index=False):
            if pd.isna(r.vsi_slot):
                continue
            site = int(getattr(r, "site_id", 1)) if not pd.isna(getattr(r, "site_id", 1)) else 1
            for i in (1, 2, 3, 4):
                o, n_, inc, tmo = (getattr(r, f"offset{i}"), getattr(r, f"number{i}"), getattr(r, f"increment{i}"), getattr(r, f"timeout{i}"))
                if pd.isna(o) or pd.isna(n_) or n_ <= 0:
                    continue
                start = int(r.vsi_slot + o) % 2250
                inc = 0 if pd.isna(inc) else int(inc)
                tmo = 0 if pd.isna(tmo) else int(tmo)
                reps = range(0, 2250, inc) if inc > 0 else (0,)
                slots = {(start + k_ + j) % 2250 for k_ in reps for j in range(int(n_))}
                for t in range(0, tmo + 1):
                    fr = r.frame + pd.Timedelta(minutes=t)
                    res.extend((site, r.channel, sl, fr) for sl in slots)
        if res:
            R_ = pd.DataFrame(res, columns=["site_id", "channel", "slot", "frame"]).drop_duplicates()
            # 2026-10-30 A6: 예약 칸 송신은 접속 방식·홍수 여부와 무관한 물리적 사실(§A2-3.3.4.3.1 "should not use FATDMA reserved
            # slots") — SOTDMA 행(S, 홍수 배 제외)만 보던 것을 선박 위치 보고 전부(Msg 1·2·3, 홍수 배 포함)로. ds_016 정답 509행 중
            # Msg 3 305행·홍수 배 397행을 전에는 못 봤다(CHANGES §1). 생성기도 홍수 배의 예약 칸 송신에 FATDMA 라벨을 붙인다.
            P = df[df.msg_type.isin(POS_MSG) & df.vsi_slot.notna() & df.channel.isin(("A", "B"))
                   & (df.mmsi >= SHIP_MMSI_MIN) & _vdm(df)]
            if thr.get("fatdma_all_pos", True):
                rows = pd.DataFrame({"site_id": (P.site_id if "site_id" in P.columns else pd.Series(1, index=P.index)),
                                     "channel": P.channel, "slot": P.vsi_slot.astype(int), "frame": P.frame}).reset_index(names="r_i")
            else:
                rows = S[["site_id", "channel", "slot", "frame"]].reset_index(names="r_i")
            rows["site_id"] = rows.site_id.astype(int); rows["channel"] = rows.channel.astype(str)
            mm = rows.merge(R_, on=["site_id", "channel", "slot", "frame"])
            if len(mm):
                put(pd.Index(mm.r_i.unique()), "INTRUSION_FATDMA")
    return hit, kind


def slot_timeout_bad(df: pd.DataFrame, thr: dict, exclude_mmsi: set | None = None) -> tuple[pd.Series, pd.Series, pd.Series]:
    """통신상태 time-out 이상 — 다음(또는 앞) 프레임에 배가 들렸을 때만 판정 (결정 문서 §6).

        NOT_DECREMENTED      같은 (채널, 슬롯)에서 바로 다음 프레임에 들렸는데 time-out 이 −1 이 아니다(줄지 않거나 더 줄음) —
                             틀린 값을 실은 행(되풀이한 둘째 행부터)만. 첫 행은 참값이라 위반이 아니다(코디네이터 ⑨;
                             옛 벌 정답지의 앞 행 라벨은 별칭 단계에서 뗀다)
        REINIT_OUT_OF_RANGE  재초기화 값이 3~7 밖. 1순위 직접 관측(basis=direct): time-out 0 이 예고한 다음 프레임 슬롯에 배가
                             왔는데 그 행의 time-out ∉ 3~7. 보완(basis=window): 40건 창의 time-out ≥3 비율이 논리 하한 1/4 미만인
                             창(건강한 국은 체인마다 3~7 시작 → 가장 짧은 체인도 1/4)의 time-out ≤2 행 — 한 행 판정은 유실과
                             못 가르므로(체인 첫 행을 놓치면 2 로 보임)
    다음 프레임에 그 배가 안 들린 경우는 전부 판정하지 않는다(환경성 유실 → REPORT_RATE_SLOW 의 ENV_LOSS 후보).
    """
    hit, kind, basis = _empty(df), _attr(df), _attr(df)
    S = _sotdma_rows(df, exclude_mmsi)
    if S.empty:
        return hit, kind, basis
    ck = ["site_id", "mmsi", "channel", "slot"]
    Ss = S.sort_values(ck + ["frame"], kind="stable")
    gc = Ss.groupby(ck, sort=False)
    gap = (Ss.frame - gc["frame"].shift()).dt.total_seconds() / 60.0
    to_prev = gc["to"].shift()
    next_frame = gap == 1
    dec = Ss.to == to_prev - 1
    not_dec = next_frame & (to_prev >= 1) & ~dec & (Ss.to <= to_prev)
    kind.loc[Ss.index[not_dec]] = "NOT_DECREMENTED"
    basis.loc[Ss.index[not_dec]] = "direct"
    hit.loc[Ss.index[not_dec]] = True
    lo, hi = thr["timeout_reinit_range"]
    # 재초기화 1순위 — 직접 관측: time-out 0 이 예고한 다음 프레임 슬롯에 그 배가 왔고 그 행의 time-out ∉ 3~7
    ann = S[(S.to == 0) & S.sub_message.notna() & (S.sub_message > 0)]
    if len(ann):
        pr = promised_slots(S, ann)
        ok = pr[pr.err.fillna(np.inf) <= 1.0]
        tgt = pd.DataFrame({"site_id": ann.loc[ok.index, "site_id"].astype(int).to_numpy(),
                            "mmsi": ann.loc[ok.index, "mmsi"].astype("int64").to_numpy(),
                            "channel": ann.loc[ok.index, "channel"].astype(str).to_numpy(),
                            "frame": ok.p_frame.to_numpy(), "slot": ok.p_slot.to_numpy()})
        rows = S[["site_id", "mmsi", "channel", "frame", "slot", "to"]].reset_index(names="r_i")
        rows["site_id"] = rows.site_id.astype(int); rows["mmsi"] = rows.mmsi.astype("int64"); rows["channel"] = rows.channel.astype(str)
        mm = rows.merge(tgt.drop_duplicates(), on=["site_id", "mmsi", "channel", "frame", "slot"])
        bad = mm[~mm.to.between(lo, hi)]
        if len(bad):
            idx = pd.Index(bad.r_i.unique())
            idx = idx[kind.loc[idx].isna()]
            kind.loc[idx] = "REINIT_OUT_OF_RANGE"; basis.loc[idx] = "direct"
            hit.loc[idx] = True
    # 보완 — 창의 time-out ≥3 비율이 논리 하한 미만인 창의 ≤2 행 (한 행 단위 판정은 유실과 못 가른다)
    hi_share = _roll((S.to >= lo).astype(float), S.mmsi, thr["timeout_window"], min_periods=thr["timeout_window"] // 2)
    bad_init = hi_share.notna() & (hi_share < thr["timeout_hi_min_share"]) & (S.to < lo)
    idx = S.index[bad_init]
    idx = idx[kind.loc[idx].isna()]
    kind.loc[idx] = "REINIT_OUT_OF_RANGE"; basis.loc[idx] = "window"
    hit.loc[S.index[bad_init]] = True
    return hit, kind, basis


# ════════════════════════════════════════════════════════════════════
# ASM 사칭(asm 엔진이 부른다 — 코드 목록 밖, SPOOF_POSITION_RSSI 에 흡수)
# ════════════════════════════════════════════════════════════════════
def spoof_asm_rssi(asm: pd.DataFrame, ais: pd.DataFrame, ctx: dict, thr: dict | None = None) -> pd.Series:
    """같은 MMSI 의 ASM 세기와 AIS 세기가 서로 다른 자리에서 왔다 — asm 엔진의 SPOOF_ASM_RSSI 판정 본체(유지).

    ASM 행에는 좌표가 없어 같은 MMSI 의 가장 가까운 AIS 위치 보고 좌표를 쓴다. 24 h 창 r_AIS·r_ASM 평균 차 ≥ 6 dB·2.5 SE.
    홍수 배·점프 행은 AIS 기준에서 뺀다.
    """
    from .rssi import NOISE_STD_DB, expected_rssi, haversine_km
    t = {**THRESHOLDS, **(thr or {})}
    out = pd.Series(False, index=asm.index)
    flood = slot_flood(ais, t)
    bad_mmsi = set(ais.mmsi[flood])
    jump, _, _ = spoof_position_jump(ais, t, exclude_mmsi=bad_mmsi, flood_mmsi=bad_mmsi)
    ais = ais[~jump & ~ais.mmsi.isin(bad_mmsi)]
    asm = asm[~asm.mmsi.isin(bad_mmsi)]
    ctx = build_rssi_context(ais, ctx)
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if model is None or site is None or asm.empty:
        return out
    p = ais[_pos_rows(ais) & (ais.site_id == 1) & ais.vsi_rssi.notna() & (ais.mmsi >= SHIP_MMSI_MIN)]
    p = p[["mmsi", "vsi_time", "lat", "lon", "vsi_rssi"]].sort_values("vsi_time")
    a = asm[(asm.site_id == 1) & asm.vsi_rssi.notna() & asm.mmsi.isin(set(p.mmsi))]
    if a.empty or p.empty:
        return out
    a = a[["mmsi", "vsi_time", "vsi_rssi"]].reset_index().sort_values("vsi_time")
    near = pd.merge_asof(a, p[["mmsi", "vsi_time", "lat", "lon"]], on="vsi_time", by="mmsi", direction="nearest",
                         tolerance=pd.Timedelta(t["asm_pos_tol"]))
    near = near.dropna(subset=["lat", "lon"])
    r_asm = near.vsi_rssi.astype(float) - expected_rssi(haversine_km(near.lat, near.lon, *site), model)
    r_ais = p.vsi_rssi.astype(float) - expected_rssi(haversine_km(p.lat, p.lon, *site), model)
    w = t["asm_rssi_window"]
    hits = []
    for mm, ga in near.assign(r=r_asm.to_numpy()).groupby("mmsi", sort=False):
        gp = p[p.mmsi == mm].assign(r=r_ais[p.mmsi == mm].to_numpy())
        sa = pd.Series(ga.r.to_numpy(), index=pd.DatetimeIndex(ga.vsi_time))
        sp = pd.Series(gp.r.to_numpy(), index=pd.DatetimeIndex(gp.vsi_time))
        ra = sa.rolling(w, center=True)
        ma, na = ra.mean(), ra.count()
        half = pd.Timedelta(w) / 2
        tp = sp.index.to_numpy()
        cs = np.concatenate([[0.0], np.cumsum(sp.to_numpy())])
        lo = np.searchsorted(tp, (sa.index - half).to_numpy(), side="left")
        hi = np.searchsorted(tp, (sa.index + half).to_numpy(), side="right")
        npa = hi - lo
        with np.errstate(invalid="ignore", divide="ignore"):
            mp = (cs[hi] - cs[lo]) / npa
            se = NOISE_STD_DB * np.sqrt(1.0 / na.to_numpy() + 1.0 / npa)
            diff = np.abs(ma.to_numpy() - mp)
        bad = ((diff >= t["asm_rssi_db"]) & (diff >= t["asm_rssi_se"] * se) & (na.to_numpy() >= t["asm_rssi_min_n"]) & (npa > 0))
        hits.extend(ga["index"].to_numpy()[bad])
    if hits:
        out.loc[hits] = True
    return out


# ════════════════════════════════════════════════════════════════════
# 전체 실행
# ════════════════════════════════════════════════════════════════════
def build_rssi_context(df: pd.DataFrame, ctx: dict | None, exclude_mmsi: set | None = None) -> dict:
    """site 1 거리 모델을 이 데이터의 선박 위치 보고로 적합해 ctx 에 얹는다 (없거나 표본 부족이면 세기 근거만 꺼진다)."""
    from .rssi import fit_distance_model
    ctx = dict(ctx or {})
    sites = ctx.get("sites")
    if sites is None or "rssi_model" in ctx:
        return ctx
    s1 = sites[sites.site_id == 1]
    if s1.empty:
        return ctx
    lat0, lon0 = float(s1.lat.iloc[0]), float(s1.lon.iloc[0])
    ship = df[(df.site_id == 1) & df.msg_type.isin(POS_MSG) & (df.mmsi >= SHIP_MMSI_MIN) & df.vsi_rssi.notna() & _valid_coord(df)]
    if "sentence_type" in ship.columns:
        ship = ship[ship.sentence_type.fillna("VDM") == "VDM"]
    if exclude_mmsi:
        ship = ship[~ship.mmsi.isin(exclude_mmsi)]
    model = fit_distance_model(ship.lat.values, ship.lon.values, ship.vsi_rssi.values, lat0, lon0)
    ctx["site1"] = (lat0, lon0)
    ctx["rssi_model"] = model
    return ctx


def detect_all(df: pd.DataFrame, thr: dict | None = None, ctx: dict | None = None,
               detail: dict | None = None) -> pd.DataFrame:
    """모든 규칙을 돌려 15코드 bool 열 + 속성 열(ATTR_COLS) + code_primary 한 장으로 돌려준다.

    순서가 곧 오염 제거다 —
        홍수 → 기지국 메시지(주체 → 사칭) → 점프 → TX_WEAK 배(배 단위) → 세기(점프 행·홍수 배 제외 · 스위치 txweak_excludes_rssi 면 TX_WEAK 배도)
        → 정적 정보 → 육지(스푸핑 배 제외) → 보고주기 가족(홍수 배 제외, Msg 2 할당 구간 면제; FAST > OFFGRID > SLOW 가족 배타)
        → 항해 입력(홍수 배 포함 — 스위치 nav_exclude_flood)
        → 채널 교대 → 슬롯 점유표(홍수 배 제외) → time-out.
    ctx (선택): sites(rx_sites) · msg20(예약 블록, timeout 포함이면 FATDMA 판정) · msg5 · msg22. 없으면 그 근거만 꺼진다.
    detail (선택): 근거별 판정·중간 표를 채워 준다(측정·문서용).
    """
    from .whitelist import load_whitelist
    t = {**THRESHOLDS, **(thr or {})}
    wl = load_whitelist()
    out = pd.DataFrame(index=df.index)
    attrs = {a: _attr(df) for a in ATTR_COLS}

    flood = slot_flood(df, t)
    flood_mmsi = set(df.mmsi[flood])
    # 홍수 오염 제거 범위(2026-11-21 B): "frame" 이면 홍수 프레임의 그 배 행만 뺀 표 H 로 이력 규칙을 돌린다
    if t.get("flood_exclude_scope", "frame") == "frame":
        H, ex = df.loc[~flood], None
    else:
        H, ex = df, flood_mmsi

    def rx(s, fill=False):
        """H 기준 결과를 df 행으로 — 빠진(홍수) 행은 fill."""
        return s if s.index.equals(df.index) else s.reindex(df.index, fill_value=fill)
    ctx = build_rssi_context(H, ctx, exclude_mmsi=ex)
    unauth, ua = unauth_control_msg(df, t, wl)
    sbs, sa, sbs_parts = spoof_base_station(df, t, wl, ctx)
    sbs &= ~unauth
    jump, jk, J = spoof_position_jump(H, t, exclude_mmsi=ex, flood_mmsi=ex)
    jump, jk = rx(jump), rx(jk, pd.NA)
    # 보고주기 가족의 공통 입력을 먼저 — TX_WEAK 배(배 단위)는 세기 사칭의 제외 집합이기도 하다(2026-10-28 A4 ①)
    d = rate_inputs(H, t, exclude_mmsi=ex)
    txweak = txweak_ships(d, t, ctx) if len(d) else set()
    pos_rssi, pa = spoof_position_rssi(H, t, ctx, exclude_mmsi=ex, drop=(jump | flood).reindex(H.index, fill_value=False),
                                       txweak_mmsi=txweak if t.get("txweak_excludes_rssi") else None)
    pos_rssi = rx(pos_rssi)
    pa = {**pa, "pos_kind": rx(pa["pos_kind"], pd.NA), "group_kind": rx(pa["group_kind"], pd.NA)}
    # ABSENT 는 주체가 이미 가려진 행(가짜 국·질의 홍수 배의 질의 행)에는 붙이지 않는다 — 가족 밖 우선순위
    iflood = interrogation_flood(df, t)
    pos_rssi &= ~(unauth | iflood | (df.mmsi.isin(set(df.mmsi[iflood])) & df.msg_type.isin(QUERY_MSG)))
    static = spoof_static_data(df, t, ctx)
    spoof_mmsi = set(df.mmsi[jump | (pos_rssi & (pa["pos_kind"] != "ABSENT"))])
    land = rx(on_land_rule(H, t, exclude_mmsi=(ex or set()) | spoof_mmsi))
    # 보고주기 가족 — 공통 입력(d)은 위에서 한 번
    fast = _empty(df); offgrid = _empty(df); slow = _empty(df)
    if len(d):
        f = report_rate_fast(d, t)
        o = report_interval_offgrid(d, t) & ~f
        s, sk = report_rate_slow(d, H, t, ctx, txweak_mmsi=txweak)
        s &= ~f & ~o
        sk = sk.where(~(f | o))
        fast.loc[d.index] = f; offgrid.loc[d.index] = o; slow.loc[d.index] = s
        attrs["slow_kind"].loc[d.index] = sk
    nav, nk = nav_input_invalid(df, t, exclude_mmsi=flood_mmsi if t.get("nav_exclude_flood") else None)   # 항해 입력은 홍수와 무관(그대로 df)
    ch = rx(ch_alternation_fail(H, t, ctx, exclude_mmsi=ex, d_rate=d if len(d) else None))
    smap, smk = slot_map_violation(H, t, ctx, wl, exclude_mmsi=ex)
    smap, smk = rx(smap), rx(smk, pd.NA)
    stb, stk, stbasis = slot_timeout_bad(H, t, exclude_mmsi=ex)
    stb, stk, stbasis = rx(stb), rx(stk, pd.NA), rx(stbasis, pd.NA)

    out["UNAUTH_CONTROL_MSG"] = unauth
    out["SPOOF_BASE_STATION"] = sbs
    out["SLOT_FLOOD"] = flood
    out["INTERROGATION_FLOOD"] = interrogation_flood(df, t) & ~flood
    out["REPORT_RATE_FAST"] = fast
    out["REPORT_INTERVAL_OFFGRID"] = offgrid
    out["REPORT_RATE_SLOW"] = slow
    out["NAV_INPUT_INVALID"] = nav
    out["SPOOF_POSITION_RSSI"] = pos_rssi
    out["SPOOF_POSITION_JUMP"] = jump
    out["SPOOF_STATIC_DATA"] = static
    out["ON_LAND"] = land
    out["CH_ALTERNATION_FAIL"] = ch
    out["SLOT_MAP_VIOLATION"] = smap
    out["SLOT_TIMEOUT_BAD"] = stb
    for c in CODES:
        out[c] = out[c].fillna(False).astype(bool)
    attrs["sender_kind"], attrs["ctrl_msg_type"], attrs["ctrl_pattern"] = ua["sender_kind"], ua["ctrl_msg_type"], ua["ctrl_pattern"]
    attrs["sbs_basis"] = sa["sbs_basis"].where(~unauth)
    attrs["nav_input_kind"] = nk
    attrs["pos_kind"] = pa["pos_kind"]
    attrs["group_kind"] = pa["group_kind"]
    attrs["jump_kind"] = jk
    attrs["slot_map_kind"] = smk
    attrs["slot_timeout_kind"] = stk
    attrs["slot_timeout_basis"] = stbasis
    for a in ATTR_COLS:
        out[a] = attrs[a]
    prim = pd.Series(pd.NA, index=df.index, dtype="object")
    for c in reversed(PRIMARY_ORDER):
        prim[out[c]] = c
    out["code_primary"] = prim
    if detail is not None:
        detail["SPOOF_BASE_STATION"] = sbs_parts
        detail["rssi_model"] = ctx.get("rssi_model")
        detail["flood_mmsi"] = flood_mmsi
        detail["txweak_candidates"] = pa.get("txweak_candidates", set())
        detail["txweak_ships"] = txweak
        detail["jump_metrics"] = J
        detail["rate_inputs"] = d
    return out
