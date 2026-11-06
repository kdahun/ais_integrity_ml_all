#!/usr/bin/env python3
"""위협 엔진 15코드 학습용 feature — 정의·코드별 목록·금지 검사·계산이 한 곳에 (2026-10-09 코드 재정의).

    ./venv/Scripts/python.exe scripts/datagen/ml_features.py            # 설정 JSON 쓰기 + 검사
    ./venv/Scripts/python.exe scripts/datagen/ml_features.py --doc      # 문서 표(마크다운) 출력

문서 `docs/datagen/2026-10-01-model-features.md` 의 표는 이 파일의 `FEATURES`·`XGB_PER_CODE`·
`KNN_COMMON` 을 `--doc` 으로 찍은 것이고, 학습 코드가 읽는 설정 파일
`output/datagen/ml_features_percode.json` 도 같은 표에서 나온다 — 문서·설정·학습이
서로 어긋날 수 없게 원천을 하나로 둔다.

행 = 수신소 1 의 VDM 메시지 1건(메시지 종류 전부). 위협 15코드는 Msg 4·5·16·20·22·23·
질의 행에도 붙으므로 예전 학습표(core.build_features, Msg 1·2·3 만)로는 절반의 코드를
배울 수 없다. 그래서 threat 엔진 조회(`engines/threat/data.py`)와 같은 행에서 계산한다.

2026-10-09 코드 재정의(29 → 15): 코드별 손 목록(XGB_PER_CODE)은 `export_ml_inputs_plan_xlsx.py` 의 PLAN
(사용자 검토 표 `output/datagen/ml_inputs_plan_20261009.xlsx`)을 옮긴 것이고, 신설 feature 는 결정 문서
`docs/datagen/2026-10-09-feature-review-decisions.md` §1~§7 의 후보 목록이다. 계획과 다르게 한 것은
`docs/datagen/2026-10-09-code-redesign-CHANGES.md` §feature 에 이유를 적었다.

금지 (CLAUDE.md 불변 규칙): mmsi 자체 · 룰엔진·위협 엔진 판정값 · 정답지 열 · 코드 속성 열(slow_kind 등 정답 유도 열).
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
# 같은 프레임 두 자리 "폭" 기준(km) — 옛 룰 clone_km. 2026-10-09 룰은 허용 거리식으로 바뀌었고 이 값은 feature(frame_pos_spread
# 기반 mmsi_split_run·anchor_dist_km)에만 남는다(설계값).
SPLIT_KM = 20.0
# 코드 목록의 한 곳 = risk/threats.ml_codes() — 위협 엔진 15코드 전부 (2026-10-09 코드 재정의). 동결 룰베이스 EVENT9 는
# 학습 목표가 아니라 참고 열(y_rule__<EVENT9>)로만 학습표에 남는다(TH.REFERENCE_RULE_CODES).
CODES = TH.ml_codes()
THREAT_CODES = list(R.CODES)
RULE_CODES = [c for c in CODES if c not in THREAT_CODES]           # 2026-10-09: 비어 있다
REFERENCE_RULE_CODES = list(TH.REFERENCE_RULE_CODES)
# 룰 전담 코드 — ML(XGB·kNN, G·R) 은 학습·판정하지 않고 화면·위험 지도·위험군에는 룰 값을 쓴다(사용자 결정 2026-10-30 ①-A).
# SPOOF_BASE_STATION: 사칭 대상이 정식 국 3곳뿐이라 train 2척·학습/평가에 같은 MMSI(정식 국 S 양쪽) — 배울 수 없고 외울 뿐이며,
# 실해역에서 일본 기지국 3곳(431…)을 사칭으로 잡았다(A5 §7-2). 학습 코드 목록에서 빼는 곳은 전부 이 표 하나를 본다.
RULE_ONLY: dict[str, str] = {
    "SPOOF_BASE_STATION": "룰 전담(사용자 결정 2026-10-30) — 사칭 대상이 정식 국 3곳뿐이라 학습 불가, ML 판정 끔",
}
# 코드 속성 열(kind) — 학습표에 rule_<속성>·truth_<속성> 으로 들어간다. feature 금지(정답 유도 열).
ATTR_COLS = list(R.ATTR_COLS)

# 정답지 기준 — 생성기 라벨 → 15코드·속성은 label_alias.LABEL_TO_CODE 한 곳(2026-10-09). 여기 따로 적지 않는다.
# 동결 룰베이스 참고 코드의 규칙군 — hold_<군> 참고 열(build_ml_table.attach_rulebase)에 쓴다. 출처: rulebase/registry.py.
# 2026-10-09: hold 행은 학습·채점에서 <b>빼지 않는다</b> — 다음 프레임에 안 들린 경우는 REPORT_RATE_SLOW 의 ENV_LOSS 갈래로
# 라벨한다(결정 문서 §6). 이 표는 참고 열 이름 맞추기에만 남는다.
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
    "mmsi_ship_fmt":    ("메시지", "MMSI 가 선박 형식(9자리, ≥1천만)인가"),
    "mmsi_base_fmt":    ("메시지", "MMSI 가 기지국 형식(00+MID 201~775)인가"),
    "mid_korea":        ("메시지", "MID 가 한국(440·441)인가"),
    # 기지국 대조
    "wl_listed":        ("기지국", "화이트리스트에 있는 MMSI 인가"),
    "wl_adjacent":      ("기지국", "화이트리스트 adjacent=1(관할 안) 국인가"),
    "station_pos_km":   ("기지국", "† Msg 4 좌표와 화이트리스트 좌표의 거리(km)"),
    "m20_layout_share": ("기지국", "이 Msg 20 의 예약 배치(펼친 절대 슬롯 집합)가 그 국 Msg 20 중 차지하는 비율"),
    "mmsi_n_msg4":      ("기지국", "† 이 MMSI 가 구간에 낸 Msg 4 건수"),
    "mmsi_m20_frames":  ("기지국", "† 이 MMSI 가 Msg 20 을 낸 프레임 수"),
    # 점유·질의
    "slots_in_frame":   ("점유", "† 이 국이 이 프레임에서 쓴 행 수(전 메시지)"),
    "frame_load":       ("점유", "† 이 프레임의 전체 행 수"),
    "query_in_frame":   ("점유", "† 이 국이 이 프레임에서 보낸 질의 수"),
    "frame_query_max":  ("점유", "† 이 프레임에서 한 국이 보낸 질의 수의 최댓값(응답 행이 공격 프레임에 있나)"),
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
    "mmsi_chA_share":   ("채널", "이 MMSI 위치 보고 중 A 채널 비율"),
    # SOTDMA comm state (기존 build_ml_table feature)
    "slot_timeout":     ("통신상태", "slot time-out(0~7)"),
    "sub_message":      ("통신상태", "sub message(슬롯 번호·offset·UTC — time-out 에 따라 뜻이 다름)"),
    "timeout_hi_40":    ("통신상태", "time-out ≥3 비율, msg 1·2·비홍수 스트림 40건 중심창(기존)"),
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
    # ── 2026-10-09 코드 재정의 신설 (결정 문서 §1~§7, 계획표 NEW) ─────────────────────────────
    # 기본값 플래그·지속 (§3, 전 코드 공통)
    "sog_na":           ("기본값", "SOG 미상(102.3)인가 (위치 보고 행)"),
    "hdg_na":           ("기본값", "선수 없음(511)인가"),
    "status_undefined": ("기본값", "항해 상태 15(미정의)인가"),
    "pos_default":      ("기본값", "좌표 기본값(181/91)인가"),
    "status_stuck_run": ("기본값", "† 상태 0(항행 중)인데 SOG<0.5 인 보고가 연속된 길이(분)"),
    "status15_run":     ("기본값", "† 상태 15 연속 길이(분)"),
    "sog_na_run":       ("기본값", "† SOG 미상 연속 길이(분)"),
    "pos_default_run":  ("기본값", "† 좌표 기본값 연속 길이(분)"),
    # 세기 (§2-1 신호 여유·칸 환경·송신기 약함, §5-2 보간 잔차·집단판)
    "sig_margin_db":    ("세기", "신호 여유 M = 행 RSSI − 같은 수신소·채널·프레임 잡음층(다른 배들 RSSI−SNR 중앙값, 룰과 같은 식)"),
    "cell_resid_med":   ("세기", "같은 0.01° 칸·같은 시간대 다른 배들의 RSSI 잔차 중앙값(배별 평균의 중앙값, 환경)"),
    "ship_resid_z":     ("세기", "이 배의 칸·시간 평균 잔차 − cell_resid_med 를 SE(σ 10/√n)로 나눈 z — 송신기 약함(≤ −2.5)"),
    "snr_std_f20":      ("세기", "프레임 단위 SNR 20프레임 이동 표준편차(고정국은 안정)"),
    "rssi_resid_interp": ("세기", "모든 메시지의 잔차 — 위치 보고는 자기 좌표, 그 밖은 앞뒤 위치 보고의 시간 보간 좌표로 기대 세기"),
    "pos_gap_s":        ("세기", "† 이 메시지와 가장 가까운 유효 위치 보고의 시간차(s)"),
    "pos_absent_run":   ("세기", "† 유효 위치 보고 없이 다른 메시지(또는 좌표 기본값 보고)만 이어진 길이(분)"),
    "group_resid_spread": ("세기", "같은 칸·같은 시간 배들의 평균 잔차 표준편차(단일 송신기면 0 근처) — 유령 집단판, feature 만"),
    "resid_dist_slope": ("세기", "이 배의 잔차 ~ log10(수신소 거리) 기울기(dB/decade) — 송신기 약함은 거리와 무관(≈0), 위치 사칭은 거리에 따름"),
    "resid_std_24h":    ("세기", "이 배의 24시간(창 전체) 잔차 표준편차(dB) — 송신기 약함은 일정(≈행 σ 10), 위치 사칭은 들쭉날쭉"),
    # 통신상태 (§6)
    "heard_next":       ("통신상태", "▶ 다음 프레임(UTC 분+1)에 이 배가 그 채널에서 들렸는가 — 슬롯·time-out 판정 가능 여부"),
    # 기지국 (§1-1 1~6)
    "vdo_match":        ("기지국", "같은 MMSI·같은 메시지 종류 VDO 가 ±10 ms 안에 있나: 1 짝 있음 / 0 그 국 VDO 는 있는데 짝 없음 / 결측 그 국 VDO 없음(실해역)"),
    "vdo_payload_same": ("기지국", "짝 VDO 의 내용이 VDM 과 같은가 — Msg 4 좌표·UTC(다른 종류는 결측, 내용 조회가 아직 Msg 4 뿐)"),
    "mmsi_sends_pos_reports": ("메시지", "같은 MMSI 가 구간에 위치 보고(Msg 1/2/3)도 내는가(진짜 배 오설정 vs 가짜 송신기)"),
    "msg4_utc_diff_s":  ("기지국", "† Msg 4 UTC 필드 − 수신 시각(s, 절댓값). 진짜 국 ≤1 s"),
    "msg4_on_land":     ("기지국", "Msg 4 좌표가 격자 밖(육지)인가 — 진짜 국은 육지"),
    "msg4_interval_s":  ("기지국", "† 같은 국 직전 Msg 4 와의 간격(s) — 기지국 보고 10 s"),
    "msg4_interval_cv": ("기지국", "최근 10개 Msg 4 간격의 변동계수"),
    "msg4_slot_fixed":  ("기지국", "이 국 Msg 4 가 직전 Msg 4 와 같은 슬롯·채널인가(FATDMA 고정) — 국별 비율"),
    "msg4_timeout":     ("기지국", "Msg 4 통신상태 time-out(radio 상위 3비트, 7→0 순환)"),
    "msg4_sync_state":  ("기지국", "Msg 4 sync_state(0 UTC 직접 …)"),
    "msg4_epfd":        ("기지국", "Msg 4 EPFD 종류"),
    "msg4_raim":        ("기지국", "Msg 4 RAIM 플래그"),
    "msg4_accuracy":    ("기지국", "Msg 4 위치 정확도 비트"),
    "slot_in_own_m20":  ("점유", "이 Msg 4/20 이 그 국 자신의 Msg 20 예약 슬롯 안에서 송신됐나(가짜 국은 빈 슬롯)"),
    "m20_reserved_slots_total": ("기지국", "† 이 Msg 20 의 4블록 합산 예약 슬롯 수(예약 점거는 200슬롯급)"),
    "m20_overlaps_station_reservation": ("기지국", "이 Msg 20 예약이 정식 국 예약 배치와 겹치는가(DOS 성격)"),
    "msg16_target_seen": ("기지국", "Msg 16 대상 MMSI 가 구간에 있나"),
    "msg16_target_dist_km": ("기지국", "† 대상 배와 송신 국(등록 좌표 또는 그 국 Msg 4 좌표 중앙값)의 거리(km)"),
    "msg22_channel_std": ("기지국", "Msg 22 채널이 2087/2088 표준인가"),
    "msg22_assigned_single": ("채널", "이 배가 수신된 Msg 22 로 한 채널만 지정받았나(교대 면제)"),
    # 보고주기 (§2)
    "assign_window":    ("주기", "Msg 16 할당 구간(Msg 2 행·그 다음 행)인가 — 지정 주기 면제"),
    "nominal_alt_match": ("주기", "직전 간격이 자기 공칭이 아닌 다른 Table 1 주기(180·10·6·3⅓·2, ±20%)에 맞는가 — 과속 정의"),
    "fast_step":        ("주기", "몇 단계 빠른 주기에 맞는가(0 정상, 1 한 단계, 2 두 단계…)"),
    "dt_lt2_rate_60":   ("주기", "위치 보고 간격 < 1.6 s(2 s − 지터 여유 20%) 비율, 60건 중심창(SLOT_FLOOD 경계, 룰 flood_dt_lo 와 같다)"),
    # 위치 (§5-4)
    "jump_allowed_m":   ("위치", "† 허용 거리 = v_max × Δt × 1.2 + ε_pos(20/100 m, 정지 신고 배는 300 m)"),
    "jump_actual_m":    ("위치", "† 직전 유효 좌표 보고와의 실제 이동 거리(m)"),
    "jump_ratio":       ("위치", "실제 / 허용 (>1 위반)"),
    "anchor_drift_m":   ("위치", "† 원래 궤적 앵커(허용 거리 안 행만 옮김)에서의 거리(m) — 'SOG 0 인데 움직임'은 NAV_INPUT 후보"),
    "pos_accuracy":     ("위치", "정확도 플래그(1 = DGNSS <10 m)"),
    "frozen_run":       ("위치", "† SOG ≥ 2 kn 인데 이동 거리 < SOG×Δt×0.3 − ε 인 보고 연속 길이(건)"),
    # 채널 (§5-1)
    "pair_lossless":    ("채널", "직전 보고와의 간격이 공칭 ±20% 인가(사이에 놓친 송신 없음)"),
    "pair_same_ch":     ("채널", "유실 없는 쌍인데 직전과 같은 채널인가(= 확정 위반)"),
    "lossless_same_ch_rate": ("채널", "그 배 유실 없는 쌍 중 같은 채널 비율(쌍 < 20 이면 결측)"),
}
FORWARD = {"dt_next", "promise_kept_next", "heard_next"}
LOG1P = {k for k, (_, d) in FEATURES.items() if "†" in d}

# ── 배 단위 feature (2026-10-08 A2 §5 메모 2) — SHAP "더하기" 후보에서 뺀다 ─────────────────
# 배 안에서 값이 (거의) 변하지 않거나 재적 길이·행 수를 세는 것 — 코드의 물리량이 아니라 "주입된 배·벌"을 외우는 축이 된다
# (1단계 ds_008 에서 G xgb 19코드 평균 84→65 의 원인). 코드 정의에 꼭 필요한 것(mmsi_*_fmt·wl_* 등)은 손 목록(XGB_PER_CODE)에
# 이미 있어 그대로 쓰고, 여기 적힌 것은 손 목록에 없는 코드에 "더해지지" 않는다. select_features.py 가 학습표에서
# "배별 표준편차 0 인 배 비율" 로 상수를 따로 측정해 합친다(feature_selection_G.json 의 ship_level_audit).
SHIP_LEVEL: dict[str, str] = {
    "rssi_resid_n_24h": "24시간 창의 행 수 — 행 수 계열",
    "mmsi_n_msg4": "구간 전체 Msg 4 건수 — 행 수 계열",
    "mmsi_m20_frames": "구간 전체 Msg 20 프레임 수 — 행 수 계열",
    "mmsi_chA_share": "구간 전체 A 채널 비율 — 배 상수",
    "on_land_rate": "구간 전체 격자 밖 비율 — 배 상수",
    "sync_mult_rate": "그 배 전체 37.5 배수 비율 — 배 상수",
    "slot_num_mismatch_rate": "그 배 전체 슬롯 번호 불일치 비율 — 배 상수",
    "static_name_n": "24시간 칸 선명 가짓수 — 배 상수", "static_dest_n": "24시간 칸 목적지 가짓수 — 배 상수",
    "static_dims_n": "24시간 칸 치수 가짓수 — 배 상수",
    "has_msg5": "Msg 5 유무 — 배 상수", "callsign_foreign_kr": "호출부호 모순 유무 — 배 상수",
    "mmsi_split_run": "구간 전체 최장 연속 길이 — 배 상수",
    "rssi_resid_mean_24h": "24시간 중심창 평균 — 하루 벌에서 배 상수에 가깝다",
    "rssi_resid_z_24h": "24시간 창 유의성 — 행 수 × 평균", "snr_resid_mean_24h": "24시간 중심창 평균 SNR 잔차",
    "wl_listed": "MMSI 자체 속성", "wl_adjacent": "MMSI 자체 속성",
    "mid_korea": "MMSI 자체 속성", "mmsi_ship_fmt": "MMSI 자체 속성", "mmsi_base_fmt": "MMSI 자체 속성",
    "m20_layout_share": "그 국 Msg 20 배치 비율 — 국 단위",
    # 2026-10-09 신설 중 배 단위
    "mmsi_sends_pos_reports": "구간 전체 유무 — 배 상수", "lossless_same_ch_rate": "구간 전체 비율 — 배 상수",
    "msg4_slot_fixed": "국별 비율 — 국 상수", "msg22_assigned_single": "배 단위 면제 — 배 상수",
    "resid_dist_slope": "배 단위 기울기 — 배 상수", "resid_std_24h": "배 단위 표준편차 — 배 상수",
}
assert set(SHIP_LEVEL) <= set(FEATURES), sorted(set(SHIP_LEVEL) - set(FEATURES))

# ── XGBoost 코드별 목록 — (feature, 그 코드에 왜 필요한가) ────────────
# 2026-10-09: export_ml_inputs_plan_xlsx.PLAN(사용자 검토 표)을 그대로 옮겼다. 계획과 다른 것:
#   · msg4_fields(범주 한 이름) → msg4_sync_state·msg4_epfd·msg4_raim·msg4_accuracy 네 열(모델은 숫자 열이 필요)
#   · resid_diff_asm_ais 제외 — ASM 행은 이 표(위협 엔진 조회)에 없다. asm 엔진 표에서 따로 다룰 것
#   · SPOOF_POSITION_RSSI·REPORT_RATE_SLOW 에 resid_dist_slope·resid_std_24h, SPOOF_POSITION_JUMP·NAV_INPUT_INVALID 에 anchor_drift_m
#     (코디네이터 2026-10-09 ①·⑥ — 송신기 약함과 위치 사칭 가르기, 'SOG 0 인데 움직임')
XGB_PER_CODE: dict[str, list[tuple[str, str]]] = {
    "UNAUTH_CONTROL_MSG": [
        ("mt_4", "기지국 전용 메시지 종류"), ("mt_16", "〃"), ("mt_20", "〃"), ("mt_2223", "〃"),
        ("mmsi_ship_fmt", "sender_kind=SHIP_MMSI 의 정의"), ("mmsi_base_fmt", "기지국 형식인가"), ("mid_korea", "외국 MID(FOREIGN 흡수)"),
        ("wl_listed", "등록 목록에 있나 — UNLISTED_STATION"), ("wl_adjacent", "관할 안 국인가"),
        ("vdo_match", "송신 기록 대조(1순위)"), ("mmsi_sends_pos_reports", "진짜 배 오설정 vs 가짜 송신기"),
        ("mmsi_n_msg4", "Msg 4 없이 Msg 20 만 — 예약 점거 패턴"), ("mmsi_m20_frames", "Msg 20 반복 프레임 수"),
        ("m20_reserved_slots_total", "예약 폭(점거)"), ("m20_overlaps_station_reservation", "정식 국 예약과 겹침"),
        ("msg16_target_seen", "할당 대상이 구간에 있나"), ("msg16_target_dist_km", "대상과의 거리"), ("msg22_channel_std", "채널 번호 표준 여부"),
        ("rssi_resid", "세기 보조 근거(덕팅 먼 국)"), ("snr_resid", "〃"),
    ],
    "SPOOF_BASE_STATION": [
        ("mmsi_base_fmt", "등록 국 MMSI 만"), ("wl_listed", "등록 국"), ("wl_adjacent", "관할 안"), ("mt_4", "메시지 종류"), ("mt_16", "〃"), ("mt_20", "〃"), ("mt_2223", "〃"),
        ("vdo_match", "송신 기록 대조 — 실해역 결측"), ("vdo_payload_same", "내용 일치"),
        ("station_pos_km", "Msg 4 좌표 vs 등록 좌표"), ("m20_layout_share", "드문 예약 배치"), ("slot_in_own_m20", "자기 예약 슬롯 안 송신인가"),
        ("rssi_resid", "등록 위치 기준 세기 잔차(행)"), ("rssi_resid_mean_1h", "1 h 평균"), ("rssi_std_f20", "세기 안정성(고정국)"), ("snr_resid", "SNR 잔차"), ("snr_std_f20", "SNR 안정성"), ("dist_site_km", "거리 모델 입력"),
        ("msg4_utc_diff_s", "UTC 필드 vs 수신 시각"), ("msg4_on_land", "진짜 국은 육지"), ("msg4_interval_s", "10 s 주기"), ("msg4_interval_cv", "주기 변동"), ("msg4_slot_fixed", "FATDMA 슬롯 고정"), ("msg4_timeout", "7→0 순환"),
        ("msg4_sync_state", "sync(실해역용)"), ("msg4_epfd", "EPFD(실해역용)"), ("msg4_raim", "RAIM(실해역용)"), ("msg4_accuracy", "accuracy(실해역용)"),
    ],
    "SLOT_FLOOD": [
        ("slots_in_frame", "프레임당 점유 — 정의(> Rr 30)"), ("frame_load", "프레임 부하 맥락"), ("mt_pos", "위치 보고 연사"), ("mmsi_ship_fmt", "선박 형식"),
        ("dt_prev", "간격 < 2 s"), ("dt_next", "▶ 다음 간격"), ("dt_lt2_rate_60", "간격 < 2 s 비율 창 — 정의"), ("nominal_t1", "표의 주기(경계 2 s 와 대조)"),
    ],
    "INTERROGATION_FLOOD": [
        ("mt_query", "질의 메시지"), ("query_in_frame", "한 국 프레임당 질의 수 — 정의"), ("frame_query_max", "프레임 최대 질의 수"), ("frame_load", "프레임 부하"),
    ],
    "REPORT_RATE_FAST": [
        ("speed", "공칭 결정"), ("status", "정박 180 s"), ("turning", "변침 3⅓·2 s 예외"), ("sog_na", "기본값 플래그"), ("status_undefined", "〃"),
        ("dt_prev", "간격"), ("dt_next", "▶ 다음 간격"), ("nominal_t1", "자기 공칭"), ("nominal_ratio_t1", "간격/공칭"),
        ("nominal_alt_match", "다른 표 주기에 맞음 — 정의"), ("fast_step", "몇 단계 빠른가"), ("ri_fast_rate_60", "공칭 절반 미만 비율(두 단계 이상)"), ("dt_med_10", "최근 간격 중앙값"),
        ("k_multiple", "격자 배수(≥2 면 느림 쪽)"), ("grid_dev_norm", "격자 편차(OFFGRID 와 가르기)"), ("assign_window", "Msg 16 할당 창 면제"), ("slots_in_frame", "홍수와 가르기"),
    ],
    "REPORT_INTERVAL_OFFGRID": [
        ("speed", "공칭 결정"), ("status", "〃"), ("turning", "변침 격자"), ("sog_na", "기본값"), ("status_undefined", "〃"),
        ("dt_prev", "간격"), ("nominal_t1", "공칭"), ("nominal_ratio_t1", "비율"), ("k_multiple", "가장 가까운 배수"), ("grid_dev_norm", "격자 편차 — 정의"),
        ("grid_dev_med_10", "편차 창 중앙값"), ("grid_dev_rate_20", "격자 밖 비율 창"), ("dt_cv_20", "일정(설정) vs 들쭉날쭉(유실)"), ("nominal_alt_match", "다른 표 주기면 FAST 쪽"),
    ],
    "REPORT_RATE_SLOW": [
        ("speed", "공칭 결정"), ("status", "〃"), ("sog_na", "기본값"), ("pos_default", "〃"),
        ("dt_prev", "간격"), ("dt_next", "▶ 다음 간격"), ("nominal_t1", "공칭"), ("nominal_ratio_t1", "비율"), ("k_multiple", "정수배 k≥2"),
        ("ri_p10_ratio_10", "습성 p10 ≥ 1.5 — CONFIRMED 축"), ("ri_slow_rate_60", "느린 비율 창"), ("dt_cv_20", "설정(일정) vs 유실"), ("grid_dev_med_10", "격자 위인가(OFFGRID 와 가르기)"),
        ("sig_margin_db", "신호 여유 M — ENV_LOSS 축"), ("snr", "잡음비"), ("rssi_resid", "세기 잔차"), ("rssi_resid_mean_1h", "1 h 평균"), ("cell_resid_med", "칸 환경"), ("ship_resid_z", "송신기 약함(TX_WEAK) 축"), ("dist_site_km", "거리"),
        ("resid_dist_slope", "송신기 약함 = 거리와 무관한 잔차(코디네이터 ①)"), ("resid_std_24h", "송신기 약함 = 일정한 잔차"),
        ("heard_next", "▶ 다음 프레임 들림(슬롯 체인 미확인 → ENV_LOSS)"), ("slot_timeout", "통신상태"),
    ],
    "NAV_INPUT_INVALID": [
        ("status", "항해 상태"), ("speed", "SOG"), ("sog_na", "SOG 미상"), ("hdg_na", "선수 없음"), ("status_undefined", "상태 15"), ("pos_default", "좌표 기본값"),
        ("status_stuck_run", "STATUS_STUCK 지속"), ("status15_run", "STATUS_UNDEFINED 지속"), ("sog_na_run", "SOG_NA 지속"), ("pos_default_run", "POS_DEFAULT 지속"),
        ("implied_kn", "실제 움직임(좌표로)"), ("step_km", "〃"), ("dt_prev", "간격"), ("anchor_drift_m", "SOG 0 신고인데 앵커에서 벗어남(코디네이터 ⑥)"),
    ],
    "SPOOF_POSITION_RSSI": [
        ("rssi", "관측 세기"), ("rssi_resid", "위치 보고 잔차"), ("rssi_resid_interp", "모든 메시지 잔차(보간) — 정의"), ("rssi_resid_mean_1h", "국소 평균"), ("rssi_resid_mean_24h", "배 단위 평균(룰 축)"), ("rssi_resid_z_24h", "유의성"), ("rssi_resid_n_24h", "행 수"),
        ("snr_resid", "SNR 잔차"), ("dist_site_km", "거리"), ("mt_pos", "위치 보고 행"), ("mt_static", "Msg 5 행"), ("mt_query", "그 밖 메시지"),
        ("pos_gap_s", "가장 가까운 위치 보고와의 시간차(보간 신뢰)"), ("pos_absent_run", "위치 미확인 지속 — ABSENT 확정"),
        ("group_resid_spread", "유령 집단판(feature 만)"), ("mmsi_ship_fmt", "선박만"), ("anchor_dist_km", "점프 행은 다른 코드"), ("slots_in_frame", "홍수 배 제외"),
        ("resid_dist_slope", "송신기 약함(거리 무관)과 가르기 — 코디네이터 ①"), ("resid_std_24h", "〃"),
    ],
    "SPOOF_POSITION_JUMP": [
        ("jump_allowed_m", "허용 거리 — 정의"), ("jump_actual_m", "실제 이동 거리"), ("jump_ratio", "실제/허용"), ("pos_accuracy", "ε_pos 선택"), ("speed", "v_max"), ("sog_na", "SOG 결측 → 대체 규칙"),
        ("dt_prev", "Δt"), ("step_km", "직전 거리"), ("implied_kn", "함축 속도"), ("frame_pos_spread_km", "같은 프레임 두 자리(CLONE)"), ("mmsi_split_run", "갈라진 프레임 연속(CLONE)"), ("anchor_dist_km", "원래 궤적에서의 거리(라벨 쪽)"),
        ("anchor_drift_m", "허용 거리 앵커에서의 거리(룰 축)"), ("frozen_run", "위치 고정(FROZEN)"), ("track_bend_deg", "꺾임"), ("mt_pos", "위치 보고만"),
    ],
    "SPOOF_STATIC_DATA": [
        ("callsign_foreign_kr", "한국 MID–외국 호출부호 — (i) 국적 모순"),
        ("mid_korea", "MID 가 한국인가"),
        ("static_name_n", "선명 가짓수 — (ii) 정적 신원 변동"),
        ("static_dest_n", "목적지 가짓수 — feature 로만(룰 조건에서 뺌, 코디네이터 ⑤)"),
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
        ("dist_site_km", "SHAP 채택(어제)"), ("step_km", "〃"), ("track_bend_deg", "〃"),
    ],
    "CH_ALTERNATION_FAIL": [
        ("pair_lossless", "유실 없는 쌍인가 — 증거 조건"), ("pair_same_ch", "같은 채널 쌍 = 위반"), ("lossless_same_ch_rate", "배 단위 비율"),
        ("frame_nch", "프레임 채널 수"), ("frame_n_reports", "프레임 보고 수"), ("mmsi_chA_share", "배 전체 A 비율"), ("msg22_assigned_single", "Msg 22 단일 채널 면제"),
        ("mt_pos", "위치 보고만"), ("slots_in_frame", "홍수 제외"),
    ],
    "SLOT_MAP_VIOLATION": [
        ("slot_timeout", "2·4·6 / 0 가르기"), ("sub_message", "슬롯 번호 또는 offset"), ("heard_next", "▶ 다음 프레임 들림(판정 가능)"),
        ("slot_num_mismatch", "NUM_MISMATCH 정의"), ("slot_num_delta", "차이 크기"), ("slot_num_mismatch_rate", "배 비율"),
        ("sync_mult_dev", "37.5 배수 편차 — UTC_SYNC_OFFSET"), ("sync_mult_k", "몇 초"), ("sync_mult_rate", "일정함"),
        ("promise_kept", "OFFSET_NOT_KEPT 정의"), ("promise_err_slots", "예고와 실제 차"), ("promise_keep_rate_20", "이행 비율 창"), ("promise_kept_next", "▶ 다음 프레임 이행"),
        ("resel_dev_ni", "재선택 편차/NI (허용 ±0.2·NI)"), ("resel_hidev_rate", "고편차 비율 창"),
        ("slot_occupancy_n", "같은 슬롯 국 수"), ("slot_owned_by_other", "INTRUSION_VESSEL 정의"), ("owned_dist_km", "≤15 km"), ("slot_promised_by_other", "남의 예고 슬롯"),
        ("is_reserved_fatdma", "INTRUSION_FATDMA 정의(상대 offset·정식 국)"), ("is_reserved_fatdma_any", "유실된 Msg 20 보완"), ("slots_in_frame", "홍수 배 제외"),
    ],
    "SLOT_TIMEOUT_BAD": [
        ("slot_timeout", "time-out 값"), ("heard_next", "▶ 다음 프레임 들림 — 판정 전제"), ("to_chain_err", "NOT_DECREMENTED 정의"), ("to_chain_err_rate_40", "오차 비율 창"),
        ("to_reinit_bad", "REINIT_OUT_OF_RANGE 정의"), ("chain_start_timeout", "체인 첫 time-out"), ("chain_start_bad_rate_20", "〃 비율"), ("timeout_hi_40", "time-out ≥3 비율(분포판)"),
        ("mt_pos", "SOTDMA 행"), ("slots_in_frame", "홍수 제외"),
    ],
}
for _c, _fs in XGB_PER_CODE.items():
    assert len({f for f, _ in _fs}) == len(_fs), _c
assert set(XGB_PER_CODE) == set(CODES), (set(XGB_PER_CODE) ^ set(CODES))

# ── kNN 공통 — 15코드가 한 거리 공간을 쓴다 ─────────────────────────
# 2026-10-09: 계획표 KNN_PLAN = 어젯밤 채택 목록 60 − 전역 제거 6(mt_response·station_has_vdo·vdo_gap_ms·birth_crowd·
# residency_min·single_ch_run) + 신설 13. 코드별 관문은 A2 가 OOF 로 정한다.
KNN_COMMON: list[str] = [
    "mt_pos", "mt_static", "mt_4", "mt_16", "mt_20", "mt_2223", "mt_query",
    "mmsi_ship_fmt", "mmsi_base_fmt", "wl_adjacent", "mmsi_n_msg4", "mmsi_m20_frames", "slots_in_frame", "query_in_frame",
    "frame_pos_spread_km", "mmsi_split_run", "anchor_dist_km", "implied_kn", "on_land_rate", "rssi_resid_mean_24h",
    "rssi_resid_z_24h", "callsign_foreign_kr", "static_name_n", "static_dest_n", "static_dims_n", "timeout_hi_40",
    "sync_mult_rate", "resel_hidev_rate", "ri_fast_rate_60", "nominal_ratio", "dist_site_km", "ri_slow_rate_60",
    "grid_dev_med_10", "promise_keep_rate_20", "grid_dev_rate_20", "speed", "sync_mult_k", "dt_p10_10", "ri_p10_ratio_10",
    "dt_med_10", "nominal_t1", "snr_resid", "track_bend_deg", "frame_n_reports", "status", "snr_resid_mean_1h",
    "slot_timeout", "on_land_cell", "step_km", "dt_p90_10", "rssi_resid_mean_1h", "turning", "to_chain_err_rate_40", "rssi_std_f20",
    # 신설 13
    "vdo_match", "sig_margin_db", "ship_resid_z", "jump_ratio", "pair_same_ch", "lossless_same_ch_rate", "nominal_alt_match",
    "sog_na", "status_undefined", "pos_default", "heard_next", "rssi_resid_interp", "dt_lt2_rate_60",
]

# ── 금지 ────────────────────────────────────────────────────────────
FORBIDDEN_EXACT = {
    "mmsi", "ri_reason", "actual_gap", "is_violation", "chain_kind",
    "anomaly_types", "vessel_labels", "vessel_profile", "split", "split_gen",
    "truth_msg", "truth_vessel", "truth_matched", "verdict",
    "run", "ship_family", "grp", "track_mmsi",          # 벌 이름·항적 가족·무리 — 배(벌)를 알아맞히는 지문 (2026-10-08 A2)
    "code_primary", "truth_exclude", "rule_seen",       # 2026-10-09 코드 재정의 — 판정·정답 유도 열
    *R.ATTR_COLS,                                       # 코드 속성 열(sender_kind·slow_kind·jump_kind …) 자체도 금지
}
FORBIDDEN_PREFIX = ("y_truth__", "y_rule__", "truth_", "rule_", "hold_", "p_", "prob_", "over_")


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
            "reference_rule_codes": REFERENCE_RULE_CODES, "attr_cols": ATTR_COLS,
            "xgb": xgb, "knn": list(KNN_COMMON), "candidates": list(FEATURES),
            "forward": sorted(FORWARD), "log1p": sorted(LOG1P),
            "hold_group": dict(HOLD_GROUP),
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


def _run_minutes(flag: pd.Series, key: pd.Series, t: pd.Series) -> pd.Series:
    """키별 연속 True 구간의 길이(분) — 구간의 모든 행에 같은 값. False 행은 0."""
    rid = R._runs(flag.fillna(False).astype(bool), key)
    g = t.groupby(rid)
    span = (g.transform("max") - g.transform("min")).dt.total_seconds() / 60.0
    return span.where(rid >= 0, 0.0)


def _redesign_features(F: pd.DataFrame, df: pd.DataFrame, V: pd.DataFrame, ctx: dict, wl, site: int,
                       site_xy, pos: pd.DataFrame, P: pd.DataFrame) -> None:
    """2026-10-09 코드 재정의 신설 feature — 룰(engines/threat/rules.py)과 같은 함수로 계산해 학습·판정의 축이 같게.

    V = 수신소 site 의 VDM 행(mmsi, vsi_time 정렬), pos = 그중 위치 보고, P = 그중 선박 형식·좌표 있는 행.
    """
    thr = dict(R.THRESHOLDS)
    new = ["sog_na", "hdg_na", "status_undefined", "pos_default", "status_stuck_run", "status15_run", "sog_na_run",
           "pos_default_run", "sig_margin_db", "cell_resid_med", "ship_resid_z", "snr_std_f20", "rssi_resid_interp",
           "pos_gap_s", "pos_absent_run", "group_resid_spread", "resid_dist_slope", "resid_std_24h", "heard_next",
           "vdo_payload_same", "mmsi_sends_pos_reports", "msg4_utc_diff_s", "msg4_on_land", "msg4_interval_s",
           "msg4_interval_cv", "msg4_slot_fixed", "msg4_timeout", "msg4_sync_state", "msg4_epfd", "msg4_raim",
           "msg4_accuracy", "slot_in_own_m20", "m20_reserved_slots_total", "m20_overlaps_station_reservation",
           "msg16_target_seen", "msg16_target_dist_km", "msg22_channel_std", "msg22_assigned_single", "assign_window",
           "nominal_alt_match", "fast_step", "dt_lt2_rate_60", "jump_allowed_m", "jump_actual_m", "jump_ratio",
           "anchor_drift_m", "pos_accuracy", "frozen_run", "pair_lossless", "pair_same_ch", "lossless_same_ch_rate"]
    for c in new:
        F[c] = np.nan
    mm, mt = V.mmsi, V.msg_type
    ship_pos = R._ship_pos(V)

    # ── 기본값 플래그·지속 (§3)
    if len(pos):
        spd = pos.speed.astype(float)
        F.loc[pos.index, "sog_na"] = (spd.isna() | (spd >= 102.0)).astype(float).to_numpy()
        F.loc[pos.index, "hdg_na"] = (pos.heading.astype(float) == 511).astype(float).to_numpy()
        st = pos.status.astype(float) if "status" in pos.columns else pd.Series(np.nan, index=pos.index)
        F.loc[pos.index, "status_undefined"] = (st == 15).astype(float).to_numpy()
        F.loc[pos.index, "pos_default"] = (~R._valid_coord(pos)).astype(float).to_numpy()
        ps = pos.sort_values(["mmsi", "vsi_time"], kind="stable")
        k = ps.mmsi.astype(str)
        conds = {"status_stuck_run": (ps.status == 0) & (ps.speed.astype(float) < 0.5),
                 "status15_run": ps.status == 15,
                 "sog_na_run": ps.speed.isna() | (ps.speed.astype(float) >= 102.0),
                 "pos_default_run": ~R._valid_coord(ps)}
        for name, c in conds.items():
            F.loc[ps.index, name] = _run_minutes(c, k, ps.vsi_time).to_numpy()
        F.loc[pos.index, "pos_accuracy"] = pos.accuracy.astype(float).to_numpy() if "accuracy" in pos.columns else np.nan

    # ── 신호 여유 M (수신소 전체 행에서 잡음층)
    nf = R._noise_floor(df, thr).reindex(V.index)
    F["sig_margin_db"] = (V.vsi_rssi.astype(float) - nf).to_numpy()
    # SNR 프레임 창 표준편차 (rssi_std_f20 와 같은 식)
    fr_first = V.groupby(["mmsi", "frame"])["vsi_snr"].transform("first").astype(float)
    is_first = ~V.duplicated(subset=["mmsi", "frame"])
    fseq = pd.Series(np.where(is_first, fr_first, np.nan), index=V.index)
    F["snr_std_f20"] = fseq.groupby(mm).transform(
        lambda s_: s_.dropna().rolling(20, min_periods=10).std().reindex(s_.index).ffill()).to_numpy()

    # ── 보간 위치 잔차 (§5-2) · 위치 미확인 · 칸 환경·송신기 약함 (§2-1)
    model = None
    if site_xy is not None and len(P):
        fit = P[P.vsi_rssi.notna()]
        model = fit_distance_model(fit.lat.values, fit.lon.values, fit.vsi_rssi.values, *site_xy)
    IP = R.interp_positions(V, thr)
    if len(IP):
        F.loc[IP.index, "pos_gap_s"] = IP.pos_gap_s.to_numpy()
        absent_like = (IP.pos_kind == "ABSENT") | (df.loc[IP.index, "msg_type"].isin(R.POS_MSG) & ~R._valid_coord(df.loc[IP.index]))
        F.loc[IP.index, "pos_absent_run"] = _run_minutes(absent_like, IP._key, V.loc[IP.index, "vsi_time"]).to_numpy()
        if model is not None:
            ok = IP.lat_i.notna() & V.loc[IP.index, "vsi_rssi"].notna()
            d_km = haversine_km(IP.loc[ok, "lat_i"], IP.loc[ok, "lon_i"], *site_xy)
            from aisint.engines.threat.rssi import expected_rssi
            r = V.loc[ok[ok].index, "vsi_rssi"].astype(float).to_numpy() - expected_rssi(d_km, model)
            F.loc[ok[ok].index, "rssi_resid_interp"] = r
            rr = pd.Series(r, index=ok[ok].index)
            prof = R.txweak_profile(rr, pd.Series(d_km, index=rr.index), IP.loc[rr.index, "_key"])
            key_of = IP.loc[rr.index, "_key"]
            F.loc[rr.index, "resid_dist_slope"] = key_of.map(prof["slope"]).to_numpy()
            F.loc[rr.index, "resid_std_24h"] = key_of.map(prof["std"]).to_numpy()
    # 칸·시간 환경 — 다른 배들의 잔차(위치 보고 행), 이 배 z, 집단판 spread
    rres = F["rssi_resid"]
    if len(P) and rres.notna().any():
        cell = R._cell(V.lat.astype(float), V.lon.astype(float), thr["cell_deg"]).where(R._valid_coord(V))
        hour = V.vsi_time.dt.floor("h")
        T = pd.DataFrame({"cell": cell, "hour": hour, "mmsi": mm, "r": rres}).dropna(subset=["cell", "r"])
        per = T.groupby(["cell", "hour", "mmsi"])["r"].agg(["mean", "size"]).reset_index()
        env = per.groupby(["cell", "hour"])["mean"].agg(["median", "std", "size"]).reset_index()
        env = env[env["size"] >= 2].rename(columns={"median": "cmed", "std": "cstd"})
        pm = per.merge(env[["cell", "hour", "cmed", "cstd"]], on=["cell", "hour"], how="left")
        pm["z"] = (pm["mean"] - pm.cmed) / (NOISE_STD_DB / np.sqrt(pm["size"]))
        j = pd.DataFrame({"cell": cell, "hour": hour, "mmsi": mm}).reset_index().merge(
            pm[["cell", "hour", "mmsi", "cmed", "cstd", "z"]], on=["cell", "hour", "mmsi"], how="left").set_index("index")
        F.loc[j.index, "cell_resid_med"] = j.cmed.to_numpy()
        F.loc[j.index, "ship_resid_z"] = j.z.to_numpy()
        F.loc[j.index, "group_resid_spread"] = j.cstd.to_numpy()

    # ── 다음 프레임 들림 (▶)
    heard = R._heard(V)
    if len(pos):
        site_s = pos.site_id.astype(int) if "site_id" in pos.columns else pd.Series(1, index=pos.index)
        q = pd.MultiIndex.from_arrays([site_s, pos.mmsi.astype("int64"), pos.channel.astype(str), pos.frame + pd.Timedelta(minutes=1)])
        F.loc[pos.index, "heard_next"] = q.isin(heard).astype(float)

    # ── 기지국 메시지 (§1-1)
    base = V[mt.isin(R.BASE_ONLY_MSG)]
    has_pos = set(V.mmsi[ship_pos])
    F.loc[base.index, "mmsi_sends_pos_reports"] = base.mmsi.isin(has_pos).astype(float).to_numpy()
    m4 = ctx.get("msg4") if ctx else None
    M4 = V[mt == 4]
    if m4 is not None and len(m4) and len(M4):
        m4 = m4[m4.site_id == site] if "site_id" in m4.columns else m4
        k4 = ["mmsi", "vsi_time", "vsi_slot", "channel"]
        a = M4[k4].reset_index()
        b = m4.copy()
        for d_ in (a, b):
            d_["vsi_slot"] = d_["vsi_slot"].astype("Int64"); d_["channel"] = d_["channel"].astype(str)
            d_["mmsi"] = d_["mmsi"].astype("int64")
        bv = b[b.sentence_type.fillna("VDM") == "VDM"].drop_duplicates(subset=k4)
        j = a.merge(bv, on=k4, how="left").set_index("index")
        utc = pd.to_datetime(dict(year=j.year, month=j.month, day=j.day, hour=j.hour, minute=j.minute, second=j.second), errors="coerce")
        recv_utc = pd.to_datetime(j.vsi_time) - pd.Timedelta(hours=9)
        F.loc[j.index, "msg4_utc_diff_s"] = (utc - recv_utc).dt.total_seconds().abs().to_numpy()
        coord = j.lat.between(-90, 90) & j.lon.between(-180, 180)
        from aisint.engines.threat.geo import on_land
        land = pd.Series(np.nan, index=j.index)
        if coord.any():
            land.loc[coord[coord].index] = on_land(j.loc[coord, "lat"].values, j.loc[coord, "lon"].values).astype(float)
        F.loc[j.index, "msg4_on_land"] = land.to_numpy()
        radio = j.radio.astype(float)
        F.loc[j.index, "msg4_timeout"] = np.floor(radio / 2 ** 14) % 8
        for c in ("sync_state", "epfd", "raim", "accuracy"):
            F.loc[j.index, f"msg4_{c}"] = j[c].astype(float).to_numpy()
        # 짝 VDO 와 내용 일치 — Msg 4 좌표·UTC (VDO 행을 같은 국·가장 가까운 시각으로)
        vdo = b[b.sentence_type.fillna("VDM") == "VDO"].sort_values("vsi_time")
        if len(vdo):
            left = j.reset_index()[["index", "mmsi", "vsi_time", "lat", "lon", "hour", "minute", "second"]].sort_values("vsi_time")
            right = vdo[["mmsi", "vsi_time", "lat", "lon", "hour", "minute", "second"]].rename(
                columns={"lat": "vlat", "lon": "vlon", "hour": "vh", "minute": "vm", "second": "vs"}).sort_values("vsi_time")
            left["vsi_time"] = pd.to_datetime(left.vsi_time); right["vsi_time"] = pd.to_datetime(right.vsi_time)
            h = pd.merge_asof(left, right, on="vsi_time", by="mmsi", direction="nearest",
                              tolerance=pd.Timedelta(seconds=thr["vdo_tol_s"]))
            same = ((h.lat - h.vlat).abs() < 1e-5) & ((h.lon - h.vlon).abs() < 1e-5) & (h.hour == h.vh) & (h.minute == h.vm) & (h.second == h.vs)
            F.loc[h["index"].to_numpy(), "vdo_payload_same"] = np.where(h.vlat.notna(), same.astype(float), np.nan)
        # Msg 4 간격·슬롯 고정
        ms = M4.sort_values(["mmsi", "vsi_time"], kind="stable")
        gap = ms.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
        F.loc[ms.index, "msg4_interval_s"] = gap.to_numpy()
        F.loc[ms.index, "msg4_interval_cv"] = (_roll_by(gap, ms.mmsi, 10, "std", 5) / _roll_by(gap, ms.mmsi, 10, "mean", 5).replace(0, np.nan)).to_numpy()
        same_slot = (ms.vsi_slot == ms.groupby("mmsi")["vsi_slot"].shift()) & (ms.channel == ms.groupby("mmsi")["channel"].shift())
        F.loc[ms.index, "msg4_slot_fixed"] = same_slot.groupby(ms.mmsi).transform("mean").to_numpy()
    # Msg 20 블록 — 자기 예약 안 송신·예약 폭·정식 국 예약과 겹침
    m20 = ctx.get("msg20") if ctx else None
    if m20 is not None and len(m20):
        m20s = m20[m20.site_id == site].copy() if "site_id" in m20.columns else m20.copy()
        if len(m20s):
            m20s["lay"] = R._m20_layout_key(m20s)
            own: dict = {}
            for mmsi_, g in m20s.groupby("mmsi"):
                sl = set()
                for key in g.lay:
                    if key:
                        sl.update(int(x) for x in key.split(","))
                own[int(mmsi_)] = sl
            legit = set(int(x) for x in wl.mmsi) if wl is not None else set()
            legit_slots = set().union(*[own[m_] for m_ in own if m_ in legit]) if legit else set()
            rows20 = V[mt == 20]
            k20 = ["mmsi", "vsi_time", "vsi_slot", "channel"]
            a = rows20[k20].reset_index(); b = m20s[k20 + ["lay"]].drop_duplicates(subset=k20)
            for d_ in (a, b):
                d_["vsi_slot"] = d_["vsi_slot"].astype("Int64"); d_["channel"] = d_["channel"].astype(str); d_["mmsi"] = d_["mmsi"].astype("int64")
            j = a.merge(b, on=k20, how="left").set_index("index")
            lay = j.lay.fillna("")
            F.loc[j.index, "m20_reserved_slots_total"] = lay.map(lambda x: len(x.split(",")) if x else 0).to_numpy()
            F.loc[j.index, "m20_overlaps_station_reservation"] = lay.map(
                lambda x: float(bool(set(int(y) for y in x.split(",")) & legit_slots)) if x else np.nan).to_numpy()
            b420 = V[mt.isin((4, 20)) & V.vsi_slot.notna()]
            F.loc[b420.index, "slot_in_own_m20"] = [float(int(sl) in own.get(int(m_), set())) if int(m_) in own else np.nan
                                                    for m_, sl in zip(b420.mmsi, b420.vsi_slot)]
    # Msg 16 대상
    m16 = ctx.get("msg16") if ctx else None
    M16 = V[mt == 16]
    if m16 is not None and len(m16) and len(M16):
        k16 = ["mmsi", "vsi_time", "vsi_slot", "channel"]
        a = M16[k16].reset_index(); b = m16.copy()
        for d_ in (a, b):
            d_["vsi_slot"] = d_["vsi_slot"].astype("Int64"); d_["channel"] = d_["channel"].astype(str); d_["mmsi"] = d_["mmsi"].astype("int64")
        b = b[b.sentence_type.fillna("VDM") == "VDM"].drop_duplicates(subset=k16) if "sentence_type" in b.columns else b.drop_duplicates(subset=k16)
        j = a.merge(b[k16 + ["mmsi1", "mmsi2"]], on=k16, how="left").set_index("index")
        seen = set(int(x) for x in V.mmsi.unique())
        tgt = j.mmsi1.where(j.mmsi1.notna() & (j.mmsi1 > 0), j.mmsi2)
        F.loc[j.index, "msg16_target_seen"] = tgt.map(lambda x: float(int(x) in seen) if pd.notna(x) and x > 0 else np.nan).to_numpy()
        # 송신 국 좌표: 등록 좌표, 없으면 그 국 Msg 4 좌표 중앙값
        src = {}
        if wl is not None:
            for r_ in wl.dropna(subset=["lat", "lon"]).itertuples(index=False):
                src[int(r_.mmsi)] = (float(r_.lat), float(r_.lon))
        m4v = V[(mt == 4) & R._valid_coord(V)]
        for mmsi_, g in m4v.groupby("mmsi"):
            src.setdefault(int(mmsi_), (float(g.lat.median()), float(g.lon.median())))
        P_t = P.sort_values("vsi_time")
        dist = []
        for ix, r_ in j.iterrows():
            t_ = tgt.loc[ix]
            if pd.isna(t_) or int(r_.mmsi) not in src or int(t_) not in seen:
                dist.append(np.nan); continue
            pt = P_t[P_t.mmsi == int(t_)]
            if pt.empty:
                dist.append(np.nan); continue
            i_ = pt.vsi_time.searchsorted(r_.vsi_time)
            i_ = min(max(i_, 0), len(pt) - 1)
            la, lo = src[int(r_.mmsi)]
            dist.append(float(haversine_km(pt.lat.iloc[i_], pt.lon.iloc[i_], la, lo)))
        F.loc[j.index, "msg16_target_dist_km"] = dist
    # Msg 22 채널 표준·단일 채널 지정
    m22 = ctx.get("msg22") if ctx else None
    M22 = V[mt == 22]
    if m22 is not None and len(m22) and len(M22):
        k22 = ["mmsi", "vsi_time", "vsi_slot", "channel"]
        a = M22[k22].reset_index(); b = m22.drop_duplicates(subset=k22).copy()
        for d_ in (a, b):
            d_["vsi_slot"] = d_["vsi_slot"].astype("Int64"); d_["channel"] = d_["channel"].astype(str); d_["mmsi"] = d_["mmsi"].astype("int64")
        j = a.merge(b[k22 + ["channel_a", "channel_b"]], on=k22, how="left").set_index("index")
        F.loc[j.index, "msg22_channel_std"] = ((j.channel_a == 2087) & (j.channel_b == 2088)).astype(float).where(j.channel_a.notna()).to_numpy()
    single = R.msg22_single_channel_ships(V, m22)
    if len(pos):
        F.loc[pos.index, "msg22_assigned_single"] = pos.mmsi.astype("int64").isin(single).astype(float).to_numpy()

    # ── 보고주기 가족 공통 입력 (룰과 같은 함수)
    d = R.rate_inputs(V, thr)
    if len(d):
        F.loc[d.index, "assign_window"] = ((d.msg_type == 2) | (d.groupby("_key")["msg_type"].shift() == 2)).astype(float).to_numpy()
        F.loc[d.index, "nominal_alt_match"] = d.alt_match.astype(float).to_numpy()
        F.loc[d.index, "fast_step"] = d.fast_step.astype(float).to_numpy()
        lt2 = pd.Series(np.where(d.dt.notna(), (d.dt < R.flood_dt_lo(thr)).astype(float), np.nan), index=d.index)   # 룰과 같은 경계 1.6 s (12-4)
        F.loc[d.index, "dt_lt2_rate_60"] = R._roll(lt2, d._key, thr["flood_window"]).to_numpy()
        # 채널 쌍 (§5-1)
        dc = d[d.channel.isin(("A", "B"))]
        same_key = dc._key.eq(dc._key.shift())
        lossless = same_key & (dc.k == 1) & dc.on_grid & ~dc.exempt
        same_ch = lossless & dc.channel.eq(dc.channel.shift())
        F.loc[dc.index, "pair_lossless"] = lossless.astype(float).to_numpy()
        F.loc[dc.index, "pair_same_ch"] = np.where(lossless, same_ch.astype(float), np.nan)
        n = lossless.groupby(dc._key).transform("sum")
        share = same_ch.groupby(dc._key).transform("sum") / n.replace(0, np.nan)
        F.loc[dc.index, "lossless_same_ch_rate"] = share.where(n >= thr["ch_pair_min"]).to_numpy()

    # ── 점프 허용 거리 (§5-4, 룰과 같은 함수)
    Jm = R.jump_metrics(V, thr)
    if len(Jm):
        F.loc[Jm.index, "jump_allowed_m"] = Jm.allowed_m.to_numpy()
        F.loc[Jm.index, "jump_actual_m"] = Jm.actual_m.to_numpy()
        F.loc[Jm.index, "jump_ratio"] = (Jm.actual_m / Jm.allowed_m.replace(0, np.nan)).to_numpy()
        F.loc[Jm.index, "anchor_drift_m"] = Jm.anchor_dist_m.to_numpy()
        rid = R._runs(Jm.frozen_pair, Jm._key)
        F.loc[Jm.index, "frozen_run"] = rid.groupby(rid).transform("size").where(rid >= 0, 0).to_numpy()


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

    # VDO 대조 — 룰과 같은 함수(3값: 1 짝 있음 / 0 짝 없음 / NaN 그 국 VDO 없음)
    F["vdo_match"] = R._vdo_match(df, R.THRESHOLDS).reindex(V.index)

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
    w = sp[sp >= SPLIT_KM].reset_index()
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
            ad[s:e] = _anchor_dist(la[s:e], lo[s:e], SPLIT_KM)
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
    for c in ("frame_nch", "frame_n_reports", "mmsi_chA_share"):
        F[c] = np.nan
    if len(C):
        g = C.groupby(["mmsi", "frame"])["channel"]
        fr = pd.DataFrame({"nch": g.nunique(), "n": g.size()}).reset_index().set_index(["mmsi", "frame"])
        idx = pd.MultiIndex.from_arrays([C.mmsi, C.frame])
        F.loc[C.index, "frame_nch"] = fr["nch"].reindex(idx).to_numpy()
        F.loc[C.index, "frame_n_reports"] = fr["n"].reindex(idx).to_numpy()
        F.loc[C.index, "mmsi_chA_share"] = (C.channel == "A").groupby(C.mmsi).transform("mean").to_numpy()

    # ── SOTDMA comm state · 보고 주기 (위치 보고 행 — 기존 feature 그대로)
    pos = V[F.mt_pos]
    legacy = legacy_threat_frame(pos) if len(pos) else pd.DataFrame()
    for c in ("timeout_hi_40", "sync_mult_dev", "sync_mult_k", "sync_mult_rate",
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
    # ── 2026-10-09 코드 재정의 신설 feature
    _redesign_features(F, df, V, ctx, wl, site, site_xy, pos, P)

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
