#!/usr/bin/env python3
"""코드 재정의(29 → 15) 뒤 코드별 입력(feature)이 어떻게 바뀌는지 — 계획표 엑셀.

    ./venv/Scripts/python.exe scripts/datagen/export_ml_inputs_plan_xlsx.py
    → output/datagen/ml_inputs_plan_20261009.xlsx

옛 입력 = 어젯밤 학습 설정(output/datagen/ml_features_percode.json 의 selection.kept — 실제 모델이 쓴 목록).
새 입력 = docs/datagen/2026-10-09-feature-review-decisions.md 의 결정을 코드별 손 목록으로 옮긴 **계획**(PLAN) —
개발자 A1 이 ml_features.XGB_PER_CODE 로 옮기고, SHAP 더하기는 A2 가 그 위에서 한다.
상태: 유지(옛 코드가 쓰던 것) · 추가(있던 feature 를 이 코드에 새로) · 신설(새 feature) · 제거(옛 코드는 썼으나 새 코드에서 뺌).
"""
from __future__ import annotations
import json, sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts" / "datagen"))
import ml_features as MF  # noqa: E402

OUT = ROOT / "output" / "datagen"
XLSX = OUT / "ml_inputs_plan_20261009.xlsx"
cfg = json.load(open(OUT / "ml_features_percode.json", encoding="utf-8"))
sel = cfg["selection"]["per_code"]; knn_old = cfg["selection"]["knn"]["kept"]
OLD = MF.FEATURES

# ── 옛 코드 → 새 코드 ──────────────────────────────────────────────────
MAP = {
 "UNAUTH_CONTROL_MSG": ["UNAUTH_BASE_STATION", "UNAUTH_ASSIGNMENT", "UNAUTH_CHANNEL_MGMT", "UNAUTH_RESERVATION", "SPOOF_BASE_STATION:FOREIGN"],
 "SPOOF_BASE_STATION": ["SPOOF_BASE_STATION"],
 "SLOT_FLOOD": ["SLOT_FLOOD"],
 "INTERROGATION_FLOOD": ["INTERROGATION_FLOOD"],
 "REPORT_RATE_FAST": ["RI_TOO_FAST", "RI_DIST_BAD"],
 "REPORT_INTERVAL_OFFGRID": ["RI_INTERVAL_BAD"],
 "REPORT_RATE_SLOW": ["RI_UNDER_REPORT", "RI_DIST_SLOW"],
 "NAV_INPUT_INVALID": [],
 "SPOOF_POSITION_RSSI": ["SPOOF_POSITION_RSSI", "GHOST_FLEET"],
 "SPOOF_POSITION_JUMP": ["SPOOF_CLONE", "SPOOF_TELEPORT"],
 "SPOOF_STATIC_DATA": ["SPOOF_STATIC_DATA"],
 "ON_LAND": ["ON_LAND"],
 "CH_ALTERNATION_FAIL": ["CH_ALTERNATION_FAIL"],
 "SLOT_MAP_VIOLATION": ["SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC", "SLOT_SYNC_OFFSET_DIST", "SLOT_RESELECT_OUT_OF_SI", "INTRUSION_OFFENSE", "FATDMA_INTRUSION"],
 "SLOT_TIMEOUT_BAD": ["TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE", "TIMEOUT_DIST_BAD"],
}
THREAT = {"UNAUTH_CONTROL_MSG": "1 제어(H) · 예약 점거는 승격→2", "SPOOF_BASE_STATION": "3 스푸핑(M)", "SLOT_FLOOD": "2 DOS(H)", "INTERROGATION_FLOOD": "2 DOS(H)",
          "REPORT_RATE_FAST": "5 ㉡(L)", "REPORT_INTERVAL_OFFGRID": "5 ㉡(L)", "REPORT_RATE_SLOW": "5 ㉡/㉠(L)", "NAV_INPUT_INVALID": "5 ㉡(L)",
          "SPOOF_POSITION_RSSI": "3 스푸핑(M)", "SPOOF_POSITION_JUMP": "3 스푸핑(M)", "SPOOF_STATIC_DATA": "3 스푸핑(M)", "ON_LAND": "3 잠정", "CH_ALTERNATION_FAIL": "3 잠정",
          "SLOT_MAP_VIOLATION": "5 ㉠(L)", "SLOT_TIMEOUT_BAD": "5 ㉠(L)"}
