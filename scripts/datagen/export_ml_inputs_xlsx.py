#!/usr/bin/env python3
"""ML 입력(feature) 검토용 엑셀 — 15코드(2026-10-09 재정의) 최종 모델 기준 (A2 (d-2) 12-2).

    ./venv/Scripts/python.exe scripts/datagen/export_ml_inputs_xlsx.py
    → output/datagen/ml_inputs_review_<날짜>_r2.xlsx   (시트: 개요 · 요약 · 코드별 설명 · 룰 판정 방식 · 코드별 입력 상세 · 입력 매트릭스 · 입력 매트릭스(gain%))

출처(전부 저장소 안 산출물·코드에서 읽음 — 손으로 옮긴 것은 DESC·RULEHOW·WHY 셋뿐):
  scripts/datagen/ml_features.py            FEATURES(사전)·XGB_PER_CODE(손 목록+이유)·KNN_COMMON·SHIP_LEVEL
  scripts/datagen/label_alias.py            생성기 라벨 → 15코드·속성 별칭 표(정답 라벨 열)
  output/datagen/ml_features_percode.json   selection(SHAP 더하기 결과: hand/added/kept/shap_share/f1)·kNN 목록
  output/datagen/models_G|R/report.json     실제 학습에 들어간 feature·행 수·파라미터·임계·트리 수
  output/datagen/models_G|R/<code>.json     XGBoost total_gain(실제 모델이 쓴 몫)
  output/datagen/model_compare.json         ds_015 채점(룰·XGB·kNN × G/R) + 속성(kind)별 F1
  output/datagen/ml_table_train.meta.json · ml_table_ds015.meta.json   코드별 양성 배 수(train/valid/eval)
  src/aisint/engines/threat/rules.py        THRESHOLDS · scripts/datagen/audit_thresholds.py SOURCES(출처 종류)
  src/aisint/risk/threats.py                위협 배정·잠정 코드
  docs/datagen/2026-10-09-retrain-CHANGES.md §5(90 미만 이유) — 손으로 옮김(WHY)
"""
from __future__ import annotations
import datetime
import json
import sys
from pathlib import Path

import xgboost as xgb
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts" / "datagen"))
import ml_features as MF                      # noqa: E402
from aisint.engines.threat import rules as R  # noqa: E402
from aisint.risk import threats as TH         # noqa: E402
from audit_thresholds import SOURCES          # noqa: E402
from label_alias import LABEL_TO_CODE         # noqa: E402

OUT = ROOT / "output" / "datagen"
XLSX = OUT / f"ml_inputs_review_{datetime.date.today():%Y%m%d}_r2.xlsx"
# 2026-11-06 A7 — `--vde` 를 주면 VDE-TER 5코드를 [코드 한눈에]에 덧붙이고 [VDE 5코드] 시트를 더한다.
# 기존 파일을 덮어쓰지 않게 `--out <새 파일>` 과 함께 쓴다(인자가 없으면 예전과 똑같이 동작).
VDE = "--vde" in sys.argv
if "--out" in sys.argv:
    XLSX = Path(sys.argv[sys.argv.index("--out") + 1])
    if not XLSX.is_absolute():
        XLSX = ROOT / XLSX
if VDE and XLSX.exists():
    sys.exit(f"이미 있는 파일은 덮어쓰지 않는다: {XLSX} — 다른 --out 을 줄 것")

cfg = json.load(open(OUT / "ml_features_percode.json", encoding="utf-8"))
sel = cfg["selection"]["per_code"]; knn_kept = cfg["selection"]["knn"]["kept"] or cfg["knn"]
repG = {c["code"]: c for c in json.load(open(OUT / "models_G" / "report.json", encoding="utf-8"))["codes"]}
repR = {c["code"]: c for c in json.load(open(OUT / "models_R" / "report.json", encoding="utf-8"))["codes"]}
mc = json.load(open(OUT / "model_compare.json", encoding="utf-8"))
mt = json.load(open(OUT / "ml_table_train.meta.json", encoding="utf-8"))
CODES = MF.CODES
FEATS = MF.FEATURES
T = R.THRESHOLDS
EVAL_NAME = (mc["meta"].get("eval") or {}).get("truth") or "ds_015"
me = json.load(open(OUT / f"ml_table_{EVAL_NAME.replace('_', '')}.meta.json", encoding="utf-8"))
TRAIN_RUNS = mt.get("runs") or []
RULE_ONLY = set(mc["meta"].get("rule_only") or getattr(MF, "RULE_ONLY", ()) or ())
N_SCORED = (mc["meta"].get("eval_scorings") or {}).get("count")

# ── ds_015 F1 (코드별) · kind 별 ─────────────────────────────────────
f1 = {c: {} for c in CODES}
for r in mc["rows"]:
    key = "rule" if r["model"] == "rule" else f"{r['version']}_{r['model']}"
    if r["code"] in f1 and key not in f1[r["code"]]:
        f1[r["code"]][key] = None if (not r.get("trained", True) or r.get("f1") is None) else round(100 * r["f1"], 1)
KIND = {}
for r in mc.get("kind_rows", []):
    key = "rule" if r["model"] == "rule" else f"{r['version']}_{r['model']}"
    KIND.setdefault((r["code"], r["attr"], r["kind"]), {"n_true": r["n_true"], "pos_ships": r["pos_ships"], "nonviol": r["nonviolation"]})[key] = \
        None if r.get("f1") is None else round(100 * r["f1"], 1)

# ── 배 수 (train/valid: 학습표 메타 · eval 정식/전체: ds_015 메타 · compare 메타) ──
pm = mt.get("positives_by_split") or {}
def ships_of(c):
    p = pm.get(c, {}) if isinstance(pm, dict) else {}
    tr = (p.get("ships") or {}).get("train"); va = (p.get("ships") or {}).get("valid")
    ev = ((mc["meta"].get("eval") or {}).get("positives_ships_primary") or {}).get(c)
    ea = (me.get("positives_truth_mmsi") or {}).get(c)
    return (tr, va, ev, ea)
SHIPS = {c: ships_of(c) for c in CODES}

# ── XGB gain (실제 모델) ───────────────────────────────────────────────
def gain(ver, code):
    rep = (repG if ver == "G" else repR).get(code, {})
    if not rep.get("trained") or not rep.get("model_file"):
        return {}
    p = OUT / f"models_{ver}" / rep["model_file"]
    if not p.exists():
        return {}
    b = xgb.Booster(); b.load_model(str(p))
    g = b.get_score(importance_type="total_gain"); s = sum(g.values()) or 1
    return {k: v / s for k, v in g.items()}
GAIN = {(v, c): gain(v, c) for v in ("G", "R") for c in CODES}

def thr(*names):
    return " · ".join(f"{n}={T[n]}" for n in names if n in T)

def thr_src(*names):
    return " / ".join(f"{n}: {SOURCES[n]['kind']}" for n in names if n in SOURCES)

