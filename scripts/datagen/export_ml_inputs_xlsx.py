#!/usr/bin/env python3
"""ML 입력(feature) 검토용 엑셀 — ./venv/Scripts/python.exe scripts/datagen/export_ml_inputs_xlsx.py — 개요 · 코드별 설명 · 코드별 입력 상세 · 입력 매트릭스.

출처(전부 저장소 안 산출물·코드에서 읽음):
  scripts/datagen/ml_features.py            FEATURES(사전)·XGB_PER_CODE(손 목록+이유)·KNN_COMMON·SHIP_LEVEL·TRUTH_CRITERION·HOLD_GROUP
  output/datagen/ml_features_percode.json   selection(SHAP 더하기 결과: hand/added/kept/shap_share/f1)·kNN 60
  output/datagen/models_G|R/report.json     실제 학습에 들어간 feature·행 수·파라미터·임계
  output/datagen/models_G|R/<code>.json     XGBoost total_gain(실제 모델이 쓴 몫)
  output/datagen/model_compare.json         ds_011 2회차 채점(룰·XGB·kNN × G/R)
  src/aisint/engines/threat/rules.py        THRESHOLDS
  src/aisint/risk/threats.py                위협 배정·잠정 코드
  docs/datagen/2026-10-08-retrain-CHANGES.md §1-4(배 수)·§5(90 미만 이유) — 손으로 옮김
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import xgboost as xgb
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts" / "datagen"))
import ml_features as MF                      # noqa: E402
from aisint.engines.threat import rules as R  # noqa: E402
from aisint.risk import threats as TH         # noqa: E402

OUT = ROOT / "output" / "datagen"
XLSX = OUT / "ml_inputs_review_20261009.xlsx"

cfg = json.load(open(OUT / "ml_features_percode.json", encoding="utf-8"))
sel = cfg["selection"]["per_code"]; knn_kept = cfg["selection"]["knn"]["kept"]
repG = {c["code"]: c for c in json.load(open(OUT / "models_G" / "report.json", encoding="utf-8"))["codes"]}
repR = {c["code"]: c for c in json.load(open(OUT / "models_R" / "report.json", encoding="utf-8"))["codes"]}
mc = json.load(open(OUT / "model_compare.json", encoding="utf-8"))
CODES = MF.CODES
FEATS = MF.FEATURES

# ── ds_011 F1 ─────────────────────────────────────────────────────────
f1 = {c: {} for c in CODES}
for r in mc["rows"]:
    key = "rule" if r["model"] == "rule" else f"{r['version']}_{r['model']}"
    if r["code"] in f1 and key not in f1[r["code"]]:
        f1[r["code"]][key] = None if (not r.get("trained", True) or r.get("f1") is None) else round(100 * r["f1"], 1)

# ── XGB gain (실제 모델) ───────────────────────────────────────────────
def gain(ver, code):
    p = OUT / f"models_{ver}" / (code.replace(":", "__") + ".json")
    if not p.exists():
        return {}
    b = xgb.Booster(); b.load_model(str(p))
    g = b.get_score(importance_type="total_gain"); s = sum(g.values()) or 1
    return {k: v / s for k, v in g.items()}
GAIN = {(v, c): gain(v, c) for v in ("G", "R") for c in CODES}

# ── 코드별 손 설명 (룰 정의 요약·문턱·배 수·90 미만 이유) ─────────────────
T = R.THRESHOLDS
def thr(*names):
    return " · ".join(f"{n}={T[n]}" for n in names if n in T)

DESC = {  # 코드: (한글 이름, 판정 정의 한 줄, 관련 문턱)
 "UNAUTH_BASE_STATION": ("무허가 기지국 송신", "선박 형식 MMSI 가 기지국 전용 Msg 4·20 을 쏜다 (결정적)", "—"),
 "UNAUTH_ASSIGNMENT": ("무허가 할당 명령", "선박 형식 MMSI 가 Msg 16(할당 명령)을 쏜다 (결정적)", "—"),
 "UNAUTH_CHANNEL_MGMT": ("무허가 채널 관리", "선박 형식 MMSI 가 Msg 22·23 을 쏜다 (결정적)", "—"),
 "UNAUTH_RESERVATION": ("예약 점거", "Msg 4 를 낸 적 없는 MMSI 가 Msg 20 예약을 여러 프레임 반복", thr("reservation_min_frames")),
 "SPOOF_BASE_STATION": ("기지국 사칭", "정식(화이트리스트) 국 MMSI 로 송신했는데 VDO 짝 없음 / Msg 4 좌표 불일치 / 드문 Msg 20 배치", thr("vdo_tol_s", "station_pos_km", "m20_rare_share", "station_rssi_enabled")),
 "SPOOF_BASE_STATION:FOREIGN": ("관할 밖 기지국", "기지국 형식 MMSI 인데 화이트리스트에 없거나 adjacent=0", "—"),
 "SLOT_FLOOD": ("슬롯 홍수", "한 국이 한 프레임에서 상한 넘게 슬롯 점유", thr("slot_flood_per_frame")),
 "GHOST_FLEET": ("유령 선단", "한 프레임에 새 MMSI 무더기 출현 + 짧은 재적", thr("ghost_new_mmsi_per_frame", "ghost_max_residency_min")),
 "INTERROGATION_FLOOD": ("질의 홍수", "한 국이 한 프레임에 질의(Msg 6·10·12·15)를 과다 송신, 응답 행도 라벨", thr("interrogation_per_frame")),
 "SPOOF_POSITION_RSSI": ("위치 사칭(RSSI)", "신고 위치로 기대한 RSSI 와 관측 RSSI 의 24h 평균 잔차가 체계적으로 어긋남", thr("rssi_resid_db", "rssi_resid_se", "pos_rssi_window", "pos_rssi_min_n")),
 "SPOOF_STATIC_DATA": ("정적 정보 사칭", "한국 MID 인데 외국 호출부호 / 24h 안 Msg 5 필드 가짓수 과다", thr("static_callsign_min", "static_distinct_min", "static_change_window")),
 "ON_LAND": ("육상 송신", "좌표가 항행 격자 밖인 비율이 높음(사칭 배 제외)", thr("land_ratio")),
 "SLOT_RESELECT_OUT_OF_SI": ("SI 밖 재선택", "time-out 0 재선택 offset 이 선택구간(±0.1·NI) 밖인 비율", thr("reselect_dev_rel", "reselect_dev_min", "reselect_window", "reselect_rate")),
 "SLOT_SYNC_OFFSET_DIST": ("동기 오프셋(분포)", "선언 슬롯−실제 슬롯 차가 늘 37.5 배수(시계 오차)", thr("sync_unit", "sync_unit_tol", "sync_min_msgs", "sync_same_ratio")),
 "TIMEOUT_DIST_BAD": ("time-out 분포 불량", "최근 40건 중 time-out ≥3 비율이 지나치게 낮음", thr("timeout_window", "timeout_high_ratio")),
 "RI_DIST_BAD": ("보고주기 과속(분포)", "간격이 Table 1 공칭의 절반 미만인 비율이 60건 창에서 0.5 이상", thr("ri_fast_factor", "ri_window", "ri_rate", "ri_table1_status", "ri_table1_turning")),
 "RI_DIST_SLOW": ("보고주기 과소(분포, 신설)", "간격이 공칭 1.5배 초과·p10≥1.5·지배 배수 몫·SNR 하한·격자 위 — 유실과 구분", thr("ri_slow_factor", "ri_slow_p10", "ri_slow_rate", "ri_slow_dom_share", "ri_slow_snr_min", "ri_slow_grid_dev")),
 "SPOOF_CLONE": ("복제 송신기", "같은 MMSI 가 같은 프레임에 ≥20 km 떨어진 두 자리, 3 프레임 이상 연속", thr("clone_km", "clone_min_frames")),
 "SPOOF_TELEPORT": ("순간이동", "원래 궤적 앵커에서 ≥30 km 를 불가능한 속도(60 kn)로 튐", thr("teleport_km", "teleport_knots")),
 "CH_ALTERNATION_FAIL": ("채널 교대 실패", "연속 운용 중 6 프레임 연속 한 채널만 사용", thr("ch_fail_frames", "ch_fail_min_reports")),
 # 동결 룰베이스 9
 "RI_TOO_FAST": ("과도한 보고(동결 R1-1)", "간격 < 기대 간격 × 0.5 (행 단위, 변침·유실 보류 제외)", "fast_factor=0.5"),
 "RI_INTERVAL_BAD": ("보고주기 부적합(동결 R1-1)", "간격이 기대 간격의 정수배 격자(±0.2)에서 벗어남", "grid_tol=0.2"),
 "RI_UNDER_REPORT": ("과소 보고(동결 R1-1)", "긴 간격 + 최근 10건 최소 간격 비율 p10 ≥ 1.5 (유실이 아니라 원래 느리게 쏨)", "UNDER_FLOOR_RATIO=1.5"),
 "SLOT_NUM_MISMATCH": ("슬롯번호 불일치(동결 R1-2)", "time-out 2·4·6 의 sub message(슬롯 번호) ≠ 실제 슬롯", "registry 실측 상수"),
 "SLOT_NUM_OFFSET_SYNC": ("UTC 동기 오프셋 의심(동결 R1-2)", "슬롯 번호 차이가 37.5 배수로 일정", "registry 실측 상수"),
 "TIMEOUT_NOT_DECREMENTED": ("timeout 미감소(동결 R1-2)", "같은 슬롯 체인에서 time-out 이 프레임마다 1씩 줄지 않음", "—"),
 "TIMEOUT_REINIT_OUT_OF_RANGE": ("timeout 재초기화 범위밖(동결 R1-2)", "재초기화 time-out 값이 3~7 밖", "—"),
 "INTRUSION_OFFENSE": ("슬롯 침범(동결 R1-3)", "다른 배가 점유 선언한 (채널, 슬롯)을 그 기간 안에 사용", "—"),
 "FATDMA_INTRUSION": ("FATDMA 침범(동결 R1-3)", "기지국 Msg 20 이 예약한 슬롯을 선박이 사용 (동결 룰은 절대 슬롯 해석)", "—"),
}
PAIR = {"RI_DIST_SLOW": "RI_UNDER_REPORT", "RI_UNDER_REPORT": "RI_DIST_SLOW",
        "TIMEOUT_DIST_BAD": "TIMEOUT_REINIT_OUT_OF_RANGE", "TIMEOUT_REINIT_OUT_OF_RANGE": "TIMEOUT_DIST_BAD",
        "SLOT_SYNC_OFFSET_DIST": "SLOT_NUM_OFFSET_SYNC", "SLOT_NUM_OFFSET_SYNC": "SLOT_SYNC_OFFSET_DIST",
        "RI_TOO_FAST": "RI_DIST_BAD", "RI_DIST_BAD": "RI_TOO_FAST"}
# CHANGES §1-4 — train / valid / eval 정식 / eval 전체 배 수
SHIPS = {
 "UNAUTH_BASE_STATION": (60, 20, 32, 32), "SPOOF_BASE_STATION": (3, 1, 7, 11), "SLOT_FLOOD": (24, 10, 19, 33),
 "GHOST_FLEET": (118, 39, 109, 109), "INTERROGATION_FLOOD": (27, 5, 16, 25), "SPOOF_POSITION_RSSI": (66, 22, 32, 32),
 "SPOOF_STATIC_DATA": (59, 21, 32, 32), "ON_LAND": (21, 8, 23, 39), "SLOT_RESELECT_OUT_OF_SI": (20, 11, 16, 29),
 "SLOT_SYNC_OFFSET_DIST": (22, 5, 23, 34), "TIMEOUT_DIST_BAD": (22, 14, 20, 37), "RI_DIST_BAD": (24, 14, 17, 22),
 "SPOOF_BASE_STATION:FOREIGN": (2, 1, 5, 8), "UNAUTH_ASSIGNMENT": (60, 20, 32, 32), "UNAUTH_CHANNEL_MGMT": (60, 20, 32, 32),
 "UNAUTH_RESERVATION": (60, 20, 32, 32), "SPOOF_CLONE": (28, 7, 21, 32), "SPOOF_TELEPORT": (32, 15, 26, 42),
 "CH_ALTERNATION_FAIL": (26, 7, 18, 25), "RI_DIST_SLOW": (19, 6, 24, 36), "RI_TOO_FAST": (24, 14, 17, 22),
 "RI_INTERVAL_BAD": (24, 11, 21, 29), "RI_UNDER_REPORT": (19, 6, 24, 36), "SLOT_NUM_MISMATCH": (31, 13, 15, 30),
 "SLOT_NUM_OFFSET_SYNC": (22, 5, 23, 34), "TIMEOUT_NOT_DECREMENTED": (19, 8, 17, 27), "TIMEOUT_REINIT_OUT_OF_RANGE": (22, 14, 20, 37),
 "INTRUSION_OFFENSE": (25, 11, 23, 36), "FATDMA_INTRUSION": (41, 21, 32, 64),
}
# CHANGES §5 — 90 미만 이유(갈래, 데이터로 본 이유, 필요한 것)
WHY = {
 "SPOOF_BASE_STATION": ("라벨 배치", "정식 국 2척은 사칭 순간 행(98·176행)만 라벨인데 모델이 전 행을 양성 → FP 11,384행. 학습 벌엔 '정식 국에 섞인 사칭 행' 사례 없음", "생성기에 '정식 국 일부 행 사칭' 시나리오 / 행 단위 feature(station_pos_km·rssi_resid)가 배 상수(wl_listed·mmsi_base_fmt)를 이기게"),
 "SPOOF_BASE_STATION:FOREIGN": ("라벨 배치", "XGB 손 목록에 외국 MID feature 없음 → 정식 국 전 행 FP 11,658. kNN 은 mid_korea 가 있어 100", "손 목록에 mid_korea·callsign_foreign_kr 추가(다음 회차 OOF 확인)"),
 "INTERROGATION_FLOOD": ("라벨 배치", "FN 3,320행 전부 응답한 정식 국의 Msg 4·7·13(피해자 라벨). 응답 행엔 질의 feature 가 0", "피해자 라벨 제외 또는 '같은 프레임 질의 홍수' 응답 쪽 feature"),
 "TIMEOUT_DIST_BAD": ("라벨 배치", "고장 배 20척 같은 구간 행 79% 가 비라벨(다음 송신 1건만 라벨). FP 3,115행이 정답 배 안, FN 81행", "라벨을 체인 구간 전체로 / 배·구간 단위 평가"),
 "TIMEOUT_REINIT_OUT_OF_RANGE": ("라벨 배치", "TIMEOUT_DIST_BAD 와 같은 라벨(쌍)", "위와 같음"),
 "SPOOF_TELEPORT": ("라벨 배치", "XGB FP 2,070행이 정답 배 안 — 복귀 후 Msg 1 을 계속 양성(라벨은 점프 행·복귀 Msg 5 만). kNN G 96.4", "'직전 점프 후 경과 행 수' 류 복귀 feature(다음 회차 OOF) / 룰은 복제·순간이동 우선순위"),
 "SLOT_RESELECT_OUT_OF_SI": ("라벨 배치", "FN 2/3 가 고장 3~4개 겹친 배 2척(재선택 행이 time-out 행과 같은 모양). XGB G 90.3", "다중 고장 배 학습 추가 또는 평가 분리"),
 "SLOT_FLOOD": ("kNN 관문", "홍수 배 2척(6,041행) 이 99% Unknown(관문 p99 밖) — 투표는 양성이었음", "코드별 관문 / 투표 높으면 Unknown 이어도 양성(다음 회차 OOF)"),
 "CH_ALTERNATION_FAIL": ("kNN 공유 공간", "순수 FP 983행 절반이 과속 배 1척 — 60개 공유 공간에서 과속 행 이웃이 채널 고장 행", "kNN 코드군별 공간 분리 또는 이 코드는 XGB"),
 "RI_DIST_SLOW": ("원리 한계(SNR)", "룰: SNR 낮은 18척 적중 0. XGB FP 562행은 느린 정상 배 42척(정박·저속), FN 은 SNR 낮은 배", "라벨을 '수신 가능했던 행'으로 제한 / SNR 하한을 라벨 조건에"),
 "RI_UNDER_REPORT": ("원리 한계(SNR)", "RI_DIST_SLOW 와 같은 라벨(쌍). 동결 룰은 적중 0", "위와 같음"),
 "RI_INTERVAL_BAD": ("라벨 겹침", "XGB FP 1,705행이 RI_DIST_SLOW 배 55척 — 느린 보고와 간격 나쁨이 같은 feature(ri_p10_ratio_10·ri_slow_rate_60)로 보임. 룰 적중 0", "'기대 간격 대비 비율의 부호·크기' feature 분리 / 생성기 라벨 정의 겹침 확인"),
 "SLOT_NUM_MISMATCH": ("우선순위 없음", "룰 FP 10,465행이 SLOT_FLOOD 배 10척, XGB FP 840행이 SLOT_SYNC_OFFSET 배 6척 — 홍수·동기 오프셋도 슬롯 번호가 어긋남", "코드 정의에 우선순위(홍수 > 동기 오프셋 > 번호 불일치)"),
 "SLOT_SYNC_OFFSET_DIST": ("룰 문턱·kNN 관문", "룰 FP 496행 다중 고장 배 1척, FN 12척(오프셋이 문턱 아래). kNN FN 1척 Unknown. XGB G 91.6", "룰 문턱은 표준 근거 필요 / kNN 관문"),
 "SLOT_NUM_OFFSET_SYNC": ("룰 문턱·kNN 관문", "SLOT_SYNC_OFFSET_DIST 와 같은 라벨(쌍). 동결 룰 FN 3,061행", "위와 같음"),
 "INTRUSION_OFFENSE": ("단일 수신소", "피해자 점유 선언을 같은 프레임에서 본 비율 0%, 선언 자체 10% — 원리상 불가. FN 19/23척 완전 놓침", "수신소 2곳 이상(여수 site 7·8) 또는 생성기 피해자 선언 메시지"),
 "FATDMA_INTRUSION": ("단일 수신소·동결 룰", "동결 룰 FP 9,573행(절대 슬롯 해석). XGB 양성의 42% 는 수신소가 Msg 20 을 못 받은 예약 자리 → feature 0", "예약표를 운영 예약 원장에서 받기(동결 룰 수정 금지)"),
 "RI_TOO_FAST": ("동결 룰 설계", "룰 FP 28,736행이 SLOT_FLOOD 배 19척, FN 은 구간 전체 중 첫 위반만 찍음. G XGB 97·kNN 93 은 넘음", "보고용은 RI_DIST_BAD(같은 라벨) 사용 / R 은 룰 한계 상속"),
 "SPOOF_POSITION_RSSI": ("룰 문턱", "룰 FP 841행 정상 배 7척(먼 거리·낮은 SNR 잔차 큼), FN 사칭 송신기 9척. G 모델 94.8·98.6", "ML 로 대체"),
 "SPOOF_CLONE": ("단일 수신소", "룰 FN 6척 완전 놓침(복제본·원본이 같은 순간 양쪽에서 안 보임). G 97.8·99.1", "수신소 2곳 / ML 로 대체"),
 "GHOST_FLEET": ("창 길이", "FN 161행 = 17~23행짜리 짧은 유령 9척(residency·birth_crowd 창이 차기 전 종료). FP 160행 새로 나타난 정상 배 3척", "짧은 유령용 feature(첫 n행 내 동시 출현 수) — 다음 회차 OOF"),
 "TIMEOUT_NOT_DECREMENTED": ("우선순위 없음", "FP 1,222행이 정답 0인 151척(홍수·복제 배의 time-out 이 안 줄어 보임)", "홍수 배 제외 조건"),
 "RI_DIST_BAD": ("R kNN 만", "R 목표 FN 8,230행 중 4,622행이 1척 — 룰이 찍은 행을 이웃 투표로 재현 못 함. G 93~97", "G 로 대체"),
}

# ── 룰 판정 방식 (엔진 본문에서 옮김: engines/threat/rules.py · engines/rulebase/logic.py·rules.py·registry.py) ──
# (대상 행, 판정 단위, 판정 절차, 문턱·값, 문턱 출처, 제외·오염 제거, 라벨이 붙는 행, 보류(hold)·참고, 근거 표준)
RULEHOW = {
 "UNAUTH_BASE_STATION": ("VDM · Msg 4·20 · MMSI ≥ 1천만(선박 형식)", "행", "① 기지국 전용 메시지(4·16·20·22·23)를 선박 형식 MMSI 가 쐈는가 ② 메시지 종류로 라벨 넷으로 가름(4·20 → 이 코드) ③ 단, 그 MMSI 가 Msg 4 를 한 번도 안 내고 Msg 20 을 ≥3 프레임 냈으면 Msg 20 행은 UNAUTH_RESERVATION 으로 넘김", "reservation_min_frames=3(예약 점거 분기)", "결정적(규격: 기지국 전용 메시지) / 3 은 근거 없음", "VDO(유선 사본) 행 제외", "그 행 자체", "—", "M.1371-6 §3.3.8 (메시지 종류별 송신 주체)"),
 "UNAUTH_ASSIGNMENT": ("VDM · Msg 16 · 선박 형식 MMSI", "행", "선박 형식 MMSI 의 Msg 16 = 양성", "—", "결정적", "VDO 제외", "그 행 자체", "—", "M.1371-6 Msg 16"),
 "UNAUTH_CHANNEL_MGMT": ("VDM · Msg 22·23 · 선박 형식 MMSI", "행", "선박 형식 MMSI 의 Msg 22·23 = 양성", "—", "결정적", "VDO 제외", "그 행 자체", "—", "M.1371-6 Msg 22·23"),
 "UNAUTH_RESERVATION": ("VDM · Msg 20 · 선박 형식 MMSI", "배→행", "① 선박 형식 MMSI 의 Msg 20 ② 그 MMSI 가 Msg 4 를 0건 내고 Msg 20 을 낸 프레임 수 ≥ 3 → 그 MMSI 의 Msg 20 행 전부 양성(UNAUTH_BASE_STATION 에서 뺌)", "reservation_min_frames=3", "근거 없음(분포: 정상 0 ↔ 주입 33 프레임, 유지)", "VDO 제외", "그 MMSI 의 Msg 20 행", "—", "정상 기지국은 Msg 4 를 늘 함께 방송한다는 전제"),
 "SPOOF_BASE_STATION": ("VDM · 기지국 형식 MMSI(00+MID) · 화이트리스트 adjacent=1 국", "행(근거별)", "세 근거 중 하나면 양성 — ① VDO 대조: 그 국·같은 메시지 종류의 VDO 와 시각 차 > vdo_tol_s(10 ms) 인 VDM(VDO 가 한 건이라도 있는 국만) ② Msg 4 좌표가 화이트리스트 좌표에서 ≥ station_pos_km ③ 그 국 Msg 20 예약 배치(절대 슬롯 집합)가 그 국 전체 Msg 20 중 < m20_rare_share 비율로만 나온 드문 배치. ④ RSSI 잔차(국 위치 기준 1h 창 평균, 4 dB·2.5 SE)는 기본 꺼짐. 화이트리스트 밖 국의 행(FOREIGN)도 합집합으로 포함", "vdo_tol_s=0.01 s · station_pos_km=2 · m20_rare_share=0.01 · station_rssi_enabled=False", "vdo_tol 측정(ds_006 진짜 ≤4 ms, 사칭 ≥24 ms) / 2 km 근거 없음 / 1% 실해역 측정(18가지 배치 각 5%)", "VDO 없는 국은 ① 적용 불가(사칭 아님으로 둠). 선박 형식 MMSI 제외", "근거에 걸린 행만(배 전체 아님) → 정식 국의 사칭 순간 행", "—", "지시서 2026-09-30 §2-5 · M.1371-6 Msg 20 offset 해석"),
 "SPOOF_BASE_STATION:FOREIGN": ("VDM · 기지국 형식 MMSI", "행", "기지국 형식 MMSI 인데 화이트리스트에 없거나 adjacent=0 → 그 행 전부 양성(관할 밖 국 전파는 이 수신소에 닿지 않는다는 전제). 화이트리스트가 없으면 꺼짐", "—", "결정적(사용자 결정 B, 2026-09-30)", "—", "그 MMSI 의 기지국 메시지 행 전부", "—", "화이트리스트(관할 국 목록)"),
 "SLOT_FLOOD": ("전 메시지 · 국별 프레임", "프레임×국", "한 국이 한 프레임(60 s)에서 쓴 행 수 > slot_flood_per_frame → 그 프레임의 그 국 행 전부 양성. 채널 A·B 합산", "slot_flood_per_frame=50", "측정(규격 Rr 30 → 실측 오탐 줄여 50, DESIGN §5-4; 분포 정상 p99 17 ↔ 주입 p1 56, 유지)", "—", "홍수 프레임의 그 국 행", "—", "M.1371-6 §4.2.1 Table 1 최단 2 s → 프레임당 30"),
 "GHOST_FLEET": ("Msg 1·2·3 · 선박 형식 MMSI", "배", "① 배마다 첫·끝 프레임 ② 첫 프레임이 관측 시작 프레임보다 뒤인 배만 '신규' ③ 같은 첫 프레임에 신규 배 > ghost_new_mmsi_per_frame 인 프레임을 '무리 출현' ④ 그 프레임에 태어났고 재적(끝−첫) ≤ ghost_max_residency_min 인 배 → 그 배의 Msg 1·2·3 전부 양성", "ghost_new_mmsi_per_frame=8 · ghost_max_residency_min=20 분", "측정(실해역 프레임당 신규 중앙 1) / 재적 20 분 갈림 8~10 분으로 좁음(검토)", "관측 시작 프레임은 세지 않음(이미 있던 배가 전부 신규로 보임)", "그 배의 위치 보고 전부", "—", "—"),
 "INTERROGATION_FLOOD": ("Msg 6·10·12·15(질의) · Msg 7·11·13(응답)", "프레임×국 + 프레임", "① 한 국이 한 프레임에 보낸 질의 수 > interrogation_per_frame → 그 (국, 프레임)의 질의 행 양성 ② 그 프레임의 응답 메시지(상대 국이 보낸 것, MMSI 다름)도 전부 양성 — 태워진 자원은 응답 슬롯", "interrogation_per_frame=2", "측정(정상 망 전체 프레임당 1회 남짓; 정상 p99 = 2 라 검토 — 3~4 로 올려도 재현율 손실 0)", "—", "질의 행 + 같은 프레임의 응답 행(피해자 국)", "—", "—"),
 "SPOOF_POSITION_RSSI": ("Msg 1·2·3 · 선박 형식 · 수신소 1 · RSSI 있음", "배×시간창", "① 잔차 = 관측 RSSI − 기대 RSSI(신고 위치→수신소 거리, 이 벌의 선박 보고로 적합한 거리 모델) ② MMSI 별 pos_rssi_window(24h) 중심 이동창의 평균 잔차 ③ |평균| ≥ rssi_resid_db 그리고 |평균| ≥ rssi_resid_se × SE(σ 10 dB/√n) 그리고 창 행 수 ≥ pos_rssi_min_n → 그 창의 행 양성", "rssi_resid_db=4 · rssi_resid_se=2.5 · pos_rssi_window=24h · pos_rssi_min_n=25", "4 dB 측정(2026-09-30 창 비교; 정상 p99 4.9 ↔ 주입 p1 1.2 겹침, SE 조건이 보완) / 24h 측정(ds_007 F1 60분 75.9 → 24h 85.7) / 25 근거 없음", "유령 배·홍수 배 통째 제외, 복제·순간이동·홍수 프레임 행 제외(그 잔차는 다른 라벨 몫)", "조건을 넘는 창에 든 행", "—", "거리 모델 engines/threat/rssi.py (σ=10 dB)"),
 "SPOOF_STATIC_DATA": ("Msg 5 로 판정 → Msg 1·2·3·5 에 라벨 · 선박 형식", "배", "(i) 한국 MID(440·441) 인데 호출부호가 다른 나라 ITU 접두(정규형 4~7자)로 시작하는 Msg 5 ≥ static_callsign_min 건 (ii) 첫 Msg 5 부터 24h 칸 안에서 선명·목적지·치수 중 한 필드의 가짓수 ≥ static_distinct_min(빈 값·치수 0 제외) → 그 배의 Msg 1·2·3·5 전부 양성", "static_callsign_min=1 · static_distinct_min=4 · static_change_window=24h", "결정적 / 4 측정(실해역 최대 3) / 24h 근거 없음", "비정규 호출부호(300KORE 등)는 보지 않음(실해역 93척 오탐 방지)", "그 배의 위치 보고·Msg 5 전부", "—", "ITU 호출부호 배정표"),
 "ON_LAND": ("Msg 1·2·3 · 선박 형식 · 좌표 있음", "배→행", "① 좌표가 항행 격자(실측 항적이 지나간 칸) 밖인가(on_land) ② 그 배 좌표의 격자 밖 비율 > land_ratio → 격자 밖 행만 양성", "land_ratio=0.6", "측정(fix_v5 진짜 육지 배 최소 52%; 주입 p1 0.27 은 주입 배 정상 구간 때문, 룰 F1 98.5 유지)", "유령·스푸핑(운동학·복제·순간이동·RSSI) 판정 배 제외 — 조작 좌표의 이탈은 육지 송신 아님", "격자 밖 행(비율 조건 충족 배)", "—", "engines/threat/geo.py 격자"),
 "SLOT_RESELECT_OUT_OF_SI": ("Msg 1·2 · time-out 0 · sub_message(offset) 있음", "행 이동창", "① NI 추정 = 2250 / (그 배 프레임당 슬롯 수 중앙값) ② 편차 = |offset − 2250| ③ 편차 > max(NI × reselect_dev_rel, reselect_dev_min) 이면 고편차 ④ time-out 0 행 스트림 reselect_window 건 중심 이동창(최소 4건)의 고편차 비율 ≥ reselect_rate → 그 행 양성", "reselect_dev_rel=0.22 · reselect_dev_min=30 · reselect_window=16 · reselect_rate=0.25", "0.22 규격(SI = ±0.1·NI 의 2배 여유)+측정 / 30·16 근거 없음 / 0.25 측정(RESULTS §13, 분포 갈림 안)", "—(홍수 프레임 미제외)", "조건 넘는 창의 time-out 0 행", "—", "M.1371-6 §A2-3.3.1.2 선택구간 ±0.1·NI"),
 "SLOT_SYNC_OFFSET_DIST": ("Msg 1·2 · time-out 2·4·6 · sub_message·슬롯 있음", "배", "① 차 = (관측 슬롯 − 보고 슬롯) mod 2250 → ±1125 로 접음 ② k = round(차/37.5), |차 − k·37.5| ≤ sync_unit_tol 이고 k ≠ 0 이면 '배수' ③ 그 배 표본 ≥ sync_min_msgs 이고 배수 비율 ≥ sync_same_ratio → 그 배의 전 메시지 양성", "sync_unit=37.5 · sync_unit_tol=4 · sync_min_msgs=20 · sync_same_ratio=0.3", "37.5 규격(1 s = 37.5 슬롯) / 4 근거 없음 / 20 근거 없음 / 0.3 측정(RESULTS §13 정밀 99%)", "홍수 프레임 행 제외(정답지가 SLOT_FLOOD 로만 라벨)", "그 배의 전 메시지(홍수 행 제외)", "—", "M.1371-6 §3.3.7.2.2 (프레임 60 s = 2250 슬롯)"),
 "TIMEOUT_DIST_BAD": ("Msg 1·2 · time-out 있음", "행 이동창", "① time-out ≥ 3 이면 1, 아니면 0 ② 배별 timeout_window 건 중심 이동창(최소 20건) 평균 ③ 평균 < timeout_high_ratio 이고 이 행의 time-out ≤ 2 → 양성", "timeout_window=40 · timeout_high_ratio=0.02", "40 근거 없음 / 0.02 측정(RESULTS §13; 분포 정상 min 0.35 ↔ 주입 0 겹침 → 룰 F1 로 판단)", "홍수 프레임 행 제외", "창 조건 충족 + time-out ≤ 2 인 행 (정답지는 '주입 다음 송신 1건'만 라벨 → 행 정밀 천장)", "—", "M.1371-6 Table 16 재초기화 3~7"),
 "RI_DIST_BAD": ("Msg 1·2·3", "행 이동창", "① 공칭 주기 = Table 1(정박·계류 & SOG ≤ 3 → 180 s, SOG ≤ 14 → 10, ≤ 23 → 6, > 23 → 2, 변침 시 3⅓·2; status 열이 있을 때만 정박 분기) ② 직전 보고 간격 < 공칭 × ri_fast_factor 이면 '과속' ③ 배별 ri_window 건 중심 이동창(최소 30건) 과속 비율 > ri_rate → 양성", "ri_fast_factor=0.5 · ri_window=60 · ri_rate=0.5 · ri_table1_status/turning=True", "0.5·60·0.5 측정(이 감사: 정상 배 p99 0.32 ↔ 주입 p1 0.66, 38 조합 sweep) / Table 1 규격", "유령 배 제외, 홍수 프레임 행 제외", "창 조건 충족 행", "—", "M.1371-6 Table 1 (Class A 보고주기)"),
 "RI_DIST_SLOW": ("Msg 1·2·3", "행 이동창", "ri_window 건 중심 창마다 다섯 조건 전부: ① 간격 > 공칭 × ri_slow_factor 인 비율 ≥ ri_slow_rate ② 창 안 (간격/공칭) p10 ≥ ri_slow_p10(유실은 최소 간격을 안 늘림) ③ 반올림 배수 k ≥ 2 하나가 창의 ≥ ri_slow_dom_share 를 지배(설정이 느린 배는 늘 같은 배수) ④ 창 평균 SNR ≥ ri_slow_snr_min(수신 한계 유실 배제) ⑤ 창 격자 편차 |비율 − k| 중앙값 ≤ ri_slow_grid_dev(격자 밖이면 RI_INTERVAL_BAD 몫)", "ri_slow_factor=1.5 · ri_slow_p10=1.5 · ri_slow_rate=0.5 · ri_slow_dom_share=0.4 · ri_slow_snr_min=15 · ri_slow_grid_dev=0.2", "1.5 동결 룰 UNDER_FLOOR_RATIO 와 같은 값 / 0.4 측정(정상 유실 창 p99 0.25 ↔ 주입 p10 0.32) / 15 측정(정상 p99 18 ↔ 주입 p10 27) / 0.2 동결 grid_tol / 0.5 혼자서는 못 가름", "유령·홍수 배 제외, 홍수 프레임 행 제외", "창 조건 충족 행", "—", "2026-10-08 ml-unify CHANGES §4-2"),
 "SPOOF_CLONE": ("Msg 1·2·3 · 선박 형식 · 좌표 있음", "배→행", "① 같은 MMSI·같은 프레임의 위치들이 ≥ clone_km 떨어진 '갈라진 프레임' ② 갈라진 프레임이 ≥ clone_min_frames 연속인 MMSI 만 후보 ③ 원래 궤적을 따라가는 앵커(clone_km 안 행만 앵커 이동)에서 ≥ clone_km 떨어진 행 = 복제 송신기 쪽 → 양성", "clone_km=20 · clone_min_frames=3", "20 근거 없음(분포 정상 0.46 ↔ 주입 31 km, 룰 F1 86) / 3 측정(순간이동은 출발·복귀 2 프레임)", "유령 배 제외", "두 번째 송신기 쪽 행만", "—", "지시서 2026-09-30 §2 (d)"),
 "SPOOF_TELEPORT": ("Msg 1·2·3 · 선박 형식 · 좌표 있음", "배→구간", "① 연속 두 행이 ≥ teleport_km 떨어진 적 있는 MMSI 만 후보 ② 앵커(마지막 원래 위치)에서 ≥ teleport_km 를 teleport_knots(60 kn ≈ 111 km/h) 이상 속도로 멀어지면 순간이동 구간 시작 ③ 가까운 행이 다시 나오면 구간 끝, 그 첫 행(복귀 점프)도 양성", "teleport_km=30 · teleport_knots=60", "30 생성기 C2 하한(30~150 km) / 60 kn 측정(2026-09-30: 30 km/5분은 놓침)", "유령·복제 배 제외, 홍수 프레임 행 제외", "구간 안 행 + 복귀 점프 행 (정답지는 점프 행·복귀 Msg 5 만)", "—", "배가 낼 수 없는 속도"),
 "CH_ALTERNATION_FAIL": ("Msg 1·2·3 · 선박 형식 · 채널 A/B", "배×프레임 연속", "① (배, 프레임)마다 쓴 채널 수·보고 수 ② 한 채널만이면 그 채널, 둘이면 'AB', 보고 수 < ch_fail_min_reports 면 '?' ③ 프레임이 끊기지 않고 같은 한 채널만 이어진 길이 ≥ ch_fail_frames → 그 프레임들의 행 양성", "ch_fail_frames=6 · ch_fail_min_reports=1", "6 측정(ds_006 F1 최대, 4 는 실해역 240척) / 1 사실상 꺼짐", "유령 배 제외, 홍수 프레임 행 제외", "연속 구간의 행", "—", "M.1371-6 §A2-3.1.4 채널 교대. 동결 R5(CH_NO_ALTERNATION·CH_SINGLE_CHANNEL)는 선박 단위 비율이라 입도가 달라 별도"),
 # ── 동결 룰베이스 EVENT9 (engines/rulebase — 수정 금지) ──
 "RI_TOO_FAST": ("Msg 1·2·3 · (segment, MMSI) 안 시계열", "행(다음 간격)", "① 기대 주기 = Table 1(SOG·status·변침; 변침 = 선수(없으면 SOG>2 kn 시 침로) 30 s 원형 평균에서 5° 초과) ② 실제 간격 = 다음 보고까지(actual_gap) ③ 비율 = 실제/기대 < fast_factor → RI_TOO_FAST (그 행에 라벨)", "fast_factor=0.5", "registry DEFAULTS(슬라이더 초기값)", "구간(segment) 경계 간격은 안 이음. 홍수 배를 따로 빼지 않음(→ 홍수 배 대량 FP)", "간격이 짧은 쪽 행(각 위반 간격마다 1행)", "RI_TURN_POSSIBLE(변침 격자에 맞는 빠른 간격) 는 hold", "M.1371 Table 1 / 상세설계서 5.2-5)①"),
 "RI_INTERVAL_BAD": ("Msg 1·2·3", "행(다음 간격)", "① k = round(실제/기대) ② |실제 − k·기대| > 허용오차(기대 ≤ 60 s 면 grid_tol × 기대, 기대 > 60 s 면 ±3 s) 이고 과속 아님 → RI_INTERVAL_BAD", "grid_tol=0.2 · SLOW_INTERVAL_TOL_SEC=3", "0.2 규격 근거(SOTDMA 선택구간 ±0.2·NI)", "구간 경계 제외", "격자 밖 간격의 앞 행", "—", "M.1371 Table 1"),
 "RI_UNDER_REPORT": ("Msg 1·2·3", "행 + 배 통계", "① 격자 위(허용오차 안)이고 k ≥ 2 → 누락 후보 ② 배 단위(같은 기대 주기별, 표본 ≥ 10) 달성 간격 비율 p10(achieved_ratio_floor) ≥ UNDER_FLOOR_RATIO 면 과소 보고(원래 느리게 쏨) ③ 아니면 '유실'로 보류: 신호여유(RSSI − 그 프레임 잡음층) < decode_margin 이면 RI_LOST_NOISE, 아니면 RI_LOST_PENDING", "UNDER_FLOOR_RATIO=1.5 · UNDER_MIN_SAMPLES=10 · decode_margin=10 dB", "동결 상수(수신 유실은 최소 간격을 늘리지 않는다는 전제)", "구간 경계 제외", "긴 간격의 앞 행", "RI_LOST_NOISE / RI_LOST_PENDING = hold(R1-1)", "M.1371 Table 1 / 상세설계서 5.2-5)①"),
 "SLOT_NUM_MISMATCH": ("Msg 1·2 · time-out 2·4·6 · 슬롯 관측됨", "행 → 배 분류", "① time-out ∈ {2,4,6} 이면 sub_message = 사용 슬롯 번호여야 함 → ≠ 관측 슬롯(VSI) 이면 불일치 (슬롯 사유 중 최우선 표기) ② refine: site 7 이면 SLOT_NUM_HOLD_SITE(hold) / 그 배 불일치 ≥ 10건·최빈 delta 비율 ≥ 0.7·delta 가 37.5 정수배(±2 슬롯, 0 제외) 면 SLOT_NUM_OFFSET_SYNC 로 바꿈 / 나머지가 SLOT_NUM_MISMATCH", "SYNC_MIN_EVENTS=10 · SYNC_DOM_FRAC=0.7 · SYNC_SLOT_TOL=2 · HOLD_SITES=(7,)", "실측 근거(상세설계서 1.2 R1-2)", "홍수 배 미제외(→ 홍수 배 FP 10,465행)", "불일치 행", "SLOT_NUM_HOLD_SITE = hold(R1-2)", "M.1371 SOTDMA comm state / 상세설계서 5.2-4)②"),
 "SLOT_NUM_OFFSET_SYNC": ("위와 같음", "배", "SLOT_NUM_MISMATCH 행 중 그 배의 delta 가 일정(최빈 ≥ 70%)하고 37.5 정수배(= 정수 초)이면 → 그 배의 불일치 행 전부 이 코드 (시계가 통째로 어긋난 장치)", "위와 같음", "실측 근거", "—", "그 배의 불일치 행", "—", "M.1371 UTC 동기 요건 / 상세설계서 5.2-2)"),
 "TIMEOUT_NOT_DECREMENTED": ("Msg 1·2 · time-out > 0(repeat) · 슬롯 관측됨", "행(다음 프레임 대조)", "① 같은 (채널, 슬롯)을 다음 프레임(UTC 분 +1)에도 써야 함 ② 다음 프레임에 그 배가 수신됐고(heard) 그 슬롯을 점유했는데 time-out ≠ 현재 − 1 → 위반 ③ 다음 프레임에 그 배가 아예 안 들리면 hold(SLOT_UNVERIF_NOISE/PENDING: 신호여유로 환경성/미상) ④ 슬롯이 비면 SLOT_REPEAT_MISSING → f+2 체인 확인으로 FIRSTLOST(hold) 또는 UNVERIFIED(hold)", "TMO 1씩 감소(규격) · decode_margin=10 dB", "규격", "VSI 슬롯 없는 행 제외", "현재 행(앞 프레임 쪽)", "SLOT_UNVERIF_* · SLOT_REPEAT_* = hold(R1-2, Msg 1·2 행의 ~85%)", "M.1371 SOTDMA / 상세설계서 5.2-4)②"),
 "TIMEOUT_REINIT_OUT_OF_RANGE": ("Msg 1·2 · time-out 0(switch) · offset 있음", "행(다음 프레임 대조)", "① 예고 슬롯 = (슬롯 + offset) mod 2250 ② 다음 프레임에 그 배가 수신됐고 예고 슬롯을 점유했는데 그 time-out ∉ [3,7] → 위반 ③ 안 들리면 hold, 예고 슬롯이 비면 SLOT_SWITCH_MISSING → f+2 에 2~6 이면 FIRSTLOST(hold), 아니면 UNVERIFIED(hold)", "TMO_MIN=3 · TMO_MAX=7", "규격(재초기화 3~7)", "VSI 슬롯 없는 행 제외", "예고한 행(앞 프레임 쪽)", "SLOT_SWITCH_* = hold", "M.1371 SOTDMA / 상세설계서 5.2-4)②"),
 "INTRUSION_OFFENSE": ("Msg 1·2 · time-out·슬롯·채널 A/B · 수신소별", "이벤트(프레임 키)", "① 예약: time-out ≥ 1 → 다음 프레임 같은 슬롯('유지'), time-out 0 → (슬롯+offset)('교체') ② 프레임 N 에 예약자 F 가 그 (수신소, 채널, 슬롯)에 없고 다른 배 G(가장 강한 RSSI)가 있음 → 침범 이벤트 ③ 선착순: G 의 체인 시작 > F 의 체인 시작 → '침범', 앞서면 '후발예약'(F 책임, info), 같으면 '동시선택보류' ④ '침범' 중 두 배 실거리 ≤ 15 km 이고 F 의 그 프레임 송신이 time-out 카운트다운으로 확정(victim_proven, 유실 레이어 브라킷)되면 INTRUSION_OFFENSE / 근거리·미확정 → INTRUSION_SUSPECT(hold) / 그 외 → INTRUSION_REUSE_LIKELY(hold)", "INTR_NEAR_KM=15 · INTR_HAB_RATE=0.005·INTR_HAB_MIN=20(상습)", "15 km 실측(침범 89% 가 15 km 이내)", "VSI 없는 행 제외. 수신소 1 하나에서는 피해자 선언·확정 행이 같은 프레임에 거의 안 보임(→ 원리상 검출 불가)", "침범자 G 의 그 (채널, 슬롯, 프레임) 행", "INTRUSION_SUSPECT·REUSE_LIKELY·TIE·VICTIM = hold(R1-3)", "M.1371 SOTDMA 예약 규칙 / 상세설계서 5.2-4)②"),
 "FATDMA_INTRUSION": ("Msg 1·2 점유 × DB 의 Msg 20 전부(송신 국 불문)", "이벤트(프레임 키)", "① DB 의 모든 Msg 20 블록(offset·number·increment·timeout ×4)을 펼쳐 예약 집합 — offset 을 절대 슬롯으로 해석, increment 반복, timeout 분 동안 유효 ② 선박 MMSI 가 그 (수신소, 채널, 슬롯, 프레임)에 있으면 FATDMA_INTRUSION", "—", "규격(Msg 20) — 단 offset 을 '송신 슬롯 기준 상대값'이 아니라 절대값으로 봄(위협 엔진·ML feature 와 다름, 동결이라 그대로)", "화이트리스트 확인 없음 → 사칭 국·선박 형식 MMSI 의 가짜 Msg 20 예약도 자리로 침 (→ FP 9,573행)", "선박의 그 슬롯 행", "—", "M.1371 Msg 20 (FATDMA) / 상세설계서 5.2-5)③"),
}
assert set(RULEHOW) == set(CODES), set(CODES) ^ set(RULEHOW)

# ── 스타일 ────────────────────────────────────────────────────────────
H = Font(bold=True, color="FFFFFF"); HF = PatternFill("solid", fgColor="305496")
WRAP = Alignment(wrap_text=True, vertical="top"); CEN = Alignment(horizontal="center", vertical="center")
thin = Side(style="thin", color="BFBFBF"); BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
F_HAND = PatternFill("solid", fgColor="C6E0B4"); F_ADD = PatternFill("solid", fgColor="FFE699")
F_LOW = PatternFill("solid", fgColor="F8CBAD"); F_KNN = PatternFill("solid", fgColor="BDD7EE"); F_SHIP = PatternFill("solid", fgColor="E7E6E6")

def header(ws, row, cols, widths=None):
    for j, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=j, value=c); cell.font = H; cell.fill = HF; cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center"); cell.border = BOX
    if widths:
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w

def put(ws, row, vals, fills=None):
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=row, column=j, value=v); c.alignment = WRAP; c.border = BOX
        if fills and fills.get(j):
            c.fill = fills[j]

wb = Workbook()

# ═══ 1. 개요 ═══════════════════════════════════════════════════════════
ws = wb.active; ws.title = "개요"
ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 120
rows = [
 ("문서", "ML 입력(feature) 검토표 — 2026-10-09 (밤샘 A2 재학습 결과 기준, 커밋 34e5993). 목적: 코드별 입력이 실제로 어떻게 들어갔는지 확인한 뒤 feature 를 수정하기 위한 원본 자료"),
 ("학습 데이터", "ds_007·008·009·010 합친 학습표 743,081행 (train 974척 / valid 346척, 항적 가족 단위 분할). 수신소 1(부산) VDM 메시지 1건 = 1행, 메시지 종류 전부"),
 ("평가 데이터", "ds_011 — 정식 채점 = 평가쪽 가족(B)+가짜 주체(F) 911척 291,008행. 시험지 채점 2회(1회차 XGB 결함 무효, 원장 eval_scoring_log.jsonl)"),
 ("코드 수", f"{len(CODES)}개 = 위협 엔진 19 + 신설 RI_DIST_SLOW + 동결 룰베이스 EVENT9. 목록의 한 곳: src/aisint/risk/threats.py ml_codes()"),
 ("정답 라벨", "생성기 정답지(anomaly_types). 같은 라벨을 공유하는 쌍 4개: RI_DIST_SLOW=RI_UNDER_REPORT · TIMEOUT_DIST_BAD=TIMEOUT_REINIT_OUT_OF_RANGE · SLOT_SYNC_OFFSET_DIST=SLOT_NUM_OFFSET_SYNC · RI_DIST_BAD=RI_TOO_FAST (G 모델에겐 같은 문제)"),
 ("모델", "버전 G = 정답 학습 / 버전 R = 룰 판정 학습. XGBoost 코드별 이진 모델 29개(코드마다 feature 목록 다름) · kNN 29코드 공통 거리 공간(feature 60개, k7 코사인, Unknown 관문 p99) · 룰(위협 엔진 20 + 동결 룰베이스 9)"),
 ("feature 후보", f"{len(FEATS)}개 (scripts/datagen/ml_features.py FEATURES). 묶음: 메시지·기지국·점유·출현·위치·세기·정적·채널·통신상태·주기. † = log1p 저장, ▶ = 전방 feature(dt_next·promise_kept_next — 다음 보고 도착 후 확정, 실시간 즉시 판정 아님)"),
 ("XGB 입력 결정 방식", "① 손 목록(XGB_PER_CODE, 코드 정의에서 끌어낸 feature + '왜 필요한가') ② SHAP '더하기': 후보에서 배 단위 상수 feature(SHIP_LEVEL 27개 + 측정 상수)를 뺀 74개를 TreeSHAP 순위로 상위 k(1~20)를 더해 보고, 벌 교차표(train=X가족∩007+009 · valid=Y가족∩008+010) valid F1 이 손 목록보다 +0.5%p 넘게 오를 때만 채택. 13/29코드 채택 ③ 이상치 절단(정상 배 p0.1/p99.9)은 valid F1 이 좋아질 때만(3코드: GHOST_FLEET·SPOOF_POSITION_RSSI·RI_UNDER_REPORT). 버전 R 도 같은 feature 목록(원칙)"),
 ("배 단위 feature 제외 이유", "1단계에서 '전부 넣고 거르기'를 하자 residency_min·rssi_resid_n_24h·mmsi_chA_share·birth_crowd 류가 주입된 배·벌을 외워 ds_008 F1 84.2→64.8. 손 목록에 이미 있는 코드는 그대로 쓰고, 다른 코드에 '더해지지' 않는다"),
 ("kNN 입력", "KNN_COMMON 36 + SHAP 총 기여 순 추가 24 = 60개(상한 60). 36개 gated 61.4 → 60개 73.6 으로 채택. 29코드가 한 공간이라 코드별 축이 섞이는 문제(CH_ALTERNATION_FAIL·SLOT_FLOOD 관문) 있음"),
 ("금지 feature", "mmsi 자체 · 룰/위협 엔진 판정값(ri_reason·actual_gap·is_violation·chain_kind…) · 정답 열 · run/ship_family/track_mmsi(벌·가족 지문). check_features() 가 어기면 멈춤. MMSI 에서 유도한 형식(선박/기지국 형식·MID 한국 여부)은 범주라 허용"),
 ("hold 정책(잠정)", "룰 채점·버전 R 은 hold 행 제외, 버전 G 는 포함(제외 수치 나란히). R1-2 hold 가 Msg 1·2 행의 85% 라 규칙대로면 TIMEOUT 코드 학습 불가 — 사용자 확정 필요"),
 ("ds_011 평균 F1", "룰 66.7 · G XGB 76.6 · G kNN 75.4 · R XGB 70.0 · R kNN 71.5 / 90 이상: 룰 14/28 · G XGB 15/29 · G kNN 14/29 · R XGB 11/24 · R kNN 9/24"),
 ("시트 안내", "[요약] 코드별 한 줄 / [코드별 설명] 코드 정의·문턱·배 수·F1·90 미만 이유 / [룰 판정 방식] 룰(위협 엔진 20 + 동결 룰베이스 9)이 어떤 행을 어떤 단계·문턱으로 판정하고 무엇을 빼고 어디에 라벨을 붙이는지, 실행 순서·hold / [코드별 입력 상세] (코드, feature) 한 줄씩 — 손 목록/SHAP 추가, 이유, SHAP 몫, 실제 모델 gain 몫(G·R), kNN 포함 / [입력 매트릭스] feature × 코드 (●손 목록, ＋SHAP 추가, K=kNN) / [입력 매트릭스(gain%)] 실제 G 모델 total_gain 비율"),
 ("색", "초록 = 손 목록 · 노랑 = SHAP 추가 · 파랑 = kNN 공통 · 회색 = 배 단위 feature(SHIP_LEVEL, 더하기 금지) · 주황 = F1 90 미만"),
 ("수정할 때", "손 목록은 ml_features.py XGB_PER_CODE, kNN 은 KNN_COMMON. 바꾸면 select_features.py → train_ml/train_knn → 가족 4겹 OOF(cv_eval.py)로 판단. ds_011 재채점은 원장에 사유 필수"),
]
header(ws, 1, ["항목", "내용"])
for i, (k, v) in enumerate(rows, 2):
    put(ws, i, [k, v]); ws.cell(row=i, column=1).font = Font(bold=True)
ws.freeze_panes = "A2"

# 요약표(코드별 한 줄)
r0 = len(rows) + 4
ws.cell(row=r0 - 1, column=1, value="코드별 요약 (ds_011 2회차 F1, 90 미만 주황)").font = Font(bold=True, size=12)
cols = ["코드", "한글", "위협", "출처", "손 목록", "SHAP 추가", "최종 XGB", "절단", "룰", "G XGB", "G kNN", "R XGB", "R kNN", "90 미만 갈래"]
# 요약표는 B열 폭이 넓어 별도 시트가 낫다 → 시트 "요약" 으로
ws2 = wb.create_sheet("요약")
header(ws2, 1, cols, [30, 24, 22, 12, 9, 9, 9, 7, 8, 8, 8, 8, 8, 20])
for i, c in enumerate(CODES, 2):
    s = sel[c]; t = TH.threat_of(c)
    tt = f"{t.rank} {t.title}" + (" (잠정)" if c in TH.PROVISIONAL_CODES else "") if t else "—"
    src = "동결 룰베이스" if c in MF.RULE_CODES else "위협 엔진"
    v = f1[c]
    vals = [c, DESC[c][0], tt, src, len(s["hand"]), len(s["added"]), len(s["kept"]), "○" if (s.get("winsorize") or {}).get("adopted") else "",
            v.get("rule"), v.get("G_xgb"), v.get("G_knn"), v.get("R_xgb"), v.get("R_knn"), WHY.get(c, ("",))[0]]
    fills = {}
    for j in range(9, 14):
        x = vals[j - 1]
        if x is not None and x < 90:
            fills[j] = F_LOW
    put(ws2, i, vals, fills)
ws2.freeze_panes = "B2"; ws2.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"
wb.move_sheet("요약", offset=-(len(wb.sheetnames) - 2))

# ═══ 2. 코드별 설명 ════════════════════════════════════════════════════
ws = wb.create_sheet("코드별 설명")
cols = ["코드", "한글 이름", "위협(G1181)", "출처 엔진", "정답 라벨(생성기)", "같은 라벨 쌍", "hold 군", "판정 정의(룰)", "관련 문턱(값)",
        "양성 배 train", "valid", "eval 정식(B+F)", "eval 전체", "XGB 손 목록 수", "SHAP 추가 수", "최종 XGB feature 수", "SHAP 추가 feature",
        "valid F1 손→채택(교차표)", "G XGB 임계", "G 트리 수", "R XGB 임계", "R 트리 수",
        "ds_011 룰", "G XGB", "G kNN", "R XGB", "R kNN", "90 미만 갈래", "데이터로 본 이유", "필요한 것"]
header(ws, 1, cols, [28, 22, 18, 11, 24, 24, 7, 48, 40, 7, 7, 8, 7, 7, 7, 8, 40, 14, 7, 7, 7, 7, 7, 7, 7, 7, 7, 16, 70, 50])
for i, c in enumerate(CODES, 2):
    s = sel[c]; t = TH.threat_of(c); g = repG.get(c, {}); rr = repR.get(c, {}); v = f1[c]
    tt = f"{t.rank} {t.title} (영향 {t.impact})" + (" 잠정" if c in TH.PROVISIONAL_CODES else "") if t else "—"
    why = WHY.get(c, ("", "", ""))
    fh, fk = s.get("f1_hand"), s.get("f1_final")
    vals = [c, DESC[c][0], tt, "동결 룰베이스" if c in MF.RULE_CODES else "위협 엔진", MF.TRUTH_CRITERION[c], PAIR.get(c, ""), MF.HOLD_GROUP.get(c, ""),
            DESC[c][1], DESC[c][2], *SHIPS[c], len(s["hand"]), len(s["added"]), len(s["kept"]), ", ".join(s["added"]),
            (f"{100*fh:.1f} → {100*fk:.1f}" if fh is not None and fk is not None else ""),
            g.get("threshold"), g.get("n_trees"), rr.get("threshold"), rr.get("n_trees"),
            v.get("rule"), v.get("G_xgb"), v.get("G_knn"), v.get("R_xgb"), v.get("R_knn"), *why]
    fills = {}
    for j in range(23, 28):
        x = vals[j - 1]
        if x is not None and x < 90:
            fills[j] = F_LOW
    put(ws, i, vals, fills)
ws.freeze_panes = "B2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"

# ═══ 2b. 룰 판정 방식 ═══════════════════════════════════════════════════
ws = wb.create_sheet("룰 판정 방식")
cols = ["코드", "한글 이름", "엔진", "대상 행(어떤 메시지·조건)", "판정 단위", "판정 절차(단계별)", "문턱(값)", "문턱 출처·근거", "제외·오염 제거(안 보는 배·행)", "라벨이 붙는 행", "보류(hold)·관련 참고 코드", "근거 표준·문서", "ds_011 룰 F1"]
header(ws, 1, cols, [28, 22, 11, 30, 12, 90, 34, 40, 36, 30, 30, 30, 8])
for i, c in enumerate(CODES, 2):
    h = RULEHOW[c]; v = f1[c].get("rule")
    vals = [c, DESC[c][0], "동결 룰베이스" if c in MF.RULE_CODES else "위협 엔진", *h, v]
    put(ws, i, vals, {13: F_LOW} if (v is not None and v < 90) else None)
ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"
# 룰 실행 순서·오염 제거(위협 엔진 detect_all) 메모
r = len(CODES) + 3
notes = [
 "위협 엔진 실행 순서(detect_all) — 순서가 곧 오염 제거",
 "① GHOST_FLEET · SLOT_FLOOD 먼저 확정 → 유령 배 MMSI 집합, 홍수 프레임 행 집합",
 "② RSSI 거리 모델을 이 벌의 선박 위치 보고로 적합(유령 배 제외)",
 "③ SPOOF_CLONE(유령 제외) → SPOOF_TELEPORT(유령·복제 배 제외, 홍수 행 제외) → SPOOF_POSITION_RSSI(유령·홍수 배 제외, 복제·순간이동·홍수 행 제외)",
 "④ 옛 운동학 판정(점프 ≥3 회 또는 SOG 불일치 비율 ≥0.2)은 라벨이 아니라 ON_LAND 제외 집합으로만 사용",
 "⑤ UNAUTH 4종(메시지 종류로 서로소) · SPOOF_BASE_STATION(세 근거 합집합 ∪ FOREIGN)",
 "⑥ ON_LAND(유령·스푸핑 배 제외) · SLOT_RESELECT(제외 없음) · SLOT_SYNC_OFFSET_DIST·TIMEOUT_DIST_BAD·RI_DIST_BAD·CH_ALTERNATION_FAIL(홍수 행 제외, RI/CH 는 유령 배도 제외) · RI_DIST_SLOW(유령·홍수 배, 홍수 행 제외)",
 "",
 "동결 룰베이스 실행 순서(rulebase) — (segment, MMSI) 안에서만 시계열을 이음",
 "① enrich: 변침·기대 주기·actual_gap(다음 보고까지)·슬롯 체인(다음 프레임 대조) 계산, 배 단위 achieved_ratio_floor(p10)",
 "② classify: 보고주기 → RI_TOO_FAST / RI_INTERVAL_BAD / RI_UNDER_REPORT / 유실 hold(NOISE·PENDING). 슬롯 체인 → TIMEOUT_NOT_DECREMENTED / TIMEOUT_REINIT_OUT_OF_RANGE / MISSING·UNVERIF hold. SLOT_NUM_MISMATCH 가 슬롯 사유 최우선",
 "③ refine: MISSING 을 f+2 복원으로 FIRSTLOST(hold)·UNVERIFIED(hold)로, SLOT_NUM_MISMATCH 를 HOLD_SITE / OFFSET_SYNC / MISMATCH 로 3분류",
 "④ R1-3: 예약(유지·교체) vs 점유 대조 → 선착순 verdict → 거리 15 km·충돌 확정으로 OFFENSE / SUSPECT(hold) / REUSE_LIKELY(hold); 상습(INTRUSION_HABITUAL, 선박 통계); FATDMA(Msg 20 절대 슬롯 예약 집합)",
 "⑤ R5 채널 교차(선박 단위 1행: CH_NO_ALTERNATION·CH_SINGLE_CHANNEL) — ML 목표 아님(위협 CH_ALTERNATION_FAIL 과 같은 라벨, 참고 열)",
 "",
 "hold 행 = 룰이 '판정 보류'한 행(R1-1: RI_TURN_POSSIBLE·RI_LOST_*, R1-2: SLOT_*_UNVERIFIED/FIRSTLOST·SLOT_UNVERIF_*·SLOT_NUM_HOLD_SITE, R1-3: INTRUSION_VICTIM/SUSPECT/REUSE_LIKELY/TIE). 룰 채점·버전 R 은 같은 규칙군 코드에서 제외, 버전 G 는 포함(잠정)",
]
for k, s in enumerate(notes):
    c = ws.cell(row=r + k, column=1, value=s); c.alignment = Alignment(wrap_text=False)
    if s and not s.startswith(("①", "②", "③", "④", "⑤", "⑥", "hold")):
        c.font = Font(bold=True)

# ═══ 3. 코드별 입력 상세 ═══════════════════════════════════════════════
ws = wb.create_sheet("코드별 입력 상세")
cols = ["코드", "feature", "묶음", "뜻", "들어간 경로", "손 목록 이유(왜 필요한가)", "SHAP 몫(교차표 valid)", "G 모델 gain 몫", "G gain 순위", "R 모델 gain 몫", "R gain 순위",
        "kNN 60 포함", "배 단위 feature", "전방(▶)", "log1p", "절단 경계(채택 시)"]
header(ws, 1, cols, [28, 26, 9, 60, 11, 44, 11, 10, 8, 10, 8, 8, 10, 7, 7, 22])
why_hand = {c: dict(MF.XGB_PER_CODE[c]) for c in CODES}
r = 2
for c in CODES:
    s = sel[c]; kept = s["kept"]; ss = s.get("shap_share") or {}
    gG, gR = GAIN[("G", c)], GAIN[("R", c)]
    rkG = {k: i + 1 for i, k in enumerate(sorted(gG, key=lambda k: -gG[k]))}
    rkR = {k: i + 1 for i, k in enumerate(sorted(gR, key=lambda k: -gR[k]))}
    wb_ = (s.get("winsorize") or {}); bounds = wb_.get("bounds") if wb_.get("adopted") else {}
    order = sorted(kept, key=lambda k: (-(gG.get(k, 0)), k))
    for f in order:
        grp, desc = FEATS[f]
        path = "손 목록" if f in s["hand"] else "SHAP 추가"
        b = bounds.get(f)
        vals = [c, f, grp, desc, path, why_hand[c].get(f, ""), round(ss.get(f, 0), 4) if f in ss else None,
                round(gG.get(f, 0), 4), rkG.get(f), round(gR.get(f, 0), 4) if gR else None, rkR.get(f),
                "K" if f in knn_kept else "", "배 상수" if f in MF.SHIP_LEVEL else "", "▶" if f in MF.FORWARD else "", "†" if f in MF.LOG1P else "",
                (f"{b[0]:.4g} ~ {b[1]:.4g}" if b else "")]
        fills = {5: F_HAND if path == "손 목록" else F_ADD}
        if f in knn_kept: fills[12] = F_KNN
        if f in MF.SHIP_LEVEL: fills[13] = F_SHIP
        put(ws, r, vals, fills); r += 1
ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{r-1}"

# ═══ 4. 입력 매트릭스 ══════════════════════════════════════════════════
def matrix(name, cellfn, legend):
    ws = wb.create_sheet(name)
    short = [c.replace("SPOOF_BASE_STATION:FOREIGN", "SPOOF_BS:FOREIGN") for c in CODES]
    cols = ["feature", "묶음", "뜻", "배 상수", "kNN", "XGB 코드 수"] + short
    header(ws, 1, cols, [26, 9, 50, 7, 5, 7] + [11] * len(CODES))
    for j in range(7, 7 + len(CODES)):
        ws.cell(row=1, column=j).alignment = Alignment(text_rotation=90, vertical="bottom", horizontal="center", wrap_text=True)
    ws.row_dimensions[1].height = 150
    ws.cell(row=2, column=1, value=legend).font = Font(italic=True, color="595959")
    r = 3
    for f, (grp, desc) in FEATS.items():
        n = sum(1 for c in CODES if f in sel[c]["kept"])
        vals = [f, grp, desc, "배 상수" if f in MF.SHIP_LEVEL else "", "K" if f in knn_kept else "", n]
        fills = {}
        if f in MF.SHIP_LEVEL: fills[4] = F_SHIP
        if f in knn_kept: fills[5] = F_KNN
        for j, c in enumerate(CODES, 7):
            v, fl = cellfn(f, c)
            vals.append(v)
            if fl: fills[j] = fl
        put(ws, r, vals, fills)
        for j in range(4, 7 + len(CODES)):
            ws.cell(row=r, column=j).alignment = CEN
        r += 1
    ws.freeze_panes = "D3"; ws.auto_filter.ref = f"A2:{get_column_letter(len(cols))}{r-1}"
    return ws

def cell_mark(f, c):
    s = sel[c]
    if f in s["hand"]: return "●", F_HAND
    if f in s["added"]: return "＋", F_ADD
    return "", None
matrix("입력 매트릭스", cell_mark, "● = 손 목록(XGB_PER_CODE)  ＋ = SHAP 더하기로 채택  K = kNN 공통 60  회색 = 배 단위 feature(더하기 금지)")

def cell_gain(f, c):
    g = GAIN[("G", c)].get(f)
    if g is None:
        return ("" , None) if f not in sel[c]["kept"] else (0.0, F_HAND if f in sel[c]["hand"] else F_ADD)
    return round(100 * g, 1), F_HAND if f in sel[c]["hand"] else F_ADD
matrix("입력 매트릭스(gain%)", cell_gain, "값 = 버전 G XGBoost 실제 모델의 total_gain 비율(%). 0.0 = 목록엔 있으나 트리가 한 번도 안 씀. 빈칸 = 그 코드 입력 아님")

wb.save(XLSX)
print("saved", XLSX, "sheets", wb.sheetnames)
# 검산
n_pairs = sum(len(sel[c]["kept"]) for c in CODES)
mismatch = [c for c in CODES if sorted(sel[c]["kept"]) != sorted(eval(repG[c]["features"]) if isinstance(repG[c]["features"], str) else repG[c]["features"])]
print("pairs", n_pairs, "kept≠report mismatch", mismatch)