ATTR = {"UNAUTH_CONTROL_MSG": "sender_kind · ctrl_msg_type · ctrl_pattern", "SPOOF_BASE_STATION": "근거별(vdo/pos/m20/rssi)", "REPORT_RATE_SLOW": "slow_kind(ENV_LOSS/TX_WEAK/CONFIRMED/UNKNOWN)",
        "NAV_INPUT_INVALID": "nav_input_kind(STATUS_STUCK/STATUS_UNDEFINED/SOG_NA/POS_DEFAULT)", "SPOOF_POSITION_RSSI": "pos_kind(REPORT/INTERP/ABSENT) · group_kind",
        "SPOOF_POSITION_JUMP": "jump_kind(CLONE/TELEPORT/FROZEN)", "SLOT_MAP_VIOLATION": "kind(NUM_MISMATCH/UTC_SYNC_OFFSET/OFFSET_NOT_KEPT/RESELECT_OUT_OF_SI/INTRUSION_VESSEL/INTRUSION_FATDMA)",
        "SLOT_TIMEOUT_BAD": "kind(NOT_DECREMENTED/REINIT_OUT_OF_RANGE)"}

# ── 신설 feature 사전: 이름 → (묶음, 뜻, 계산법·원천, 결정 문서 §) ──────────
NEW = {
 "sog_na":            ("기본값", "SOG 미상(102.3)인가", "Msg 1/2/3 speed==102.3", "§3"),
 "hdg_na":            ("기본값", "선수 없음(511)인가", "heading==511", "§3"),
 "status_undefined":  ("기본값", "항해 상태 15(미정의)인가", "status==15", "§3"),
 "pos_default":       ("기본값", "좌표 기본값(181/91)인가", "lon==181 or lat==91", "§3"),
 "status_stuck_run":  ("기본값", "† 상태 0(항행 중)인데 SOG<0.5 인 보고가 연속된 길이(분)", "배별 연속 길이", "§3"),
 "status15_run":      ("기본값", "† 상태 15 연속 길이(분)", "배별 연속 길이", "§3"),
 "sog_na_run":        ("기본값", "† SOG 미상 연속 길이(분)", "배별 연속 길이", "§3"),
 "pos_default_run":   ("기본값", "† 좌표 기본값 연속 길이(분)", "배별 연속 길이", "§3·§5-4"),
 "sig_margin_db":     ("세기", "신호 여유 M = 행 RSSI − 같은 수신소·채널·프레임 잡음층(다른 배들 RSSI−SNR 중앙값)", "동결 룰 _signal_margin 과 같은 식", "§2-1"),
 "cell_resid_med":    ("세기", "같은 1 km 칸·같은 시간대 다른 배들의 RSSI 잔차 중앙값(환경)", "build_risk_map 칸 집계 재사용", "§2-1"),
 "ship_resid_z":      ("세기", "이 배 창 평균 잔차 − cell_resid_med, SE(σ 10/√n) 로 나눈 z — 송신기 약함(≤ −2.5)", "통계 기준, dB 문턱 없음", "§2-1"),
 "heard_next":        ("통신상태", "▶ 다음 프레임(UTC 분+1)에 이 배가 그 채널에서 들렸는가 — 슬롯·time-out 판정 가능 여부", "동결 chain_heard_next 와 같은 정의, 위협 엔진에서 재계산", "§6"),
 "vdo_match":         ("기지국", "같은 MMSI·같은 메시지 종류 VDO 가 ±10 ms 안에 있나: 1 짝 있음 / 0 그 국 VDO 는 있는데 짝 없음 / 결측 그 국 VDO 없음(실해역)", "station_has_vdo·vdo_gap_ms 대체", "§1·§4"),
 "vdo_payload_same":  ("기지국", "짝 VDO 의 내용이 VDM 과 같은가(Msg 4 좌표·UTC, Msg 20 블록, Msg 16 대상, Msg 22 채널)", "ais_msg_* 필드 비교", "§1-1"),
 "mmsi_sends_pos_reports": ("메시지", "같은 MMSI 가 구간에 Msg 1/2/3/5 도 내는가(진짜 배 오설정 vs 가짜 송신기)", "배별 집계", "§1-1"),
 "snr_std_f20":       ("세기", "프레임 단위 SNR 20프레임 이동 표준편차(고정국은 안정)", "rssi_std_f20 와 같은 식", "§1-1"),
 "msg4_utc_diff_s":   ("기지국", "Msg 4 UTC 필드 − 수신 시각(s). 진짜 국 ≤1 s", "ais_msg_4 year~second", "§1-1"),
 "msg4_on_land":      ("기지국", "Msg 4 좌표가 격자 밖(육지)인가 — 진짜 국은 육지", "geo.on_land", "§1-1"),
 "msg4_interval_s":   ("기지국", "† 같은 국 직전 Msg 4 와의 간격(s) — 기지국 보고 10 s", "", "§1-1"),
 "msg4_interval_cv":  ("기지국", "최근 10개 Msg 4 간격의 변동계수", "", "§1-1"),
 "msg4_slot_fixed":   ("기지국", "이 국 Msg 4 가 프레임마다 같은 슬롯인가(FATDMA 고정)", "ais_msg_4 radio·vsi_slot", "§1-1"),
 "msg4_timeout":      ("기지국", "Msg 4 통신상태 time-out(7→0 순환)", "radio 열", "§1-1"),
 "msg4_fields":       ("기지국", "sync_state·epfd·raim·accuracy 범주(생성 벌에선 상수, 실해역용)", "ais_msg_4", "§1-1"),
 "slot_in_own_m20":   ("점유", "이 Msg 4/20 이 그 국 자신의 Msg 20 예약 슬롯 안에서 송신됐나(가짜 국은 빈 슬롯)", "_m20_layout_key 재사용", "§1-1"),
 "m20_reserved_slots_total": ("기지국", "† 이 Msg 20 의 4블록 합산 예약 슬롯 수(예약 점거는 200슬롯급)", "ais_msg_20", "§1-1·§4"),
 "m20_overlaps_station_reservation": ("기지국", "이 Msg 20 예약이 정식 국 예약과 겹치는가(DOS 성격)", "", "§1-1"),
 "msg16_target_seen": ("기지국", "Msg 16 대상 MMSI 가 구간에 있나", "ais_msg_16 mmsi1·mmsi2", "§1-1"),
 "msg16_target_dist_km": ("기지국", "† 대상 배와 송신 국(등록 좌표 또는 Msg 4 좌표)의 거리(km)", "", "§1-1"),
 "msg22_channel_std": ("기지국", "Msg 22 채널이 2087/2088 표준인가", "ais_msg_22", "§1-1"),
 "msg22_assigned_single": ("채널", "이 배가 수신된 Msg 22 로 한 채널만 지정받았나(교대 면제)", "ais_msg_22 txrx·구역", "§5-1"),
 "assign_window":     ("주기", "Msg 16 할당 창 안인가(지정 주기 면제)", "check_assign_windows 로직", "§2"),
 "nominal_alt_match": ("주기", "직전 간격이 자기 공칭이 아닌 **다른 Table 1 주기**(180·10·6·3⅓·2, ±20%)에 맞는가 — 과속 정의", "table1_nominal", "§2"),
 "fast_step":         ("주기", "몇 단계 빠른 주기에 맞는가(0 정상, 1 한 단계, 2 두 단계…)", "", "§2"),
 "dt_lt2_rate_60":    ("주기", "위치 보고 간격 < 2 s 비율, 60건 중심창(SLOT_FLOOD 경계)", "", "§2"),
 "rssi_resid_interp": ("세기", "모든 메시지의 잔차 — 위치 보고는 자기 좌표, 그 밖은 앞뒤 위치 보고 시간 보간 좌표로 기대 세기 계산", "SPOOF_ASM_RSSI 흡수", "§5-2"),
 "pos_gap_s":         ("세기", "† 이 메시지와 가장 가까운 위치 보고(좌표 유효)의 시간차(s)", "", "§5-2"),
 "pos_absent_run":    ("세기", "† 위치 보고(유효 좌표) 없이 다른 메시지만 이어진 길이(분) — 공칭 3배 넘으면 ABSENT", "좌표 181/91 은 없음으로", "§5-2·§5-4"),
 "resid_diff_asm_ais": ("세기", "같은 MMSI 의 ASM 행 잔차 − AIS 행 잔차(1 h 창)", "asm 엔진 spoof_asm_rssi 재사용", "§5-2"),
 "group_resid_spread": ("세기", "같은 칸·같은 시간 다른 MMSI 들과 이 배의 잔차 차이(단일 송신기면 0 근처) — 유령 집단판", "feature 만, 룰 판정은 안 함", "§5-2"),
 "jump_allowed_m":    ("위치", "허용 거리 = v_max × Δt × 1.2 + ε_pos(20/100 m)", "§5-4 식", "§5-4"),
 "jump_actual_m":     ("위치", "직전 유효 좌표 보고와의 실제 이동 거리(m)", "haversine", "§5-4"),
 "jump_ratio":        ("위치", "실제 / 허용 (>1 위반)", "", "§5-4"),
 "pos_accuracy":      ("위치", "정확도 플래그(1 = DGNSS <10 m)", "Msg 1/2/3 accuracy", "§5-4"),
 "frozen_run":        ("위치", "† SOG ≥ 2 kn 인데 이동 거리 < SOG×Δt×0.3 − ε 인 보고 연속 길이", "", "§5-4"),
 "pair_lossless":     ("채널", "직전 보고와의 간격이 공칭 ±20% 인가(사이에 놓친 송신 없음)", "", "§5-1"),
 "pair_same_ch":      ("채널", "유실 없는 쌍인데 직전과 같은 채널인가(= 확정 위반)", "", "§5-1"),
 "lossless_same_ch_rate": ("채널", "그 배 유실 없는 쌍 중 같은 채널 비율(쌍 ≥ 20)", "", "§5-1"),
}
assert not set(NEW) & set(OLD), set(NEW) & set(OLD)
ALL = {**{k: (g, d) for k, (g, d) in OLD.items()}, **{k: (g, d) for k, (g, d, _, _) in NEW.items()}}