# ── 코드별 손 설명 (한글 이름, 판정 정의 한 줄, 관련 문턱) — 결정 문서 §7 · A1 CHANGES §1 ──
DESC = {
 "UNAUTH_CONTROL_MSG": ("비인가 제어 메시지", "기지국 전용 메시지(4/16/20/22/23)의 주체가 선박 형식 MMSI 이거나 등록 목록 밖·관할 밖 국 — 결정적. 속성 sender_kind·ctrl_msg_type·ctrl_pattern(RESERVATION_SQUAT = Msg 4 없이 Msg 20 ≥ 3 프레임). 실해역도 판정", thr("reservation_min_frames")),
 "SPOOF_BASE_STATION": ("정식 국 사칭", "【룰 전담 — ML 판정 끔, 2026-10-30 사용자 결정】 사칭 대상이 정식 국 3곳뿐이라 학습·평가에 같은 MMSI 가 나와 ML 이 배울 수 없음. 등록 국(adjacent=1) MMSI 의 VDM 이 ① VDO 짝 없음 ② Msg 4 좌표 ≥ 2 km ③ Msg 20 드문 배치. VDO 없는 국(실해역 전부)은 VDO_NA = 대조 불가(위반 아님). 세기 근거는 ML 입력으로만", thr("vdo_tol_s", "station_pos_km", "m20_min_n", "m20_rare_max_count")),
 "SLOT_FLOOD": ("슬롯 홍수(DOS)", "위치 보고 간격 < 1.6 s(2 s − 지터 여유 20%) 비율 ≥ 0.5(60건 창) 또는 프레임당 위치 보고 > Rr 30 — SOG·상태 무관", thr("slot_flood_per_frame", "flood_dt_s", "flood_dt_tol", "flood_window", "flood_rate")),
 "INTERROGATION_FLOOD": ("질의 홍수(DOS)", "한 국의 프레임당 질의(6/10/12/15) > 2 — 질의 행만(응답 행은 피해자 국, 라벨 없음)", thr("interrogation_per_frame")),
 "REPORT_RATE_FAST": ("과속 보고(설정)", "자기 공칭 격자 밖 비율 ≥ 0.5 인 60건 창에서, 간격이 자기 공칭보다 빠른 다른 Table 1 주기(±20%)에 맞는 행", thr("table1_periods", "grid_dev", "ri_window", "ri_rate")),
 "REPORT_INTERVAL_OFFGRID": ("보고주기 격자 밖(설정)", "같은 창에서 어느 표 주기(자기 공칭 정수배·다른 주기)에도 안 맞는 행(±20%, 180 s 는 ±3 s)", thr("grid_dev", "grid_dev_180_s", "ri_window", "ri_rate")),
 "REPORT_RATE_SLOW": ("과소 보고(설정/송신기 약함)", "격자 위 정수배 k ≥ 2 비율 ≥ 0.5 인 창 → slow_kind: ENV_LOSS(M < 10 dB 이고 같은 칸·시간 다른 배도 < 10, 위반 아님) / TX_WEAK(배 단위: 창 전체 잔차 평균 ≤ −4 dB·≤ −2.5 SE·n ≥ 5, 칸·시간 환경 기준선 뺌) / CONFIRMED(M ≥ 10, p10 ≥ 1.5) / UNKNOWN(보류). 플래그는 CONFIRMED·TX_WEAK 만", thr("sig_margin_db", "ri_slow_p10", "txweak_se", "rssi_resid_db", "txweak_ship_min_n", "cell_deg")),
 "NAV_INPUT_INVALID": ("항해 입력 이상(설정)", "POS_DEFAULT(181/91) / SOG_NA(102.3) / STATUS_UNDEFINED(15) / STATUS_STUCK(0 인데 SOG < 0.5) 가 연속 ≥ 10 분·≥ 4 건(홍수 배 포함)", thr("nav_run_min", "nav_run_reports")),
 "SPOOF_POSITION_RSSI": ("위치 사칭(세기)", "모든 메시지 (보간) 위치 잔차 — (A) 24 h 절대 |m| ≥ 4 dB·2.5 SE·n ≥ 25 ∪ (B) 자기 중앙값 뺀 1 h 국소. ABSENT(60 분 창 다른 메시지 ≥ 3건인데 유효 위치 0건·좌표 기본값 공칭 3배 구간)는 확정. 송신기 약함 후보 제외. 실해역은 B 만(A 경로 미적용, 잠정)", thr("rssi_resid_db", "rssi_resid_se", "pos_rssi_window", "pos_rssi_local_window", "pos_rssi_min_n", "pos_rssi_abs_path", "absent_window_s", "absent_min_msgs", "pos_absent_factor")),
 "SPOOF_POSITION_JUMP": ("위치 사칭(점프)", "앵커(원래 궤적)에서 실제 거리 > v_max × Δt × 1.2 + ε(20/100 m, 정지 신고 300 m) 인 행. CLONE(먼·가까운 행이 한 프레임에 ≥ 3 연속) / TELEPORT(그 밖, 복귀 없이 30 분 넘으면 항적 불연속) / FROZEN(SOG ≥ 2 kn 인데 이동 < SOG×Δt×0.3 − ε 10건 연속)", thr("jump_speed_margin", "jump_eps_dgnss_m", "jump_eps_m", "jump_stopped_kn", "jump_anchor_swing_m", "jump_sog_cap_kn", "clone_min_frames", "frozen_factor", "frozen_min_sog_kn", "frozen_run", "jump_episode_max_s")),
 "SPOOF_STATIC_DATA": ("정적 정보 사칭", "(i) 한국 MID + 외국 ITU 접두 호출부호 (ii) 선명·치수 24 h 가짓수 ≥ 3(목적지 제외). 양성은 그 배의 위치 보고·Msg 5 전부", thr("static_callsign_min", "static_distinct_min", "static_change_window")),
 "ON_LAND": ("육상 송신", "항행 격자 밖 좌표가 그 배 좌표의 60% 넘게(스푸핑 판정 배 제외)", thr("land_ratio")),
 "CH_ALTERNATION_FAIL": ("채널 교대 실패", "유실 없는 쌍(간격 = 공칭 ±20%)이 같은 채널 — 배 단위 쌍 ≥ 20·비율 ≥ 0.3 이면 그 쌍의 두 행. Msg 22 단일 채널 지정 면제", thr("ch_pair_min", "ch_same_share", "grid_dev")),
 "SLOT_MAP_VIOLATION": ("슬롯 점유표 위반(오작동)", "UTC_SYNC_OFFSET(배 단위, 37.5 배수 비율 ≥ 0.3·n ≥ 20) > NUM_MISMATCH(행) > OFFSET_NOT_KEPT(예고 자리 미이행 ≥ 0.5, 다음 프레임 들림) > RESELECT_OUT_OF_SI(|offset − 2250| > 0.2·NI 비율 ≥ 0.25) > INTRUSION_VESSEL(앞 프레임에 다른 배가 time-out ≥ 1 로 예약한 칸에 나중에 끼어든 배 — 2026-10-30 사용자 정의) > INTRUSION_FATDMA(정식 국 Msg 20 예약 칸, 선박 위치 보고 전부)", thr("sync_unit", "sync_unit_tol", "sync_min_msgs", "sync_same_ratio", "promise_window", "promise_fail_rate", "reselect_dev_rel", "reselect_window", "reselect_rate")),
 "SLOT_TIMEOUT_BAD": ("time-out 이상(오작동)", "NOT_DECREMENTED(같은 슬롯 다음 프레임 time-out ≠ −1, 틀린 값 행만) · REINIT_OUT_OF_RANGE(direct: 예고 슬롯 행 time-out ∉ 3~7 / window: 40건 창 ≥3 비율 < 1/4 의 ≤2 행). 다음 프레임에 배가 들렸을 때만", thr("timeout_reinit_range", "timeout_window", "timeout_hi_min_share")),
}
assert set(DESC) == set(CODES), set(CODES) ^ set(DESC)

