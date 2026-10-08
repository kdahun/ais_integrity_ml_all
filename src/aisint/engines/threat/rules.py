"""위협 1~3 판정 규칙 12종.

입력은 `data.load()` 가 만든 한 장의 표다 — 실해역 조회 SQL 의 16개 컬럼에
`sentence_type` · `station_role` 을 더한 것. 각 규칙은 그 표에서 자기 코드의
양성 행 인덱스를 골라낸다.

## 오염 제거 (2026-08-26 라벨 수리)

fix_v5 정답지 대조에서 오탐의 몸통이 **위반 코드끼리의 오염**으로 확인됐다 —
ASM 트랙에서 확립한 것과 같은 구조다(06f96ab "수신기가 못 쓰는 것은 규칙도 안 쓴다").

    홍수(SLOT_FLOOD) 선박   초 단위 연사가 붙어 ① 연속 두 점의 함축 속도 폭발
                            ② RSSI 이동창이 몇 초로 좁아져 평평 ③ time-out 분포 붕괴
    유령(GHOST_FLEET) 선박  가짜 궤적이라 SOG·좌표가 아무 물리와도 안 맞아
                            스푸핑·육지 규칙이 전부 헛짚는다

그래서 detect_all 이 유령·홍수를 먼저 판정하고, 이력 기반 규칙들은
**홍수 프레임**(그 국이 그 프레임에서 상한 넘게 점유)과 **유령 선박**을 빼고 본다.
fix_v5 측정으로 이 제외가 리콜을 깎지 않음을 확인했다(홍수∩타임아웃 = 홍수∩스푸핑 = 0).

## 결정적 규칙과 문턱 규칙

    UNAUTH_BASE_STATION         기지국 전용 메시지를 선박 대역 MMSI 가 쐈다 (결정적)
    SPOOF_BASE_STATION          해안국 VDM 은 있는데 VDO(유선 사본)가 없다 (결정적)

나머지는 문턱이 필요하다. 문턱은 `THRESHOLDS` 에 모아 두고 정답지로 잰다
(측정 스크립트: scripts/datagen/score_threat.py).

## Msg 2 (2026-09-29)

Msg 2(할당 모드 위치 보고)는 Msg 1 과 필드·SOTDMA comm state 가 같고 ID 만 2 다.
위치 보고 선택은 (1, 2, 3), SOTDMA comm state 규칙(slot_timeout·sub_message)은
(1, 2) 를 본다. 라벨 코드 목록(CODES)은 그대로다 — 정답지가 메시지 종류가 아니라
행동으로 라벨하므로 Msg 2 행도 같은 코드로 떨어진다.

## 왜 TIMEOUT_DIST_BAD · RI_DIST_BAD 를 새로 만드나

룰베이스(동결 v8)의 같은 계열 규칙은 실측 전제(같은 슬롯 연속 두 프레임 등)가
생성 데이터의 주입 방식과 어긋나 검출률이 0.4~2.7% 에 그친다. 동결본을 고치면
골든 테스트가 깨지므로 **그대로 두고** 분포 기반 코드를 여기에 따로 만든다 —
TIMEOUT_DIST_BAD 를 만들 때 정한 방식 그대로다(2026-08-22).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import on_land

# ── 문턱 ────────────────────────────────────────────────────────────
# 규격에서 오는 값과 데이터에서 재야 하는 값을 구분해 둔다.
THRESHOLDS = {
    # 규격 — ITU-R M.1371-6. 재지 않는다
    "sync_unit": 37.5,               # 시계 오차 1초 = 37.5슬롯
    "sync_unit_tol": 4.0,            # 그 배수에서 이만큼 벗어나면 배수로 안 본다
    # 데이터에서 잰 값 — calibrate 근거는 docs/datagen/DESIGN.md §5-4,
    # 2026-08-26 라벨 수리 근거는 docs/datagen/RESULTS.md §13
    "slot_flood_per_frame": 50,      # (규격 Rr 30 이지만 실측 오탐을 줄여 50 으로 — §5-4)
    "timeout_window": 40,            # time-out 비율을 보는 이동창(건)
    "timeout_high_ratio": 0.02,      # 창 안 time-out ≥3 비율이 이보다 낮으면 고장
    "interrogation_per_frame": 2,    # 한 국이 프레임당 이보다 많이 질의하면
    "ghost_new_mmsi_per_frame": 8,   # 한 프레임에 새 MMSI 가 이보다 많이 나오고
    "ghost_max_residency_min": 20,   # 재적이 이보다 짧으면 가짜 선박 무리
    "static_window": 20,             # 고정 송신기 — 프레임 단위 이동창 크기
    "static_rssi_std": 1.0,          # 창 안 RSSI 표준편차가 이보다 작으면 붙박이
    "teleport_knots": 60.0,          # 연속 두 프레임의 함축 속도가 이보다 크면 순간이동
    "kinematic_ratio": 2.5,          # 함축 속도와 보고 SOG 의 비가 이 밖이면 불일치
    "spoof_jump_min": 3,             # 점프가 이 횟수 이상이거나
    "spoof_kin_ratio": 0.2,          # 속도 불일치가 이 비율 이상이면 그 배 전체를 조작으로
    "sync_min_msgs": 20,             # 동기 오차 판정에 필요한 최소 관측
    "sync_same_ratio": 0.3,          # 차이가 37.5 배수인 비율
    "reselect_dev_rel": 0.22,        # 재선택 편차가 NI 의 이 비율을 넘으면 고편차
    "reselect_dev_min": 30,          # …단 절대값 하한(슬롯)
    "reselect_window": 16,           # 고편차 비율을 보는 t0 이동창(건)
    "reselect_rate": 0.25,           # 창 안 고편차 비율이 이 이상이면 위반
    "land_ratio": 0.6,               # 그 배 좌표의 이 비율 넘게 격자 밖이면 육지
    "ri_fast_factor": 0.5,           # 보고 간격이 공칭의 이 비율보다 짧으면 과속
    "ri_window": 60,                 # 과속 비율을 보는 이동창(건)
    "ri_rate": 0.5,                  # 창 안 과속 비율이 이 이상이면 위반
    # 2026-10-08 ML 통합 §4-1 — 공칭 주기를 Table 1 전체로(항해 상태·변침). 생성기(ReportIntervalTable)와
    # 동결 룰베이스(logic.expected_interval_sec)가 쓰는 해석과 같다. status 열은 엔진 조회(data.py)에 없어
    # 호출자(build_ml_table.load_window)가 붙여 줄 때만 쓰고, 없으면 예전처럼 SOG 만 본다.
    "ri_table1_status": True,        # 정박·계류(status 1·5) & SOG ≤ 3 kn → 공칭 180 s
    "ri_table1_turning": True,       # 변침(선수 30 s 원형 평균에서 5° 초과) → 공칭 3⅓·2 s
    # 2026-10-08 ML 통합 §4-2 — RI_DIST_SLOW(과소 보고, 분포 기반). 근거(분포 측정·F1)는 CHANGES §4-2.
    "ri_slow_factor": 1.5,           # 간격이 공칭의 이 배를 넘으면 "느린 보고" (동결 RI_UNDER_REPORT 의 UNDER_FLOOR_RATIO 와 같은 값)
    "ri_slow_p10": 1.5,              # 창 안 (간격/공칭) 의 p10 이 이 이상 — 유실은 최소 간격을 늘리지 않는다(동결 룰과 같은 전제). 측정: 주입 배 창 p10 ≥1.5, 정상 배는 90% 이상 유실 창에서만
    "ri_slow_rate": 0.5,             # 창 안 느린 보고 비율 — 주입 배 p1 0.87, 정상 배 p50 0.83 (혼자서는 못 가른다 → 아래 두 근거와 함께)
    "ri_slow_dom_share": 0.4,        # 창 안 "지배 배수(k≥2)" 몫 — 설정이 느린 배는 간격이 k×공칭(k 고정)이라 몫이 크고(주입 창 p10 0.32·p50 0.64), 유실은 들쭉날쭉(정상 창 p99 0.25). 갈림 0.25~0.32 안
    "ri_slow_snr_min": 15.0,         # 창 안 평균 SNR — 이보다 낮으면 수신 한계(못 받은 것). 정상 유실 창 p99 18.0 ↔ 주입 창 p10 26.6 의 갈림 안
    "ri_slow_grid_dev": 0.2,         # 창 안 |간격/공칭 − 반올림 배수| 의 중앙값 상한 — 과소 보고는 정수배 격자 위(0 근처), 보고주기 부적합(RI_INTERVAL_BAD)은 격자 밖(0.3~0.45). 동결 룰베이스 grid_tol 0.2(SOTDMA 선택구간 ±0.2·NI) 와 같은 값
    # ── 2026-09-30 사칭·무허가 (지시서 §2 (b)~(d)) ──
    # VDO 짝 허용오차(초). 진짜 송신의 VDM↔VDO 시각 차는 ds_006 최대 4 ms, 사칭 행은
    # 최소 24 ms 였다 — 옛 0.5 초는 사칭 행 31.5% 를 남의 VDO 에 짝지었다.
    "vdo_tol_s": 0.01,
    "station_pos_km": 2.0,           # Msg 4 좌표가 화이트리스트 좌표에서 이만큼 벗어나면 재원 불일치
    "m20_rare_share": 0.01,          # 그 국 Msg 20 중 이 비율 미만으로만 나온 예약 배치 = 재원 불일치
    "rssi_resid_db": 4.0,            # 평균 잔차가 이만큼 벗어나고
    "rssi_resid_se": 2.5,            # …표준오차의 이 배 이상일 때만 (행 σ≈10 dB)
    # 기지국 RSSI 근거(②)는 기본 꺼짐 — 실해역 3일치에서 문턱 4/6/8/10 dB 에 1,065/631/109/94행
    # 오탐(실제 기지국 세기가 1시간 평균으로도 출렁임), ds_006 에서 정답 0건. VDO 대조가 생성
    # 데이터의 사칭을 전부 잡는다. ds_007 에서 VDO 가 놓치는 사칭이 있으면 다시 잰다.
    "station_rssi_enabled": False,
    "station_rssi_min_n": 25,        # 기지국 RSSI 창의 최소 행 수
    "station_rssi_window": "60min",  # 기지국 RSSI 이동창
    "reservation_min_frames": 3,     # Msg 4 없는 Msg 20 이 이 프레임 수 이상 반복되면 예약 점거
    # (d) 선박 사칭
    "clone_km": 20.0,                # 같은 프레임 두 극이 이만큼 떨어지면 복제
    "clone_min_frames": 3,           # …그런 프레임이 이 수 이상 연속 (순간이동 출발·복귀는 떨어져 있다)
    "teleport_km": 30.0,             # 이 거리를
    "teleport_window_s": 300,        # (참고값 — 판정은 거리 + teleport_knots 속도로 한다)
    # 위치 사칭 — 잔차 평균을 보는 중심 이동창. S1 은 가짜 배의 생애 전체가 사칭이라 배 단위
    # 평균이 맞는 입도다. ds_007 F1: 60분 75.9% · 2시간 78.2% · 4시간 83.0% · 24시간 85.7%
    "pos_rssi_window": "24h",
    "pos_rssi_min_n": 25,            # …창 안 최소 행 수
    "static_callsign_min": 1,        # 국적이 다른 호출부호 Msg 5 가 이 건수 이상
    "static_change_window": "24h",   # Msg 5 내용 가짓수를 세는 칸
    "static_distinct_min": 4,        # …한 필드가 이 가짓수 이상이면 모순 (실해역 최대 3)
    "ch_fail_frames": 6,             # 이 프레임 수 연속 한 채널만이면 교대 실패 (ds_006 F1 최대, 4 는 실해역 240척)
    "ch_fail_min_reports": 1,        # …프레임마다 최소 들린 보고 수 (적으면 우연히 한 채널)
    # ASM 사칭 — AIS·ASM 잔차 평균을 보는 창. 사칭 대상 배 X 는 ASM 을 스스로 안 내므로 그 MMSI
    # 의 ASM 전부가 가짜다 → 배 단위(24시간). ds_007 F1: 1시간·4 dB 55.8% · 24시간·4 dB 73.0% ·
    # 24시간·6 dB 89.0% · 24시간·8 dB 85.4%. 생성기 보장(잡음 없는 차이 ≥ 8 dB) 안쪽인 6 dB.
    "asm_rssi_window": "24h",
    "asm_rssi_db": 6.0,              # |r_ASM − r_AIS| 문턱
    "asm_rssi_se": 2.5,              # …SE 의 이 배 이상
    "asm_rssi_min_n": 25,            # …창 안 ASM 행 최소
    "asm_pos_tol": "2min",           # ASM 행에 붙일 AIS 좌표의 최대 시각 차 (10분이면 이동 거리 오차)
}

# 2026-09-30 사칭·무허가 개명(지시서 §1): CONTROL_UNAUTHORIZED_MMSI→UNAUTH_BASE_STATION,
# CONTROL_SPOOF_STATION→SPOOF_BASE_STATION, SPOOF_POSITION→SPOOF_POSITION_RSSI,
# SPOOF_STATIC_TX→SPOOF_STATIC_DATA. 옛 벌 정답지는 scripts/datagen/label_alias.py 가 옮긴다.
CODES = [
    "UNAUTH_BASE_STATION",
    "SPOOF_BASE_STATION",
    "SLOT_FLOOD",
    "GHOST_FLEET",
    "INTERROGATION_FLOOD",
    "SPOOF_POSITION_RSSI",
    "SPOOF_STATIC_DATA",
    "ON_LAND",
    "SLOT_RESELECT_OUT_OF_SI",
    "SLOT_SYNC_OFFSET_DIST",
    "TIMEOUT_DIST_BAD",
    "RI_DIST_BAD",
    # 2026-09-30 신설 (지시서 §2 (b)(c))
    "SPOOF_BASE_STATION:FOREIGN",
    "UNAUTH_ASSIGNMENT",
    "UNAUTH_CHANNEL_MGMT",
    "UNAUTH_RESERVATION",
    # 2026-09-30 신설 (지시서 §2 (d)). SPOOF_ASM_RSSI 는 ASM 행에 붙어 asm 엔진에 있다
    "SPOOF_CLONE",
    "SPOOF_TELEPORT",
    "CH_ALTERNATION_FAIL",
    # 2026-10-08 ML 통합 §4-2 — 동결 RI_UNDER_REPORT 의 분포 기반 짝(과소 보고). 수신 손실과 가르는 근거는 함수 주석.
    "RI_DIST_SLOW",
]

# 기지국 전용 메시지. 선박이 쏘면 권한 없는 송신이다 (16 = 할당 명령, 2026-09-30 추가)
BASE_ONLY_MSG = (4, 16, 20, 22, 23)
# 선박 형식 MMSI 의 기지국 메시지 → 라벨 세분 (msg_type 로 가른다, 지시서 §2-6)
UNAUTH_LABEL_BY_MSG = {4: "UNAUTH_BASE_STATION", 20: "UNAUTH_BASE_STATION",
                       16: "UNAUTH_ASSIGNMENT",
                       22: "UNAUTH_CHANNEL_MGMT", 23: "UNAUTH_CHANNEL_MGMT"}
# 질의 계열 — 상대의 응답 슬롯을 태우는 것이 목적인 공격에 쓰인다
QUERY_MSG = (6, 10, 12, 15)
# 그 질의에 대한 응답. 공격이 태우는 자원은 이쪽이다
RESPONSE_MSG = (7, 11, 13)
# 기지국 MMSI 는 00MID**** — 앞 두 자리가 0 이라 정수로는 8자리 이하가 된다
SHIP_MMSI_MIN = 10_000_000


def is_base_format(mmsi: pd.Series) -> pd.Series:
    """해안국 형식 MMSI(00 + MID 201~775 + 4자리)인가.

    `mmsi < SHIP_MMSI_MIN` 만으로는 MMSI 0(무효·미설정)까지 들어온다 — 실해역에서
    0 이 1,642행이나 "관할 밖 기지국"으로 걸렸다. MID 범위(ITU MID 표)로 좁힌다.
    """
    mid = mmsi // 10_000
    return (mmsi < SHIP_MMSI_MIN) & mid.between(201, 775)


def _empty(df: pd.DataFrame) -> pd.Series:
    return pd.Series(False, index=df.index)


def _by_vessel(df: pd.DataFrame, mmsis, types=(1, 2, 3)) -> pd.Series:
    """이 MMSI 들의 해당 타입 메시지 전부를 양성으로 친다.

    선박의 <b>성격</b>을 판정하는 규칙(가짜 선박·고정 송신기·위치 조작)은 그 배의
    모든 메시지가 그 기준에 속한다. 정답지도 그렇게 라벨을 붙인다 — 한 건만 집으면
    검출률이 실제보다 훨씬 낮게 나온다.
    """
    return df.mmsi.isin(set(mmsis)) & df.msg_type.isin(types)


def _flood_frame(df: pd.DataFrame, thr: dict) -> pd.Series:
    """그 국이 그 프레임에서 상한 넘게 점유한 행 — 이력 기반 규칙의 제외 대상."""
    n = df.groupby(["mmsi", "frame"])["vsi_slot"].transform("size")
    return n > thr["slot_flood_per_frame"]


# ── 위협 1 · 비인가 제어 ────────────────────────────────────────────
def control_unauthorized_mmsi(df: pd.DataFrame) -> pd.Series:
    """기지국 전용 메시지(4/16/20/22/23)를 선박 대역 MMSI 가 쐈다. 결정적.

    라벨 세분은 `unauth_by_msg` 가 한다 — 이 함수는 그 합집합(판정 근거)이다.
    """
    return (df.msg_type.isin(BASE_ONLY_MSG) & (df.mmsi >= SHIP_MMSI_MIN)
            & _vdm(df))


def _vdm(df: pd.DataFrame) -> pd.Series:
    """무선 수신본만. VDO 는 유선 사본이라 "무선으로 관측된 송신"이 아니다."""
    if "sentence_type" not in df.columns:
        return pd.Series(True, index=df.index)
    return df.sentence_type.fillna("VDM") == "VDM"


def unauth_by_msg(df: pd.DataFrame, thr: dict) -> dict[str, pd.Series]:
    """선박 형식 MMSI 의 기지국 메시지 → 라벨 넷으로 가른다 (서로소).

        Msg 4 / 20   UNAUTH_BASE_STATION   가짜 기지국 (U1)
        Msg 16       UNAUTH_ASSIGNMENT     가짜 할당 명령 (U2)
        Msg 22 / 23  UNAUTH_CHANNEL_MGMT   가짜 채널 관리 (U3)
        Msg 20 (Msg 4 없이 ≥3 프레임)  UNAUTH_RESERVATION  예약 점거 (U4)

    U4 는 "Msg 4 없는 Msg 20" 이다 — 정상 기지국은 Msg 4(자기 위치·시각)를 늘
    함께 방송하므로, Msg 20 만 되풀이하는 선박 MMSI 는 자원 점거 말고 할 일이 없다.
    그 MMSI 의 Msg 20 행은 UNAUTH_BASE_STATION 대신 UNAUTH_RESERVATION 으로 간다.
    """
    hit = control_unauthorized_mmsi(df)
    out = {c: _empty(df) for c in ("UNAUTH_BASE_STATION", "UNAUTH_ASSIGNMENT",
                                   "UNAUTH_CHANNEL_MGMT", "UNAUTH_RESERVATION")}
    if not hit.any():
        return out
    for mt, code in UNAUTH_LABEL_BY_MSG.items():
        out[code] |= hit & (df.msg_type == mt)

    # 예약 점거: 이 MMSI 가 Msg 4 를 한 번도 안 냈고 Msg 20 을 ≥ N 프레임 냈다
    ship = df[hit]
    n4 = ship[ship.msg_type == 4].groupby("mmsi").size()
    f20 = ship[ship.msg_type == 20].groupby("mmsi")["frame"].nunique()
    squat = set(f20.index[(f20 >= thr["reservation_min_frames"])
                          & (n4.reindex(f20.index).fillna(0) == 0)])
    if squat:
        r = hit & (df.msg_type == 20) & df.mmsi.isin(squat)
        out["UNAUTH_RESERVATION"] |= r
        out["UNAUTH_BASE_STATION"] &= ~r
    return out


def spoof_base_station_foreign(df: pd.DataFrame, wl: pd.DataFrame | None) -> pd.Series:
    """기지국 형식 MMSI 인데 화이트리스트에 없거나 adjacent=0 — 관할 밖 국의 송신.

    관할 밖 국의 전파는 이 수신소에 물리적으로 닿지 않으므로, 그 MMSI 가 <b>들리는
    것 자체</b>가 사칭 증거다(사용자 결정 B, 2026-09-30). 화이트리스트가 없으면 끈다.
    """
    if wl is None:
        return _empty(df)
    ok = set(wl.mmsi[wl.adjacent == 1])
    return is_base_format(df.mmsi) & ~df.mmsi.isin(ok) & _vdm(df)


def _vdo_unmatched(df: pd.DataFrame, thr: dict) -> pd.Series:
    """해안국 VDM 인데 같은 국의 유선 사본(VDO)에 짝이 없다.

    진짜 해안국은 무선(VDM)과 상위 운영국으로 올라간 사본(VDO)이 1:1 로 남는다.
    사칭 송신기는 VDM 만 남긴다 — 그 국이 실제로 쏜 적이 없기 때문이다.

    <b>VDO 가 한 건이라도 있는 국만 본다.</b> 실해역 수집에는 VDO 가 아예 없다 —
    예전 코드는 "VDO 가 비면 VDM 전부 양성"이라 실해역 기지국 송신을 통째로
    사칭으로 몰았다. VDO 로그가 없는 국은 이 근거를 쓸 수 없는 것이지 사칭이 아니다.

    <b>슬롯으로는 못 맞춘다.</b> VDO 는 유선이라 짝이 되는 VSI 가 없어 `vsi_slot` 이
    비고, 시각도 VSI(1/100초)가 아니라 수신 시각이다. (mmsi, msg_type) 별로 시각이
    가장 가까운 것을 찾아 허용오차(`vdo_tol_s`) 안이면 짝으로 본다.
    """
    out = _empty(df)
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
    right = vdo[["mmsi", "msg_type", "vsi_time"]].sort_values("vsi_time")
    right = right.assign(vdo_time=right.vsi_time)
    hit = pd.merge_asof(left, right[["mmsi", "msg_type", "vsi_time", "vdo_time"]],
                        on="vsi_time", by=["mmsi", "msg_type"],
                        tolerance=pd.Timedelta(seconds=thr["vdo_tol_s"]),
                        direction="nearest")
    out.loc[hit.loc[hit.vdo_time.isna(), "index"]] = True
    return out


def _station_pos_mismatch(df: pd.DataFrame, wl: pd.DataFrame, thr: dict) -> pd.Series:
    """Msg 4 가 방송한 국 좌표가 화이트리스트 좌표에서 `station_pos_km` 이상 벗어났다."""
    from .rssi import haversine_km
    ref = wl.dropna(subset=["lat", "lon"]).set_index("mmsi")[["lat", "lon"]]
    m = ((df.msg_type == 4) & df.mmsi.isin(ref.index) & _vdm(df)
         & df.lat.between(-90, 90) & df.lon.between(-180, 180))
    out = _empty(df)
    if not m.any():
        return out
    d = df[m]
    r = ref.reindex(d.mmsi)
    km = haversine_km(d.lat.values, d.lon.values, r.lat.values, r.lon.values)
    out.loc[d.index[km >= thr["station_pos_km"]]] = True
    return out


def _m20_layout_key(m20: pd.DataFrame) -> pd.Series:
    """Msg 20 한 건의 예약 배치 = 예약된 <b>절대 슬롯 집합</b>(펼친 것).

    offset 은 이 문장의 슬롯 기준 상대값이라 절대 슬롯(vsi_slot + offset)으로 옮기고,
    increment 가 있으면 한 프레임 안의 반복(start + k·increment)까지 펼친다.
    (시작, 개수, 간격) 그대로 비교하면 같은 예약의 다른 표기가 다른 배치로 보인다 —
    실해역 4310704 의 "슬롯 379·1129·1879 에서 increment 750" 세 표기는 모두
    {379, 1129, 1879} 인데 따로 세어 75행이 드문 배치로 걸렸다. timeout 은 국별
    순환값이라 뺀다.
    """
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


def _m20_layout_mismatch(df: pd.DataFrame, m20: pd.DataFrame | None,
                         wl: pd.DataFrame, thr: dict) -> pd.Series:
    """이 국의 Msg 20 예약 배치가 그 국의 다른 Msg 20 과 다르다 (드문 배치).

    실해역 기지국은 예약 배치를 여럿 돌려 쓴다(4310704 는 하루 18가지, 각 5% 안팎)
    — "최빈 배치와 다르면 사칭"으로 하면 실해역이 통째로 걸린다. 그래서 그 국 Msg 20
    중 `m20_rare_share`(1%) 미만으로만 나온 배치를 불일치로 본다.
    """
    out = _empty(df)
    if m20 is None or m20.empty:
        return out
    ok_mmsi = set(wl.mmsi[wl.adjacent == 1])
    m = m20[m20.mmsi.isin(ok_mmsi)].copy()
    if m.empty:
        return out
    m["key"] = _m20_layout_key(m)
    share = m.groupby(["mmsi", "key"])["key"].transform("size") \
        / m.groupby("mmsi")["key"].transform("size")
    rare = m[share < thr["m20_rare_share"]]
    if rare.empty:
        return out
    # 판정 표의 행과는 (mmsi, frame, vsi_slot, channel) 로 잇는다
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    bad = set(map(tuple, rare[key].astype(object).values))
    rows = df[(df.msg_type == 20) & df.mmsi.isin(set(rare.mmsi))]
    tup = pd.Series(list(map(tuple, rows[key].astype(object).values)), index=rows.index)
    out.loc[tup.index[tup.isin(bad)]] = True
    return out


def _station_rssi_offset(df: pd.DataFrame, wl: pd.DataFrame, ctx: dict,
                         thr: dict) -> pd.Series:
    """국 위치 대비 RSSI 잔차 — 1시간 이동창 평균이 그 국의 평소 잔차에서 4 dB·2.5 SE 이상 어긋난다.

    행 하나의 잔차는 σ≈10 dB 라 가를 수 없다(`rssi.NOISE_STD_DB`). 국마다 시간순
    이동창 평균을 내고 표준오차로 유의성을 본다. 기대 세기는 선박 위치 보고로 잰
    "그 거리에서 해독된 메시지의 보통 세기"(rssi.expected_rssi)라 먼 국도 절단 편향 없이
    비교된다. site 1 행만 본다(거리 모델이 성립하는 수신소).
    """
    from .rssi import NOISE_STD_DB, expected_rssi, haversine_km
    out = _empty(df)
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if model is None or site is None:
        return out
    ref = wl[(wl.adjacent == 1)].dropna(subset=["lat", "lon"]).set_index("mmsi")
    exp_by = pd.Series(expected_rssi(haversine_km(ref.lat, ref.lon, site[0], site[1]),
                                     model), index=ref.index)
    m = (df.mmsi.isin(exp_by.index) & (df.site_id == 1) & df.vsi_rssi.notna() & _vdm(df))
    if not m.any():
        return out
    d = df[m].sort_values("vsi_time")
    r = d.vsi_rssi.astype(float) - d.mmsi.map(exp_by)
    # 그 국 자신의 평소 잔차를 뺀다. 실제 해안국은 안테나 높이·출력이 선박과 달라
    # 선박으로 잰 거리 모델보다 체계적으로 세다 — 절대 잔차로 보면 실해역 기지국
    # 6,027행(4310704·4403102 등)이 통째로 걸렸다. 사칭 송신은 그 국 송신의 일부라
    # 중앙값은 진짜 송신이 정하고, 사칭 구간만 그 기준에서 벗어난다.
    r = r - r.groupby(d.mmsi).transform("median")
    w = thr["station_rssi_window"]
    res = []
    for mm, g in r.groupby(d.mmsi):
        t = d.loc[g.index, "vsi_time"]
        s = pd.Series(g.values, index=t.values)
        mean = s.rolling(w).mean()
        n = s.rolling(w).count()
        se = NOISE_STD_DB / np.sqrt(n)
        bad = ((mean.abs() >= thr["rssi_resid_db"]) & (mean.abs() >= thr["rssi_resid_se"] * se)
               & (n >= thr["station_rssi_min_n"]))
        res.append(pd.Series(bad.values, index=g.index))
    if res:
        hit = pd.concat(res)
        out.loc[hit.index[hit]] = True
    return out


def spoof_base_station(df: pd.DataFrame, thr: dict, wl: pd.DataFrame | None,
                       ctx: dict) -> tuple[pd.Series, dict]:
    """진짜 인접 국 MMSI 로 사칭 송신 — 세 근거 중 하나면 위반 (지시서 §2-5).

        ① VDO 대조   같은 국의 VDO 에 짝이 없는 VDM (VDO 로그가 있는 국만)
        ② RSSI 잔차  국 위치(화이트리스트) 기준 기대 세기와 이동창 평균이 어긋남
        ③ 재원 불일치 Msg 4 좌표가 화이트리스트에서 ≥ 2 km, 또는 Msg 20 배치가
                     그 국의 다른 Msg 20 과 다름(드문 배치)

    옛 "예약 밖 슬롯" 근거는 뺐다 — 사칭자는 아무 빈 슬롯에 쏜다(사용자 9/30).
    화이트리스트가 없으면 ①만 돈다(②③은 국 좌표가 필요하다).
    대상은 기지국 형식 MMSI 의 VDM 이고, 화이트리스트 밖 국은 FOREIGN 이 맡는다.

    반환: (판정, 근거별 판정 dict) — 근거별 기여를 CHANGES 에 적으려고 같이 준다.
    """
    parts = {"vdo": _vdo_unmatched(df, thr)}
    if wl is not None:
        parts["pos"] = _station_pos_mismatch(df, wl, thr)
        parts["m20"] = _m20_layout_mismatch(df, ctx.get("msg20"), wl, thr)
        if thr["station_rssi_enabled"]:
            parts["rssi"] = _station_rssi_offset(df, wl, ctx, thr)
    hit = _empty(df)
    for p in parts.values():
        hit |= p
    hit &= is_base_format(df.mmsi) & _vdm(df)
    if wl is not None:
        hit &= df.mmsi.isin(set(wl.mmsi[wl.adjacent == 1]))
    return hit, parts


# ── 위협 2 · DOS ────────────────────────────────────────────────────
def slot_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 국이 한 프레임에서 규격 상한(Rr 30)보다 많은 슬롯을 점유한다.

    채널을 나눠 세지 않는다 — 규격의 Rr 은 한 국이 프레임 전체에서 쓸 수 있는 슬롯
    수이고, A·B 를 나눠 밟아도 자원 고갈의 크기는 같기 때문이다.
    """
    return _flood_frame(df, thr)