# ── 새 코드별 손 목록 계획 (feature, 왜) ────────────────────────────────
PLAN = {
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
  ("msg4_utc_diff_s", "UTC 필드 vs 수신 시각"), ("msg4_on_land", "진짜 국은 육지"), ("msg4_interval_s", "10 s 주기"), ("msg4_interval_cv", "주기 변동"), ("msg4_slot_fixed", "FATDMA 슬롯 고정"), ("msg4_timeout", "7→0 순환"), ("msg4_fields", "sync·EPFD·RAIM·accuracy(실해역용)"),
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
  ("heard_next", "▶ 다음 프레임 들림(슬롯 체인 미확인 → ENV_LOSS)"), ("slot_timeout", "통신상태"),
 ],
 "NAV_INPUT_INVALID": [
  ("status", "항해 상태"), ("speed", "SOG"), ("sog_na", "SOG 미상"), ("hdg_na", "선수 없음"), ("status_undefined", "상태 15"), ("pos_default", "좌표 기본값"),
  ("status_stuck_run", "STATUS_STUCK 지속"), ("status15_run", "STATUS_UNDEFINED 지속"), ("sog_na_run", "SOG_NA 지속"), ("pos_default_run", "POS_DEFAULT 지속"),
  ("implied_kn", "실제 움직임(좌표로)"), ("step_km", "〃"), ("dt_prev", "간격"),
 ],
 "SPOOF_POSITION_RSSI": [
  ("rssi", "관측 세기"), ("rssi_resid", "위치 보고 잔차"), ("rssi_resid_interp", "모든 메시지 잔차(보간) — 정의"), ("rssi_resid_mean_1h", "국소 평균"), ("rssi_resid_mean_24h", "배 단위 평균(룰 축)"), ("rssi_resid_z_24h", "유의성"), ("rssi_resid_n_24h", "행 수"),
  ("snr_resid", "SNR 잔차"), ("dist_site_km", "거리"), ("mt_pos", "위치 보고 행"), ("mt_static", "Msg 5 행"), ("mt_query", "그 밖 메시지"),
  ("pos_gap_s", "가장 가까운 위치 보고와의 시간차(보간 신뢰)"), ("pos_absent_run", "위치 미확인 지속 — ABSENT 확정"), ("resid_diff_asm_ais", "ASM↔AIS 잔차 차(SPOOF_ASM 흡수)"),
  ("group_resid_spread", "유령 집단판(feature 만)"), ("mmsi_ship_fmt", "선박만"), ("anchor_dist_km", "점프 행은 다른 코드"), ("slots_in_frame", "홍수 배 제외"),
 ],
 "SPOOF_POSITION_JUMP": [
  ("jump_allowed_m", "허용 거리 — 정의"), ("jump_actual_m", "실제 이동 거리"), ("jump_ratio", "실제/허용"), ("pos_accuracy", "ε_pos 선택"), ("speed", "v_max"), ("sog_na", "SOG 결측 → 대체 규칙"),
  ("dt_prev", "Δt"), ("step_km", "직전 거리"), ("implied_kn", "함축 속도"), ("frame_pos_spread_km", "같은 프레임 두 자리(CLONE)"), ("mmsi_split_run", "갈라진 프레임 연속(CLONE)"), ("anchor_dist_km", "원래 궤적에서의 거리(라벨 쪽)"),
  ("frozen_run", "위치 고정(FROZEN)"), ("track_bend_deg", "꺾임"), ("mt_pos", "위치 보고만"),
 ],
 "SPOOF_STATIC_DATA": [(f, w) for f, w in MF.XGB_PER_CODE["SPOOF_STATIC_DATA"]],
 "ON_LAND": [(f, w) for f, w in MF.XGB_PER_CODE["ON_LAND"]] + [("dist_site_km", "SHAP 채택(어제)"), ("step_km", "〃"), ("track_bend_deg", "〃")],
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
for c, fs in PLAN.items():
    bad = [f for f, _ in fs if f not in ALL]
    assert not bad, (c, bad)
    assert len({f for f, _ in fs}) == len(fs), c