# ── 룰 판정 방식 (engines/threat/rules.py 본문에서 옮김) ──
# (대상 행, 판정 단위, 판정 절차, 문턱(값), 문턱 출처, 제외·오염 제거, 라벨이 붙는 행, 속성(kind), 근거 표준·문서)
RULEHOW = {
 "UNAUTH_CONTROL_MSG": ("VDM · Msg 4·16·20·22·23", "행(+배: 예약 점거)", "① 선박 형식 MMSI(≥ 1천만)의 기지국 전용 메시지 → SHIP_MMSI ② 기지국 형식인데 화이트리스트 없음·adjacent=0 → UNLISTED_STATION ③ 그 MMSI 가 Msg 4 를 0건 내고 Msg 20 을 ≥ 3 프레임 냈으면 Msg 20 행에 ctrl_pattern=RESERVATION_SQUAT", thr("reservation_min_frames"), thr_src("reservation_min_frames") + " / 주체 판정은 결정적(규격: 메시지 종류별 송신 주체)", "VDO(자기 송신 사본) 제외 · 화이트리스트 없으면 UNLISTED 꺼짐", "그 행 자체", "sender_kind · ctrl_msg_type · ctrl_pattern", "M.1371-6 §3.3.8 · 결정 문서 §1·§4 (실해역도 판정 — VDO 불필요)"),
 "SPOOF_BASE_STATION": ("VDM · 기지국 형식 MMSI · 화이트리스트 adjacent=1 국 · Msg 4·16·20·22·23", "행(근거별)", "세 근거 중 하나면 양성 — ① VDO 대조: 같은 국·같은 메시지 종류의 VDO 와 ±10 ms 짝 없음(그 국 VDO 가 있을 때만) ② Msg 4 좌표가 등록 좌표에서 ≥ 2 km ③ 그 국 Msg 20 ≥ 20건 중 ≤ 2건만 나온 배치(드문 배치). VDO 가 없는 국의 행은 VDO_NA(대조 불가) 표시", thr("vdo_tol_s", "station_pos_km", "m20_min_n", "m20_rare_max_count"), thr_src("vdo_tol_s", "station_pos_km", "m20_min_n", "m20_rare_max_count"), "UNAUTH_CONTROL_MSG 행 제외(주체 → 사칭 순) · 선박 형식 제외", "근거에 걸린 행만(배 전체 아님)", "sbs_basis {VDO, POS, M20 조합, VDO_NA}", "결정 문서 §1-1·§4 · 코디네이터 ④(배치 문턱 교체)"),
 "SLOT_FLOOD": ("위치 보고(1·2·3) · 선박 형식 · 수신소별", "프레임×국 / 60건 창", "① 그 국이 그 프레임에서 낸 위치 보고 수 > 30 → 그 프레임의 그 국 행 전부 ② 위치 보고 간격 < 1.6 s 비율이 60건 중심창에서 ≥ 0.5 → 그 창의 위치 보고 행. 채널 합산", thr("slot_flood_per_frame", "flood_dt_s", "flood_dt_tol", "flood_window", "flood_rate"), thr_src("slot_flood_per_frame", "flood_dt_s", "flood_dt_tol", "flood_window", "flood_rate"), "— (가장 먼저 — 다른 룰의 제외 집합을 만든다)", "홍수 프레임의 그 국 행 · 창 안 위치 보고 행", "—", "M.1371-6 Table 1 최단 2 s → Rr 30 · 결정 문서 §2 · A2 12-4(지터 여유 1.6 s)"),
 "INTERROGATION_FLOOD": ("질의 Msg 6·10·12·15 · VDM", "프레임×국", "한 국이 한 프레임에 보낸 질의 수 > 2 → 그 (국, 프레임)의 질의 행 양성. 응답 행은 라벨하지 않는다(피해자 국)", thr("interrogation_per_frame"), thr_src("interrogation_per_frame"), "홍수 행 제외", "질의 행", "—", "결정 문서 §2 (응답 행 라벨 제거 — B 가 ds_012~ 생성기에서도 뺌)"),
 "REPORT_RATE_FAST": ("위치 보고(1·2·3) · 선박 형식 · 수신소별 · 홍수 배 제외", "행 이동창(60건)", "① 공칭 = Table 1(status·SOG·변침; 상태 15 → 항행 중, SOG 미상 → 10 s) ② 간격이 자기 공칭 정수배 ±20% 가 아니고 ≥ 1.6 s 면 '격자 밖' ③ 격자 밖 비율 ≥ 0.5 인 창 안에서 간격이 자기 공칭보다 빠른 다른 Table 1 주기(±20%)에 맞는 행 → FAST", thr("table1_periods", "grid_dev", "ri_window", "ri_rate", "flood_dt_s", "flood_dt_tol"), thr_src("table1_periods", "grid_dev", "ri_window", "ri_rate"), "Msg 2 할당 구간(Msg 2 행·그 다음 행)·30 분 넘는 공백·첫 행은 증거에서 뺌(exempt) · 홍수 배 제외", "창 조건 충족 + 다른 주기에 맞는 행", "—", "M.1371-6 Table 1 · 결정 문서 §2 · 코디네이터 ⑧"),
 "REPORT_INTERVAL_OFFGRID": ("위와 같음", "행 이동창(60건)", "같은 '격자 밖 창' 안에서 자기 공칭 정수배에도 다른 표 주기에도 안 맞는 행 → OFFGRID (FAST 가 아닌 행만)", thr("grid_dev", "grid_dev_180_s", "ri_window", "ri_rate"), thr_src("grid_dev", "grid_dev_180_s", "ri_window", "ri_rate"), "위와 같음", "창 조건 충족 + 어느 주기에도 안 맞는 행", "—", "결정 문서 §2"),
 "REPORT_RATE_SLOW": ("위와 같음", "행 이동창(60건) + 칸(0.01°)×시간", "① 격자 위 정수배 k ≥ 2 비율 ≥ 0.5 인 창 ② 신호 여유 M = 행 RSSI − 같은 수신소·채널·프레임 잡음층(다른 배 RSSI−SNR 중앙값) ③ ENV_LOSS: 창 평균 M < 10 이고 같은 칸·시간 다른 배 M 중앙값 < 10 / TX_WEAK: 배 단위 — 창 전체 위치 보고 잔차 평균(칸·시간 환경 기준선 뺌) ≤ −4 dB 이고 ≤ −2.5 SE, n ≥ 5 (2026-10-28 A4) / CONFIRMED: M ≥ 10 이고 창 p10 ≥ 1.5 / UNKNOWN: 그 밖. 플래그는 CONFIRMED·TX_WEAK", thr("sig_margin_db", "sig_margin_min_n", "ri_slow_p10", "txweak_se", "rssi_resid_db", "txweak_ship_min_n", "cell_deg"), thr_src("sig_margin_db", "ri_slow_p10", "txweak_se", "rssi_resid_db", "txweak_ship_min_n", "cell_deg"), "FAST·OFFGRID 행 제외(가족 배타) · exempt · 홍수 배 제외. 지배 배수 몫·창 SNR 15 는 룰 조건에서 뺌(생성 분포)", "창 조건 충족 행 중 CONFIRMED·TX_WEAK", "slow_kind {ENV_LOSS, TX_WEAK, CONFIRMED, UNKNOWN}", "결정 문서 §2-1 · 코디네이터 ② · ENV_LOSS 정답 창 = manifest WEAK 유실"),
 "NAV_INPUT_INVALID": ("위치 보고(1·2·3) · 선박 형식 (홍수 배 포함, 2026-10-28)", "배 연속 구간", "네 조건이 연속 ≥ 10 분이고 ≥ 4 건이면 그 구간 행 — 우선순위 POS_DEFAULT(좌표 181/91) > SOG_NA(102.3) > STATUS_UNDEFINED(15) > STATUS_STUCK(상태 0 인데 SOG < 0.5)", thr("nav_run_min", "nav_run_reports"), thr_src("nav_run_min", "nav_run_reports"), "홍수 배 제외", "지속 구간의 행", "nav_input_kind 4종", "결정 문서 §3 · B 생성기 NavInputFix(정상 배 정정)·히스테리시스"),
 "SPOOF_POSITION_RSSI": ("모든 VDM(위치 보고 + 보간 가능한 다른 메시지) · 선박 형식 · 수신소 1", "배×시간창", "① 위치: 위치 보고는 자기 좌표, 그 밖(5·6·8·12…)은 앞뒤 위치 보고(≤ 10 분) 시간 보간 ② 잔차 = 관측 RSSI − 기대 RSSI(이 벌 선박 보고로 적합한 거리 모델, 홍수 배 제외) ③ 송신기 약함 후보(24 h 평균 < 0 · 기울기 |b| ≤ 5 · 표준편차 ≤ 12)는 뺌 ④ (A) 24 h 중심창 평균 |m| ≥ 4 dB·≥ 2.5 SE·n ≥ 25 (B) 자기 중앙값 뺀 1 h 창 같은 문턱 ⑤ ABSENT: 60 분 창에 다른 메시지 ≥ 3건인데 유효 위치 보고 0건, 또는 좌표 기본값 행이 공칭 3배 넘게 이어진 구간 → 확정", thr("rssi_resid_db", "rssi_resid_se", "pos_rssi_window", "pos_rssi_local_window", "pos_rssi_min_n", "pos_rssi_abs_path", "txweak_slope_db", "txweak_resid_std_db", "interp_max_gap_s", "absent_window_s", "absent_min_msgs", "pos_absent_factor"), thr_src("rssi_resid_db", "rssi_resid_se", "pos_rssi_window", "pos_rssi_local_window", "pos_rssi_min_n", "pos_rssi_abs_path", "txweak_slope_db", "txweak_resid_std_db", "absent_window_s", "absent_min_msgs", "pos_absent_factor"), "홍수 배·점프 행 제외 · 주체가 가려진 행(UNAUTH·질의 홍수 질의 행)엔 ABSENT 안 붙임 · 실해역은 (A) 끔(배별 세기 편차, 잠정)", "창 조건을 넘는 행 · ABSENT 행", "pos_kind {REPORT, INTERP, ABSENT} · group_kind(feature 만)", "결정 문서 §5-2 · 코디네이터 ①·⑦ · A2 12-1(실해역 B 경로만)"),
 "SPOOF_POSITION_JUMP": ("위치 보고(1·2·3) · 선박 형식 · 좌표 있음 · 홍수 배 프레임당 1점", "배→행", "① 앵커(원래 궤적)와 다음 좌표 있는 보고의 실제 거리 ② 허용 = v_max(두 SOG 중 큰 값; 둘 다 < 0.5 kn 이면 0.5) × Δt × 1.2 + ε(두 점 정확도 1 이면 20 m, 아니면 100 m; 정지 신고는 max(ε, 300 m)) ③ 실제 > 허용이면 '먼 행' ④ 먼 행과 가까운 행이 한 프레임에 함께 ≥ 3 프레임 연속 → CLONE, 그 밖 → TELEPORT(복귀 없이 30 분 넘으면 재앵커·라벨 없음) ⑤ FROZEN: SOG ≥ 2 kn 인데 이동 < SOG×Δt×0.3 − ε 가 10건 연속. SOG 없음 → 짝 SOG → 60 kn 상한", thr("jump_speed_margin", "jump_eps_dgnss_m", "jump_eps_m", "jump_stopped_kn", "jump_anchor_swing_m", "jump_sog_cap_kn", "jump_episode_max_s", "clone_min_frames", "frozen_factor", "frozen_min_sog_kn", "frozen_run"), thr_src("jump_speed_margin", "jump_eps_dgnss_m", "jump_eps_m", "jump_stopped_kn", "jump_anchor_swing_m", "jump_sog_cap_kn", "jump_episode_max_s", "clone_min_frames", "frozen_factor"), "좌표 없는 보고는 건너뜀(공칭 3배 넘으면 앵커 폐기·재출현) · 홍수 배 프레임당 1점", "앵커에서 벗어난 행만(복귀 행 제외)", "jump_kind {CLONE, TELEPORT, FROZEN}", "결정 문서 §5-4 · 코디네이터 ⑥ · M.1371 정확도 비트"),
 "SPOOF_STATIC_DATA": ("Msg 5 로 판정 → 위치 보고·Msg 5 에 라벨 · 선박 형식", "배", "(i) 한국 MID(440·441)인데 호출부호가 다른 나라 ITU 접두(정규형 4~7자)로 시작 ≥ 1건 (ii) 첫 Msg 5 부터 24 h 칸 안에서 선명 또는 치수의 가짓수 ≥ 3(빈 값·치수 0 제외, 목적지는 제외)", thr("static_callsign_min", "static_distinct_min", "static_change_window"), thr_src("static_callsign_min", "static_distinct_min", "static_change_window"), "비정규 호출부호는 보지 않음", "그 배의 위치 보고·Msg 5 전부", "—", "ITU 호출부호 배정표 · 코디네이터 ⑤(가짓수 3·목적지 제외)"),
 "ON_LAND": ("위치 보고(1·2·3) · 선박 형식 · 좌표 있음", "배→행", "좌표가 항행 격자 밖인 행 비율 > 0.6 인 배의 격자 밖 행", thr("land_ratio"), thr_src("land_ratio"), "홍수 배·스푸핑(점프·세기) 판정 배 제외", "격자 밖 행", "—", "engines/threat/geo.py 격자 · 결정 문서 §5-3(그대로)"),
 "CH_ALTERNATION_FAIL": ("위치 보고(1·2·3) · 채널 A/B · 선박 형식", "배 → 쌍", "① 연속 두 보고의 간격이 공칭 ±20%(k = 1, 격자 위, exempt 아님) = '유실 없는 쌍' ② 같은 채널이면 그 쌍은 위반 ③ 배 단위 유실 없는 쌍 ≥ 20 중 같은 채널 비율 ≥ 0.3 이면 그 배의 같은 채널 쌍 두 행", thr("ch_pair_min", "ch_same_share", "grid_dev"), thr_src("ch_pair_min", "ch_same_share", "grid_dev"), "수신된 Msg 22 로 한 채널 지정받은 배 면제 · 홍수 배 제외", "같은 채널 쌍의 두 행", "—", "M.1371-6 §A2-3.1.4 채널 교대 · 결정 문서 §5-1(6 프레임 문턱 삭제)"),
 "SLOT_MAP_VIOLATION": ("SOTDMA 위치 보고(Msg 1·2) · 슬롯·통신상태 있음 · 홍수 배 제외", "배 / 행 / 창 / 이벤트", "우선순위대로 kind 하나 — ① UTC_SYNC_OFFSET: time-out 2·4·6 의 sub message(슬롯 번호) ≠ 실제 슬롯인 차가 37.5 배수(±4 슬롯)인 비율 ≥ 0.3(n ≥ 20) → 그 배의 위치 보고 전부 ② NUM_MISMATCH: 위가 설명 못 하는 불일치 행 ③ OFFSET_NOT_KEPT: time-out 0 이 예고한 (슬롯+offset) 자리에 다음 프레임에 안 왔는데 배는 들림 — 예고 10건 창 미이행 ≥ 0.5 ④ RESELECT_OUT_OF_SI: |offset − 2250| > 0.2·NI(NI = 2250/프레임당 슬롯 수 중앙값) 비율이 t0 16건 창에서 ≥ 0.25 → 창 안 t0 행 ⑤ INTRUSION_VESSEL: 다른 배가 time-out T(≥ 1)로 선언한 (채널, 슬롯)을 T 프레임 안에 씀 — 두 배가 모두 선언했으면 나중에 점유를 시작한 쪽이 침범(2026-10-30) ⑥ INTRUSION_FATDMA: 정식 국 Msg 20 예약(송신 슬롯 기준 상대 offset·timeout 분) — 선박 위치 보고(Msg 1·2·3) 전부, 홍수 배 포함(fatdma_all_pos, 2026-10-30)", thr("sync_unit", "sync_unit_tol", "sync_min_msgs", "sync_same_ratio", "promise_window", "promise_fail_rate", "reselect_dev_rel", "reselect_window", "reselect_rate"), thr_src("sync_unit", "sync_unit_tol", "sync_min_msgs", "sync_same_ratio", "promise_window", "promise_fail_rate", "reselect_dev_rel", "reselect_window", "reselect_rate"), "홍수 배 제외 · 다음 프레임에 안 들린 경우는 판정 안 함(ENV_LOSS 후보)", "kind 별(배 전부 / 불일치 행 / 미이행 행 / t0 행 / 침범 행)", "slot_map_kind 6종", "M.1371-6 §3.3.7.2.2(37.5) · §A2-3.3.1.2(SI) · Msg 20 · 결정 문서 §6 · 코디네이터 ⑩ · 단일 수신소 한계(INTRUSION_VESSEL)"),
 "SLOT_TIMEOUT_BAD": ("SOTDMA 위치 보고(Msg 1·2) · time-out·슬롯 있음 · 홍수 배 제외", "행(다음 프레임 대조) / 40건 창", "① NOT_DECREMENTED: 같은 (수신소, 배, 채널, 슬롯)에서 바로 다음 프레임에 들렸는데 time-out ≠ 직전 − 1 → 틀린 값 행(둘째 행부터) ② REINIT_OUT_OF_RANGE direct: time-out 0 이 예고한 다음 프레임 슬롯에 왔는데 그 행 time-out ∉ 3~7 ③ window(보완): 40건 창의 time-out ≥ 3 비율 < 1/4 인 창의 time-out ≤ 2 행", thr("timeout_reinit_range", "timeout_window", "timeout_hi_min_share"), thr_src("timeout_reinit_range", "timeout_window", "timeout_hi_min_share"), "다음 프레임에 안 들린 행은 판정 안 함(ENV_LOSS 후보) · 홍수 배 제외", "틀린 값 행 / 예고 슬롯 행 / 창 안 ≤2 행", "slot_timeout_kind 2종 · slot_timeout_basis {direct, window}", "M.1371-6 Table 16(3~7) · 결정 문서 §6 · 코디네이터 ⑨"),
}
assert set(RULEHOW) == set(CODES), set(CODES) ^ set(RULEHOW)

