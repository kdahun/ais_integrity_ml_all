#!/usr/bin/env python3
"""위협 엔진 19코드 학습용 feature — 정의·코드별 목록·금지 검사·계산이 한 곳에.

    ./venv/Scripts/python.exe scripts/datagen/ml_features.py            # 설정 JSON 쓰기 + 검사
    ./venv/Scripts/python.exe scripts/datagen/ml_features.py --doc      # 문서 표(마크다운) 출력

문서 `docs/datagen/2026-10-01-model-features.md` 의 표는 이 파일의 `FEATURES`·`XGB_PER_CODE`·
`KNN_COMMON` 을 `--doc` 으로 찍은 것이고, 학습 코드가 읽는 설정 파일
`output/datagen/ml_features_percode.json` 도 같은 표에서 나온다 — 문서·설정·학습이
서로 어긋날 수 없게 원천을 하나로 둔다.

행 = 수신소 1 의 VDM 메시지 1건(메시지 종류 전부). 위협 19코드는 Msg 4·5·16·20·22·23·
질의/응답 행에도 붙으므로 예전 학습표(core.build_features, Msg 1·2·3 만)로는 절반의 코드를
배울 수 없다. 그래서 threat 엔진 조회(`engines/threat/data.py`)와 같은 행에서 계산한다.

금지 (CLAUDE.md 불변 규칙): mmsi 자체 · 룰엔진·위협 엔진 판정값 · 정답지 열.
`check_features()` 가 어기면 멈춘다. MMSI 에서 유도한 <b>형식</b>(선박/기지국 형식·MID 가
한국인가)은 식별자가 아니라 범주라 쓴다 — 같은 형식의 배는 수만 척이다.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aisint.engines.threat import rules as R  # noqa: E402
from aisint.engines.threat.rssi import (fit_distance_model, haversine_km,  # noqa: E402
                                        residual, NOISE_STD_DB)
from aisint.risk import threats as TH  # noqa: E402

OUT = ROOT / "output" / "datagen"
CONFIG_JSON = OUT / "ml_features_percode.json"
# 코드 목록의 한 곳 = risk/threats.ml_codes() — 위협 엔진 19 + 동결 룰베이스 EVENT9 (2026-10-08 ML 통합)
CODES = TH.ml_codes()
THREAT_CODES = list(R.CODES)
RULE_CODES = [c for c in CODES if c not in THREAT_CODES]

# 정답지 기준 이름 — 코드 → 생성기 라벨(별칭 적용 후). 위협 19코드는 score_threat 와 같은 표,
# 룰베이스 9코드는 score_rules.CRITERION_TO_CODES 의 역방향(대응표는 CHANGES §1).
TRUTH_CRITERION: dict[str, str] = {
    # 위협 엔진 19 (score_threat.CODE_TO_CRITERION 과 같다 — 두 곳이 어긋나면 build_ml_table 이 멈춘다)
    "UNAUTH_BASE_STATION": "UNAUTH_BASE_STATION", "SPOOF_BASE_STATION": "SPOOF_BASE_STATION",
    "SLOT_FLOOD": "SLOT_FLOOD", "GHOST_FLEET": "GHOST_FLEET", "INTERROGATION_FLOOD": "INTERROGATION_FLOOD",
    "SPOOF_POSITION_RSSI": "SPOOF_POSITION_RSSI", "SPOOF_STATIC_DATA": "SPOOF_STATIC_DATA", "ON_LAND": "ON_LAND",
    "SLOT_RESELECT_OUT_OF_SI": "SLOT_RESELECT_OUT_OF_SI", "SLOT_SYNC_OFFSET_DIST": "SLOT_SYNC_OFFSET",
    "TIMEOUT_DIST_BAD": "TIMEOUT_OUT_OF_RANGE", "RI_DIST_BAD": "RI_TOO_FAST",
    "SPOOF_BASE_STATION:FOREIGN": "SPOOF_BASE_STATION:FOREIGN", "UNAUTH_ASSIGNMENT": "UNAUTH_ASSIGNMENT",
    "UNAUTH_CHANNEL_MGMT": "UNAUTH_CHANNEL_MGMT", "UNAUTH_RESERVATION": "UNAUTH_RESERVATION",
    "SPOOF_CLONE": "SPOOF_CLONE", "SPOOF_TELEPORT": "SPOOF_TELEPORT", "CH_ALTERNATION_FAIL": "CH_ALTERNATION_FAIL",
    "RI_DIST_SLOW": "RI_UNDER_REPORT",
    # 동결 룰베이스 EVENT9 ↔ 생성기 라벨 (ds_007·008 에 라벨이 있는 9개)
    "RI_TOO_FAST": "RI_TOO_FAST", "RI_INTERVAL_BAD": "RI_INTERVAL_BAD", "RI_UNDER_REPORT": "RI_UNDER_REPORT",
    "TIMEOUT_NOT_DECREMENTED": "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE": "TIMEOUT_OUT_OF_RANGE",
    "SLOT_NUM_MISMATCH": "SLOT_OFFSET_MISMATCH", "SLOT_NUM_OFFSET_SYNC": "SLOT_SYNC_OFFSET",
    "INTRUSION_OFFENSE": "SLOT_INTRUSION_VESSEL", "FATDMA_INTRUSION": "SLOT_INTRUSION_FATDMA",
}
# 룰베이스 코드의 규칙군 — hold 행 제외(CLAUDE.md 불변 규칙)에 쓴다. 출처: rulebase/registry.py
# (build_ml_table 이 rules_<벌>/registry.json 과 같은지 확인한다). 표의 열 이름은 hold_<군>.
HOLD_GROUP: dict[str, str] = {
    "RI_TOO_FAST": "R1-1", "RI_INTERVAL_BAD": "R1-1", "RI_UNDER_REPORT": "R1-1",
    "SLOT_NUM_MISMATCH": "R1-2", "SLOT_NUM_OFFSET_SYNC": "R1-2",
    "TIMEOUT_NOT_DECREMENTED": "R1-2", "TIMEOUT_REINIT_OUT_OF_RANGE": "R1-2",
    "INTRUSION_OFFENSE": "R1-3", "FATDMA_INTRUSION": "R1-3",
}

# ── feature 정의 ────────────────────────────────────────────────────
# 이름 → (묶음, 뜻). † = log1p 로 저장(꼬리가 긴 양 — 트리는 단조 변환에 무관하고 kNN 거리는
# 압축된 쪽이 낫다). ▶ = 전방 feature(dt_next 계열) — 다음 보고가 도착한 뒤에야 값이 정해진다
# ("후행 증거 도착 후 확정", 실시간 즉시 판정이 아니다).
FEATURES: dict[str, tuple[str, str]] = {
    # 메시지 종류·식별 형식
    "mt_pos":           ("메시지", "위치 보고(Msg 1·2·3)인가"),
    "mt_static":        ("메시지", "정적 정보(Msg 5)인가"),
    "mt_4":             ("메시지", "기지국 보고(Msg 4)인가"),
    "mt_16":            ("메시지", "할당 명령(Msg 16)인가"),
    "mt_20":            ("메시지", "슬롯 예약(Msg 20)인가"),
    "mt_2223":          ("메시지", "채널 관리(Msg 22·23)인가"),
    "mt_query":         ("메시지", "질의(Msg 6·10·12·15)인가"),
    "mt_response":      ("메시지", "응답(Msg 7·11·13)인가"),
    "mmsi_ship_fmt":    ("메시지", "MMSI 가 선박 형식(9자리, ≥1천만)인가"),
    "mmsi_base_fmt":    ("메시지", "MMSI 가 기지국 형식(00+MID 201~775)인가"),
    "mid_korea":        ("메시지", "MID 가 한국(440·441)인가"),
    # 기지국 대조
    "wl_listed":        ("기지국", "화이트리스트에 있는 MMSI 인가"),
    "wl_adjacent":      ("기지국", "화이트리스트 adjacent=1(관할 안) 국인가"),
    "station_pos_km":   ("기지국", "† Msg 4 좌표와 화이트리스트 좌표의 거리(km)"),
    "station_has_vdo":  ("기지국", "이 MMSI 의 VDO(유선 사본)가 구간에 한 건이라도 있나"),
    "vdo_gap_ms":       ("기지국", "† 같은 국·같은 메시지 종류의 가장 가까운 VDO 와의 시각 차(ms, 상한 60,000). VDO 없는 국은 결측"),
    "m20_layout_share": ("기지국", "이 Msg 20 의 예약 배치(펼친 절대 슬롯 집합)가 그 국 Msg 20 중 차지하는 비율"),
    "mmsi_n_msg4":      ("기지국", "† 이 MMSI 가 구간에 낸 Msg 4 건수"),
    "mmsi_m20_frames":  ("기지국", "† 이 MMSI 가 Msg 20 을 낸 프레임 수"),
    # 점유·질의
    "slots_in_frame":   ("점유", "† 이 국이 이 프레임에서 쓴 행 수(전 메시지)"),
    "frame_load":       ("점유", "† 이 프레임의 전체 행 수"),
    "query_in_frame":   ("점유", "† 이 국이 이 프레임에서 보낸 질의 수"),
    "frame_query_max":  ("점유", "† 이 프레임에서 한 국이 보낸 질의 수의 최댓값(응답 행이 공격 프레임에 있나)"),
    # 선박 출현
    "new_mmsi_in_frame": ("출현", "† 이 프레임에 처음 나타난 선박 MMSI 수"),
    "birth_crowd":      ("출현", "† 이 배가 처음 나타난 프레임에 함께 처음 나타난 선박 수(관측 시작 프레임은 0)"),
    "residency_min":    ("출현", "† 이 MMSI 의 첫·끝 프레임 간격(분)"),
    # 위치 기하
    "frame_pos_spread_km": ("위치", "† 같은 MMSI·같은 프레임 위치 보고들의 최대 폭(km) — 두 자리 동시 송신"),
    "mmsi_split_run":   ("위치", "† 폭 ≥20 km 인 프레임이 연속으로 이어진 최장 길이(이 MMSI)"),
    "anchor_dist_km":   ("위치", "† 원래 궤적 앵커(20 km 안 행만 앵커를 옮김)에서의 거리(km)"),
    "step_km":          ("위치", "† 같은 MMSI 직전 위치 보고와의 거리(km)"),
    "implied_kn":       ("위치", "† 직전 위치 보고에서 여기까지의 함축 속도(kn, 간격 ≥1 s)"),
    "dist_site_km":     ("위치", "† 신고 위치에서 수신소 1 까지 거리(km)"),
    "on_land_cell":     ("위치", "좌표가 항행 격자 밖(육지)인가"),
    "on_land_rate":     ("위치", "이 MMSI 좌표 중 격자 밖 비율"),
    # 신호 세기
    "rssi":             ("세기", "관측 RSSI(dBm)"),
    "snr":              ("세기", "관측 SNR"),
    "rssi_resid":       ("세기", "관측 RSSI − 기대 RSSI(신고 위치, 수신소 1 구간 중앙값 거리 모델)"),
    "rssi_resid_mean_24h": ("세기", "MMSI 별 24시간 중심창 평균 잔차"),
    "rssi_resid_n_24h": ("세기", "† 그 창의 행 수"),
    "rssi_resid_z_24h": ("세기", "그 창 평균 잔차 / SE(σ=10 dB/√n) — 유의성"),
    "rssi_resid_mean_1h": ("세기", "MMSI 별 1시간 중심창 평균 잔차(국소)"),
    "rssi_std_f20":     ("세기", "프레임 단위 RSSI 20프레임 이동 표준편차(기존)"),
    "rssi_dev":         ("세기", "RSSI − 100행 이동평균(기존)"),
    # 정적 정보 (Msg 5)
    "has_msg5":         ("정적", "이 MMSI 의 Msg 5 가 구간에 있나"),
    "callsign_foreign_kr": ("정적", "한국 MID 인데 호출부호가 외국 ITU 접두(정규형 4~7자)인 Msg 5 가 있나 — MID–호출부호 일치"),
    "static_name_n":    ("정적", "24시간 칸 안 선명 가짓수의 최댓값"),
    "static_dest_n":    ("정적", "24시간 칸 안 목적지 가짓수의 최댓값"),
    "static_dims_n":    ("정적", "24시간 칸 안 치수 가짓수의 최댓값"),
    # 채널
    "frame_nch":        ("채널", "이 MMSI 가 이 프레임에서 쓴 채널 수(1·2)"),
    "frame_n_reports":  ("채널", "이 MMSI 의 이 프레임 위치 보고 수"),
    "single_ch_run":    ("채널", "† 같은 한 채널만 쓴 프레임이 끊김 없이 이어진 길이(이 프레임 포함, 두 채널이면 0)"),
    "mmsi_chA_share":   ("채널", "이 MMSI 위치 보고 중 A 채널 비율"),
    # SOTDMA comm state (기존 build_ml_table feature)
    "slot_timeout":     ("통신상태", "slot time-out(0~7)"),
    "sub_message":      ("통신상태", "sub message(슬롯 번호·offset·UTC — time-out 에 따라 뜻이 다름)"),
    "timeout_hi_40":    ("통신상태", "time-out ≥3 비율, msg 1·2·비홍수 스트림 40건 중심창(기존)"),
    "timeout_hi_all":   ("통신상태", "time-out ≥3 비율, 그 배 전체(기존)"),
    "sync_mult_dev":    ("통신상태", "(슬롯−sub message) 가 37.5 배수에서 벗어난 정도(time-out 2·4·6 행, 기존)"),
    "sync_mult_k":      ("통신상태", "그 배수 k(시계 오차 초, 기존)"),
    "sync_mult_rate":   ("통신상태", "그 배의 37.5 배수 비율(기존)"),
    "resel_hidev_rate": ("통신상태", "time-out 0 행 재선택 고편차 비율, 16건 중심창(기존)"),
    # 보고 주기
    "speed":            ("주기", "SOG(kn, 102.3=미상은 결측)"),
    "dt_prev":          ("주기", "† 직전 위치 보고와의 간격(s)"),
    "dt_next":          ("주기", "▶ † 다음 위치 보고까지 간격(s) — 후행 증거 도착 후 확정"),
    "nominal_ratio":    ("주기", "직전 간격 / SOG 공칭 주기(10·6·2 s)"),
    "ri_fast_rate_60":  ("주기", "공칭 절반 미만 간격 비율, 60건 중심창(기존)"),
    # ── 2026-10-08 ML 통합 §2 새 후보 — 룰베이스 9코드가 보는 물리량 + 사용자 질문 4(예고 슬롯) ──
    # 보고주기 (Table 1 전체 — 항해 상태·변침까지. 생성기 ReportIntervalTable 과 같은 해석)
    "status":           ("주기", "항해 상태(Msg 1·2·3 nav status 0~15; 1 정박·5 계류)"),
    "turning":          ("주기", "변침 중인가 — 선수(없으면 침로) 30 s 원형 평균에서 5° 넘게 벗어남(동결 룰베이스 logic 과 같은 식)"),
    "nominal_t1":       ("주기", "Table 1 공칭 주기(s) — 정박·계류 ≤3 kn 180, 그 외 SOG 구간 10·6·2, 변침 3⅓·2"),
    "nominal_ratio_t1": ("주기", "직전 간격 / Table 1 공칭 주기(항해 상태·변침 반영)"),
    "k_multiple":       ("주기", "직전 간격이 공칭의 몇 배인가(반올림) — 1 정상, ≥2 유실 또는 과소 보고"),
    "grid_dev_norm":    ("주기", "|직전 간격 − k·공칭| / 공칭 — 정수배 격자에서 벗어난 정도(RI_INTERVAL_BAD 의 축)"),
    "dt_med_10":        ("주기", "† 최근 10개 간격의 중앙값(s)"),
    "dt_p10_10":        ("주기", "† 최근 10개 간격의 p10(s)"),
    "dt_p90_10":        ("주기", "† 최근 10개 간격의 p90(s)"),
    "ri_p10_ratio_10":  ("주기", "최근 10개 간격의 p10 / 공칭 — 동결 RI_UNDER_REPORT 와 같은 정의(≥1.5 면 습성적 저율), 단 feature"),
    "ri_slow_rate_60":  ("주기", "공칭×1.5 를 넘는 간격 비율, 60건 중심창 — 과속 비율의 짝"),
    "dt_cv_20":         ("주기", "최근 20개 간격의 변동계수(표준편차/평균) — 유실(들쭉날쭉)과 과소 보고 설정(일정)을 가른다"),
    # 통신상태 — "다음 슬롯을 예고대로 썼는가"(사용자 질문 4), time-out 감소 순서, 슬롯 번호 일치
    "to_chain_err":     ("통신상태", "같은 (채널, 슬롯)의 직전 사용 대비 time-out 감소 오차 = (이전−현재) − 지난 프레임 수 (0 정상, 재초기화 제외)"),
    "to_chain_err_rate_40": ("통신상태", "그 오차가 0 이 아닌 비율, Msg 1·2 40건 중심창"),
    "to_reinit_bad":    ("통신상태", "재초기화(time-out 이 이전보다 큼)인데 값이 3~7 밖인가(재초기화 행만, 그 외 결측)"),
    "promise_kept":     ("통신상태", "직전 프레임의 예고(time-out 0 의 slot offset)대로 이 프레임에 쐈는가 — 예고가 있던 배의 행만, 그 외 결측"),
    "promise_err_slots": ("통신상태", "† 예고 슬롯과 실제 슬롯의 차(슬롯, 절댓값)"),
    "promise_keep_rate_20": ("통신상태", "예고 이행 비율, 그 배의 최근 20건 예고 중심창"),
    "promise_kept_next": ("통신상태", "▶ 이 행이 예고한 다음 슬롯을 다음 프레임에 실제로 썼는가(예고 행만) — 다음 프레임 도착 후 확정"),
    "slot_num_mismatch": ("통신상태", "time-out 2·4·6 행에서 sub message(슬롯 번호) ≠ 실제 슬롯인가(그 행만, 그 외 결측)"),
    "slot_num_delta":   ("통신상태", "† 그 차이의 절댓값(슬롯)"),
    "slot_num_mismatch_rate": ("통신상태", "그 배의 time-out 2·4·6 행 중 불일치 비율"),
    "resel_dev_ni":     ("통신상태", "time-out 0 행의 재선택 편차 |offset − 2250| / NI(그 배 프레임당 슬롯 수로 추정) — 연속값"),
    # 점유·침범 — 이 (프레임, 채널, 슬롯)을 남이 쓰거나 예약했나
    "slot_occupancy_n": ("점유", "† 같은 (프레임, 채널, 슬롯)에서 들린 서로 다른 국 수(수신소 1)"),
    "slot_owned_by_other": ("점유", "다른 배가 앞 프레임에 time-out T 로 점유를 선언한 (채널, 슬롯)을 그 T 프레임 안에 썼는가"),
    "owned_dist_km":    ("점유", "† 그 점유 선언 배와의 거리(km, 가장 가까운 것)"),
    "slot_promised_by_other": ("점유", "다른 배가 직전 프레임에 예고(time-out 0)한 (채널, 슬롯)인가"),
    "is_reserved_fatdma": ("점유", "정식 기지국(화이트리스트) Msg 20 이 예약한 (채널, 슬롯, 프레임)인가 — 예약 offset 은 Msg 20 송신 슬롯 기준 상대값, timeout 분 동안 유효 (2026-10-09: 선박 형식·목록 밖 국의 Msg 20 은 제외)"),
    "is_reserved_fatdma_any": ("점유", "정식 기지국이 구간 안 어느 때든 선언한 예약 배치(채널, 슬롯)에 드는가 — Msg 20 이 유실된 프레임도 덮는다(기지국 FATDMA 배치는 고정이라는 가정)"),
    "chain_start_timeout": ("통신상태", "이 행이 속한 (채널, 슬롯) 체인의 첫 관측 time-out 값 — 정상 재초기화는 3~7, 1~2 는 Table 16 밖(유실로 첫 행을 놓치면 낮게 보일 수 있다)"),
    "chain_start_bad_rate_20": ("통신상태", "체인 첫 관측 time-out ≤2 인 행 비율, Msg 1·2 20건 중심창"),
    "grid_dev_med_10": ("주기", "격자 편차(grid_dev_norm)의 최근 10개 중앙값 — RI_INTERVAL_BAD 의 창 버전"),
    "grid_dev_rate_20": ("주기", "격자 편차 > 0.2 인 간격 비율, 20건 중심창"),
    # 위치
    "frame_rssi_spread": ("위치", "같은 MMSI·같은 프레임 위치 보고들의 RSSI 최대−최소(dB) — 두 자리 송신기는 세기도 갈린다"),
    "heading_rate":     ("위치", "† 직전 위치 보고 대비 선수(없으면 침로) 변화율(°/s)"),
    "track_bend_deg":   ("위치", "직전 두 변위 벡터 사이 꺾임각(°)"),
    # 세기 — SNR 잔차(build_risk_map 과 같은 방식: 거리 대비 SNR 기대값을 뺀 값)
    "snr_resid":        ("세기", "관측 SNR − 기대 SNR(신고 위치, 수신소 구간 중앙값 거리 모델)"),
    "snr_resid_mean_1h": ("세기", "MMSI 별 1시간 중심창 평균 SNR 잔차"),
    "snr_resid_mean_24h": ("세기", "MMSI 별 24시간 중심창 평균 SNR 잔차"),
    # 채널
    "single_ch_run_share": ("채널", "한 채널만 쓴 프레임 연속 길이 / 그 배가 들린 프레임 수 — 비율형"),
}
FORWARD = {"dt_next", "promise_kept_next"}
LOG1P = {k for k, (_, d) in FEATURES.items() if "†" in d}

# ── 배 단위 feature (2026-10-08 A2 §5 메모 2) — SHAP "더하기" 후보에서 뺀다 ─────────────────
# 배 안에서 값이 (거의) 변하지 않거나 재적 길이·행 수를 세는 것 — 코드의 물리량이 아니라 "주입된 배·벌"을 외우는 축이 된다
# (1단계 ds_008 에서 G xgb 19코드 평균 84→65 의 원인). 코드 정의에 꼭 필요한 것(mmsi_*_fmt·wl_* 등)은 손 목록(XGB_PER_CODE)에
# 이미 있어 그대로 쓰고, 여기 적힌 것은 손 목록에 없는 코드에 "더해지지" 않는다. select_features.py 가 학습표에서
# "배별 표준편차 0 인 배 비율" 로 상수를 따로 측정해 합친다(feature_selection_G.json 의 ship_level_audit).
SHIP_LEVEL: dict[str, str] = {
    "residency_min": "첫·끝 프레임 간격 — 재적 길이(배 상수)",
    "rssi_resid_n_24h": "24시간 창의 행 수 — 행 수 계열",
    "mmsi_n_msg4": "구간 전체 Msg 4 건수 — 행 수 계열",
    "mmsi_m20_frames": "구간 전체 Msg 20 프레임 수 — 행 수 계열",
    "birth_crowd": "처음 나타난 프레임의 동반 출현 수 — 배 상수",
    "mmsi_chA_share": "구간 전체 A 채널 비율 — 배 상수",
    "on_land_rate": "구간 전체 격자 밖 비율 — 배 상수",
    "timeout_hi_all": "그 배 전체 time-out ≥3 비율 — 배 상수",
    "sync_mult_rate": "그 배 전체 37.5 배수 비율 — 배 상수",
    "slot_num_mismatch_rate": "그 배 전체 슬롯 번호 불일치 비율 — 배 상수",
    "static_name_n": "24시간 칸 선명 가짓수 — 배 상수", "static_dest_n": "24시간 칸 목적지 가짓수 — 배 상수",
    "static_dims_n": "24시간 칸 치수 가짓수 — 배 상수",
    "has_msg5": "Msg 5 유무 — 배 상수", "callsign_foreign_kr": "호출부호 모순 유무 — 배 상수",
    "mmsi_split_run": "구간 전체 최장 연속 길이 — 배 상수",
    "single_ch_run_share": "연속 길이 / 들린 프레임 수 — 재적 길이 계열",
    "rssi_resid_mean_24h": "24시간 중심창 평균 — 하루 벌에서 배 상수에 가깝다",
    "rssi_resid_z_24h": "24시간 창 유의성 — 행 수 × 평균", "snr_resid_mean_24h": "24시간 중심창 평균 SNR 잔차",
    "station_has_vdo": "국 자체 속성", "wl_listed": "MMSI 자체 속성", "wl_adjacent": "MMSI 자체 속성",
    "mid_korea": "MMSI 자체 속성", "mmsi_ship_fmt": "MMSI 자체 속성", "mmsi_base_fmt": "MMSI 자체 속성",
    "m20_layout_share": "그 국 Msg 20 배치 비율 — 국 단위",
}
assert set(SHIP_LEVEL) <= set(FEATURES), sorted(set(SHIP_LEVEL) - set(FEATURES))

# ── XGBoost 코드별 목록 — (feature, 그 코드에 왜 필요한가) ────────────
_MSG_ALL = ["mt_4", "mt_16", "mt_20", "mt_2223"]
XGB_PER_CODE: dict[str, list[tuple[str, str]]] = {
    "UNAUTH_BASE_STATION": [
        ("mt_4", "Msg 4 는 기지국만 낸다 — 선박 형식이 내면 무허가"),
        ("mt_20", "Msg 20 도 기지국 전용"),
        ("mt_16", "Msg 16 은 다른 라벨(할당) — 가르는 축"),
        ("mt_2223", "Msg 22·23 은 다른 라벨(채널 관리) — 가르는 축"),
        ("mmsi_ship_fmt", "보낸 쪽이 선박 형식인가 — 무허가의 정의"),
        ("mmsi_base_fmt", "기지국 형식이면 정상 국(또는 사칭 쪽 라벨)"),
        ("mmsi_n_msg4", "Msg 4 를 낸 적이 있으면 예약 점거(U4)가 아니라 이쪽"),
        ("mmsi_m20_frames", "Msg 20 반복 정도 — 예약 점거와 가르는 축"),
    ],
    "UNAUTH_ASSIGNMENT": [
        ("mt_16", "Msg 16 = 할당 명령, 기지국 전용"),
        ("mt_4", "다른 무허가 라벨과 가르는 축"),
        ("mt_20", "다른 무허가 라벨과 가르는 축"),
        ("mt_2223", "다른 무허가 라벨과 가르는 축"),
        ("mmsi_ship_fmt", "보낸 쪽이 선박 형식인가"),
        ("mmsi_base_fmt", "기지국 형식이면 정상 할당"),
    ],
    "UNAUTH_CHANNEL_MGMT": [
        ("mt_2223", "Msg 22·23 = 채널 관리, 기지국 전용"),
        ("mt_4", "다른 무허가 라벨과 가르는 축"),
        ("mt_16", "다른 무허가 라벨과 가르는 축"),
        ("mt_20", "다른 무허가 라벨과 가르는 축"),
        ("mmsi_ship_fmt", "보낸 쪽이 선박 형식인가"),
        ("mmsi_base_fmt", "기지국 형식이면 정상 채널 관리"),
    ],
    "UNAUTH_RESERVATION": [
        ("mt_20", "예약 점거는 Msg 20 행에 붙는다"),
        ("mt_4", "Msg 4 행은 이 라벨이 아니다"),
        ("mmsi_ship_fmt", "선박 형식 MMSI 의 기지국 메시지"),
        ("mmsi_base_fmt", "기지국 형식이면 정상 예약"),
        ("mmsi_n_msg4", "Msg 4 를 한 번도 안 낸 MMSI 인가 — U4 의 정의"),
        ("mmsi_m20_frames", "Msg 20 을 여러 프레임 되풀이했나"),
    ],
    "SPOOF_BASE_STATION": [
        ("mmsi_base_fmt", "기지국 형식 MMSI 의 송신만 대상"),
        ("mt_4", "사칭 국이 내는 메시지 종류"),
        ("mt_20", "사칭 국이 내는 메시지 종류"),
        ("mt_2223", "사칭 국이 내는 메시지 종류"),
        ("mt_16", "사칭 국이 내는 메시지 종류"),
        ("wl_listed", "목록 밖 국은 상위 라벨(FOREIGN 포함)"),
        ("wl_adjacent", "관할 밖 국(adjacent=0)도 상위 라벨"),
        ("station_has_vdo", "VDO 로그가 있는 국만 VDO 대조가 성립"),
        ("vdo_gap_ms", "VDO 짝이 없으면(시각 차 큼) 그 국이 실제로 쏜 게 아니다"),
        ("station_pos_km", "Msg 4 좌표가 등록 좌표에서 벗어나면 재원 불일치"),
        ("m20_layout_share", "그 국이 안 쓰는 드문 예약 배치면 재원 불일치"),
        ("rssi_resid", "다른 자리에서 쏜 세기(룰은 기본 꺼짐 — ML 이 쓸 수 있나 본다)"),
        ("rssi_resid_mean_1h", "같은 근거의 1시간 평균"),
    ],
    "SPOOF_BASE_STATION:FOREIGN": [
        ("mmsi_base_fmt", "기지국 형식 MMSI 인가"),
        ("wl_listed", "화이트리스트에 없으면 관할 밖"),
        ("wl_adjacent", "adjacent=0 이면 관할 밖"),
        ("mt_4", "관할 밖 국이 내는 메시지 종류"),
        ("mt_20", "관할 밖 국이 내는 메시지 종류"),
        ("mt_2223", "관할 밖 국이 내는 메시지 종류"),
        ("mt_16", "관할 밖 국이 내는 메시지 종류"),
    ],
    "SLOT_FLOOD": [
        ("slots_in_frame", "한 국이 한 프레임에 상한 넘게 점유 — 정의 그 자체"),
        ("frame_load", "프레임 전체 부하 — 홍수 프레임의 맥락"),
        ("mt_pos", "홍수는 위치 보고 연사"),
        ("mmsi_ship_fmt", "선박 형식 국의 연사"),
        ("dt_prev", "초 단위 연사 간격"),
    ],
    "GHOST_FLEET": [
        ("new_mmsi_in_frame", "새 MMSI 무더기 출현 프레임"),
        ("birth_crowd", "이 배가 무리와 함께 태어났나"),
        ("residency_min", "가짜 배는 몇 분 떠 있다 사라진다"),
        ("mt_pos", "유령은 위치 보고"),
        ("mmsi_ship_fmt", "선박 형식"),
        ("rssi_resid_mean_24h", "한 송신기에서 나온 가짜 배 무리의 세기"),
        ("on_land_rate", "가짜 궤적은 물리와 안 맞는다"),
    ],
    "INTERROGATION_FLOOD": [
        ("mt_query", "질의 메시지"),
        ("mt_response", "공격이 태운 응답 슬롯도 라벨"),
        ("query_in_frame", "한 국이 한 프레임에 보낸 질의 수 — 정의"),
        ("frame_query_max", "응답 행이 공격 프레임에 있나"),
        ("frame_load", "프레임 부하 맥락"),
    ],
    "SPOOF_POSITION_RSSI": [
        ("rssi", "관측 세기"),
        ("rssi_resid", "신고 위치로 기대한 세기와의 차 — 행 하나(σ≈10 dB)"),
        ("rssi_resid_mean_24h", "배 단위 평균 잔차 — 룰의 판정 축"),
        ("rssi_resid_n_24h", "평균이 몇 행에서 나왔나"),
        ("rssi_resid_z_24h", "평균 잔차의 유의성"),
        ("rssi_resid_mean_1h", "국소 평균(가림 구역 흔들림과 가르기)"),
        ("dist_site_km", "거리 모델의 입력 — 거리에 따라 잔차 분포가 다르다"),
        ("slots_in_frame", "홍수 선박은 세기 흐름이 뒤틀려 룰이 제외"),
        ("mt_pos", "위치 보고 행만"),
        ("mmsi_ship_fmt", "선박만"),
        ("anchor_dist_km", "순간이동·복제 행은 다른 라벨의 몫"),
    ],
    "SPOOF_STATIC_DATA": [
        ("callsign_foreign_kr", "한국 MID–외국 호출부호 — (i) 국적 모순"),
        ("mid_korea", "MID 가 한국인가"),
        ("static_name_n", "선명 가짓수 — (ii) 정적 정보 변동"),
        ("static_dest_n", "목적지 가짓수"),
        ("static_dims_n", "치수 가짓수"),
        ("has_msg5", "Msg 5 가 있어야 판정 가능"),
        ("mt_pos", "라벨은 위치 보고에도 붙는다"),
        ("mt_static", "라벨은 Msg 5 에도 붙는다"),
        ("mmsi_ship_fmt", "선박만"),
    ],
    "ON_LAND": [
        ("on_land_cell", "이 좌표가 격자 밖인가"),
        ("on_land_rate", "그 배 좌표의 격자 밖 비율 — 룰의 판정 축"),
        ("mt_pos", "위치 보고만"),
        ("speed", "육상 송신기는 정지"),
        ("implied_kn", "조작 좌표(사칭)의 격자 밖 이탈은 육지 송신이 아니다"),
        ("anchor_dist_km", "같은 이유 — 사칭 행과 가르는 축"),
        ("mmsi_split_run", "같은 이유 — 복제 배와 가르는 축"),
    ],
    "SLOT_RESELECT_OUT_OF_SI": [
        ("slot_timeout", "time-out 0 행이 재선택 행"),
        ("sub_message", "time-out 0 이면 slot offset — 재선택 편차"),
        ("resel_hidev_rate", "SI 밖 재선택 비율 — 룰의 판정 축"),
        ("mt_pos", "SOTDMA 위치 보고만"),
        ("slots_in_frame", "홍수 연사 맥락"),
    ],
    "SLOT_SYNC_OFFSET_DIST": [
        ("slot_timeout", "time-out 2·4·6 행만 sub message 가 슬롯 번호"),
        ("sub_message", "예고 슬롯"),
        ("sync_mult_dev", "차이가 37.5 배수인가 — 시계 오차의 지문"),
        ("sync_mult_k", "몇 초 어긋났나"),
        ("sync_mult_rate", "그 배에서 배수 비율 — 룰의 판정 축"),
        ("slots_in_frame", "홍수 프레임은 룰이 제외"),
    ],
    "TIMEOUT_DIST_BAD": [
        ("slot_timeout", "라벨은 time-out ≤2 행에"),
        ("timeout_hi_40", "time-out ≥3 비율 창 — 룰의 판정 축"),
        ("timeout_hi_all", "그 배 전체 비율"),
        ("slots_in_frame", "홍수 프레임은 룰이 제외"),
        ("mt_pos", "SOTDMA 위치 보고만"),
        ("chain_start_timeout", "체인 첫 관측 time-out(1~2 면 Table 16 밖 재초기화)"), ("chain_start_bad_rate_20", "그 비율 창"),
    ],
    "RI_DIST_BAD": [
        ("speed", "공칭 주기를 정하는 SOG"),
        ("dt_prev", "보고 간격"),
        ("dt_next", "▶ 다음 간격 — 판정 지연(B팔)"),
        ("nominal_ratio", "간격 / 공칭 주기"),
        ("ri_fast_rate_60", "공칭 절반 미만 비율 창 — 룰의 판정 축"),
        ("slots_in_frame", "홍수 프레임은 룰이 제외"),
    ],
    "SPOOF_CLONE": [
        ("frame_pos_spread_km", "같은 프레임 두 위치 거리 — 두 송신기"),
        ("mmsi_split_run", "갈라진 프레임이 연속인가 — 복제의 정의(순간이동은 떨어져 있다)"),
        ("anchor_dist_km", "원래 궤적에서 먼 쪽이 복제 행"),
        ("step_km", "직전 보고와의 거리"),
        ("implied_kn", "두 궤적이 섞이면 함축 속도가 폭발"),
        ("mt_pos", "위치 보고만"),
        ("rssi_resid", "다른 자리 송신기의 세기"),
    ],
    "SPOOF_TELEPORT": [
        ("anchor_dist_km", "원래 궤적 앵커에서의 거리 — 룰의 판정 축"),
        ("step_km", "튄 거리"),
        ("implied_kn", "배가 낼 수 없는 속도로 튀었나"),
        ("frame_pos_spread_km", "출발·복귀 프레임의 두 자리"),
        ("mmsi_split_run", "복제와 가르는 축(연속이면 복제)"),
        ("dt_prev", "몇 분 안 들리다 나타났나"),
        ("mt_pos", "위치 보고만"),
        ("slots_in_frame", "홍수 프레임은 룰이 제외"),
    ],
    "CH_ALTERNATION_FAIL": [
        ("single_ch_run", "한 채널만 쓴 프레임 연속 길이 — 룰의 판정 축"),
        ("frame_nch", "이 프레임에 두 채널이 다 보였나"),
        ("frame_n_reports", "보고가 적은 프레임은 우연히 한 채널(유실)"),
        ("mmsi_chA_share", "배 전체로는 교대하나"),
        ("mt_pos", "위치 보고만"),
        ("slots_in_frame", "홍수 프레임은 룰이 제외"),
    ],
    "RI_DIST_SLOW": [
        ("speed", "공칭 주기를 정하는 SOG"), ("status", "정박·계류면 공칭 180 s"),
        ("dt_prev", "보고 간격"), ("nominal_ratio_t1", "간격 / Table 1 공칭"),
        ("ri_p10_ratio_10", "최근 10개 p10 / 공칭 — 룰의 유실 구분 축"),
        ("ri_slow_rate_60", "공칭×1.5 초과 비율 창 — 룰의 판정 축"),
        ("rssi_resid_mean_1h", "세기가 약하면 못 받은 것"), ("snr_resid_mean_1h", "잡음비 잔차"),
    ],
    # ── 동결 룰베이스 EVENT9 (2026-10-08 ML 통합 §1) — "손으로 고른 목록". 실제 학습 feature 는
    #    select_features.py 가 전부 넣고 SHAP 으로 거른 결과(설정 JSON 의 selection)가 우선한다.
    "RI_TOO_FAST": [
        ("speed", "공칭 주기를 정하는 SOG"), ("status", "정박·계류면 공칭 180 s"),
        ("turning", "변침 중이면 공칭이 3배 빨라진다(규정 동작)"),
        ("dt_prev", "보고 간격"), ("dt_next", "▶ 다음 간격 — 판정 지연(B팔)"),
        ("nominal_ratio_t1", "간격 / Table 1 공칭"), ("ri_fast_rate_60", "공칭 절반 미만 비율 창"),
        ("dt_med_10", "최근 간격 중앙값"), ("slots_in_frame", "홍수 연사와 가르는 축"),
    ],
    "RI_UNDER_REPORT": [
        ("speed", "공칭 주기를 정하는 SOG"), ("status", "정박·계류면 공칭 180 s"),
        ("dt_prev", "보고 간격"), ("nominal_ratio_t1", "간격 / Table 1 공칭"),
        ("ri_p10_ratio_10", "최근 10개 p10 / 공칭 — 동결 룰과 같은 정의"),
        ("ri_slow_rate_60", "공칭×1.5 초과 비율 창"), ("dt_cv_20", "유실(들쭉날쭉)과 설정(일정)을 가른다"),
        ("rssi_resid_mean_1h", "세기가 약하면 유실 쪽"), ("snr", "잡음비가 낮으면 유실 쪽"),
    ],
    "RI_INTERVAL_BAD": [
        ("speed", "공칭 주기를 정하는 SOG"), ("status", "정박·계류면 공칭 180 s"),
        ("turning", "변침 주기 격자(3⅓·2 s)와 가르는 축"),
        ("dt_prev", "보고 간격"), ("nominal_ratio_t1", "간격 / Table 1 공칭"),
        ("grid_dev_norm", "정수배 격자에서 벗어난 정도 — 룰의 판정 축"), ("k_multiple", "몇 배 격자 근처인가"),
        ("dt_cv_20", "격자 밖 간격이 일정하면 설정"),
        ("grid_dev_med_10", "격자 편차 최근 10개 중앙값 — 유실로 생긴 한 행의 편차와 가른다"), ("grid_dev_rate_20", "격자 밖 간격 비율 창"),
    ],
    "TIMEOUT_NOT_DECREMENTED": [
        ("slot_timeout", "time-out 값"), ("to_chain_err", "같은 슬롯 직전 사용 대비 감소 오차 — 룰의 판정 축"),
        ("to_chain_err_rate_40", "그 오차 비율 창"), ("timeout_hi_40", "time-out 분포(분포 기반 짝 코드의 축)"),
        ("mt_pos", "SOTDMA 위치 보고만"),
        ("chain_start_timeout", "재초기화 값 1~2(OUT_OF_RANGE)와 가르는 축 — 안 줄이는 배는 3~7 에서 시작"),
    ],
    "TIMEOUT_REINIT_OUT_OF_RANGE": [
        ("slot_timeout", "time-out 값"), ("to_reinit_bad", "재초기화 값이 3~7 밖 — 룰의 판정 축"),
        ("to_chain_err_rate_40", "체인 오차 비율 창"), ("timeout_hi_40", "time-out ≥3 비율 창"),
        ("timeout_hi_all", "그 배 전체 비율"),
        ("chain_start_timeout", "체인 첫 관측 time-out(1~2 면 Table 16 밖 재초기화)"), ("chain_start_bad_rate_20", "그 비율 창"),
    ],
    "SLOT_NUM_MISMATCH": [
        ("slot_timeout", "2·4·6 행만 sub message 가 슬롯 번호"), ("sub_message", "보고한 슬롯"),
        ("slot_num_mismatch", "보고 슬롯 ≠ 관측 슬롯 — 룰의 판정 축"), ("slot_num_delta", "차이 크기"),
        ("slot_num_mismatch_rate", "그 배의 불일치 비율"), ("sync_mult_dev", "37.5 배수면 동기 오프셋(다른 코드)"),
        ("promise_kept", "예고 이행 여부 — 슬롯 체인 불량과 같은 계열"), ("promise_err_slots", "예고 슬롯과의 차"),
    ],
    "SLOT_NUM_OFFSET_SYNC": [
        ("slot_timeout", "2·4·6 행만"), ("sub_message", "보고한 슬롯"),
        ("sync_mult_dev", "차이가 37.5 배수인가 — 시계 오차의 지문"), ("sync_mult_k", "몇 초 어긋났나"),
        ("sync_mult_rate", "그 배의 배수 비율 — 룰의 판정 축(일정함)"), ("slot_num_mismatch_rate", "불일치 비율"),
    ],
    "INTRUSION_OFFENSE": [
        ("slot_occupancy_n", "같은 슬롯에서 들린 국 수"), ("slot_owned_by_other", "남이 점유 선언한 슬롯인가 — 룰의 판정 축"),
        ("owned_dist_km", "그 배와의 거리 — 근거리(≤15 km)는 서로 들린다"),
        ("slot_promised_by_other", "남이 예고한 슬롯인가"), ("resel_dev_ni", "재선택 편차"),
        ("slot_timeout", "time-out 값"),
    ],
    "FATDMA_INTRUSION": [
        ("is_reserved_fatdma", "정식 기지국 Msg 20 예약 슬롯인가 — 룰의 판정 축"),
        ("is_reserved_fatdma_any", "구간 안 정식 국 예약 배치(유실된 Msg 20 프레임도 덮음)"), ("slot_occupancy_n", "같은 슬롯에서 들린 국 수"),
        ("slot_owned_by_other", "선박 점유와 가르는 축"), ("mt_pos", "위치 보고만"), ("slot_timeout", "time-out 값"),
    ],
}

# ── kNN 공통 — 19코드가 한 거리 공간을 쓴다 ─────────────────────────
# 코드마다 결정 축이 달라 전부 넣으면 무관 축이 거리를 희석한다(kNN 트랙 v3 실측: 40개 공간에서
# SLOT 2종 실패). 그래서 코드별 <b>핵심 축 하나씩</b> + 메시지 종류·형식만 고른다.
KNN_COMMON: list[str] = [
    "mt_pos", "mt_static", "mt_4", "mt_16", "mt_20", "mt_2223", "mt_query", "mt_response",
    "mmsi_ship_fmt", "mmsi_base_fmt", "wl_adjacent", "station_has_vdo", "vdo_gap_ms",
    "mmsi_n_msg4", "mmsi_m20_frames", "slots_in_frame", "query_in_frame", "birth_crowd",
    "residency_min", "frame_pos_spread_km", "mmsi_split_run", "anchor_dist_km", "implied_kn",
    "on_land_rate", "rssi_resid_mean_24h", "rssi_resid_z_24h", "callsign_foreign_kr",
    "static_name_n", "static_dest_n", "static_dims_n", "single_ch_run", "timeout_hi_40",
    "sync_mult_rate", "resel_hidev_rate", "ri_fast_rate_60", "nominal_ratio",
]

# ── 금지 ────────────────────────────────────────────────────────────
FORBIDDEN_EXACT = {
    "mmsi", "ri_reason", "actual_gap", "is_violation", "chain_kind",
    "anomaly_types", "vessel_labels", "vessel_profile", "split", "split_gen",
    "truth_msg", "truth_vessel", "truth_matched", "verdict",
    "run", "ship_family", "grp", "track_mmsi",          # 벌 이름·항적 가족·무리 — 배(벌)를 알아맞히는 지문 (2026-10-08 A2)
}
FORBIDDEN_PREFIX = ("y_truth__", "y_rule__", "truth_", "hold_", "p_", "prob_", "over_")


def _rule_code_names() -> set[str]:
    """룰베이스·위협 엔진 판정 코드 이름 — feature 로 새면 판정값 금지 위반이다."""
    names = set(CODES)
    try:
        from aisint.core.features import FEATURE_EXCLUDE
        names |= set(FEATURE_EXCLUDE)
    except Exception:          # noqa: BLE001 — core 가 없어도 위협 코드 검사는 한다
        pass
    names |= {"RI_TOO_FAST", "RI_UNDER_REPORT", "RI_INTERVAL_BAD", "TIMEOUT_NOT_DECREMENTED",
              "TIMEOUT_REINIT_OUT_OF_RANGE", "SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC",
              "SLOT_CHAIN_BAD", "CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL", "INTRUSION_OFFENSE",
              "INTRUSION_HABITUAL", "FATDMA_INTRUSION", "SPOOF_ASM_RSSI"}
    return names


def check_features(cols, where: str = "") -> list[str]:
    """금지 열이 하나라도 있으면 멈춘다. 정의되지 않은 열도 멈춘다(우발 혼입 방지)."""
    cols = list(cols)
    bad = sorted({c for c in cols
                  if c in FORBIDDEN_EXACT or c in _rule_code_names()
                  or c.startswith(FORBIDDEN_PREFIX)})
    unknown = sorted({c for c in cols if c not in FEATURES})
    if bad or unknown:
        raise ValueError(f"금지 feature 검사 실패{(' — ' + where) if where else ''}: "
                         f"금지 {bad} · 정의 밖 {unknown}")
    return cols


def config() -> dict:
    """학습 코드가 읽는 설정의 <b>정의 부분</b>(문서 표와 같은 원천 — 코드에서만 나온다).

    `xgb` = 손으로 고른 코드별 목록(선택 전 기본), `candidates` = 후보 전부(FEATURES). 전부 넣고 SHAP 으로
    거른 결과는 `select_features.py` 가 같은 파일의 `selection` 블록에 쓴다 — 학습·예측은 `xgb_features()`·
    `knn_features()`·`winsor_bounds()` 로 읽어 selection 이 있으면 그것을, 없으면 손 목록을 쓴다.
    """
    xgb = {c: [f for f, _ in XGB_PER_CODE[c]] for c in CODES}
    return {"codes": CODES, "threat_codes": THREAT_CODES, "rule_codes": RULE_CODES,
            "xgb": xgb, "knn": list(KNN_COMMON), "candidates": list(FEATURES),
            "forward": sorted(FORWARD), "log1p": sorted(LOG1P),
            "truth_criterion": dict(TRUTH_CRITERION), "hold_group": dict(HOLD_GROUP),
            "features": {k: {"group": g, "desc": d} for k, (g, d) in FEATURES.items()}}


def _check_selection(sel: dict) -> None:
    for c, r in (sel.get("per_code") or {}).items():
        check_features(r.get("kept", []), f"selection xgb {c}")
        check_features((r.get("winsorize") or {}).get("bounds", {}).keys(), f"selection winsorize {c}")
    if sel.get("knn", {}).get("kept"):
        check_features(sel["knn"]["kept"], "selection knn")


def write_config(path: Path = CONFIG_JSON, selection: dict | None = None) -> Path:
    """정의 부분을 쓴다. selection 을 주면 그 블록을 함께 쓰고, 안 주면 파일에 있던 selection 을 보존한다
    (표를 다시 만들어도 거르기 결과가 지워지지 않게). 코드 목록이나 feature 사전이 바뀌면 selection 은 버린다."""
    cfg = config()
    for c, fs in cfg["xgb"].items():
        check_features(fs, f"xgb {c}")
    check_features(cfg["knn"], "knn")
    if selection is None and path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        sel = old.get("selection")
        if sel and old.get("codes") == cfg["codes"] and old.get("candidates") == cfg["candidates"]:
            selection = sel
    if selection:
        _check_selection(selection)
        cfg["selection"] = selection
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_config(path: Path = CONFIG_JSON) -> dict:
    """설정 파일을 읽고 다시 검사한다 — 파일을 손으로 고쳐 금지 열을 넣어도 여기서 걸린다."""
    if not path.exists():
        write_config(path)
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for c, fs in cfg["xgb"].items():
        check_features(fs, f"xgb {c}")
    check_features(cfg["knn"], "knn")
    if cfg.get("selection"):
        _check_selection(cfg["selection"])
    return cfg


def xgb_features(cfg: dict, code: str) -> list[str]:
    """XGBoost 코드별 feature — selection(SHAP 으로 거른 결과)이 있으면 그것, 없으면 손 목록."""
    sel = (cfg.get("selection") or {}).get("per_code", {}).get(code)
    feats = sel["kept"] if sel and sel.get("kept") else cfg["xgb"][code]
    return check_features(feats, f"xgb {code}")


def knn_features(cfg: dict) -> list[str]:
    """kNN 공통 feature — selection.knn.kept(채택됐을 때)이 있으면 그것, 없으면 KNN_COMMON."""
    sel = (cfg.get("selection") or {}).get("knn") or {}
    feats = sel["kept"] if sel.get("adopted") and sel.get("kept") else cfg["knn"]
    return check_features(feats, "knn")


def winsor_bounds(cfg: dict, code: str) -> dict[str, tuple[float, float]]:
    """코드별 이상치 절단 경계 {feature: (lo, hi)} — selection 에서 채택된 것만. 없으면 {}."""
    sel = (cfg.get("selection") or {}).get("per_code", {}).get(code) or {}
    w = sel.get("winsorize") or {}
    if not w.get("adopted"):
        return {}
    return {f: (float(lo), float(hi)) for f, (lo, hi) in (w.get("bounds") or {}).items()}


def apply_winsor(X: pd.DataFrame, bounds: dict) -> pd.DataFrame:
    """경계 밖 값을 경계로 자른다(행은 버리지 않는다). 경계가 없으면 그대로."""
    if not bounds:
        return X
    X = X.copy()
    for f, (lo, hi) in bounds.items():
        if f in X.columns:
            X[f] = X[f].clip(lower=lo, upper=hi)
    return X


def doc_tables() -> str:
    """문서용 마크다운 표 — feature 사전, 코드별 XGBoost 목록, kNN 공통 목록."""
    out = ["### feature 사전 († log1p 저장 · ▶ 전방 = 후행 증거 도착 후 확정)", "",
           "| feature | 묶음 | 뜻 |", "|---|---|---|"]
    for k, (g, d) in FEATURES.items():
        out.append(f"| `{k}` | {g} | {d} |")
    out += ["", "### XGBoost — 코드별 feature", ""]
    for c in CODES:
        out += [f"#### `{c}` ({len(XGB_PER_CODE[c])}개)", "", "| feature | 왜 필요한가 |", "|---|---|"]
        out += [f"| `{f}` | {why} |" for f, why in XGB_PER_CODE[c]]
        out.append("")
    out += [f"### kNN — {len(CODES)}코드 공통 기본 ({len(KNN_COMMON)}개 — 선택 결과는 설정 JSON selection.knn)", "",
            ", ".join(f"`{f}`" for f in KNN_COMMON), ""]
    return "\n".join(out)


# ════════════════════════════════════════════════════════════════════
# 계산
# ════════════════════════════════════════════════════════════════════
def _hav1(la1, lo1, la2, lo2) -> float:
    p1, p2 = math.radians(la1), math.radians(la2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2)
    return 12742.0 * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def _anchor_dist(lat: np.ndarray, lon: np.ndarray, km: float) -> np.ndarray:
    """원래 궤적 앵커에서의 거리 — 앵커는 km 안 행만 옮긴다(룰 `_anchor_track` 의 비구간형과 같은 앵커)."""
    n = len(lat)
    out = np.zeros(n)
    if n == 0:
        return out
    a_la, a_lo = lat[0], lon[0]
    for i in range(1, n):
        d = _hav1(a_la, a_lo, lat[i], lon[i])
        out[i] = d
        if d < km:
            a_la, a_lo = lat[i], lon[i]
    return out


def _roll_time_mean(r: pd.Series, key: pd.Series, t: pd.Series, window: str):
    """키별 시간 중심 이동창의 평균·개수 (룰 `_window_offset` 과 같은 창)."""
    mean = pd.Series(np.nan, index=r.index)
    cnt = pd.Series(np.nan, index=r.index)
    for _, g in r.groupby(key, sort=False):
        s = pd.Series(g.to_numpy(), index=pd.DatetimeIndex(t.loc[g.index].to_numpy()))
        roll = s.rolling(window, center=True)
        mean.loc[g.index] = roll.mean().to_numpy()
        cnt.loc[g.index] = roll.count().to_numpy()
    return mean, cnt


def legacy_threat_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """예전 `build_ml_table.add_threat_features` 의 계산 본체 — 주석까지 그대로 옮겼다.

    반환 표의 index 는 raw 를 (mmsi, vsi_time) 로 정렬한 순서의 raw index 이고, 끝에 조인 키
    다섯 열(site_id·mmsi·vsi_time·vsi_slot·channel)이 붙는다. 예전 표는 이 키로 merge 하고,
    새 표(`compute`)는 index 로 붙인다.
    """
    from aisint.engines.threat.geo import on_land

    d = raw.sort_values(["mmsi", "vsi_time"])
    g = d.groupby("mmsi")

    # ── 신호 세기·잡음비 — 룰베이스는 RSSI 를 판정에 쓰지 않는다
    feat = pd.DataFrame(index=d.index)
    feat["rssi"] = d.vsi_rssi.astype(float)
    feat["snr"] = d.vsi_snr.astype(float)
    for w in (20, 100):
        feat[f"rssi_std_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).std())
        feat[f"rssi_mean_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).mean())
    feat["rssi_dev"] = feat["rssi"] - feat["rssi_mean_100"]

    # ── 항행수역 — 좌표가 격자 밖인가
    m = d.lat.notna() & d.lon.notna()
    land = pd.Series(0.0, index=d.index)
    if m.any():
        land.loc[d.index[m]] = on_land(d.loc[m, "lat"].values,
                                       d.loc[m, "lon"].values).astype(float)
    feat["on_land_cell"] = land
    feat["on_land_rate"] = land.groupby(d.mmsi).transform("mean")

    # ── 프레임 점유 — 이 국이 이 프레임에서 몇 슬롯을 쓰나
    feat["slots_in_frame"] = d.groupby(["mmsi", "frame"])["vsi_slot"].transform("size")
    feat["frame_load"] = d.groupby("frame")["vsi_slot"].transform("size")

    # ── time-out 분포 — 규칙과 같은 스트림에서 굴린다
    #
    # 규칙(timeout_dist_bad)은 msg 1 · 홍수 프레임 제외 스트림에서 중심창 40 을
    # 쓴다. feature 가 전체 행에서 굴리면 창 통계가 어긋나 valid 에서 배운 경계가
    # test 선박으로 이전되지 않는다 (v2 재학습에서 실측 — valid F1 0.98 인데
    # test 검출 13.8%).
    flood_row = feat["slots_in_frame"] > 50
    # msg 1·2 — Msg 2(할당 모드)도 같은 SOTDMA comm state 를 싣는다(규칙과 같은 전제)
    to_stream = d.msg_type.isin((1, 2)) & d.slot_timeout.notna() & ~flood_row
    hi = pd.Series(np.where(to_stream, (d.slot_timeout >= 3).astype(float), np.nan),
                   index=d.index)
    feat["timeout_hi_40"] = hi.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(40, min_periods=20, center=True).mean()
                   .reindex(s.index))
    feat["timeout_hi_all"] = hi.groupby(d.mmsi).transform("mean")

    # ── 슬롯 오프셋이 37.5 의 배수인가 (시계 오차의 지문)
    #
    # sub_message 가 슬롯 번호인 것은 time-out ∈ {2,4,6} 일 때뿐이다 — 규칙과 같은
    # 전제다. 예전에는 전 행에서 계산해 다른 의미의 sub_message(offset·UTC)가
    # 잡음으로 섞였고, 그래서 이 축이 무정보였다(PR-AUC 0.03 — 발표 ③의 진단).
    valid_sync = d.slot_timeout.isin((2, 4, 6)) & d.sub_message.notna() & d.vsi_slot.notna()
    diff = (d.vsi_slot - d.sub_message) % 2250
    signed = np.where(diff > 1125, diff - 2250, diff)
    k = np.round(signed / 37.5)
    mdev = np.abs(signed - k * 37.5)
    feat["sync_mult_dev"] = np.where(valid_sync, mdev, np.nan)
    feat["sync_mult_k"] = np.where(valid_sync, k, np.nan)
    is_mult = pd.Series(np.where(valid_sync, (mdev <= 4.0) & (k != 0), np.nan),
                        index=d.index, dtype=float)
    feat["sync_mult_rate"] = is_mult.groupby(d.mmsi).transform("mean")

    # ── 보고 간격이 SOG 공칭 주기의 절반 미만인 비율 (보고주기 과속의 지문)
    dt_s = g["vsi_time"].diff().dt.total_seconds()
    sog = d.speed.where(d.speed < 102.0)
    nominal = np.where(sog < 14, 10.0, np.where(sog < 23, 6.0, 2.0))
    fast = ((dt_s > 0) & (dt_s < nominal * 0.5)).astype(float)
    feat["ri_fast_rate_60"] = fast.groupby(d.mmsi).transform(
        lambda s: s.rolling(60, min_periods=30, center=True).mean())

    # ── 재선택 편차의 고편차 비율 (SI 밖 재선택의 지문 — 진동이라 창으로 본다)
    #
    # 규칙(slot_reselect_out_of_si)과 같은 <b>t0 행만의 스트림</b>에서 창을 굴린다.
    # 전체 행 스트림에서 굴리면 창 16 에 t0 행이 두어 개뿐이라 통계가 무너진다
    # (v2 재학습에서 실측 — valid F1 0.29).
    zero = (d.slot_timeout == 0) & d.sub_message.notna() & d.msg_type.isin((1, 2))
    spf = d.groupby(["mmsi", "frame"])["vsi_slot"].transform("nunique") \
        .groupby(d.mmsi).transform("median")
    ni = 2250.0 / spf.clip(lower=1)
    rdev = (d.sub_message - 2250).abs()
    hidev = pd.Series(np.where(zero, (rdev > np.maximum(ni * 0.22, 30)).astype(float),
                               np.nan), index=d.index)
    feat["resel_hidev_rate"] = hidev.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(16, min_periods=5, center=True).mean()
                   .reindex(s.index))

    # ── 프레임 단위 RSSI 창 — 행 단위 창은 홍수 연사에서 몇 초로 좁아진다
    fr_first = d.groupby(["mmsi", "frame"])["vsi_rssi"].transform("first").astype(float)
    is_first = ~d.duplicated(subset=["mmsi", "frame"])
    fseq = pd.Series(np.where(is_first, fr_first, np.nan), index=d.index)
    feat["rssi_std_f20"] = fseq.groupby(d.mmsi).transform(
        lambda s: s.dropna().rolling(20, min_periods=10).std().reindex(s.index).ffill())

    # ── 신규 MMSI 출현률 — 가짜 선박 무리
    first = d.groupby("mmsi")["frame"].transform("min")
    is_new = (d.frame == first).astype(float)
    feat["new_mmsi_in_frame"] = is_new.groupby(d.frame).transform("sum")
    span = (d.groupby("mmsi")["frame"].transform("max")
            - d.groupby("mmsi")["frame"].transform("min")).dt.total_seconds() / 60.0
    feat["residency_min"] = span

    # 키 조인으로 붙인다 — 위치(순서) 정합은 금지.
    #
    # build_features 는 (mmsi, site_id, segment_id, 시각) 순으로 정렬하고 여기의
    # raw 는 (site_id, mmsi, 시각) 순이라 <b>행 순서가 다르다</b>. 예전엔 순서가
    # 같다고 믿고 위치로 붙여서, 위협용 feature 전부가 엉뚱한 행에 붙어 있었다
    # (일치율 91% = 희귀 라벨에서 무작위 순열 둘이 우연히 겹치는 수준 — RESULTS
    # §13-5).
    #
    # 키에 슬롯·채널까지 넣는 이유 — (site_id, mmsi, vsi_time) 세 개만으로는 ds_003
    # 에서 동점이 난다. 같은 배가 같은 순간·같은 슬롯에 A·B 양쪽 채널로 송신한 것으로
    # 기록된 행이 5쌍(10행, 0.003%) 있다. 송신기 하나로는 불가능하니 생성기 결함이지만,
    # 여기서는 조인이 one_to_one 을 못 지켜 멈춘다. 슬롯·채널을 더하면 이 표의
    # <b>송신의 물리적 정체</b>가 되어 동점이 0 이 된다(2026-09-07 실측).
    key = ["site_id", "mmsi", "vsi_time", "vsi_slot", "channel"]
    feat[key] = d[key]
    return feat


def table1_nominal(speed: pd.Series, status: pd.Series | None, turning: pd.Series | None) -> np.ndarray:
    """ITU-R M.1371-6 Table 1 (Class A) 공칭 보고주기(s) — 생성기 `ReportIntervalTable.lookup` 과 동결
    룰베이스 `logic.expected_interval_sec` 과 같은 해석.

        정박·계류(status 1·5) & (SOG ≤ 3 kn 또는 속도 없음) → 180
        정박·계류 & SOG > 3                                  → 10
        SOG ≤ 14 (또는 속도 없음)                            → 10 (변침 3⅓)
        SOG ≤ 23                                             → 6  (변침 2)
        > 23                                                 → 2
    """
    sog = pd.Series(np.asarray(speed, float), index=speed.index)
    no_speed = sog.isna() | (sog >= 102.0) | (sog < 0)
    st = (pd.Series(status, index=speed.index).astype(float) if status is not None
          else pd.Series(np.nan, index=speed.index))
    tn = (pd.Series(turning, index=speed.index).fillna(False).astype(bool) if turning is not None
          else pd.Series(False, index=speed.index))
    anchored = st.isin((1, 5))
    conds = [anchored & (no_speed | (sog <= 3)), anchored,
             (no_speed | (sog <= 14)) & tn, no_speed | (sog <= 14),
             (sog <= 23) & tn, sog <= 23]
    choices = [180.0, 10.0, 10.0 / 3, 10.0, 2.0, 6.0]
    return np.select(conds, choices, default=2.0)


def _turning(pos: pd.DataFrame) -> pd.Series:
    """변침 중 — 동결 룰베이스 `logic.enrich_vessel` 과 같은 식(선수 우선, 없으면 SOG>2 의 침로; 30 s 원형
    평균(closed=left)과 5° 넘게 다르면 변침). pos 는 (mmsi, vsi_time) 정렬 위치 보고 행."""
    hdg = pos.heading.astype(float)
    cog = pos.course.astype(float)
    spd = pos.speed.astype(float)
    proxy = np.where(hdg.notna() & (hdg != 511), hdg,
                     np.where(cog.notna() & (cog != 360.0) & (spd > 2) & (spd < 102.0), cog, np.nan))
    out = pd.Series(False, index=pos.index)
    rad = np.radians(proxy)
    sn = pd.Series(np.sin(rad), index=pos.index)
    cs = pd.Series(np.cos(rad), index=pos.index)
    for _, g in pos.groupby("mmsi", sort=False):
        t = pd.DatetimeIndex(g.vsi_time.to_numpy())
        ss = pd.Series(sn.loc[g.index].to_numpy(), index=t).rolling("30s", closed="left").mean()
        cc = pd.Series(cs.loc[g.index].to_numpy(), index=t).rolling("30s", closed="left").mean()
        avg = np.degrees(np.arctan2(ss.to_numpy(), cc.to_numpy())) % 360
        d = np.abs((proxy[pos.index.get_indexer(g.index)] - avg + 180) % 360 - 180)
        out.loc[g.index] = np.where(np.isnan(d), False, d > 5.0)
    return out


def _roll_by(s: pd.Series, key: pd.Series, window: int, fn: str, min_periods: int,
             center: bool = False, q: float | None = None) -> pd.Series:
    """키별 건수 이동창. fn = mean|median|std|quantile."""
    def f(x):
        r = x.rolling(window, min_periods=min_periods, center=center)
        if fn == "quantile":
            return r.quantile(q)
        return getattr(r, fn)()
    return s.groupby(key, sort=False).transform(f)


def _extra_features(F: pd.DataFrame, V: pd.DataFrame, ctx: dict, site: int,
                    site_xy: tuple | None, pos: pd.DataFrame, P: pd.DataFrame) -> None:
    """새 후보 feature 를 F 에 채운다(제자리). V = 수신소 site 의 VDM 행(mmsi, vsi_time 정렬),
    pos = 그중 위치 보고(1·2·3), P = 그중 선박 형식·좌표 있는 행."""
    new = ["status", "turning", "nominal_t1", "nominal_ratio_t1", "k_multiple", "grid_dev_norm",
           "dt_med_10", "dt_p10_10", "dt_p90_10", "ri_p10_ratio_10", "ri_slow_rate_60", "dt_cv_20",
           "to_chain_err", "to_chain_err_rate_40", "to_reinit_bad", "promise_kept", "promise_err_slots",
           "promise_keep_rate_20", "promise_kept_next", "slot_num_mismatch", "slot_num_delta",
           "slot_num_mismatch_rate", "resel_dev_ni", "slot_occupancy_n", "slot_owned_by_other",
           "owned_dist_km", "slot_promised_by_other", "is_reserved_fatdma", "frame_rssi_spread",
           "heading_rate", "track_bend_deg", "snr_resid", "snr_resid_mean_1h", "snr_resid_mean_24h",
           # 2026-10-09 A2 3회차 — 오답 분석(CHANGES §3)에서 나온 창·체인·정식 국 버전
           "is_reserved_fatdma_any", "chain_start_timeout", "chain_start_bad_rate_20", "grid_dev_med_10", "grid_dev_rate_20"]
    for c in new:
        F[c] = np.nan
    if "status" in V.columns:
        F["status"] = V.status.astype(float)

    # ── 보고주기 (Table 1 전체)
    if len(pos):
        pos = pos.sort_values(["mmsi", "vsi_time"], kind="stable")
        tn = _turning(pos)
        F.loc[pos.index, "turning"] = tn.astype(float).to_numpy()
        st = pos.status if "status" in pos.columns else None
        nom = pd.Series(table1_nominal(pos.speed, st, tn), index=pos.index)
        F.loc[pos.index, "nominal_t1"] = nom.to_numpy()
        dt = pos.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
        ratio = dt / nom
        k = np.round(ratio)
        F.loc[pos.index, "nominal_ratio_t1"] = ratio.to_numpy()
        F.loc[pos.index, "k_multiple"] = k.to_numpy()
        F.loc[pos.index, "grid_dev_norm"] = (np.abs(dt - k * nom) / nom).to_numpy()
        key = pos.mmsi
        F.loc[pos.index, "dt_med_10"] = _roll_by(dt, key, 10, "median", 5).to_numpy()
        p10 = _roll_by(dt, key, 10, "quantile", 5, q=0.10)
        F.loc[pos.index, "dt_p10_10"] = p10.to_numpy()
        F.loc[pos.index, "dt_p90_10"] = _roll_by(dt, key, 10, "quantile", 5, q=0.90).to_numpy()
        F.loc[pos.index, "ri_p10_ratio_10"] = (p10 / nom).to_numpy()
        slow = pd.Series(np.where(dt.notna(), (dt > nom * 1.5).astype(float), np.nan), index=pos.index)
        F.loc[pos.index, "ri_slow_rate_60"] = _roll_by(slow, key, 60, "mean", 30, center=True).to_numpy()
        mean20 = _roll_by(dt, key, 20, "mean", 10)
        std20 = _roll_by(dt, key, 20, "std", 10)
        F.loc[pos.index, "dt_cv_20"] = (std20 / mean20.replace(0, np.nan)).to_numpy()
        gdev = pd.Series(F.loc[pos.index, "grid_dev_norm"].to_numpy(), index=pos.index)
        F.loc[pos.index, "grid_dev_med_10"] = _roll_by(gdev, key, 10, "median", 5).to_numpy()
        gbad = pd.Series(np.where(gdev.notna(), (gdev > 0.2).astype(float), np.nan), index=pos.index)
        F.loc[pos.index, "grid_dev_rate_20"] = _roll_by(gbad, key, 20, "mean", 10, center=True).to_numpy()

    # ── 통신상태 (SOTDMA Msg 1·2, time-out 있는 행, A/B 채널)
    S = V[V.msg_type.isin((1, 2)) & V.slot_timeout.notna() & V.vsi_slot.notna()
          & V.channel.isin(("A", "B"))].copy()
    if len(S):
        S["to"] = S.slot_timeout.astype(int)
        S["slot"] = S.vsi_slot.astype(int)
        ck = ["mmsi", "channel", "slot"]
        Ss = S.sort_values(ck + ["frame"], kind="stable")
        gc = Ss.groupby(ck, sort=False)
        gap = (Ss.frame - gc["frame"].shift()).dt.total_seconds() / 60.0
        to_prev = gc["to"].shift()
        live = gap <= to_prev                       # 이전 time-out 이 덮는 기간 안의 재사용만 같은 체인
        reinit = Ss.to > to_prev
        err = ((to_prev - Ss.to) - gap).where(live & ~reinit)
        F.loc[Ss.index, "to_chain_err"] = err.to_numpy()
        F.loc[Ss.index, "to_reinit_bad"] = np.where(live & reinit, (~Ss.to.between(3, 7)).astype(float), np.nan)
        bad = pd.Series(np.where(err.notna(), (err != 0).astype(float), np.nan), index=Ss.index)
        bad = bad.reindex(S.index)                  # S 는 (mmsi, vsi_time) 순서 — 창은 그 순서로
        F.loc[S.index, "to_chain_err_rate_40"] = S.assign(b=bad).groupby("mmsi")["b"].transform(
            lambda x: x.rolling(40, min_periods=10, center=True).mean()).to_numpy()
        # 체인 첫 관측 time-out — 새 체인 = 같은 (채널, 슬롯)의 첫 행, 이전 time-out 이 덮지 못한 뒤의 재사용, 또는 재초기화(증가)
        start = to_prev.isna() | ~live | reinit
        chain_id = start.cumsum()
        cst = Ss.groupby(chain_id)["to"].transform("first").astype(float)
        F.loc[Ss.index, "chain_start_timeout"] = cst.to_numpy()
        cbad = (cst <= 2).astype(float).reindex(S.index)
        F.loc[S.index, "chain_start_bad_rate_20"] = S.assign(b=cbad).groupby("mmsi")["b"].transform(
            lambda x: x.rolling(20, min_periods=5, center=True).mean()).to_numpy()

        # 예고 이행 — time-out 0 의 sub message = 다음 송신 슬롯까지의 offset (ITU-R M.1371 §3.3.7.2.2)
        ann = S[(S.to == 0) & S.sub_message.notna() & (S.sub_message > 0)]
        if len(ann):
            ann = ann.assign(p_frame=ann.frame + pd.Timedelta(minutes=1),
                             p_slot=(ann.slot + ann.sub_message.astype(int)) % 2250).reset_index(names="a_i")
            rows = S[["mmsi", "channel", "frame", "slot"]].reset_index(names="r_i")
            own = rows.merge(ann[["a_i", "mmsi", "channel", "p_frame", "p_slot"]],
                             left_on=["mmsi", "channel", "frame"], right_on=["mmsi", "channel", "p_frame"])
            if len(own):
                own["err"] = ((own.slot - own.p_slot + 1125) % 2250) - 1125
                best = (own.assign(a=own.err.abs()).sort_values("a").drop_duplicates("a_i").drop_duplicates("r_i"))
                F.loc[best.r_i.to_numpy(), "promise_kept"] = (best.err == 0).astype(float).to_numpy()
                F.loc[best.r_i.to_numpy(), "promise_err_slots"] = best.err.abs().to_numpy()
                kept_next = pd.Series(0.0, index=ann.a_i)
                exact = best[best.err == 0].a_i
                kept_next.loc[exact] = 1.0
            else:
                kept_next = pd.Series(0.0, index=ann.a_i)
            # 다음 프레임에 그 배가 아예 안 들렸으면 "이행 못 봄"(결측) — 유실과 위반을 섞지 않는다
            heard = rows.groupby(["mmsi", "channel", "frame"]).size()
            nxt = pd.MultiIndex.from_frame(ann[["mmsi", "channel", "p_frame"]].rename(columns={"p_frame": "frame"}))
            seen = nxt.isin(heard.index)
            kn = kept_next.to_numpy()
            kn = np.where(seen, kn, np.nan)
            F.loc[ann.a_i.to_numpy(), "promise_kept_next"] = kn
            kseries = pd.Series(kn, index=ann.a_i.to_numpy())
            # 예고 행의 이행 비율 창(그 배의 예고 20건 중심) → 그 배의 모든 S 행에 최근 값으로 전파
            a_sorted = ann.set_index("a_i").loc[kseries.index]
            r20 = kseries.groupby(a_sorted.mmsi.to_numpy()).transform(
                lambda x: x.rolling(20, min_periods=5, center=True).mean())
            tmp = pd.Series(np.nan, index=S.index)
            tmp.loc[r20.index] = r20.to_numpy()
            F.loc[S.index, "promise_keep_rate_20"] = tmp.groupby(S.mmsi).transform(lambda x: x.ffill().bfill()).to_numpy()

        # 슬롯 번호 일치 (time-out 2·4·6 → sub message = 슬롯 번호, §3.3.7.2.2 Table 19)
        m246 = S.to.isin((2, 4, 6)) & S.sub_message.notna()
        if m246.any():
            d = ((S.loc[m246, "slot"] - S.loc[m246, "sub_message"].astype(int) + 1125) % 2250) - 1125
            F.loc[d.index, "slot_num_mismatch"] = (d != 0).astype(float).to_numpy()
            F.loc[d.index, "slot_num_delta"] = d.abs().to_numpy()
            rate = (d != 0).astype(float).groupby(S.loc[m246, "mmsi"]).mean()
            F.loc[S.index, "slot_num_mismatch_rate"] = S.mmsi.map(rate).to_numpy()
        # 재선택 편차 / NI
        z = (S.to == 0) & S.sub_message.notna()
        if z.any():
            spf = V[V.msg_type.isin((1, 2, 3))].groupby(["mmsi", "frame"])["vsi_slot"].nunique().groupby("mmsi").median()
            ni = 2250.0 / S.loc[z, "mmsi"].map(spf).clip(lower=1)
            F.loc[S.index[z], "resel_dev_ni"] = ((S.loc[z, "sub_message"].astype(float) - 2250).abs() / ni).to_numpy()

    # ── 점유·침범 (수신소 site 의 위치 보고 행, A/B 채널)
    Q = V[V.msg_type.isin((1, 2, 3)) & V.vsi_slot.notna() & V.channel.isin(("A", "B"))]
    if len(Q):
        okey = ["frame", "channel", "vsi_slot"]
        F.loc[Q.index, "slot_occupancy_n"] = Q.groupby(okey)["mmsi"].transform("nunique").to_numpy()
        rows = Q[["mmsi", "frame", "channel", "vsi_slot", "lat", "lon"]].reset_index(names="r_i")
        rows["vsi_slot"] = rows.vsi_slot.astype(int)
        # 점유 선언: time-out T 인 송신은 그 (채널, 슬롯)을 T 프레임 더 쓴다 (§3.3.7.3.2)
        src = Q[Q.msg_type.isin((1, 2)) & (Q.slot_timeout >= 1)]
        F.loc[Q.index, "slot_owned_by_other"] = 0.0
        if len(src):
            T = src.slot_timeout.astype(int).to_numpy()
            rep_ = src.loc[src.index.repeat(T)]
            offs = np.arange(T.sum()) - np.repeat(np.cumsum(T) - T, T) + 1
            rep_ = pd.DataFrame({"owner": rep_.mmsi.to_numpy(), "channel": rep_.channel.to_numpy(),
                                 "vsi_slot": rep_.vsi_slot.astype(int).to_numpy(),
                                 "frame": rep_.frame.to_numpy() + pd.to_timedelta(offs, unit="m"),
                                 "o_lat": rep_.lat.to_numpy(float), "o_lon": rep_.lon.to_numpy(float)})
            m = rows.merge(rep_, on=["channel", "vsi_slot", "frame"])
            m = m[m.owner != m.mmsi]
            if len(m):
                m["dist"] = haversine_km(m.lat.astype(float), m.lon.astype(float), m.o_lat, m.o_lon)
                F.loc[m.r_i.unique(), "slot_owned_by_other"] = 1.0
                near = m.groupby("r_i")["dist"].min()
                F.loc[near.index.to_numpy(), "owned_dist_km"] = near.to_numpy()
        # 남의 예고
        F.loc[Q.index, "slot_promised_by_other"] = 0.0
        annq = Q[Q.msg_type.isin((1, 2)) & (Q.slot_timeout == 0) & Q.sub_message.notna() & (Q.sub_message > 0)]
        if len(annq):
            pr = pd.DataFrame({"owner": annq.mmsi.to_numpy(), "channel": annq.channel.to_numpy(),
                               "frame": annq.frame.to_numpy() + pd.Timedelta(minutes=1),
                               "vsi_slot": ((annq.vsi_slot.astype(int) + annq.sub_message.astype(int)) % 2250).to_numpy()})
            m = rows.merge(pr, on=["channel", "vsi_slot", "frame"])
            m = m[m.owner != m.mmsi]
            if len(m):
                F.loc[m.r_i.unique(), "slot_promised_by_other"] = 1.0
        # 기지국 FATDMA 예약 (Msg 20 — offset 은 송신 슬롯 기준 상대값, timeout 분 동안 유효)
        m20 = ctx.get("msg20") if ctx else None
        if m20 is not None and len(m20) and all(f"timeout{i}" in m20.columns for i in (1, 2, 3, 4)):
            m20 = m20[m20.channel.isin(("A", "B"))]
            if "site_id" in m20.columns:
                m20 = m20[m20.site_id == site]
            # 정식 국만 — 선박 형식 MMSI(UNAUTH_RESERVATION)·목록 밖 국의 Msg 20 은 생성기가 예약으로 존중하지 않는다
            # (2026-10-09 오답 분석: 그 Msg 20 까지 펼치면 정상 위치 보고 2.2% 가 "예약 자리"로 잘못 표시됐다)
            legit = ctx.get("_legit_stations") if ctx else None
            if legit:
                m20 = m20[m20.mmsi.isin(legit)]
            res = []
            res_any = set()
            for r in m20.itertuples(index=False):
                base_slot = r.vsi_slot
                if pd.isna(base_slot):
                    continue
                for i in (1, 2, 3, 4):
                    o, n_, inc, tmo = (getattr(r, f"offset{i}"), getattr(r, f"number{i}"),
                                       getattr(r, f"increment{i}"), getattr(r, f"timeout{i}"))
                    if pd.isna(o) or pd.isna(n_) or n_ <= 0:
                        continue
                    start = int(base_slot + o) % 2250
                    inc = 0 if pd.isna(inc) else int(inc)
                    tmo = 0 if pd.isna(tmo) else int(tmo)
                    reps = range(0, 2250, inc) if inc > 0 else (0,)
                    slots = {(start + k_ + j) % 2250 for k_ in reps for j in range(int(n_))}
                    res_any.update((r.channel, sl) for sl in slots)
                    for t in range(0, tmo + 1):
                        fr = r.frame + pd.Timedelta(minutes=t)
                        res.extend((r.channel, sl, fr) for sl in slots)
            F.loc[Q.index, "is_reserved_fatdma"] = 0.0
            F.loc[Q.index, "is_reserved_fatdma_any"] = 0.0
            if res:
                R_ = pd.DataFrame(res, columns=["channel", "vsi_slot", "frame"]).drop_duplicates()
                m = rows.merge(R_, on=["channel", "vsi_slot", "frame"])
                if len(m):
                    F.loc[m.r_i.unique(), "is_reserved_fatdma"] = 1.0
            if res_any:
                RA = pd.DataFrame(sorted(res_any), columns=["channel", "vsi_slot"])
                m = rows.merge(RA, on=["channel", "vsi_slot"])
                if len(m):
                    F.loc[m.r_i.unique(), "is_reserved_fatdma_any"] = 1.0

    # ── 위치: 같은 프레임 세기 폭, 선수 변화율, 꺾임각
    if len(P):
        g = P.groupby(["mmsi", "frame"])["vsi_rssi"]
        spread = (g.transform("max") - g.transform("min")).astype(float)
        F.loc[P.index, "frame_rssi_spread"] = spread.to_numpy()
        Ps = P.sort_values(["mmsi", "vsi_time"], kind="stable")
        same = Ps.mmsi.eq(Ps.mmsi.shift())
        hdg = Ps.heading.astype(float).where(Ps.heading != 511)
        hdg = hdg.where(hdg.notna(), Ps.course.astype(float).where(Ps.course != 360.0))
        dh = np.abs((hdg - hdg.shift() + 180) % 360 - 180)
        dts = Ps.vsi_time.diff().dt.total_seconds()
        F.loc[Ps.index, "heading_rate"] = (dh / dts).where(same & (dts >= 1.0)).to_numpy()
        la, lo = Ps.lat.astype(float), Ps.lon.astype(float)
        dx1, dy1 = (lo - lo.shift()) * np.cos(np.radians(la)), la - la.shift()
        dx2, dy2 = dx1.shift(), dy1.shift()
        same2 = same & Ps.mmsi.eq(Ps.mmsi.shift(2))
        ang1 = np.degrees(np.arctan2(dy1, dx1))
        ang2 = np.degrees(np.arctan2(dy2, dx2))
        bend = np.abs((ang1 - ang2 + 180) % 360 - 180)
        moved = (np.hypot(dx1, dy1) > 1e-5) & (np.hypot(dx2, dy2) > 1e-5)
        F.loc[Ps.index, "track_bend_deg"] = bend.where(same2 & moved).to_numpy()

    # ── SNR 잔차 (RSSI 잔차와 같은 거리 모델 방식 — build_risk_map.snr_residual)
    if site_xy is not None and len(P):
        fit = P[P.vsi_snr.notna()]
        model = fit_distance_model(fit.lat.values, fit.lon.values, fit.vsi_snr.values, *site_xy)
        if model is not None:
            coord = V.lat.between(-90, 90) & V.lon.between(-180, 180) & V.vsi_snr.notna()
            F.loc[coord, "snr_resid"] = residual(V.loc[coord, "lat"], V.loc[coord, "lon"], V.loc[coord, "vsi_snr"],
                                                 site_xy[0], site_xy[1], model)
            sr = F["snr_resid"].dropna()
            if len(sr):
                m1, _ = _roll_time_mean(sr, V.loc[sr.index, "mmsi"], V.vsi_time, "1h")
                m24, _ = _roll_time_mean(sr, V.loc[sr.index, "mmsi"], V.vsi_time, "24h")
                F.loc[sr.index, "snr_resid_mean_1h"] = m1
                F.loc[sr.index, "snr_resid_mean_24h"] = m24


def compute(df: pd.DataFrame, ctx: dict, wl: pd.DataFrame | None,
            site: int = 1) -> pd.DataFrame:
    """판정 구간 표(전 수신소·VDM+VDO) → 수신소 `site` VDM 행의 feature 표(index = df 의 index).

    VDO 짝은 전 수신소의 VDO 로 찾는다(유선 사본이라 수신소와 무관). 나머지는 그 수신소
    행만으로 계산한다 — 학습·판정이 같은 수신소 환경에서 이뤄지게(filter_sites 주석).
    """
    stype = df.sentence_type.fillna("VDM") if "sentence_type" in df.columns \
        else pd.Series("VDM", index=df.index)
    V = df[(df.site_id == site) & (stype == "VDM")].copy()
    V = V.sort_values(["mmsi", "vsi_time"], kind="stable")
    F = pd.DataFrame(index=V.index)
    mt, mm = V.msg_type, V.mmsi

    # ── 메시지 종류·형식
    F["mt_pos"] = mt.isin((1, 2, 3))
    F["mt_static"] = mt == 5
    F["mt_4"] = mt == 4
    F["mt_16"] = mt == 16
    F["mt_20"] = mt == 20
    F["mt_2223"] = mt.isin((22, 23))
    F["mt_query"] = mt.isin(R.QUERY_MSG)
    F["mt_response"] = mt.isin(R.RESPONSE_MSG)
    F["mmsi_ship_fmt"] = mm >= R.SHIP_MMSI_MIN
    F["mmsi_base_fmt"] = R.is_base_format(mm)
    F["mid_korea"] = (mm // 1_000_000).isin(R.KOREA_MID)

    # ── 기지국 대조
    if wl is not None:
        F["wl_listed"] = mm.isin(set(wl.mmsi))
        F["wl_adjacent"] = mm.isin(set(wl.mmsi[wl.adjacent == 1]))
        ref = wl.dropna(subset=["lat", "lon"]).set_index("mmsi")[["lat", "lon"]]
        m4 = (mt == 4) & mm.isin(ref.index) & V.lat.between(-90, 90) & V.lon.between(-180, 180)
        F["station_pos_km"] = np.nan
        if m4.any():
            r = ref.reindex(V.loc[m4, "mmsi"])
            F.loc[m4, "station_pos_km"] = haversine_km(V.loc[m4, "lat"].values, V.loc[m4, "lon"].values,
                                                       r.lat.values, r.lon.values)
    else:
        F["wl_listed"] = np.nan
        F["wl_adjacent"] = np.nan
        F["station_pos_km"] = np.nan

    base_all = df[(df.mmsi < R.SHIP_MMSI_MIN) & df.msg_type.isin(R.BASE_ONLY_MSG)]
    vdo = base_all[stype.loc[base_all.index] == "VDO"]
    has_vdo = set(vdo.mmsi)
    F["station_has_vdo"] = mm.isin(has_vdo)
    F["vdo_gap_ms"] = np.nan
    q = V[V.msg_type.isin(R.BASE_ONLY_MSG) & V.mmsi.isin(has_vdo)]
    if len(q) and len(vdo):
        left = q[["mmsi", "msg_type", "vsi_time"]].reset_index().sort_values("vsi_time")
        right = vdo[["mmsi", "msg_type", "vsi_time"]].sort_values("vsi_time")
        right = right.assign(vdo_time=right.vsi_time)
        for c in ("mmsi", "msg_type"):
            left[c] = left[c].astype("int64")
            right[c] = right[c].astype("int64")
        hit = pd.merge_asof(left, right[["mmsi", "msg_type", "vsi_time", "vdo_time"]],
                            on="vsi_time", by=["mmsi", "msg_type"], direction="nearest")
        gap = (hit.vsi_time - hit.vdo_time).abs().dt.total_seconds() * 1000.0
        F.loc[hit["index"].to_numpy(), "vdo_gap_ms"] = gap.fillna(60_000).clip(upper=60_000).to_numpy()

    F["m20_layout_share"] = np.nan
    m20 = ctx.get("msg20") if ctx else None
    if m20 is not None and len(m20):
        m20 = m20[m20.site_id == site].copy() if "site_id" in m20.columns else m20.copy()
        if len(m20):
            m20["lay"] = R._m20_layout_key(m20)
            m20["share"] = (m20.groupby(["mmsi", "lay"])["lay"].transform("size")
                            / m20.groupby("mmsi")["lay"].transform("size"))
            k = ["mmsi", "vsi_time", "vsi_slot", "channel"]
            a = V.loc[V.msg_type == 20, k].reset_index()
            b = m20[k + ["share"]].drop_duplicates(subset=k)
            for d_ in (a, b):
                d_["vsi_slot"] = d_["vsi_slot"].astype("Int64")
                d_["channel"] = d_["channel"].astype(str)
            j = a.merge(b, on=k, how="left")
            F.loc[j["index"].to_numpy(), "m20_layout_share"] = j["share"].to_numpy()

    F["mmsi_n_msg4"] = (mt == 4).groupby(mm).transform("sum")
    m20f = V.frame.where(mt == 20)
    F["mmsi_m20_frames"] = m20f.groupby(mm).transform("nunique")

    # ── 점유·질의
    F["slots_in_frame"] = V.groupby(["mmsi", "frame"])["msg_type"].transform("size")
    F["frame_load"] = V.groupby("frame")["msg_type"].transform("size")
    qn = F["mt_query"].astype(int).groupby([V.mmsi, V.frame]).transform("sum")
    F["query_in_frame"] = qn
    F["frame_query_max"] = qn.groupby(V.frame).transform("max")

    # ── 선박 출현 (선박 형식 위치 보고 기준 — 유령 룰과 같은 모집단)
    ship = V[F.mt_pos & F.mmsi_ship_fmt]
    first = ship.groupby("mmsi")["frame"].min()
    last = ship.groupby("mmsi")["frame"].max()
    born = first.value_counts()
    t0 = V.frame.min()
    F["new_mmsi_in_frame"] = V.frame.map(born).fillna(0)
    crowd = first.map(born).where(first > t0, 0)
    F["birth_crowd"] = mm.map(crowd)
    F["residency_min"] = mm.map((last - first).dt.total_seconds() / 60.0)

    # ── 위치 기하 (선박 형식 위치 보고·좌표 있는 행)
    P = V[F.mt_pos & F.mmsi_ship_fmt & V.lat.between(-90, 90) & V.lon.between(-180, 180)]
    span = P.groupby(["mmsi", "frame"]).agg(la0=("lat", "min"), la1=("lat", "max"),
                                            lo0=("lon", "min"), lo1=("lon", "max"))
    span["km"] = haversine_km(span.la0, span.lo0, span.la1, span.lo1)
    sp = span["km"]
    F["frame_pos_spread_km"] = np.nan
    if len(P):
        idx = pd.MultiIndex.from_arrays([P.mmsi, P.frame])
        F.loc[P.index, "frame_pos_spread_km"] = sp.reindex(idx).to_numpy()
    w = sp[sp >= R.THRESHOLDS["clone_km"]].reset_index()
    if len(w):
        w = w.sort_values(["mmsi", "frame"])
        brk = (w.mmsi != w.mmsi.shift()) | (w.frame - w.frame.shift() != pd.Timedelta(minutes=1))
        runs = w.groupby(brk.cumsum())["frame"].transform("size").groupby(w.mmsi).max()
    else:
        runs = pd.Series(dtype=float)
    F["mmsi_split_run"] = np.where(F.mt_pos & F.mmsi_ship_fmt, mm.map(runs).fillna(0), np.nan)

    F["anchor_dist_km"] = np.nan
    F["step_km"] = np.nan
    F["implied_kn"] = np.nan
    if len(P):
        la, lo = P.lat.to_numpy(float), P.lon.to_numpy(float)
        ad = np.empty(len(P))
        starts = np.r_[0, np.flatnonzero(P.mmsi.to_numpy()[1:] != P.mmsi.to_numpy()[:-1]) + 1, len(P)]
        for s, e in zip(starts[:-1], starts[1:]):
            ad[s:e] = _anchor_dist(la[s:e], lo[s:e], R.THRESHOLDS["clone_km"])
        F.loc[P.index, "anchor_dist_km"] = ad
        same = P.mmsi.eq(P.mmsi.shift())
        step = pd.Series(haversine_km(P.lat, P.lon, P.lat.shift(), P.lon.shift()), index=P.index)
        dts = P.vsi_time.diff().dt.total_seconds()
        F.loc[P.index, "step_km"] = step.where(same).to_numpy()
        kn = (step / (dts / 3600.0) / 1.852).where(same & (dts >= 1.0))
        F.loc[P.index, "implied_kn"] = kn.to_numpy()

    site_xy = None
    sites = ctx.get("sites") if ctx else None
    if sites is not None and len(sites[sites.site_id == site]):
        s1 = sites[sites.site_id == site].iloc[0]
        site_xy = (float(s1.lat), float(s1.lon))
    coord = V.lat.between(-90, 90) & V.lon.between(-180, 180)
    F["dist_site_km"] = np.nan
    if site_xy is not None and coord.any():
        F.loc[coord, "dist_site_km"] = haversine_km(V.loc[coord, "lat"], V.loc[coord, "lon"], *site_xy)

    # ── 신호 세기 — 거리 모델은 이 구간 선박 위치 보고로 적합(판정값으로 거르지 않는다)
    F["rssi_resid"] = np.nan
    if site_xy is not None and len(P):
        fit = P[P.vsi_rssi.notna()]
        model = fit_distance_model(fit.lat.values, fit.lon.values, fit.vsi_rssi.values, *site_xy)
        if model is not None:
            c = coord & V.vsi_rssi.notna()
            F.loc[c, "rssi_resid"] = residual(V.loc[c, "lat"], V.loc[c, "lon"], V.loc[c, "vsi_rssi"],
                                              site_xy[0], site_xy[1], model)
    rr = F["rssi_resid"].dropna()
    F["rssi_resid_mean_24h"] = np.nan
    F["rssi_resid_n_24h"] = np.nan
    F["rssi_resid_mean_1h"] = np.nan
    if len(rr):
        m24, n24 = _roll_time_mean(rr, V.loc[rr.index, "mmsi"], V.vsi_time, "24h")
        m1, _ = _roll_time_mean(rr, V.loc[rr.index, "mmsi"], V.vsi_time, "1h")
        F.loc[rr.index, "rssi_resid_mean_24h"] = m24
        F.loc[rr.index, "rssi_resid_n_24h"] = n24
        F.loc[rr.index, "rssi_resid_mean_1h"] = m1
    F["rssi_resid_z_24h"] = F.rssi_resid_mean_24h / (NOISE_STD_DB / np.sqrt(F.rssi_resid_n_24h))

    # ── 정적 정보 (Msg 5) — 판정 구간으로 자른 ctx["msg5"]
    for c in ("has_msg5", "callsign_foreign_kr", "static_name_n", "static_dest_n", "static_dims_n"):
        F[c] = 0.0
    m5 = ctx.get("msg5") if ctx else None
    if m5 is not None and len(m5):
        m5 = m5[m5.mmsi >= R.SHIP_MMSI_MIN].sort_values(["mmsi", "vsi_time"])
        F["has_msg5"] = mm.isin(set(m5.mmsi))
        cs = R._norm_text(m5.callsign)
        form = cs.str.match(r"^[A-Z0-9]{4,7}$") & cs.str.match(r"^([A-Z]{2}|[A-Z][0-9]|[0-9][A-Z])")
        prefixes = tuple(p for v in R.FOREIGN_CALLSIGN_PREFIX.values() for p in v)
        wrong = form & (m5.mmsi // 1_000_000).isin(R.KOREA_MID) & cs.str.startswith(prefixes)
        F["callsign_foreign_kr"] = mm.map(wrong.groupby(m5.mmsi).any()).fillna(False)
        first5 = m5.groupby("mmsi")["vsi_time"].transform("min")
        day = ((m5.vsi_time - first5) // pd.Timedelta(R.THRESHOLDS["static_change_window"])).astype(int)
        dims = m5[["to_bow", "to_stern", "to_port", "to_starboard"]].fillna(0).astype(int)
        fields = {"static_name_n": R._norm_text(m5.shipname),
                  "static_dest_n": R._norm_text(m5.destination),
                  "static_dims_n": dims.astype(str).agg(",".join, axis=1).where(dims.sum(axis=1) > 0, "")}
        for name, sig in fields.items():
            nd = sig.where(sig != "").groupby([m5.mmsi, day]).nunique().groupby(level=0).max()
            F[name] = mm.map(nd).fillna(0)

    # ── 채널 (선박 형식 위치 보고, A/B)
    C = V[F.mt_pos & F.mmsi_ship_fmt & V.channel.isin(("A", "B"))]
    for c in ("frame_nch", "frame_n_reports", "single_ch_run", "mmsi_chA_share"):
        F[c] = np.nan
    if len(C):
        g = C.groupby(["mmsi", "frame"])["channel"]
        fr = pd.DataFrame({"nch": g.nunique(), "n": g.size(), "first": g.first()}).reset_index()
        fr["ch"] = np.where(fr.nch == 1, fr["first"], "AB")
        fr = fr.sort_values(["mmsi", "frame"])
        new_run = ((fr.mmsi != fr.mmsi.shift()) | (fr.ch != fr.ch.shift())
                   | (fr.frame - fr.frame.shift() != pd.Timedelta(minutes=1)) | (fr.ch == "AB"))
        fr["run"] = fr.groupby(new_run.cumsum())["ch"].transform("size").where(fr.ch != "AB", 0)
        fr = fr.set_index(["mmsi", "frame"])
        idx = pd.MultiIndex.from_arrays([C.mmsi, C.frame])
        F.loc[C.index, "frame_nch"] = fr["nch"].reindex(idx).to_numpy()
        F.loc[C.index, "frame_n_reports"] = fr["n"].reindex(idx).to_numpy()
        F.loc[C.index, "single_ch_run"] = fr["run"].reindex(idx).to_numpy()
        F.loc[C.index, "mmsi_chA_share"] = (C.channel == "A").groupby(C.mmsi).transform("mean").to_numpy()
        nfr = fr.groupby(level="mmsi").size()
        F.loc[C.index, "single_ch_run_share"] = (fr["run"] / nfr.reindex(fr.index.get_level_values("mmsi")).to_numpy()
                                                 ).reindex(idx).to_numpy()
    if "single_ch_run_share" not in F.columns:
        F["single_ch_run_share"] = np.nan

    # ── SOTDMA comm state · 보고 주기 (위치 보고 행 — 기존 feature 그대로)
    pos = V[F.mt_pos]
    legacy = legacy_threat_frame(pos) if len(pos) else pd.DataFrame()
    for c in ("timeout_hi_40", "timeout_hi_all", "sync_mult_dev", "sync_mult_k", "sync_mult_rate",
              "resel_hidev_rate", "ri_fast_rate_60", "rssi_std_f20", "rssi_dev", "on_land_cell",
              "on_land_rate"):
        F[c] = np.nan
        if len(legacy):
            F.loc[legacy.index, c] = legacy[c].to_numpy()
    F["rssi"] = V.vsi_rssi.astype(float)
    F["snr"] = V.vsi_snr.astype(float)
    F["slot_timeout"] = V.slot_timeout.astype(float)
    F["sub_message"] = V.sub_message.astype(float)
    F["speed"] = V.speed.where(V.speed < 102.0).astype(float)
    F["dt_prev"] = np.nan
    F["dt_next"] = np.nan
    F["nominal_ratio"] = np.nan
    if len(pos):
        dtp = pos.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
        dtn = -pos.groupby("mmsi")["vsi_time"].diff(-1).dt.total_seconds()
        sog = pos.speed.where(pos.speed < 102.0)
        nominal = np.where(sog < 14, 10.0, np.where(sog < 23, 6.0, 2.0))
        F.loc[pos.index, "dt_prev"] = dtp.to_numpy()
        F.loc[pos.index, "dt_next"] = dtn.to_numpy()
        F.loc[pos.index, "nominal_ratio"] = (dtp / nominal).to_numpy()

    # ── 2026-10-08 ML 통합 §2 새 후보 (Table 1 전체·통신상태 대조·점유·위치·SNR 잔차)
    if wl is not None and len(wl):
        ctx = dict(ctx or {})
        ctx["_legit_stations"] = set(int(m) for m in wl.mmsi)      # FATDMA 예약 feature 가 정식 국 Msg 20 만 펼치게
    _extra_features(F, V, ctx, site, site_xy, pos, P)

    # ── 정리: bool → 0/1, † 열 log1p, 정의 순서
    for c in F.columns:
        if F[c].dtype == bool or F[c].dtype == object:
            F[c] = F[c].astype(float)
    for c in LOG1P:
        F[c] = np.log1p(F[c].astype(float).clip(lower=0))
    missing = [c for c in FEATURES if c not in F.columns]
    if missing:
        raise RuntimeError(f"계산하지 않은 feature: {missing}")
    F = F[list(FEATURES)].astype("float32")
    check_features(F.columns, "compute")
    return F.reindex(V.index)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--doc", action="store_true", help="문서용 마크다운 표를 출력한다")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.doc:
        print(doc_tables())
        return 0
    p = write_config()
    cfg = load_config(p)
    print(f"설정 {p} — 코드 {len(cfg['codes'])}개 · feature 정의 {len(FEATURES)}개 · "
          f"kNN 공통 {len(cfg['knn'])}개 · 금지 검사 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