REMOVED_GLOBAL = {"residency_min": "GHOST 제거·배 상수", "birth_crowd": "GHOST 제거·배 상수", "new_mmsi_in_frame": "GHOST 제거(모니터링 지표로)",
                  "station_has_vdo": "vdo_match 로 대체", "vdo_gap_ms": "vdo_match 로 대체", "single_ch_run": "6 프레임 방식 폐기 → pair_* 로",
                  "mt_response": "INTERROGATION 응답 행 라벨 제거", "timeout_hi_all": "배 상수"}
KNN_PLAN = [f for f in knn_old if f not in REMOVED_GLOBAL] + ["vdo_match", "sig_margin_db", "ship_resid_z", "jump_ratio", "pair_same_ch", "lossless_same_ch_rate",
                                                              "nominal_alt_match", "sog_na", "status_undefined", "pos_default", "heard_next", "rssi_resid_interp", "dt_lt2_rate_60"]

# ── 스타일 ────────────────────────────────────────────────────────────
H = Font(bold=True, color="FFFFFF"); HF = PatternFill("solid", fgColor="305496")
WRAP = Alignment(wrap_text=True, vertical="top"); CEN = Alignment(horizontal="center", vertical="center")
thin = Side(style="thin", color="BFBFBF"); BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
F = {"유지": PatternFill("solid", fgColor="C6E0B4"), "추가": PatternFill("solid", fgColor="FFE699"), "신설": PatternFill("solid", fgColor="F4B084"),
     "제거": PatternFill("solid", fgColor="D9D9D9"), "K": PatternFill("solid", fgColor="BDD7EE")}