# ── 90 미만 이유 (CHANGES §5 — 채점 뒤 손으로 옮김: 갈래, 데이터로 본 이유, 필요한 것) ──
WHY_FILE = OUT / f"why_{EVAL_NAME.replace('_', '')}.json"
WHY = json.load(open(WHY_FILE, encoding="utf-8")) if WHY_FILE.exists() else {}

# 정답 라벨(생성기) — 별칭 표에서 코드별로 모은다
TRUTH_LABELS = {}
for lab, (code, at) in LABEL_TO_CODE.items():
    TRUTH_LABELS.setdefault(code, []).append(lab + (f"({','.join(f'{k}={v}' for k, v in at.items())})" if at else ""))

# ── 스타일 ────────────────────────────────────────────────────────────
H = Font(bold=True, color="FFFFFF"); HF = PatternFill("solid", fgColor="305496")
WRAP = Alignment(wrap_text=True, vertical="top"); CEN = Alignment(horizontal="center", vertical="center")
thin = Side(style="thin", color="BFBFBF"); BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
F_HAND = PatternFill("solid", fgColor="C6E0B4"); F_ADD = PatternFill("solid", fgColor="FFE699")
F_LOW = PatternFill("solid", fgColor="F8CBAD"); F_KNN = PatternFill("solid", fgColor="BDD7EE"); F_SHIP = PatternFill("solid", fgColor="E7E6E6")
F_NV = PatternFill("solid", fgColor="EDEDED")


