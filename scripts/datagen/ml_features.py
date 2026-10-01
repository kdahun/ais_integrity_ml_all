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

OUT = ROOT / "output" / "datagen"
CONFIG_JSON = OUT / "ml_features_percode.json"
CODES = list(R.CODES)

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
}
FORWARD = {"dt_next"}
LOG1P = {k for k, (_, d) in FEATURES.items() if "†" in d}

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
    """학습 코드가 읽는 설정(문서 표와 같은 원천)."""
    xgb = {c: [f for f, _ in XGB_PER_CODE[c]] for c in CODES}
    return {"codes": CODES, "xgb": xgb, "knn": list(KNN_COMMON),
            "forward": sorted(FORWARD), "log1p": sorted(LOG1P),
            "features": {k: {"group": g, "desc": d} for k, (g, d) in FEATURES.items()}}


def write_config(path: Path = CONFIG_JSON) -> Path:
    cfg = config()
    for c, fs in cfg["xgb"].items():
        check_features(fs, f"xgb {c}")
    check_features(cfg["knn"], "knn")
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
    return cfg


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
    out += [f"### kNN — 19코드 공통 ({len(KNN_COMMON)}개)", "",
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