def header(ws, cols, widths=None, row=1):
    for j, c in enumerate(cols, 1):
        x = ws.cell(row=row, column=j, value=c); x.font = H; x.fill = HF; x.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center"); x.border = BOX
    if widths:
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w

def put(ws, row, vals, fills=None):
    for j, v in enumerate(vals, 1):
        x = ws.cell(row=row, column=j, value=v); x.alignment = WRAP; x.border = BOX
        if fills and fills.get(j): x.fill = fills[j]

wb = Workbook()
# ═══ 개요 ═══
ws = wb.active; ws.title = "개요"
ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 120
rows = [
 ("문서", "코드 재정의(29 → 15, 2026-10-09 리뷰) 뒤 코드별 입력(feature) 변경 계획. 결정 근거는 docs/datagen/2026-10-09-feature-review-decisions.md §1~§7, 구현 지시는 2026-10-09-code-redesign-spec-A1.md"),
 ("옛 입력", "어젯밤 실제 학습에 들어간 목록(ml_features_percode.json selection.kept = 손 목록 + SHAP 채택). 새 코드가 흡수한 옛 코드들의 합집합과 대조"),
 ("새 입력", "손 목록 **계획**. 개발자 A1 이 XGB_PER_CODE 로 옮기고, A2 가 그 위에서 SHAP 더하기(배 상수 제외·벌 교차)로 최종 확정. 즉 이 표는 출발점이지 최종 목록이 아님"),
 ("상태 뜻", "유지 = 옛 코드가 쓰던 feature 그대로 · 추가 = 있던 feature 를 이 코드에 새로 · 신설 = 새 feature(사전 시트) · 제거 = 옛 코드는 썼으나 새 코드에서 뺌(이유 열)"),
 ("공통 신설", "기본값 플래그 4(sog_na·hdg_na·status_undefined·pos_default) · 신호 여유 sig_margin_db · heard_next(다음 프레임 들림) · vdo_match(3값) · 보간 잔차 rssi_resid_interp · 허용 거리식 jump_* · 유실 없는 쌍 pair_*"),
 ("전역 제거", " · ".join(f"{k}({v})" for k, v in REMOVED_GLOBAL.items())),
 ("kNN", f"옛 60 → 계획 {len(KNN_PLAN)} (제거 {len([f for f in knn_old if f in REMOVED_GLOBAL])} · 신설 추가 13). 공통 공간·코사인 유지, 코드별 관문은 A2 가 OOF 로"),
 ("시트", "[코드 매핑] 옛→새, 옛 입력 수·새 입력 수 / [코드별 입력 변경] (새 코드, feature) 한 줄씩 상태·왜 / [신설 feature 사전] / [입력 매트릭스] feature × 새 코드 / [제거 목록]"),
 ("색", "초록 유지 · 노랑 추가 · 주황 신설 · 회색 제거 · 파랑 kNN"),
]
header(ws, ["항목", "내용"])
for i, (k, v) in enumerate(rows, 2):
    put(ws, i, [k, v]); ws.cell(row=i, column=1).font = Font(bold=True)