def header(ws, row, cols, widths=None):
    for j, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=j, value=c); cell.font = H; cell.fill = HF
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center"); cell.border = BOX
    if widths:
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w


def put(ws, row, vals, fills=None):
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=row, column=j, value=v); c.alignment = WRAP; c.border = BOX
        if fills and fills.get(j):
            c.fill = fills[j]


wb = Workbook()
selm = cfg["selection"]["meta"]
tr_ships = (mt.get("ships_by_split") or {})
ev_meta = mc["meta"].get("eval") or {}
avg = {}
for key in ("rule", "G_xgb", "G_knn", "R_xgb", "R_knn"):
    vals = [f1[c][key] for c in CODES if f1[c].get(key) is not None]
    avg[key] = (round(sum(vals) / len(vals), 1) if vals else None, sum(1 for v in vals if v >= 90), len(vals))

# ═══ 1. 개요 ═══════════════════════════════════════════════════════════
ws = wb.active; ws.title = "개요"
ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 120
rows = [
 ("문서", f"ML 입력(feature) 검토표 — {datetime.date.today()} (15코드 · 최신 학습 모델 기준, 커밋 {mc['meta'].get('commit')}). 목적: 15코드가 무엇을 잡는지([코드 한눈에]), 룰이 어떻게 판정하는지, 입력이 어떻게 들어갔는지 확인하는 원본 자료"),
 ("학습 데이터", f"{'·'.join(TRAIN_RUNS)} 합친 학습표 {mt.get('rows'):,}행 (train {tr_ships.get('train')}척 / valid {tr_ships.get('valid')}척, 항적 가족 단위 분할). 수신소 1(부산) VDM 메시지 1건 = 1행. 옛 벌은 라벨 정의·생성 규칙이 달라 섞지 않음"),
 ("평가 데이터", f"{EVAL_NAME} — 정식 채점 = 평가쪽 가족(B)+가짜 주체(F)+정식 국(S) {ev_meta.get('ships')}척 {ev_meta.get('rows'):,}행 (전체 {ev_meta.get('ships_in_table')}척). 시험지 채점 {N_SCORED}회(원장 eval_scoring_log.jsonl, eval_truth={EVAL_NAME})"),
 ("코드 수", f"{len(CODES)}개 — 2026-10-09 재정의(29 → 15, docs/datagen/2026-10-09-feature-review-decisions.md §7). 목록의 한 곳: src/aisint/risk/threats.py ml_codes(). 동결 룰베이스 EVENT9 는 학습 목표가 아니라 참고 열"),
 ("정답 라벨", "생성기 정답지(anomaly_types) → scripts/datagen/label_alias.py 별칭 표로 15코드 + 속성(kind). 라벨이 같은 쌍은 없다(29→15 에서 해소). REPORT_RATE_SLOW 의 ENV_LOSS 정답 창은 manifest WEAK 유실로 만든다(위반 아님)"),
 ("모델", f"버전 G = 정답 학습 / 버전 R = 룰 판정 학습. XGBoost 코드별 이진 모델 15개(코드마다 feature 목록 다름) · kNN 15코드 공통 거리 공간(feature {len(knn_kept)}개, k7 코사인, Unknown 관문 p99{' + 코드별 관문' if (mc['meta'].get('versions') or {}).get('G', {}).get('knn_code_gate') else ''}) · 룰 = 위협 엔진 15코드"),
 ("feature 후보", f"{len(FEATS)}개 (scripts/datagen/ml_features.py FEATURES). † = log1p 저장, ▶ = 전방 feature(dt_next 계열 — 다음 보고 도착 후 확정, 실시간 즉시 판정 아님)"),
 ("XGB 입력 결정 방식", f"① 손 목록(XGB_PER_CODE, 코드 정의에서 끌어낸 feature + '왜 필요한가') ② SHAP '더하기': 후보에서 배 단위 상수 feature(SHIP_LEVEL + 측정 상수)를 뺀 {selm.get('pool_size')}개를 TreeSHAP 순위로 상위 k 를 더해 보고, 벌 교차표({selm.get('decision_table')}) valid F1 이 손 목록보다 +{selm.get('add_gain', 0.005) * 100:.1f}%p 넘게 오를 때만 채택 ③ 이상치 절단은 valid F1 이 좋아질 때만. 버전 R 도 같은 feature 목록"),
 ("kNN 입력", f"KNN_COMMON {len(cfg['knn'])}개 → {'SHAP 추가 합집합 채택 ' + str(len(knn_kept)) + '개' if cfg['selection']['knn'].get('adopted') else '그대로 ' + str(len(knn_kept)) + '개'}"),
 ("금지 feature", "mmsi 자체 · 룰/위협 엔진 판정값 · 정답 열 · 속성(kind) 열 · code_primary · run/ship_family/track_mmsi(벌·가족 지문). check_features() 가 어기면 멈춤"),
 (f"{EVAL_NAME} 평균 F1", " · ".join(f"{k} {v[0]} (90 이상 {v[1]}/{v[2]})" for k, v in avg.items())),
 ("시트 안내", "[코드 한눈에] 초심자용 — 무엇을 잡나·예·회차별 F1·남은 과제 / [요약] 코드별 한 줄 / [코드별 설명] 코드 정의·문턱·배 수·F1·속성(kind)별 F1·90 미만 이유 / [룰 판정 방식] 위협 엔진 15코드가 어떤 행을 어떤 단계·문턱으로 판정하고 무엇을 빼고 어디에 라벨을 붙이는지 / [코드별 입력 상세] (코드, feature) 한 줄씩 — 손 목록/SHAP 추가, 이유, SHAP 몫, 실제 모델 gain 몫(G·R), kNN 포함 / [입력 매트릭스] feature × 코드 / [입력 매트릭스(gain%)] 실제 G 모델 total_gain 비율"),
 ("색", "초록 = 손 목록 · 노랑 = SHAP 추가 · 파랑 = kNN 공통 · 회색 = 배 단위 feature(더하기 금지) · 주황 = F1 90 미만 · 연회색 = 위반 아닌 갈래"),
 ("수정할 때", "손 목록은 ml_features.py XGB_PER_CODE, kNN 은 KNN_COMMON. 바꾸면 select_features.py → cv_eval.py(가족 4겹 OOF)로 판단 → train_ml/train_knn --refit-all. 평가 벌 재채점은 원장에 사유 필수"),
]
header(ws, 1, ["항목", "내용"])
for i, (k, v) in enumerate(rows, 2):
    put(ws, i, [k, v]); ws.cell(row=i, column=1).font = Font(bold=True)
ws.freeze_panes = "A2"