def interrogation_flood(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 국이 한 프레임에서 질의를 지나치게 많이 보낸다.

    정상은 망 전체에서 프레임당 1회 남짓이다. 한 국이 혼자 그 몇 배를 보내면 상대
    해안국의 응답 슬롯을 태우려는 것이다.

    <b>그 응답까지 함께 양성으로 친다.</b> 태워진 자원은 질의가 아니라 응답 슬롯이고,
    질의만 세면 공격이 만든 부하의 절반만 보게 된다.
    """
    q = df.msg_type.isin(QUERY_MSG)
    if not q.any():
        return _empty(df)
    n = df[q].groupby(["mmsi", "frame"])["msg_type"].transform("size")
    hot_idx = n.index[n > thr["interrogation_per_frame"]]
    if not len(hot_idx):
        return _empty(df)
    hot_frames = set(df.loc[hot_idx, "frame"])
    hot_pairs = set(map(tuple, df.loc[hot_idx, ["mmsi", "frame"]].drop_duplicates().values))
    pair = pd.Series(list(zip(df.mmsi, df.frame)), index=df.index)
    # 질의는 그 국이 보낸 것, 응답은 <b>상대 해안국</b>이 보낸 것이라 MMSI 가 다르다.
    # 태워지는 자원은 응답 슬롯이므로 같은 프레임의 응답도 함께 센다.
    return ((pair.isin(hot_pairs) & df.msg_type.isin(QUERY_MSG))
            | (df.frame.isin(hot_frames) & df.msg_type.isin(RESPONSE_MSG)))


def ghost_fleet(df: pd.DataFrame, thr: dict) -> pd.Series:
    """한 프레임에 새 MMSI 가 무더기로 나타난다 — 가짜 선박 무리.

    정상적인 입항 흐름에서는 프레임당 새 MMSI 가 한둘이다(실측 중앙 1, 상위 25% 도 1).
    무리로 띄운 배들은 그 프레임에 수십 개가 동시에 등장한다. 그렇게 걸린 MMSI 는
    <b>그 배의 모든 메시지</b>가 가짜다.

    <b>관측 시작 프레임은 세지 않는다.</b> 관측이 시작되는 순간에는 이미 있던 배
    전부가 '신규'로 보인다 — 그 프레임을 무리 출현으로 치면 우연히 재적이 짧았던
    정상 배가 유령이 된다(fix_v5 오탐 3척 전부가 이 경우였다).
    """
    ship = df[(df.mmsi >= SHIP_MMSI_MIN) & df.msg_type.isin((1, 2, 3))]
    if ship.empty:
        return _empty(df)
    span = ship.groupby("mmsi")["frame"].agg(["min", "max"])
    newborn = span[span["min"] > df.frame.min()]
    per_frame = newborn["min"].value_counts()
    hot = set(per_frame.index[per_frame > thr["ghost_new_mmsi_per_frame"]])
    # 무리로 등장한 것만으로는 부족하다 — 가짜 선박은 몇 분 떠 있다 사라지므로
    # <b>재적 길이</b>가 갈라 준다.
    minutes = (span["max"] - span["min"]).dt.total_seconds() / 60.0
    bad = span.index[span["min"].isin(hot)
                     & (minutes <= thr["ghost_max_residency_min"])]
    return _by_vessel(df, bad)


# ── 위협 3 · 스푸핑 ─────────────────────────────────────────────────
def spoof_position(df: pd.DataFrame, thr: dict,
                   exclude_mmsi: set | None = None) -> pd.Series:
    """좌표가 조작됐다 — 주입기가 만드는 네 갈래를 두 신호로 잡는다.

    · 순간이동(TELEPORT) · 동시출현(CLONE)  → 연속 두 점의 함축 속도가 불가능하다.
      CLONE 은 두 자리를 오가므로 점프가 되풀이된다.
    · 속도 불일치(KINEMATIC)                → 좌표에서 유도한 속도와 <b>스스로 신고한</b>
      SOG 의 비가 크게 어긋난다(주입기는 SOG 에 0.2 또는 4.0 을 곱한다).
    · 없는 배(FABRICATED)                   → 직선 항해라 위 둘로는 안 잡힌다.
      ML 이 배울 몫으로 남긴다.

    <b>프레임당 한 점만 본다.</b> 홍수 선박은 초 단위로 연사해 dt 가 몇 초로 좁아지고,
    정상 좌표 잡음만으로도 함축 속도가 폭발한다 — fix_v5 오탐의 72% 가 이것이었다.
    한 프레임(60초) 안의 위치는 운동학적으로 같은 점이므로 첫 관측만 쓴다.

    유령 판정 선박은 뺀다 — 가짜 궤적의 운동학 불일치는 좌표 조작이 아니라
    가짜 선박의 성질이고, 정답지도 GHOST_FLEET 로만 라벨한다.
    """
    d = df[df.msg_type.isin((1, 2, 3)) & df.lat.notna() & df.lon.notna()]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    d = d.sort_values(["mmsi", "vsi_time"]).drop_duplicates(subset=["mmsi", "frame"])
    if d.empty:
        return _empty(df)
    g = d.groupby("mmsi")
    dt = g["vsi_time"].diff().dt.total_seconds()
    dlat, dlon = g["lat"].diff(), g["lon"].diff()
    nm = np.sqrt((dlat * 60) ** 2 + (dlon * 60 * np.cos(np.radians(d.lat))) ** 2)
    knots = nm / (dt / 3600.0)
    jump = (dt > 0) & (dt < 600) & (knots > thr["teleport_knots"])

    sog = d.speed.where(d.speed < 102.0)          # 102.3 = 정보 없음
    moving = (dt > 0) & sog.notna() & (sog > 0.5) & (knots > 0.5)
    ratio = knots / sog.replace(0, np.nan)
    kin = moving & ((ratio > thr["kinematic_ratio"]) | (ratio < 1 / thr["kinematic_ratio"]))

    n_jump = jump.groupby(d.mmsi).transform("sum")
    kin_rate = kin.groupby(d.mmsi).transform("mean")
    bad = d.mmsi[(n_jump >= thr["spoof_jump_min"])
                 | (kin_rate >= thr["spoof_kin_ratio"])]
    return _by_vessel(df, bad)


# ── 위협 3 · 스푸핑 (2026-09-30 지시서 §2 (d)) ─────────────────────
def _pos_rows(df: pd.DataFrame) -> pd.Series:
    """선박 위치 보고(1/2/3) 중 좌표가 있는 VDM 행."""
    return (df.msg_type.isin((1, 2, 3)) & df.lat.between(-90, 90) & df.lon.between(-180, 180)
            & _vdm(df))


def _anchor_track(lat: np.ndarray, lon: np.ndarray, t: np.ndarray, km_thr: float,
                  kmh_thr: float, episodic: bool) -> tuple[np.ndarray, np.ndarray]:
    """원래 궤적을 따라가는 앵커에서 `km_thr` 이상 떨어진 행을 가른다.

    앵커 = 마지막으로 "원래 배"로 판정한 행의 위치. 가까운 행만 앵커를 옮긴다 — 먼 행
    (복제 송신기·순간이동 좌표)이 앵커를 끌고 가지 못하게. 첫 행은 원래 배로 본다
    (복제·순간이동은 정상 운항 중인 진짜 배의 항적 중간에 끼어든다 — 생성기 설계 §3).

    episodic=False (복제): 먼 행 = 복제. 원래 배 행과 섞여 와도 행마다 따로 판정한다.
    episodic=True  (순간이동): 앵커에서 `kmh_thr` 보다 빠르게 멀어진 첫 행부터 가까운
        행이 다시 나올 때까지가 한 구간, 그 가까운 첫 행은 "복귀 점프" 행으로 따로 표시.
    반환: (먼 행 bool, 복귀 행 bool)
    """
    from .rssi import haversine_km
    n = len(lat)
    far = np.zeros(n, dtype=bool)
    ret = np.zeros(n, dtype=bool)
    if n == 0:
        return far, ret
    a_lat, a_lon, a_t = lat[0], lon[0], t[0]
    f_lat = f_lon = None                                    # 구간 안 마지막 먼 위치
    out = False
    for i in range(1, n):
        d = float(haversine_km(lat[i], lon[i], a_lat, a_lon))
        if not episodic:
            if d >= km_thr:
                far[i] = True
            else:
                a_lat, a_lon, a_t = lat[i], lon[i], t[i]
            continue
        if not out:
            hours = max((t[i] - a_t) / 3.6e12, 1e-9)       # ns → h
            if d >= km_thr and d / hours >= kmh_thr:
                out = True
                far[i] = True
            else:
                a_lat, a_lon, a_t = lat[i], lon[i], t[i]
        else:
            # 복귀 = 앵커 근처로 돌아왔거나, 마지막 먼 위치에서 다시 km_thr 이상 튀었다
            # (구간이 길어 진짜 배가 앵커에서 멀어졌어도 복귀 점프는 알아본다)
            back = d < km_thr or float(haversine_km(lat[i], lon[i], f_lat, f_lon)) >= km_thr
            if back:
                out = False
                ret[i] = True
                a_lat, a_lon, a_t = lat[i], lon[i], t[i]
            else:
                far[i] = True
        if far[i]:
            f_lat, f_lon = lat[i], lon[i]
    return far, ret


def _split_frames(d: pd.DataFrame, km: float) -> pd.Series:
    """MMSI 별 "같은 프레임에 km 이상 떨어진 두 자리" 프레임이 <b>연속</b>으로 이어진 최장 길이.

    복제는 두 송신기가 동시에 계속 들려 갈라진 프레임이 이어진다. 순간이동도 출발·복귀
    프레임은 두 자리가 섞여 갈라져 보이지만 한 구간에 둘뿐이고 서로 떨어져 있다 — 여러 번
    순간이동한 배를 "갈라진 프레임 수"로 세면 복제로 잘못 간다(ds_007 에서 실제로 그랬다).
    """
    from .rssi import haversine_km
    span = d.groupby(["mmsi", "frame"]).agg(la0=("lat", "min"), la1=("lat", "max"),
                                            lo0=("lon", "min"), lo1=("lon", "max")).reset_index()
    span["split"] = haversine_km(span.la0, span.lo0, span.la1, span.lo1) >= km
    w = span[span.split].sort_values(["mmsi", "frame"])
    if w.empty:
        return pd.Series(dtype=int)
    brk = (w.mmsi != w.mmsi.shift()) | (w.frame - w.frame.shift() != pd.Timedelta(minutes=1))
    run = brk.cumsum()
    size = w.groupby(run)["frame"].transform("size")
    return size.groupby(w.mmsi).max()


def spoof_clone(df: pd.DataFrame, thr: dict,
                exclude_mmsi: set | None = None) -> pd.Series:
    """같은 MMSI 가 같은 프레임에 ≥ 20 km 떨어진 두 자리에서 보고한다 — 복제 송신기.

    두 송신기는 각자 SOTDMA 로 자리를 잡으므로 한 프레임 안에 두 궤적이 섞여 들린다.
    그런 "갈라진 프레임"이 `clone_min_frames`(3) 이상 <b>연속</b>된 MMSI 만 복제로 본다 —
    순간이동은 출발·복귀 프레임만 하나씩 떨어져 갈라져 보인다.

    <b>라벨은 두 번째 송신기 쪽에만.</b> 원래 배의 궤적을 따라가는 앵커(`_anchor_track`)
    에서 `clone_km` 이상 떨어진 행이 복제다. 원래 배가 안 들리고 복제만 들리는 프레임도
    이 방식이면 복제로 간다 — 프레임 단위로 두 극을 나누던 첫 구현은 그런 프레임에서
    앵커가 복제 쪽으로 옮겨 가 방향이 뒤집혔다(ds_007 8척 중 3척).
    """
    out = _empty(df)
    d = df[_pos_rows(df) & (df.mmsi >= SHIP_MMSI_MIN)]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if d.empty:
        return out
    cnt = _split_frames(d, thr["clone_km"])
    cand = set(cnt.index[cnt >= thr["clone_min_frames"]])
    hits = []
    for _, g in d[d.mmsi.isin(cand)].sort_values(["mmsi", "vsi_time"]).groupby("mmsi", sort=False):
        far, _ = _anchor_track(g.lat.to_numpy(float), g.lon.to_numpy(float),
                               g.vsi_time.to_numpy("datetime64[ns]").astype("int64"),
                               thr["clone_km"], 0.0, episodic=False)
        hits.extend(g.index[far])
    if hits:
        out.loc[hits] = True
    return out


def spoof_teleport(df: pd.DataFrame, thr: dict,
                   exclude_mmsi: set | None = None,
                   drop: pd.Series | None = None) -> pd.Series:
    """신고 위치가 원래 궤적에서 ≥ 30 km 로 불가능하게 빨리 튀었다가 돌아온다 — 순간이동.

    `ri_dist_bad`·옛 `spoof_position` 의 속도 문턱(60 kn)은 좌표 잡음·홍수 연사까지
    섞였다. 여기서는 <b>거리와 속도를 함께</b> 본다 — 앵커(마지막 원래 위치)에서
    `teleport_km`(30 km) 이상을 배가 낼 수 없는 속도(`teleport_knots` 60 kn) 이상으로
    멀어지면 순간이동 구간이 시작된다. 가까운 행이 다시 나오면
    구간이 끝나고 그 첫 행(복귀 점프)도 라벨한다(정답지 C2: Q 에서 낸 행 + 복귀 점프 행).

    점프 둘을 "나감·돌아옴"으로 짝짓던 첫 구현은 점프 하나를 놓치면 짝이 어긋나 정상
    구간을 통째로 칠했다(ds_007 오탐 2,106행). 복제 MMSI 와 홍수 프레임 행은 뺀다.
    """
    out = _empty(df)
    m = _pos_rows(df) & (df.mmsi >= SHIP_MMSI_MIN)
    if drop is not None:
        m &= ~drop.reindex(df.index, fill_value=False)
    d = df[m]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if d.empty:
        return out
    d = d.sort_values(["mmsi", "vsi_time"])
    # 먼저 싸게 — 연속 두 행이 teleport_km 이상 떨어진 적이 있는 MMSI 만 추적한다
    from .rssi import haversine_km
    same = d.mmsi.eq(d.mmsi.shift())
    step = pd.Series(haversine_km(d.lat, d.lon, d.lat.shift(), d.lon.shift()), index=d.index)
    cand = set(d.mmsi[same & (step >= thr["teleport_km"])])
    # 속도 문턱 = 배가 낼 수 없는 속도(teleport_knots 60 kn ≈ 111 km/h). "30 km/5분"(360 km/h)
    # 을 그대로 쓰면 배가 몇 분 안 들리다 먼 곳에서 나타난 순간이동을 놓치고, 그 가짜
    # 위치로 앵커가 옮겨 가 진짜 위치로의 복귀를 순간이동으로 오인한다(ds_007 에서 한
    # 배의 정상 행 2,000여 행이 그렇게 칠해졌다).
    kmh = thr["teleport_knots"] * 1.852
    hits = []
    for _, g in d[d.mmsi.isin(cand)].groupby("mmsi", sort=False):
        far, ret = _anchor_track(g.lat.to_numpy(float), g.lon.to_numpy(float),
                                 g.vsi_time.to_numpy("datetime64[ns]").astype("int64"),
                                 thr["teleport_km"], kmh, episodic=True)
        hits.extend(g.index[far | ret])
    if hits:
        out.loc[hits] = True
    return out


def spoof_position_rssi(df: pd.DataFrame, thr: dict, ctx: dict,
                        exclude_mmsi: set | None = None,
                        drop: pd.Series | None = None) -> pd.Series:
    """신고 위치로 계산한 기대 세기와 관측 세기가 체계적으로 어긋난다 — 위치 사칭(S1).

    잔차 = 관측 RSSI − 기대 RSSI(신고 위치, site 1 거리 모델 `rssi.expected_rssi`).
    행 하나는 σ≈10 dB 라 못 가른다. MMSI 마다 1시간(`pos_rssi_window`) 중심 이동창의
    평균 잔차가 `rssi_resid_db` 이상 · `rssi_resid_se`×SE 이상 · 행 수 `pos_rssi_min_n`
    이상인 창에 든 행을 양성으로 친다. site 1 행만 본다(거리 모델이 성립하는 수신소).

    순간이동·복제 행(`drop`)과 유령 선박은 뺀다 — 그 잔차는 다른 라벨의 몫이다.
    """
    from .rssi import NOISE_STD_DB, residual
    out = _empty(df)
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if model is None or site is None:
        return out
    m = _pos_rows(df) & (df.mmsi >= SHIP_MMSI_MIN) & (df.site_id == 1) & df.vsi_rssi.notna()
    if drop is not None:
        m &= ~drop.reindex(df.index, fill_value=False)
    d = df[m]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if d.empty:
        return out
    d = d.sort_values(["mmsi", "vsi_time"])
    r = pd.Series(residual(d.lat, d.lon, d.vsi_rssi, site[0], site[1], model), index=d.index)
    hit = _window_offset(r, d.mmsi, d.vsi_time, thr["pos_rssi_window"],
                         thr["pos_rssi_min_n"], thr, NOISE_STD_DB)
    out.loc[hit.index[hit]] = True
    return out


def _window_offset(r: pd.Series, key: pd.Series, t: pd.Series, window: str,
                   min_n: int, thr: dict, sigma: float) -> pd.Series:
    """키(MMSI)별 시간 중심 이동창의 평균 잔차가 문턱·유의성을 넘는 행."""
    res = []
    for _, g in r.groupby(key, sort=False):
        s = pd.Series(g.to_numpy(), index=pd.DatetimeIndex(t.loc[g.index].to_numpy()))
        roll = s.rolling(window, center=True)
        mean, n = roll.mean(), roll.count()
        se = sigma / np.sqrt(n)
        bad = ((mean.abs() >= thr["rssi_resid_db"]) & (mean.abs() >= thr["rssi_resid_se"] * se)
               & (n >= min_n))
        res.append(pd.Series(bad.to_numpy(), index=g.index))
    return pd.concat(res) if res else pd.Series(dtype=bool)


# 한국(MID 440·441) 선박인데 호출부호가 <b>다른 나라의 ITU 접두</b>로 시작한다 — 국적 모순.
#
# "한국 접두(D7–D9·DS·DT·HL·6K–6N)가 아니면 위반"으로 하면 실해역이 대거 걸린다 —
# 실해역 한국 소형선 93척이 "300KORE"·"SSD"·"B210024" 같은 비정규 문자열을 호출부호
# 칸에 넣는다(Msg 5 3,217행). 그래서 주요 선적국의 배정 접두(ITU 호출부호 배정표)로
# 시작하는 정규 형식만 본다 — 실해역 3일치에서 0건.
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
KOREA_MID = (440, 441)


def _norm_text(s: pd.Series) -> pd.Series:
    return (s.fillna("").astype(str).str.upper().str.replace("@", "", regex=False)
            .str.replace(" ", "", regex=False))


def spoof_static_data(df: pd.DataFrame, thr: dict, ctx: dict) -> pd.Series:
    """정적 정보(Msg 5)가 모순된다 — 정적 정보 사칭(S2).

        (i)  한국 MID(440·441) 선박의 호출부호가 다른 나라 ITU 접두로 시작한다
             (`FOREIGN_CALLSIGN_PREFIX`, 정규 형식 4~7자만)
        (ii) 선명·목적지·치수 중 하나가 24시간 안에 `static_distinct_min`(4)가지 이상의
             값을 가진다. 정상 선박은 항차가 바뀔 때 목적지를 고치거나 트랜스폰더 두 대가
             두 값을 오갈 뿐이다 — 실해역 3일치 최대 3가지(목적지). 변동 <b>횟수</b>로
             세면 두 값을 수백 번 오가는 배(273378130 410회)가 걸려 가짓수로 센다.
             빈 값·치수 0/미상은 "정보 없음"이라 가짓수에서 뺀다.

    양성은 그 MMSI 의 위치 보고·Msg 5 전부다(배 단위 성격 판정 — `_by_vessel` 정례).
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

    # 24시간 칸 — 그 MMSI 의 첫 Msg 5 부터 24시간 단위로 자른다
    first = m5.groupby("mmsi")["vsi_time"].transform("min")
    day = ((m5.vsi_time - first) // pd.Timedelta(thr["static_change_window"])).astype(int)
    dims = m5[["to_bow", "to_stern", "to_port", "to_starboard"]].fillna(0).astype(int)
    fields = {
        "name": _norm_text(m5.shipname),
        "dest": _norm_text(m5.destination),
        "dims": dims.astype(str).agg(",".join, axis=1).where(dims.sum(axis=1) > 0, ""),
    }
    for sig in fields.values():
        v = sig.where(sig != "")
        nd = v.groupby([m5.mmsi, day]).nunique()
        bad |= set(nd.index.get_level_values(0)[nd >= thr["static_distinct_min"]])
    if not bad:
        return out
    return df.mmsi.isin(bad) & df.msg_type.isin((1, 2, 3, 5)) & _vdm(df)


def ch_alternation_fail(df: pd.DataFrame, thr: dict,
                        exclude_mmsi: set | None = None,
                        drop: pd.Series | None = None) -> pd.Series:
    """연속 운용 중인 배가 `ch_fail_frames`(4) 프레임 연속 한 채널로만 보고한다.

    SOTDMA 는 송신마다 A·B 를 번갈아 쓴다(§A2-3.1.4) — 한 프레임에 두 번 이상
    보고하면 두 채널이 다 보여야 하고, 프레임에 한 번이면 프레임마다 바뀌어야 한다.
    <b>프레임이 비지 않고 이어진 구간</b>만 본다 — 수신 공백을 사이에 둔 두 프레임은
    교대 여부를 알 수 없다. 룰베이스 R5(CH_NO_ALTERNATION)는 선박 단위 비율이라
    생성 데이터의 구간 주입과 입도가 달라 이 코드를 따로 둔다.
    """
    out = _empty(df)
    m = (df.msg_type.isin((1, 2, 3)) & (df.mmsi >= SHIP_MMSI_MIN) & _vdm(df)
         & df.channel.isin(("A", "B")))
    if drop is not None:
        m &= ~drop.reindex(df.index, fill_value=False)
    d = df[m]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if d.empty:
        return out
    g = d.groupby(["mmsi", "frame"])["channel"]
    fr = pd.DataFrame({"nch": g.nunique(), "n": g.size(), "first": g.first()}).reset_index()
    fr["ch"] = np.where(fr.nch == 1, fr["first"], "AB")
    # 들린 보고가 적은 프레임은 증거가 못 된다 — 6번 중 2번만 들려도 둘이 같은 채널일
    # 확률이 40% 다. `ch_fail_min_reports` 미만인 프레임은 구간을 끊는다.
    fr.loc[fr.n < thr["ch_fail_min_reports"], "ch"] = "?"
    fr = fr.sort_values(["mmsi", "frame"])
    new_run = ((fr.mmsi != fr.mmsi.shift()) | (fr.ch != fr.ch.shift())
               | (fr.frame - fr.frame.shift() != pd.Timedelta(minutes=1))
               | fr.ch.isin(("AB", "?")))
    run = new_run.cumsum()
    size = fr.groupby(run)["ch"].transform("size")
    bad = fr[fr.ch.isin(("A", "B")) & (size >= thr["ch_fail_frames"])]
    if bad.empty:
        return out
    pair = pd.MultiIndex.from_frame(bad[["mmsi", "frame"]])
    key = pd.MultiIndex.from_arrays([d.mmsi, d.frame])
    out.loc[d.index[key.isin(pair)]] = True
    return out


def spoof_asm_rssi(asm: pd.DataFrame, ais: pd.DataFrame, ctx: dict,
                   thr: dict | None = None) -> pd.Series:
    """같은 MMSI 의 ASM 세기와 AIS 세기가 서로 다른 자리에서 왔다 — ASM 사칭(S4).

    행 하나로는 못 가른다(관측 잡음 σ≈10 dB). <b>평균 잔차의 차</b>로 판정한다.
        잔차 = 관측 RSSI − 거리 모델 기대 RSSI(신고 위치, site 1)
        ASM 행에는 좌표가 없어 같은 MMSI 의 가장 가까운 AIS 위치 보고 좌표를 쓴다
        (그 배가 "여기 있다"고 신고한 자리 — 사칭 ASM 은 이 자리에서 오지 않는다).
        MMSI 별 창(`asm_rssi_window` 24시간 — 배 단위)마다 r_AIS·r_ASM 평균,
        SE = 10·√(1/n_AIS + 1/n_ASM).
        위반: |r_ASM − r_AIS| ≥ `asm_rssi_db`(6) 이고 ≥ `asm_rssi_se`(2.5)·SE,
        n_ASM ≥ `asm_rssi_min_n`(25). 그 창의 ASM 행에 라벨.

    asm: ASM 판정 표(asm/data.load — mmsi·vsi_time·vsi_rssi·site_id)
    ais: threat 판정 표(위치 보고 행을 쓴다). 반환은 asm 인덱스의 bool.
    """
    from .rssi import NOISE_STD_DB, expected_rssi, haversine_km
    t = {**THRESHOLDS, **(thr or {})}
    out = pd.Series(False, index=asm.index)
    # AIS 쪽 기준을 깨끗이 — 유령·홍수 선박은 통째로, 복제·순간이동·홍수 프레임 행은 뺀다.
    # 그 좌표·세기는 그 배가 실제로 있던 자리가 아니다(ds_007 오탐의 절반이 홍수 선박 세 척·
    # 순간이동 배 한 척이었다).
    ghost = ghost_fleet(ais, t)
    bad_mmsi = set(ais.mmsi[ghost]) | set(ais.mmsi[slot_flood(ais, t)])
    fl = _flood_frame(ais, t)
    clone = spoof_clone(ais, t, exclude_mmsi=bad_mmsi)
    tele = spoof_teleport(ais, t, exclude_mmsi=bad_mmsi | set(ais.mmsi[clone]), drop=fl)
    ais = ais[~(clone | tele | fl) & ~ais.mmsi.isin(bad_mmsi)]
    asm = asm[~asm.mmsi.isin(bad_mmsi)]
    ctx = build_rssi_context(ais, ctx)
    model, site = ctx.get("rssi_model"), ctx.get("site1")
    if model is None or site is None or asm.empty:
        return out
    p = ais[_pos_rows(ais) & (ais.site_id == 1) & ais.vsi_rssi.notna()
            & (ais.mmsi >= SHIP_MMSI_MIN)]
    p = p[["mmsi", "vsi_time", "lat", "lon", "vsi_rssi"]].sort_values("vsi_time")
    a = asm[(asm.site_id == 1) & asm.vsi_rssi.notna() & asm.mmsi.isin(set(p.mmsi))]
    if a.empty or p.empty:
        return out
    a = a[["mmsi", "vsi_time", "vsi_rssi"]].reset_index().sort_values("vsi_time")
    near = pd.merge_asof(a, p[["mmsi", "vsi_time", "lat", "lon"]], on="vsi_time",
                         by="mmsi", direction="nearest",
                         tolerance=pd.Timedelta(t["asm_pos_tol"]))
    near = near.dropna(subset=["lat", "lon"])
    r_asm = near.vsi_rssi.astype(float) - expected_rssi(
        haversine_km(near.lat, near.lon, *site), model)
    r_ais = p.vsi_rssi.astype(float) - expected_rssi(
        haversine_km(p.lat, p.lon, *site), model)
    w = t["asm_rssi_window"]
    hits = []
    for mm, ga in near.assign(r=r_asm.to_numpy()).groupby("mmsi", sort=False):
        gp = p[p.mmsi == mm].assign(r=r_ais[p.mmsi == mm].to_numpy())
        # 두 스트림을 한 시간축에 두고 ASM 행 시각마다 창 통계를 낸다
        sa = pd.Series(ga.r.to_numpy(), index=pd.DatetimeIndex(ga.vsi_time))
        sp = pd.Series(gp.r.to_numpy(), index=pd.DatetimeIndex(gp.vsi_time))
        ra = sa.rolling(w, center=True)
        ma, na = ra.mean(), ra.count()
        # AIS 창 평균을 ASM 시각에 맞춘다 — 누적합 차로 [t−w/2, t+w/2] 구간 평균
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
        bad = ((diff >= t["asm_rssi_db"]) & (diff >= t["asm_rssi_se"] * se)
               & (na.to_numpy() >= t["asm_rssi_min_n"]) & (npa > 0))
        hits.extend(ga["index"].to_numpy()[bad])
    if hits:
        out.loc[hits] = True
    return out


def on_land_rule(df: pd.DataFrame, thr: dict,
                 exclude_mmsi: set | None = None) -> pd.Series:
    """항행수역 격자 밖 좌표.

    격자는 실측 항적이 지나간 자리라 정식 해안선보다 보수적이다. 한 건이 경계에
    걸치는 것은 흔하므로, 그 배의 좌표가 <b>거듭</b>(비율 land_ratio 이상) 격자
    밖일 때만 본다. 진짜 육지 선박은 재적의 절반 이상이 격자 밖이었고(fix_v5 최소
    52%), 좌표 조작 선박의 점프 이탈은 그보다 낮다 — 0.6 이 그 사이를 가른다.

    유령·스푸핑 판정 선박은 뺀다 — 가짜·조작 좌표가 격자 밖에 찍히는 것은 육지
    송신이 아니고, 정답지도 ON_LAND 로 라벨하지 않는다.
    """
    m = df.lat.notna() & df.lon.notna() & (df.mmsi >= SHIP_MMSI_MIN) \
        & df.msg_type.isin((1, 2, 3))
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


# ── 위협 5 · 룰베이스가 못 잡는 셋 ──────────────────────────────────
def slot_reselect_out_of_si(df: pd.DataFrame, thr: dict) -> pd.Series:
    """선택구간(SI) 밖에서 슬롯을 다시 잡았다.

    §A2-3.3.1.2 — 재선택은 공칭 슬롯(NS)의 <b>±0.1×NI</b> 안에서만 해야 한다.
    주입기는 그 3~5배 밖으로 던진다.

    <b>한 건의 편차로는 못 가른다.</b> comm state 의 offset 은 <b>현재 슬롯</b> 기준
    이동량이라, NS 에서 이미 밀려나 있는 상태에서 반대쪽 NS±SI 밖으로 던지면 offset
    은 정상 크기로 보인다 — 위반 행의 절반이 그랬다. 대신 위반 선박의 t0 행들은
    편차가 큰 값·작은 값을 <b>오가는 진동</b>을 보이므로(NS 를 사이에 두고 왕복),
    t0 스트림의 고편차 비율을 이동창으로 본다.

    NI 는 그 배의 프레임당 점유 슬롯 수로 추정한다(NI = 2250/Rr).
    """
    d = df[df.msg_type.isin((1, 2)) & df.vsi_slot.notna() & df.sub_message.notna()
           & (df.slot_timeout == 0)].sort_values(["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    spf = df[df.msg_type.isin((1, 2, 3))].groupby(["mmsi", "frame"])["vsi_slot"] \
        .nunique().groupby("mmsi").median()
    ni = 2250.0 / d.mmsi.map(spf).clip(lower=1)
    dev = (d.sub_message.astype(int) - 2250).abs()
    hidev = (dev > np.maximum(ni * thr["reselect_dev_rel"],
                              thr["reselect_dev_min"])).astype(float)
    w = thr["reselect_window"]
    rate = hidev.groupby(d.mmsi).transform(
        lambda s: s.rolling(w, min_periods=max(4, w // 3), center=True).mean())
    out = _empty(df)
    out.loc[d.index[rate.notna() & (rate >= thr["reselect_rate"])]] = True
    return out


def slot_sync_offset_dist(df: pd.DataFrame, thr: dict,
                          drop: pd.Series | None = None) -> pd.Series:
    """선언한 슬롯과 실린 슬롯의 차이가 <b>늘 37.5 의 배수</b>다 = 시계가 어긋났다.

    `sub_message` 가 슬롯 번호를 뜻하는 것은 <b>time-out ∈ {2,4,6}</b> 일 때뿐이다
    (0 이면 offset, 홀수면 UTC/수신국 수). 그 밖의 행을 섞으면 정상 국도 차이가
    0 이 아니라 판정이 무너진다.

    시계 오차 1초 = 37.5슬롯. 한 번짜리 오기입은 차이가 매번 다르고, 시계 오차는
    늘 같은 배수로 보인다 — 이 일정함이 둘을 가르는 지문이다.

    양성은 그 배의 전 메시지지만 <b>홍수 프레임 행은 뺀다</b> — 정답지가 그 행을
    SLOT_FLOOD 로만 라벨하기 때문이다(fix_v5 오탐의 95%).
    """
    d = df[df.msg_type.isin((1, 2)) & df.slot_timeout.isin((2, 4, 6))
           & df.sub_message.notna() & df.vsi_slot.notna()]
    if d.empty:
        return _empty(df)
    diff = (d.vsi_slot - d.sub_message) % 2250
    signed = np.where(diff > 1125, diff - 2250, diff)
    unit = thr["sync_unit"]
    k = np.round(signed / unit)
    is_mult = (np.abs(signed - k * unit) <= thr["sync_unit_tol"]) & (k != 0)
    mult = pd.Series(is_mult, index=d.index)
    n = mult.groupby(d.mmsi).transform("size")
    rate = mult.groupby(d.mmsi).transform("mean")
    bad = d.mmsi[(n >= thr["sync_min_msgs"]) & (rate >= thr["sync_same_ratio"])]
    out = _by_vessel(df, bad)
    if drop is not None:
        out &= ~drop
    return out


def timeout_dist_bad(df: pd.DataFrame, thr: dict,
                     drop: pd.Series | None = None) -> pd.Series:
    """이 국의 최근 송신 중 time-out ≥ 3 인 비율이 지나치게 낮다.

    정상 국은 슬롯을 잡을 때마다 3~7 을 방송하므로, 관측을 모아 보면 3 이상이 절반쯤
    된다. 재부여 값을 1~2 로만 쓰는 고장 장비는 그 비율이 몇 % 로 떨어진다.

    <b>이동창으로 보고, 창 안에서도 time-out ≤ 2 인 행만 집는다.</b> 고장이
    간헐적이면 재적 전체 평균은 희석되고, 창만 보면 창에 낀 정상 행(건강한 슬롯의
    2→1→0 감쇠)까지 딸려 온다. 홍수 프레임 행은 창에서 뺀다 — 홍수 연사의 time-out
    은 이 배 장비의 분포가 아니다.

    행 정밀도의 천장은 정답지 입도다 — 생성기는 라벨을 '주입 커밋 다음 송신'에
    실으므로(피기백) 위반 구간 행의 일부에만 정답 라벨이 있다. 선박·구간 단위로는
    fix_v5 에서 정밀 100%/검출 85% 를 확인했다.
    """
    d = df[df.msg_type.isin((1, 2)) & df.slot_timeout.notna()]
    if drop is not None:
        d = d[~drop.reindex(d.index, fill_value=False)]
    d = d.sort_values(["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    hi = (d.slot_timeout >= 3).astype(float)
    w = thr["timeout_window"]
    roll = hi.groupby(d.mmsi).transform(
        lambda s: s.rolling(w, min_periods=max(20, w // 5), center=True).mean())
    out = _empty(df)
    out.loc[d.index[roll.notna() & (roll < thr["timeout_high_ratio"])
                    & (d.slot_timeout <= 2)]] = True
    return out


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
    for _, g in d.groupby("mmsi", sort=False):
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

        정박·계류(status 1·5) & (SOG ≤ 3 kn 또는 속도 없음) → 180   (ri_table1_status 이고 status 열이 있을 때)
        정박·계류 & SOG > 3                                  → 10
        SOG ≤ 14 (또는 속도 없음)                            → 10, 변침 3⅓ (ri_table1_turning)
        SOG ≤ 23                                             → 6,  변침 2
        > 23                                                 → 2
    생성기 `ReportIntervalTable.lookup` · 동결 룰베이스 `logic.expected_interval_sec` 과 같은 해석(2026-10-08 §4-1).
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


def ri_dist_bad(df: pd.DataFrame, thr: dict,
                exclude_mmsi: set | None = None,
                drop: pd.Series | None = None) -> pd.Series:
    """보고 간격이 공칭 주기의 절반보다 꾸준히 짧다 — 보고주기 과속 설정.

    Table 1 의 공칭 주기(`table1_nominal` — 정박·계류 180 s, SOG 구간 10·6·2 s, 변침 3⅓·2 s)를
    기준으로, 간격이 그 `ri_fast_factor` 배 미만인 보고의 비율을 `ri_window` 건 중심 이동창으로 보고
    `ri_rate` 를 넘으면 위반. 주입기는 공칭의 0.2~0.4 배를 재적 내내 쓰므로 위반 구간에서는 이 비율이
    1 에 붙는다. 세 값의 근거(분포 측정)는 docs/datagen/2026-10-08-ml-unify-CHANGES.md §3.

    2026-10-08 전에는 SOG 만 봤다(정박 배의 180 s 분기·변침 분기 없음) — 항해 상태는 엔진 조회에 없어
    호출자가 `status` 열을 붙여 줄 때만 반영된다(없으면 SOG 구간만, 변침은 선수·침로로 본다).

    동결 룰베이스의 RI_TOO_FAST 는 §A2-3.3.5.5 확인 창 전제가 생성 데이터의 주입
    방식과 어긋나 검출률 2.7% 에 그친다 — 그래서 분포 기반 코드를 새로 만든다
    (TIMEOUT_DIST_BAD 와 같은 정례). 홍수 프레임·유령 선박은 뺀다.
    """
    d = df[df.msg_type.isin((1, 2, 3))]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if drop is not None:
        d = d[~drop.reindex(d.index, fill_value=False)]
    d = d.sort_values(["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    dt = d.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
    nominal = table1_nominal(d, thr)
    fast = (dt > 0) & (dt < nominal * thr["ri_fast_factor"])
    w = thr["ri_window"]
    rate = fast.astype(float).groupby(d.mmsi).transform(
        lambda s: s.rolling(w, min_periods=w // 2, center=True).mean())
    out = _empty(df)
    out.loc[d.index[rate.notna() & (rate > thr["ri_rate"])]] = True
    return out


def ri_dist_slow(df: pd.DataFrame, thr: dict, ctx: dict | None = None,
                 exclude_mmsi: set | None = None,
                 drop: pd.Series | None = None) -> pd.Series:
    """보고 간격이 공칭 주기보다 꾸준히 길다 — 과소 보고 설정(동결 RI_UNDER_REPORT 의 분포 기반 짝, 2026-10-08 §4-2).

    창(`ri_window` 건 중심)마다 네 가지를 본다 — 수신 유실("못 받은 것")과 가르는 근거는 ②③④.
      ① 느린 보고 비율: 간격 > 공칭×`ri_slow_factor` 인 비율 ≥ `ri_slow_rate`
      ② 창 안 (간격/공칭) 의 p10 ≥ `ri_slow_p10`: 유실은 간격을 늘리기만 하고 <b>가장 짧은 간격</b>은 남긴다 — 동결 룰베이스
         RI_UNDER_REPORT 의 전제(achieved_ratio_floor)와 같다. 생성기도 2·3·4배 정수배로 주입한다.
      ③ 지배 배수 몫 ≥ `ri_slow_dom_share`(k≥2): 설정이 느린 배는 간격이 늘 같은 배수(k×공칭)라 반올림 배수 하나가 창을 지배하고,
         유실은 1×·2×·3× 가 섞여 어느 배수도 지배하지 못한다 — ds_007 측정 정상 유실 창 p99 0.25 ↔ 주입 창 p10 0.32.
      ④ 창 안 평균 SNR ≥ `ri_slow_snr_min`: 수신 한계에서 못 받은 배는 SNR 이 낮다 — 정상 유실 창 p99 18 ↔ 주입 창 p10 27.
      ⑤ 창 안 격자 편차 중앙값 ≤ `ri_slow_grid_dev`: 과소 보고는 정수배 격자 위, 보고주기 부적합(RI_INTERVAL_BAD, k±0.3~0.45)은 격자 밖 —
         이 조건이 없으면 ds_008 에서 부적합 배 603행을 과소 보고로 잘못 집는다.
    근거 수치는 CHANGES §4-2. RSSI 잔차(거리 모델 기준)는 가르지 못해 쓰지 않는다(측정: 정상 유실 창과 주입 창의 잔차 분포가 겹침).
    홍수 프레임·유령 선박은 뺀다.
    """
    d = df[df.msg_type.isin((1, 2, 3))]
    if exclude_mmsi:
        d = d[~d.mmsi.isin(exclude_mmsi)]
    if drop is not None:
        d = d[~drop.reindex(d.index, fill_value=False)]
    d = d.sort_values(["mmsi", "vsi_time"])
    if d.empty:
        return _empty(df)
    dt = d.groupby("mmsi")["vsi_time"].diff().dt.total_seconds()
    nominal = table1_nominal(d, thr)
    ratio = dt / nominal
    w = thr["ri_window"]
    g = d.mmsi

    def roll(s: pd.Series, fn="mean"):
        r = s.groupby(g).transform(lambda x: getattr(x.rolling(w, min_periods=w // 2, center=True), fn)())
        return r

    valid = dt > 0
    slow = pd.Series(np.where(valid, (ratio > thr["ri_slow_factor"]).astype(float), np.nan), index=d.index)
    rate = roll(slow)
    p10 = ratio.where(valid).groupby(g).transform(lambda x: x.rolling(w, min_periods=w // 2, center=True).quantile(0.10))
    k = np.round(ratio)
    shares = np.column_stack([roll(pd.Series(np.where(valid, (k == kk).astype(float), np.nan), index=d.index)).to_numpy()
                              for kk in range(1, 7)])
    with np.errstate(invalid="ignore"):
        dom_share = np.nanmax(np.where(np.isnan(shares), -1, shares), axis=1)
        dom_k = np.argmax(np.where(np.isnan(shares), -1, shares), axis=1) + 1
    snr_w = roll(d.vsi_snr.astype(float)) if "vsi_snr" in d.columns else pd.Series(np.nan, index=d.index)
    gdev = (ratio - k).abs().where(valid).groupby(g).transform(
        lambda x: x.rolling(w, min_periods=w // 2, center=True).median())
    hit = (rate.notna() & (rate >= thr["ri_slow_rate"]) & (p10 >= thr["ri_slow_p10"])
           & (dom_k >= 2) & (dom_share >= thr["ri_slow_dom_share"])
           & (snr_w.isna() | (snr_w >= thr["ri_slow_snr_min"]))
           & (gdev <= thr["ri_slow_grid_dev"]))
    out = _empty(df)
    out.loc[d.index[hit]] = True
    return out


# ── 전체 실행 ───────────────────────────────────────────────────────
def build_rssi_context(df: pd.DataFrame, ctx: dict | None,
                       exclude_mmsi: set | None = None) -> dict:
    """site 1 거리 모델을 이 데이터의 선박 위치 보고로 적합해 ctx 에 얹는다.

    ctx["sites"] 에 rx_sites(site_id·lat·lon)가 있어야 한다. 없거나 표본이 부족하면
    모델 없이 돌려준다 — RSSI 기반 근거만 꺼지고 나머지 룰은 그대로 돈다.
    """
    from .rssi import fit_distance_model
    ctx = dict(ctx or {})
    sites = ctx.get("sites")
    if sites is None or "rssi_model" in ctx:
        return ctx
    s1 = sites[sites.site_id == 1]
    if s1.empty:
        return ctx
    lat0, lon0 = float(s1.lat.iloc[0]), float(s1.lon.iloc[0])
    ship = df[(df.site_id == 1) & df.msg_type.isin((1, 2, 3)) & (df.mmsi >= SHIP_MMSI_MIN)
              & df.vsi_rssi.notna() & df.lat.between(-90, 90) & df.lon.between(-180, 180)]
    if "sentence_type" in ship.columns:
        ship = ship[ship.sentence_type.fillna("VDM") == "VDM"]
    if exclude_mmsi:
        ship = ship[~ship.mmsi.isin(exclude_mmsi)]
    model = fit_distance_model(ship.lat.values, ship.lon.values,
                               ship.vsi_rssi.values, lat0, lon0)
    ctx["site1"] = (lat0, lon0)
    ctx["rssi_model"] = model
    return ctx


def detect_all(df: pd.DataFrame, thr: dict | None = None,
               ctx: dict | None = None, detail: dict | None = None) -> pd.DataFrame:
    """모든 규칙을 돌려 코드별 bool 컬럼 한 장으로 돌려준다.

    순서가 곧 오염 제거다 — 유령·홍수를 먼저 확정하고, 이력 기반 규칙은 그
    선박·프레임을 빼고 본다. 육지 규칙은 스푸핑 판정까지 빼야 한다(조작 좌표의
    격자 밖 이탈은 육지 송신이 아니다).

    ctx (선택, 2026-09-30) — 판정 표 밖의 자료. 없으면 그 자료가 필요한 근거만 꺼진다.
        sites   rx_sites (site_id·lat·lon) — RSSI 거리 모델의 기준점
        msg20   Msg 20 예약 블록 (data.load_msg20_blocks)
        msg5    Msg 5 정적 정보 (data.load_msg5)
    detail (선택) — 넘기면 근거별 판정을 채워 준다(측정·문서용).
    """
    from .whitelist import load_whitelist
    t = {**THRESHOLDS, **(thr or {})}
    wl = load_whitelist()
    ghost = ghost_fleet(df, t)
    flood = slot_flood(df, t)
    flood_rows = _flood_frame(df, t)
    ghost_mmsi = set(df.mmsi[ghost])
    ctx = build_rssi_context(df, ctx, exclude_mmsi=ghost_mmsi)
    # 선박 사칭 — 복제 → 순간이동 → 세기 순. 앞 것의 행은 뒤 것에서 뺀다(오염 제거).
    # 홍수 프레임 행도 뺀다 — 정답지가 그 행을 SLOT_FLOOD 로만 라벨하고, 연사의 좌표·세기는
    # 그 배의 궤적이 아니다(ds_006 순간이동 오탐 2,700행·위치 사칭 오탐 16,801행이 홍수 행).
    clone = spoof_clone(df, t, exclude_mmsi=ghost_mmsi)
    teleport = spoof_teleport(df, t, exclude_mmsi=ghost_mmsi | set(df.mmsi[clone]),
                              drop=flood_rows)
    # 홍수 선박은 통째로 뺀다 — 홍수 프레임 밖 행도 세기 흐름이 주입으로 뒤틀려 있다
    # (ds_007 위치 사칭 오탐 1,039행 중 879행이 홍수 선박 두 척의 비홍수 행).
    flood_mmsi = set(df.mmsi[flood])
    pos_rssi = spoof_position_rssi(df, t, ctx, exclude_mmsi=ghost_mmsi | flood_mmsi,
                                   drop=clone | teleport | flood_rows)
    # 옛 운동학 판정(점프·속도 불일치)은 라벨이 아니라 ON_LAND 의 제외 집합으로만 남긴다 —
    # 조작 좌표의 격자 밖 이탈은 육지 송신이 아니다(2026-08-26 오염 제거 정례)
    kin = spoof_position(df, t, exclude_mmsi=ghost_mmsi)
    spoof_mmsi = set(df.mmsi[kin | clone | teleport | pos_rssi])
    unauth = unauth_by_msg(df, t)
    sbs, sbs_parts = spoof_base_station(df, t, wl, ctx)
    # 라벨 계층 — 정답지는 관할 밖 국 행에 상위 SPOOF_BASE_STATION 과 하위 :FOREIGN 을 함께
    # 단다(ds_007: 671행 전부 "SPOOF_BASE_STATION|SPOOF_BASE_STATION:FOREIGN"). 판정도 같게.
    foreign = spoof_base_station_foreign(df, wl)
    sbs = sbs | foreign
    if detail is not None:
        detail["SPOOF_BASE_STATION"] = sbs_parts
        detail["rssi_model"] = ctx.get("rssi_model")
    return pd.DataFrame({
        "UNAUTH_BASE_STATION":       unauth["UNAUTH_BASE_STATION"],
        "SPOOF_BASE_STATION":        sbs,
        "SLOT_FLOOD":                flood,
        "GHOST_FLEET":               ghost,
        "INTERROGATION_FLOOD":       interrogation_flood(df, t),
        "SPOOF_POSITION_RSSI":       pos_rssi,
        "SPOOF_STATIC_DATA":         spoof_static_data(df, t, ctx),
        "ON_LAND":                   on_land_rule(df, t, exclude_mmsi=ghost_mmsi | spoof_mmsi),
        "SLOT_RESELECT_OUT_OF_SI":   slot_reselect_out_of_si(df, t),
        "SLOT_SYNC_OFFSET_DIST":     slot_sync_offset_dist(df, t, drop=flood_rows),
        "TIMEOUT_DIST_BAD":          timeout_dist_bad(df, t, drop=flood_rows),
        "RI_DIST_BAD":               ri_dist_bad(df, t, exclude_mmsi=ghost_mmsi,
                                                 drop=flood_rows),
        "SPOOF_BASE_STATION:FOREIGN": foreign,
        "UNAUTH_ASSIGNMENT":         unauth["UNAUTH_ASSIGNMENT"],
        "UNAUTH_CHANNEL_MGMT":       unauth["UNAUTH_CHANNEL_MGMT"],
        "UNAUTH_RESERVATION":        unauth["UNAUTH_RESERVATION"],
        "SPOOF_CLONE":               clone,
        "SPOOF_TELEPORT":            teleport,
        "CH_ALTERNATION_FAIL":       ch_alternation_fail(df, t, exclude_mmsi=ghost_mmsi,
                                                         drop=flood_rows),
        "RI_DIST_SLOW":              ri_dist_slow(df, t, ctx, exclude_mmsi=ghost_mmsi | flood_mmsi,
                                                  drop=flood_rows),
    }, index=df.index)