# ═══ 코드 매핑 ═══
ws = wb.create_sheet("코드 매핑")
cols = ["새 코드", "위협", "옛 코드(흡수)", "속성 열", "옛 입력 수(합집합)", "새 입력 수(계획)", "유지", "추가", "신설", "제거", "제거된 feature"]
header(ws, cols, [26, 22, 60, 50, 9, 9, 7, 7, 7, 7, 50])
STATS = {}
for i, (c, olds) in enumerate(MAP.items(), 2):
    old_union = set().union(*[set(sel[o]["kept"]) for o in olds]) if olds else set()
    new = [f for f, _ in PLAN[c]]
    keep = [f for f in new if f in old_union]; add = [f for f in new if f in OLD and f not in old_union]; brand = [f for f in new if f in NEW]
    rem = sorted(old_union - set(new))
    STATS[c] = (old_union, keep, add, brand, rem)
    put(ws, i, [c, THREAT[c], ", ".join(olds) or "(신설)", ATTR.get(c, "—"), len(old_union), len(new), len(keep), len(add), len(brand), len(rem), ", ".join(rem)])
ws.freeze_panes = "B2"

# ═══ 코드별 입력 변경 ═══
ws = wb.create_sheet("코드별 입력 변경")
cols = ["새 코드", "feature", "상태", "묶음", "뜻", "왜(이 코드에)", "옛 코드에서 쓰던 곳", "kNN 계획", "전방(▶)", "제거 이유"]
header(ws, cols, [24, 28, 7, 9, 60, 40, 40, 7, 7, 30])
r = 2
for c, olds in MAP.items():
    old_union, keep, add, brand, rem = STATS[c]
    for f, why in PLAN[c]:
        st = "신설" if f in NEW else ("유지" if f in old_union else "추가")
        used = ", ".join(o for o in olds if f in sel[o]["kept"])
        grp, desc = ALL[f]
        put(ws, r, [c, f, st, grp, desc, why, used, "K" if f in KNN_PLAN else "", "▶" if (f in MF.FORWARD or f in ("heard_next",)) else "", ""],
            {3: F[st], 8: F["K"] if f in KNN_PLAN else None}); r += 1
    for f in rem:
        grp, desc = ALL[f]
        put(ws, r, [c, f, "제거", grp, desc, "", ", ".join(o for o in olds if f in sel[o]["kept"]), "", "", REMOVED_GLOBAL.get(f, "코드 정의에 안 쓰임(SHAP 더하기로 되살아날 수 있음)")],
            {3: F["제거"]}); r += 1
ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{r-1}"