# ═══ 0b. 코드 한눈에 (초심자용 — 무엇을 잡나·예·회차별 F1·지금 상태) ═════════════
# (무엇을 잡나, 쉬운 예, 왜 위험한가) — 손으로 쓴 설명. 회차별 F1 은 model_compare.json 백업에서 읽는다
PLAIN = {
 "UNAUTH_CONTROL_MSG": ("기지국만 보낼 수 있는 제어 메시지를 허가 없는 송신자가 보냄", "일반 선박 번호로 '이 시간 칸은 내가 예약한다'(Msg 20)를 방송", "주변 배들의 송신 칸·채널을 마음대로 바꿀 수 있다"),
 "SPOOF_BASE_STATION": ("정식 기지국의 번호를 다른 송신기가 흉내 냄", "부산 기지국 번호로 엉뚱한 위치에서 기지국 메시지를 보냄", "가짜 기지국이 진짜처럼 시간·예약 정보를 퍼뜨린다"),
 "SLOT_FLOOD": ("한 송신기가 시간 칸(슬롯)을 비정상적으로 많이 차지", "1분에 30번 넘게 위치를 보냄(표준 최대 30)", "다른 배가 쓸 칸이 없어져 통신이 막힌다(DOS)"),
 "INTERROGATION_FLOOD": ("다른 배에 '정보 보내라'는 질의를 지나치게 많이 보냄", "한 국이 1분에 질의를 3번 넘게 보냄", "응답이 쏟아져 채널이 막힌다(DOS)"),
 "REPORT_RATE_FAST": ("배 상태에 비해 위치를 너무 자주 보냄(설정 잘못)", "10초마다 보내면 되는 배가 2초마다 보냄", "채널을 낭비해 혼잡을 만든다"),
 "REPORT_INTERVAL_OFFGRID": ("표준에 없는 간격으로 위치를 보냄(설정·장비 이상)", "10초 배가 7.3초 같은 어느 표준 주기에도 안 맞는 간격으로 보냄", "장비 시계·설정이 깨졌다는 신호"),
 "REPORT_RATE_SLOW": ("배 상태에 비해 위치를 너무 드물게 보냄", "10초마다 보내야 하는 배가 30초마다 들림(송신기 약함 포함)", "관제가 배 위치를 늦게·띄엄띄엄 본다"),
 "NAV_INPUT_INVALID": ("항해 정보 입력값이 실제와 다름", "정박 중인데 '항해 중'으로 고정, 좌표가 기본값(91/181)", "관제 화면에 배 상태가 틀리게 나온다"),
 "SPOOF_POSITION_RSSI": ("신고한 위치와 신호 세기가 맞지 않음(위치 사칭)", "100 km 밖이라 신고했는데 세기는 5 km 거리만큼 셈", "실제와 다른 곳에 있는 척한다"),
 "SPOOF_POSITION_JUMP": ("물리적으로 불가능하게 위치가 튐", "10노트 배가 1분 만에 30 km 이동 / 같은 번호가 두 곳에 동시에", "위치 조작·복제 송신기"),
 "SPOOF_STATIC_DATA": ("배 이름·크기·호출부호 같은 고정 정보가 모순", "한국 배인데 다른 나라 호출부호, 하루에 이름이 세 번 바뀜", "신원 위장"),
 "ON_LAND": ("배가 육지 위에 있다고 신고", "위치 대부분이 산·시내 좌표", "육상 송신기(가짜) 또는 GPS 고장"),
 "CH_ALTERNATION_FAIL": ("A·B 두 채널을 번갈아 쓰지 않고 한 채널만 씀", "유실 없는 연속 보고가 계속 같은 채널", "한 채널이 막히면 그 배가 사라진다"),
 "SLOT_MAP_VIOLATION": ("시간 칸 예약 규칙을 어김(남의 칸 침범 포함)", "예고한 칸에 안 오거나, 다른 배가 예약한 칸에 끼어듦", "충돌로 두 배의 메시지가 모두 깨질 수 있다"),
 "SLOT_TIMEOUT_BAD": ("칸 예약 남은 시간(time-out) 숫자가 규칙대로 줄지 않음", "3→2→1 이어야 하는데 3→3→3", "장비 펌웨어 이상 — 다른 배가 칸을 잘못 판단한다"),
}
assert set(PLAIN) == set(CODES), set(CODES) ^ set(PLAIN)

def _f1_hist(path):
    if not path.exists():
        return {}
    m = json.load(open(path, encoding="utf-8")); out = {}
    for r_ in m["rows"]:
        key = "rule" if r_["model"] == "rule" else f"{r_['version']}_{r_['model']}"
        if key in ("rule", "G_xgb") and (r_["code"], key) not in out:
            out[(r_["code"], key)] = None if (not r_.get("trained", True) or r_.get("f1") is None) else round(100 * r_["f1"], 1)
    return {"name": (m["meta"].get("eval") or {}).get("truth"), "f1": out}
HIST = [h for h in (_f1_hist(OUT / "_backup_20261029" / "model_compare.json"), _f1_hist(OUT / "_backup_20261030" / "model_compare.json")) if h and h["name"] != EVAL_NAME]

ws0 = wb.create_sheet("코드 한눈에", 1)
hn = [h["name"] for h in HIST]
cols = ["코드", "한글 이름", "위협(G1181)", "무엇을 잡나", "쉬운 예", "왜 위험한가", "누가 판정하나",
        *[f"{n} 룰" for n in hn], f"{EVAL_NAME} 룰", *[f"{n} G XGB" for n in hn], f"{EVAL_NAME} G XGB", f"{EVAL_NAME} G kNN", "지금 상태 · 남은 과제"]
header(ws0, 1, cols, [28, 20, 22, 40, 44, 34, 18, *[9] * len(hn), 9, *[9] * len(hn), 9, 9, 60])
for i, c in enumerate(CODES, 2):
    t = TH.threat_of(c); v = f1[c]; why = WHY.get(c) or ["", "", ""]
    tt = f"{t.rank} {t.title} (영향 {t.impact})" if t else "—"
    who = "룰 전담 (ML 끔)" if c in RULE_ONLY else "룰 + ML(XGB·kNN)"
    gx = v.get("G_xgb"); low = [x for x in (v.get("rule"), gx) if x is not None and x < 90]
    state = (f"{why[0]} — 필요: {why[2]}" if why[0] else ("90 이상 — 남은 과제 없음" if not low else "")) if c not in RULE_ONLY else \
            f"룰 {v.get('rule')} — 사칭 대상이 정식 국 3곳뿐이라 ML 이 배울 재료가 없음(2026-10-30 결정)"
    vals = [c, DESC[c][0], tt, *PLAIN[c], who,
            *[h["f1"].get((c, "rule")) for h in HIST], v.get("rule"),
            *[h["f1"].get((c, "G_xgb")) for h in HIST], gx, v.get("G_knn"), state]
    nh = len(hn); score_cols = range(8, 8 + 2 * (nh + 1) + 1)
    fills = {j: F_LOW for j in score_cols if isinstance(vals[j - 1], (int, float)) and vals[j - 1] < 90}
    put(ws0, i, vals, fills)
n_vde = 0
if VDE:
    VDE_DOC = json.load(open(OUT / "vde" / "model_compare_vde.json", encoding="utf-8"))
    VDE_PLAIN = {
     "VDE_NO_ALLOC": ("자원 할당(#4)을 받지 않고 데이터 조각(#74~76)을 보냄", "요청(#90)도 할당(#4)도 없이 조각부터 / 거절(LC 255)·무응답인데 조각", "남의 데이터 칸을 깨뜨린다"),
     "VDE_RR_FLOOD": ("자원 요청(#90)을 규칙보다 자주·많이 보냄", "7초도 안 기다리고 다시 요청 / 응답 없는데 5번 넘게 요청", "요청 칸(RAC)이 막혀 다른 배가 요청을 못 한다(DOS)"),
     "VDE_SLOT_MISUSE": ("칸(슬롯) 기능에 맞지 않는 송신 국·메시지", "선박이 게시판 칸(BBSC)·해안국 칸(ASC)에 송신 / 할당 직후 데이터 칸에 요청", "칸 배치가 깨져 충돌이 난다"),
     "VDE_BB_INVALID": ("해안국 게시판(#20~22)이 무효", "유효 기간이 지난 게시판 / 시작 시각이 60분보다 오래됨 / 크기가 필드로 계산한 값과 다름", "배들이 틀린 칸 배치를 따른다"),
     "VDE_SHORE_SPOOF": ("해안국 전용 메시지를 가짜 송신기가 해안국 번호로 보냄", "목록에 없는 해안국 번호 / 수신 범위 밖 국 번호 / 거리에 비해 너무 센 신호 / 송신 기록에 없는 패킷", "가짜 해안국이 할당·게시판을 퍼뜨린다"),
    }
    for j, r_ in enumerate(VDE_DOC["codes"]):
        i = len(CODES) + 2 + j
        rule_, gx, gk = (r_.get(k, {}).get("f1") for k in ("룰", "G XGB", "G kNN"))
        pc = lambda v: None if v is None else round(100 * v, 1)
        low = [x for x in (rule_, gx, gk) if x is not None and x < 0.85]
        state = ("85 이상 — " if not low else "85 미만 있음 — ") + f"정답 {r_['actual']:,}행 · 송신원 {r_['senders']} (VDE 층, 행 = 패킷) · 자세히 [VDE 5코드] 시트"
        vals = [r_["code"], VDE_PLAIN[r_["code"]][0][:20], "VDE-TER (2026-11-06 신설)", *VDE_PLAIN[r_["code"]], "룰 + ML(XGB·kNN)",
                *[None for _ in hn], pc(rule_), *[None for _ in hn], pc(gx), pc(gk), state]
        nh = len(hn); score_cols = range(8, 8 + 2 * (nh + 1) + 1)
        fills = {k: F_LOW for k in score_cols if isinstance(vals[k - 1], (int, float)) and vals[k - 1] < 90}
        put(ws0, i, vals, fills)
        n_vde += 1
ws0.freeze_panes = "C2"; ws0.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1+n_vde}"
r0 = len(CODES) + n_vde + 3
for k, s_ in enumerate([
    "읽는 법",
    "F1 = 놓친 것(놓침)과 잘못 잡은 것(오경보)을 함께 본 점수(0~100). 90 이상이면 잘 잡는다. 주황 칸 = 90 미만",
    "룰 = 사람이 정한 규칙으로 판정 · G XGB = 정답을 보고 배운 XGBoost · G kNN = 정답을 보고 배운 '비슷한 배 찾기'",
    f"회차: {' → '.join(hn + [EVAL_NAME])} (평가 벌마다 1회만 채점). 회차 사이에 생성기 정답 규칙과 룰이 바뀌어 같은 데이터 비교는 아니다",
    "빈 칸 = 그 회차에 해당 판정기가 없음(룰 전담 등)"]):
    cc = ws0.cell(row=r0 + k, column=1, value=s_)
    if k == 0:
        cc.font = Font(bold=True)

# ═══ 1b. 요약 ══════════════════════════════════════════════════════════
ws2 = wb.create_sheet("요약")
cols = ["코드", "한글", "위협", "손 목록", "SHAP 추가", "최종 XGB", "절단", "룰", "G XGB", "G kNN", "R XGB", "R kNN", "90 미만 갈래"]
header(ws2, 1, cols, [28, 24, 22, 9, 9, 9, 7, 8, 8, 8, 8, 8, 20])
for i, c in enumerate(CODES, 2):
    s = sel.get(c, {}); t = TH.threat_of(c)
    tt = f"{t.rank} {t.title}" + (" (잠정)" if c in TH.PROVISIONAL_CODES else "") if t else "—"
    v = f1[c]
    vals = [c, DESC[c][0], tt, len(s.get("hand", [])), len(s.get("added", [])), len(s.get("kept", [])), "○" if (s.get("winsorize") or {}).get("adopted") else "",
            v.get("rule"), v.get("G_xgb"), v.get("G_knn"), v.get("R_xgb"), v.get("R_knn"), (WHY.get(c) or [""])[0]]
    fills = {j: F_LOW for j in range(8, 13) if vals[j - 1] is not None and vals[j - 1] < 90}
    put(ws2, i, vals, fills)
ws2.freeze_panes = "B2"; ws2.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"

# ═══ 2. 코드별 설명 ════════════════════════════════════════════════════
ws = wb.create_sheet("코드별 설명")
cols = ["코드", "한글 이름", "위협(G1181)", "정답 라벨(생성기 → 별칭)", "속성(kind) 열", "판정 정의(룰)", "관련 문턱(값)",
        "양성 배 train", "valid", "eval 정식(B+F)", "eval 전체", "XGB 손 목록 수", "SHAP 추가 수", "최종 XGB feature 수", "SHAP 추가 feature",
        "valid F1 손→채택(교차표)", "G XGB 임계", "G 트리 수", "R XGB 임계", "R 트리 수",
        f"{EVAL_NAME} 룰", "G XGB", "G kNN", "R XGB", "R kNN", "속성(kind)별 F1 (룰 / G XGB / G kNN)", "90 미만 갈래", "데이터로 본 이유", "필요한 것"]
header(ws, 1, cols, [28, 22, 18, 36, 20, 56, 44, 7, 7, 8, 7, 7, 7, 8, 40, 14, 7, 7, 7, 7, 7, 7, 7, 7, 7, 46, 16, 70, 50])
for i, c in enumerate(CODES, 2):
    s = sel.get(c, {}); t = TH.threat_of(c); g = repG.get(c, {}); rr = repR.get(c, {}); v = f1[c]
    tt = f"{t.rank} {t.title} (영향 {t.impact})" + (" 잠정" if c in TH.PROVISIONAL_CODES else "") if t else "—"
    why = WHY.get(c) or ["", "", ""]
    fh, fk = s.get("f1_hand"), s.get("f1_final")
    kl = "; ".join(f"{a}={k}{'(위반 아님)' if d['nonviol'] else ''}: {d.get('rule')}/{d.get('G_xgb')}/{d.get('G_knn')} (정답 {d['n_true']:,}행·{d['pos_ships']}척)"
                   for (cc, a, k), d in KIND.items() if cc == c)
    vals = [c, DESC[c][0], tt, "; ".join(TRUTH_LABELS.get(c, [])), " · ".join(R.ATTR_OF_CODE.get(c, ())) or "—",
            DESC[c][1], DESC[c][2], *SHIPS[c], len(s.get("hand", [])), len(s.get("added", [])), len(s.get("kept", [])), ", ".join(s.get("added", [])),
            (f"{100*fh:.1f} → {100*fk:.1f}" if fh is not None and fk is not None else ""),
            g.get("threshold"), g.get("n_trees"), rr.get("threshold"), rr.get("n_trees"),
            v.get("rule"), v.get("G_xgb"), v.get("G_knn"), v.get("R_xgb"), v.get("R_knn"), kl, *why]
    fills = {j: F_LOW for j in range(21, 26) if vals[j - 1] is not None and vals[j - 1] < 90}
    put(ws, i, vals, fills)
ws.freeze_panes = "B2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"

# ═══ 2b. 룰 판정 방식 ═══════════════════════════════════════════════════
ws = wb.create_sheet("룰 판정 방식")
cols = ["코드", "한글 이름", "대상 행(어떤 메시지·조건)", "판정 단위", "판정 절차(단계별)", "문턱(값)", "문턱 출처 종류", "제외·오염 제거(안 보는 배·행)", "라벨이 붙는 행", "속성(kind)", "근거 표준·문서", f"{EVAL_NAME} 룰 F1"]
header(ws, 1, cols, [28, 22, 30, 14, 96, 40, 40, 36, 30, 30, 34, 8])
for i, c in enumerate(CODES, 2):
    h = RULEHOW[c]; v = f1[c].get("rule")
    put(ws, i, [c, DESC[c][0], *h, v], {12: F_LOW} if (v is not None and v < 90) else None)
ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(CODES)+1}"
r = len(CODES) + 3
notes = [
 "위협 엔진 실행 순서(detect_all) — 순서가 곧 오염 제거",
 "① SLOT_FLOOD(홍수 배·프레임) → ② RSSI 거리 모델 적합(홍수 배 제외) → ③ 기지국 메시지: UNAUTH_CONTROL_MSG(주체) → SPOOF_BASE_STATION(사칭, 주체 행 제외)",
 "④ SPOOF_POSITION_JUMP(홍수 배 프레임당 1점) → ⑤ SPOOF_POSITION_RSSI(점프 행·홍수 배 제외, 송신기 약함 후보 제외) → ⑥ SPOOF_STATIC_DATA → ⑦ ON_LAND(홍수·스푸핑 배 제외)",
 "⑧ 보고주기 가족(홍수 배 제외, Msg 2 할당 구간·30 분 공백 exempt): REPORT_RATE_FAST > REPORT_INTERVAL_OFFGRID > REPORT_RATE_SLOW(4갈래) — 가족 안 배타",
 "⑨ NAV_INPUT_INVALID → ⑩ CH_ALTERNATION_FAIL(유실 없는 쌍) → ⑪ SLOT_MAP_VIOLATION(kind 우선순위) → ⑫ SLOT_TIMEOUT_BAD(다음 프레임 들린 행만)",
 "가족이 다른 코드는 한 행에 공존하고 code_primary(영향 H → M → L, 같은 등급 안 §7 순서)가 대표 코드. 속성(kind)은 코드 안에서 배타",
 "",
 "동결 룰베이스(EVENT9)는 학습 목표가 아니다 — y_rule__<EVENT9>·hold_<군> 참고 열로만 표에 남는다(📊 hold 표시용). hold 행을 빼지 않는다 — '다음 프레임에 안 들림'은 REPORT_RATE_SLOW 의 ENV_LOSS 갈래로 본다(결정 문서 §6)",
]
for k, s_ in enumerate(notes):
    cc = ws.cell(row=r + k, column=1, value=s_); cc.alignment = Alignment(wrap_text=False)
    if s_ and not s_.startswith(("①", "④", "⑧", "⑨", "가족", "동결")):
        cc.font = Font(bold=True)