# ═══ 신설 feature 사전 ═══
ws = wb.create_sheet("신설 feature 사전")
cols = ["feature", "묶음", "뜻", "계산법·원천", "결정 문서", "쓰는 새 코드", "kNN 계획"]
header(ws, cols, [28, 9, 70, 40, 10, 40, 7])
for i, (f, (g, d, how, sec)) in enumerate(NEW.items(), 2):
    users = [c for c, fs in PLAN.items() if any(x == f for x, _ in fs)]
    put(ws, i, [f, g, d, how, sec, ", ".join(users), "K" if f in KNN_PLAN else ""], {7: F["K"] if f in KNN_PLAN else None})
ws.freeze_panes = "B2"

# ═══ 입력 매트릭스 ═══
ws = wb.create_sheet("입력 매트릭스")
codes = list(MAP)
cols = ["feature", "묶음", "뜻", "신설", "kNN", "코드 수"] + codes
header(ws, cols, [26, 9, 50, 6, 5, 6] + [11] * len(codes))
for j in range(7, 7 + len(codes)):
    ws.cell(row=1, column=j).alignment = Alignment(text_rotation=90, vertical="bottom", horizontal="center", wrap_text=True)
ws.row_dimensions[1].height = 150
ws.cell(row=2, column=1, value="● 유지  ＋ 추가  ★ 신설  × 제거(옛 코드는 썼음)  K = kNN 계획").font = Font(italic=True, color="595959")
r = 3
feat_order = list(OLD) + list(NEW)
for f in feat_order:
    marks = {}
    for c in codes:
        old_union, keep, add, brand, rem = STATS[c]
        if f in brand: marks[c] = ("★", F["신설"])
        elif f in keep: marks[c] = ("●", F["유지"])
        elif f in add: marks[c] = ("＋", F["추가"])
        elif f in rem: marks[c] = ("×", F["제거"])
    if not marks and f not in KNN_PLAN:
        continue
    grp, desc = ALL[f]
    vals = [f, grp, desc, "★" if f in NEW else "", "K" if f in KNN_PLAN else "", sum(1 for v in marks.values() if v[0] != "×")]
    fills = {5: F["K"] if f in KNN_PLAN else None}
    for j, c in enumerate(codes, 7):
        m = marks.get(c); vals.append(m[0] if m else "")
        if m: fills[j] = m[1]
    put(ws, r, vals, fills)
    for j in range(4, 7 + len(codes)): ws.cell(row=r, column=j).alignment = CEN
    r += 1
ws.freeze_panes = "D3"; ws.auto_filter.ref = f"A2:{get_column_letter(len(cols))}{r-1}"

# ═══ 제거 목록 ═══
ws = wb.create_sheet("제거 목록")
header(ws, ["feature", "묶음", "뜻", "옛 코드(쓰던 곳)", "새 코드에서", "이유"], [28, 9, 60, 50, 24, 40])
r = 2
seen = {}
for c in codes:
    for f in STATS[c][4]:
        seen.setdefault(f, []).append(c)
for f, cs in seen.items():
    grp, desc = ALL[f]
    olds = [o for o in sel if f in sel[o]["kept"]]
    put(ws, r, [f, grp, desc, ", ".join(olds), ", ".join(cs), REMOVED_GLOBAL.get(f, "코드 정의에 안 쓰임(SHAP 더하기로 되살아날 수 있음)")]); r += 1

wb.save(XLSX)
print("saved", XLSX, wb.sheetnames)
tot = {k: sum(len(STATS[c][i]) for c in codes) for i, k in ((1, "유지"), (2, "추가"), (3, "신설"), (4, "제거"))}
print("pairs", sum(len(PLAN[c]) for c in codes), tot, "new features", len(NEW), "knn", len(KNN_PLAN))