# ═══ 3. 코드별 입력 상세 ═══════════════════════════════════════════════
ws = wb.create_sheet("코드별 입력 상세")
cols = ["코드", "feature", "묶음", "뜻", "들어간 경로", "손 목록 이유(왜 필요한가)", "SHAP 몫(교차표 valid)", "G 모델 gain 몫", "G gain 순위", "R 모델 gain 몫", "R gain 순위",
        "kNN 포함", "배 단위 feature", "전방(▶)", "log1p", "절단 경계(채택 시)"]
header(ws, 1, cols, [28, 26, 9, 60, 11, 44, 11, 10, 8, 10, 8, 8, 10, 7, 7, 22])
why_hand = {c: dict(MF.XGB_PER_CODE[c]) for c in CODES}
r = 2
for c in CODES:
    s = sel.get(c, {}); kept = s.get("kept") or [f for f, _ in MF.XGB_PER_CODE[c]]; ss = s.get("shap_share") or {}
    gG, gR = GAIN[("G", c)], GAIN[("R", c)]
    rkG = {k: i + 1 for i, k in enumerate(sorted(gG, key=lambda k: -gG[k]))}
    rkR = {k: i + 1 for i, k in enumerate(sorted(gR, key=lambda k: -gR[k]))}
    wb_ = (s.get("winsorize") or {}); bounds = wb_.get("bounds") if wb_.get("adopted") else {}
    order = sorted(kept, key=lambda k: (-(gG.get(k, 0)), k))
    hand = set(s.get("hand") or [f for f, _ in MF.XGB_PER_CODE[c]])
    for f in order:
        grp, desc = FEATS.get(f, ("?", "?"))
        path = "손 목록" if f in hand else "SHAP 추가"
        b = bounds.get(f)
        vals = [c, f, grp, desc, path, why_hand[c].get(f, ""), round(ss.get(f, 0), 4) if f in ss else None,
                round(gG.get(f, 0), 4) if gG else None, rkG.get(f), round(gR.get(f, 0), 4) if gR else None, rkR.get(f),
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
    cols = ["feature", "묶음", "뜻", "배 상수", "kNN", "XGB 코드 수"] + list(CODES)
    header(ws, 1, cols, [26, 9, 50, 7, 5, 7] + [11] * len(CODES))
    for j in range(7, 7 + len(CODES)):
        ws.cell(row=1, column=j).alignment = Alignment(text_rotation=90, vertical="bottom", horizontal="center", wrap_text=True)
    ws.row_dimensions[1].height = 150
    ws.cell(row=2, column=1, value=legend).font = Font(italic=True, color="595959")
    r = 3
    for f, (grp, desc) in FEATS.items():
        n = sum(1 for c in CODES if f in (sel.get(c, {}).get("kept") or []))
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
    s = sel.get(c, {})
    if f in (s.get("hand") or []): return "●", F_HAND
    if f in (s.get("added") or []): return "＋", F_ADD
    return "", None
matrix("입력 매트릭스", cell_mark, f"● = 손 목록(XGB_PER_CODE)  ＋ = SHAP 더하기로 채택  K = kNN 공통 {len(knn_kept)}  회색 = 배 단위 feature(더하기 금지)")


def cell_gain(f, c):
    g = GAIN[("G", c)].get(f)
    s = sel.get(c, {})
    if g is None:
        return ("", None) if f not in (s.get("kept") or []) else (0.0, F_HAND if f in (s.get("hand") or []) else F_ADD)
    return round(100 * g, 1), F_HAND if f in (s.get("hand") or []) else F_ADD
matrix("입력 매트릭스(gain%)", cell_gain, "값 = 버전 G XGBoost 실제 모델의 total_gain 비율(%). 0.0 = 목록엔 있으나 트리가 한 번도 안 씀. 빈칸 = 그 코드 입력 아님")

if VDE:
    wv = wb.create_sheet("VDE 5코드", 2)
    names = ["룰", "G XGB", "G kNN", "R XGB", "R kNN"]
    header(wv, 1, ["코드", "정답 행", "송신원", "정답 hold 행(채점에서 뺌)", *[f"{n} F1" for n in names], *[f"{n} 정밀도" for n in names],
                   *[f"{n} 재현율" for n in names]], [20, 9, 7, 9, *[8] * 15])
    for i, r_ in enumerate(VDE_DOC["codes"], 2):
        g = lambda n, k: None if r_.get(n, {}).get(k) is None else round(100 * r_[n][k], 1)
        vals = [r_["code"], r_["actual"], r_["senders"], r_["truth_hold"], *[g(n, "f1") for n in names],
                *[g(n, "precision") for n in names], *[g(n, "recall") for n in names]]
        put(wv, i, vals, {k: F_LOW for k in range(5, 10) if isinstance(vals[k - 1], (int, float)) and vals[k - 1] < 85})
    r1 = len(VDE_DOC["codes"]) + 3
    header(wv, r1, ["코드", "종류", "정답 행", "송신원", *[f"{n} 검출률" for n in names]])
    for i, k_ in enumerate(VDE_DOC["kinds"], r1 + 1):
        put(wv, i, [k_["code"], k_["kind"], k_["actual"], k_["senders"],
                    *[None if k_.get(n) is None else round(100 * k_[n], 1) for n in names]])
    r2 = r1 + len(VDE_DOC["kinds"]) + 2
    header(wv, r2, ["코드", "송신 ID", "정답 행", "송신원", *[f"{n} F1" for n in names]])
    for i, x in enumerate(VDE_DOC["id_split"], r2 + 1):
        put(wv, i, [x["code"], "학습에서 본 ID" if x["ids"] == "seen" else "처음 보는 ID", x["actual"], x["senders"],
                    *[None if x.get(n) is None else round(100 * x[n], 1) for n in names]])
    r3 = r2 + len(VDE_DOC["id_split"]) + 2
    for k, s_ in enumerate([
        "읽는 법 (VDE)",
        f"평가 {VDE_DOC['eval_truth']} VDE 층 1회 채점({VDE_DOC['created']}) · 행 = 부산 수신소가 받은 VDE 패킷 하나 · 무리 {VDE_DOC['groups']}",
        "F1 85 미만 = 주황(사용자 합격선). 정답 hold(#4 못 들음 · 송신 기록 빠짐) 행은 그 코드 채점에서만 뺐다",
        "G = 생성기 정답으로 학습 · R = 룰 판정으로 학습. 채택 조합은 학습 8벌 가족 4겹 OOF 로 골랐다(평가 벌을 보지 않음)",
        "처음 보는 ID 표 = 학습 표에 한 번도 안 나온 송신 국 번호만 따로 잰 F1 — ID 를 외웠는지 확인용"]):
        cc = wv.cell(row=r3 + k, column=1, value=s_)
        if k == 0:
            cc.font = Font(bold=True)
    wv.freeze_panes = "B2"

wb.save(XLSX)
print("saved", XLSX, "sheets", wb.sheetnames)
# 검산 — selection.kept 와 실제 학습 feature 목록이 같은가
mismatch = [c for c in CODES if repG.get(c, {}).get("trained") and sorted(sel.get(c, {}).get("kept") or []) != sorted(repG[c]["features"])]
print("pairs", sum(len(sel.get(c, {}).get("kept") or []) for c in CODES), "kept≠report mismatch", mismatch)
