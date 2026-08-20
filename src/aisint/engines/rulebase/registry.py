"""규칙 카탈로그 — 설계서 1.4 (0): 모든 규칙 설명의 단일 출처.

화면의 도움말(ⓘ)·이벤트 설명문·CSV 내보내기가 전부 여기서 나온다.
설명문(explain)은 이벤트 행(dict)을 받아 사람이 읽는 문장을 만든다 —
문장이 곧 판정 근거가 되도록 근거값을 반드시 문장 안에 박는다.
"""
from dataclasses import dataclass, field
from typing import Callable

# 판정 파라미터 기본값 (사이드바 슬라이더의 초기값)
DEFAULTS = dict(
    grid_tol=0.2,        # 정수배 격자 허용오차(비율) — SOTDMA 선택구간 ±0.2·NI 근거
    fast_factor=0.5,     # 이 비율 미만이면 과도한 보고
    decode_margin=10.0,  # 신호여유(dB) < 이 값 → 환경성 유실 추정
    r5_min_pairs=20,     # 채널 교차 판정에 필요한 최소 증거 쌍
    r5_same_thr=0.30,    # 같은채널 증거 쌍 비율 임계
    r5_skew_thr=0.95,    # 단일 채널 고착 판정 채널 쏠림 임계
    # 선박 단위 판정 (위반/관찰/정상/표본부족) — 이벤트 1건 ≠ 위반 선박
    v_min_msgs=50,       # 이보다 적으면 표본부족
    v_viol_rate=0.05,    # 위반 메시지율 ≥ 이 값 (그리고 이벤트 ≥ v_min_events) → 위반
    v_min_events=20,
    v_obs_rate=0.01,     # 위반 메시지율 ≥ 이 값 또는 이벤트 ≥ 5 → 관찰
    # 슬롯 체인 선박 통계 (개별 누락은 수신 유실과 구분 불가 → 선박 비율로 판정)
    chain_min_checks=100,   # 검사 가능한 체인 표본 최소
    chain_fail_thr=0.30,    # 미확인 누락 비율 ≥ 이 값 → 체인 불량(위반)
)

# SLOT_NUM 오프셋 분류 상수 (실측 근거 — 설계서 1.2 R1-2)
SYNC_MIN_EVENTS = 10     # 선박당 최소 불일치 표본
SYNC_DOM_FRAC = 0.7      # 최빈 delta 가 불일치의 이 비율 이상이면 '일정'
SYNC_SLOT_TOL = 2        # 37.5 정수배(=정수 초)로 보는 슬롯 허용오차
HOLD_SITES = (7,)        # 수신기 동기 의심 장소 — SLOT_NUM 판정 보류 (설계서 8-3)

# 침범 판정의 선박 간 거리 기준 (실측: 침범 이벤트의 89%가 15km 이내)
# 거리는 한 방향으로만 쓴다 — 근거리(≤15km)는 '반드시 서로 들린다'의 근거가 되지만,
# 원거리는 '안 들린다'의 근거가 못 된다(덕팅·안테나 높이에 따라 40km+ 수신 가능,
# 2026-08-04 사용자 지적으로 원거리=정상재사용 판정 제거).
INTR_NEAR_KM = 15.0
INTR_HAB_RATE = 0.005    # 상습 침범: 근거리 침범 / 자기 송신 ≥ 0.5%
INTR_HAB_MIN = 20        #            그리고 근거리 침범 ≥ 20건


def _f(v, fmt="{:.1f}", na="?"):
    try:
        if v is None or v != v:      # NaN
            return na
        return fmt.format(v)
    except (TypeError, ValueError):
        return na


@dataclass(frozen=True)
class Rule:
    code: str
    name: str            # 짧은 한국어 이름 (뱃지·표)
    group: str           # R1-1 / R1-2 / R1-3 / R5
    kind: str            # violation(위반) | hold(보류) | info(참고)
    standard: str        # 근거 (M.1371 / 상세설계서 절)
    what: str            # 규칙이 요구하는 것
    how: str             # 우리가 판정하는 방법
    explain: Callable[[dict], str] = field(repr=False, default=lambda e: "")


_R: dict[str, Rule] = {}


def _reg(rule: Rule):
    _R[rule.code] = rule


# ── R1-1 보고 간격 ────────────────────────────────────────────
_reg(Rule(
    "RI_TOO_FAST", "과도한 보고", "R1-1", "violation",
    "M.1371 Table 1 / 상세설계서 5.2-5)①",
    "보고 간격은 SOG·항해상태·변침에 따른 기대 주기를 따라야 한다",
    "실제 간격 / 기대 주기 비율이 fast_factor 미만",
    lambda e: (f"간격 {_f(e.get('actual_gap'))}초 — 기대 {_f(e.get('expected_interval'), '{:.1f}')}초의 "
               f"{_f(e.get('ratio'), '{:.2f}')}배로 지나치게 잦음"
               f" (당시 SOG {_f(e.get('speed'))}kn)")))
_reg(Rule(
    "RI_INTERVAL_BAD", "보고주기 부적합", "R1-1", "violation",
    "M.1371 Table 1 / 상세설계서 5.2-5)①",
    "간격이 기대 주기의 정수배 격자 위에 있어야 한다(유실 시에도 격자는 유지됨)",
    "|실제 − k·기대| 가 허용오차(기대의 ±20%, 정박 180초는 ±3초)를 초과",
    lambda e: (f"간격 {_f(e.get('actual_gap'))}초 — 기대 {_f(e.get('expected_interval'), '{:.1f}')}초의 "
               f"어느 정수배와도 안 맞음 (가장 가까운 {_f(e.get('k'), '{:.0f}')}배에서 "
               f"{_f(e.get('dev'))}초 이탈, 허용 {_f(e.get('allowed'))}초)")))
_reg(Rule(
    "RI_UNDER_REPORT", "과소 보고", "R1-1", "violation",
    "M.1371 Table 1 / 상세설계서 5.2-5)①",
    "평균 보고율이 규정을 달성해야 한다",
    "간격이 기대의 k배(k≥2)이고, 이 선박의 달성 최소간격(p10)이 기대의 1.5배 이상 "
    "— 유실로는 설명되지 않는 습성적 저율 송신",
    lambda e: (f"간격 {_f(e.get('actual_gap'))}초 = 기대 {_f(e.get('expected_interval'), '{:.1f}')}초의 "
               f"약 {_f(e.get('k'), '{:.0f}')}배. 이 선박의 최소 달성 간격이 기대의 "
               f"{_f(e.get('p10'), '{:.2f}')}배로 규정 주기 미달성(원래 느리게 쏨)")))
_reg(Rule(
    "RI_TURN_POSSIBLE", "변침 가속 가능(보류)", "R1-1", "hold",
    "M.1371 Table 1 (변침 시 3.33s/2s)",
    "변침 중에는 보고율이 3배 빨라지는 것이 규정이다",
    "간격이 그 속도 구간의 변침 주기 격자에 맞음 — 변침 감지가 안 됐을 뿐 규정 동작일 "
    "수 있어 보류 (heading 없는 선박 등)",
    lambda e: (f"간격 {_f(e.get('actual_gap'))}초 — 기대 {_f(e.get('expected_interval'), '{:.1f}')}초보다 "
               f"빠르지만 변침 주기 {_f(e.get('turn_exp'), '{:.2f}')}초 격자에 맞음 → 변침 가속 가능")))
_reg(Rule(
    "RI_LOST_NOISE", "보고 유실(환경성 추정)", "R1-1", "hold",
    "-", "—",
    "간격이 정수배인데 이 선박은 평소 규정 주기를 달성 → 이번만 유실. "
    "추정 RSSI−잡음층 < decode_margin → 신호가 잡음에 묻힌 환경성",
    lambda e: (f"보고 {_f(e.get('k'), '{:.0f}')}배 간격 — 약 {int(e.get('missed', 0))}건 유실 추정. "
               f"신호여유 {_f(e.get('margin'))}dB 로 수신한계 근접(환경성)")))
_reg(Rule(
    "RI_LOST_PENDING", "보고 유실(원인 미상)", "R1-1", "hold",
    "-", "—",
    "위와 같으나 신호여유가 충분 → 원인 미상(침범 대조는 R1-3에서)",
    lambda e: (f"보고 {_f(e.get('k'), '{:.0f}')}배 간격 — 약 {int(e.get('missed', 0))}건 유실 추정. "
               f"신호여유 {_f(e.get('margin'))}dB 로 환경성 아님 → 원인 미상")))

# ── R1-2 슬롯 체인 ────────────────────────────────────────────
_reg(Rule(
    "SLOT_NUM_MISMATCH", "슬롯번호 불일치", "R1-2", "violation",
    "M.1371 SOTDMA comm state / 상세설계서 5.2-4)②",
    "timeout ∈ {2,4,6} 이면 sub_message 는 사용 중인 슬롯 번호여야 한다",
    "보고한 슬롯(sub_message) ≠ 우리 수신기가 관측한 슬롯(VSI) — 불규칙 패턴",
    lambda e: (f"보고한 슬롯 {int(e.get('sub', -1))} ≠ 관측 슬롯 {int(e.get('slot', -1))} "
               f"(차이 {int(e.get('delta', 0))}슬롯, timeout {int(e.get('timeout', -1))})")))
_reg(Rule(
    "SLOT_NUM_OFFSET_SYNC", "UTC 동기 오프셋 의심", "R1-2", "violation",
    "M.1371 (UTC 동기 요건) / 상세설계서 5.2-2)",
    "장치의 슬롯 시계는 UTC 에 동기되어야 한다",
    "슬롯번호 불일치 delta 가 이 선박에서 일정하고 37.5의 정수배(=정수 초) "
    "— 슬롯 위반이 아니라 시계가 통째로 어긋난 장치의 서명",
    lambda e: (f"보고 슬롯과 관측 슬롯이 일정하게 {int(e.get('delta', 0))}슬롯"
               f"(≈{_f(e.get('delta_sec'), '{:+.0f}')}초) 어긋남 — 장치 UTC 동기 이상 의심 "
               f"(이 선박 불일치의 {_f(e.get('dom_frac', 0), '{:.0%}')}가 동일 delta)")))
_reg(Rule(
    "SLOT_NUM_HOLD_SITE", "슬롯번호 검사 보류(수신기 동기 의심 장소)", "R1-2", "hold",
    "설계서 8-3",
    "—",
    "이 장소(site 7)는 관측 선박 96%가 불일치 — 우리 수신기 동기 문제 가능성이 높아 "
    "선박 탓으로 돌리지 않고 보류",
    lambda e: (f"보고 슬롯 {int(e.get('sub', -1))} ≠ 관측 {int(e.get('slot', -1))} — "
               f"수신기 동기 확인 전까지 판정 보류(site {int(e.get('site_id', 0))})")))
_reg(Rule(
    "SLOT_REPEAT_UNVERIFIED", "슬롯 반복 미확인(보류)", "R1-2", "hold",
    "M.1371 SOTDMA / 상세설계서 5.2-4)②",
    "timeout ≥ 1 이면 다음 프레임에도 같은 슬롯을 써야 한다",
    "다음 프레임에 그 슬롯이 비어 보이지만, '그 한 발만 우리가 못 받은 것'과 구분할 "
    "방법이 없다(f+2 복원·유실 브라킷 모두 실패) → 개별 건은 보류, 선박 단위 비율로만 "
    "위반 판정(SLOT_CHAIN_BAD)",
    lambda e: (f"슬롯 {int(e.get('slot', -1))} (timeout {int(e.get('timeout', -1))}) 유지 예약인데 "
               f"다음 프레임 미관측 — 한 발 수신 유실과 구분 불가, 보류")))
_reg(Rule(
    "SLOT_CHAIN_BAD", "슬롯 체인 불량(선박 통계)", "R1-2", "violation",
    "M.1371 SOTDMA / 상세설계서 5.2-4)②",
    "예약 체인은 대부분 이어져야 한다 — 수신 유실을 감안해도 비율이 높으면 장치 문제",
    "검사 가능한 체인 중 미확인 누락 비율이 임계(기본 30%) 이상, 표본 ≥ 100",
    lambda e: (f"체인 검사 {int(e.get('n_checks', 0)):,}건 중 미확인 누락 "
               f"{int(e.get('n_fail', 0)):,}건({_f(e.get('fail_rate', 0), '{:.0%}')}) — "
               f"전체 선단 중앙값({_f(e.get('fleet_med', 0), '{:.0%}')})을 크게 웃돎")))
_reg(Rule(
    "SLOT_REPEAT_FIRSTLOST", "슬롯 반복 — 한 발 유실 추정", "R1-2", "hold",
    "-", "—",
    "다음 프레임 미점유였지만 f+2 에 timeout 일관 체인이 이어짐 — 그 한 발만 수신 유실",
    lambda e: (f"슬롯 {int(e.get('slot', -1))} 다음 프레임 미관측이나 f+2 에 timeout "
               f"{int(e.get('t2', -1))}로 체인 계속 — 한 발 유실로 보류")))
_reg(Rule(
    "TIMEOUT_NOT_DECREMENTED", "timeout 미감소", "R1-2", "violation",
    "M.1371 SOTDMA / 상세설계서 5.2-4)②",
    "slot timeout 은 프레임마다 1씩 감소해야 한다",
    "다음 프레임 같은 슬롯의 timeout ≠ 현재 − 1",
    lambda e: (f"슬롯 {int(e.get('slot', -1))} timeout {int(e.get('timeout', -1))} → 다음 프레임 "
               f"{_f(e.get('next_to'), '{:.0f}')} (기대 {_f(e.get('exp_to'), '{:.0f}')})")))
_reg(Rule(
    "SLOT_SWITCH_UNVERIFIED", "슬롯 교체 미확인(보류)", "R1-2", "hold",
    "M.1371 SOTDMA / 상세설계서 5.2-4)②",
    "timeout = 0 이면 다음 프레임에 (슬롯+offset) mod 2250 을 써야 한다",
    "예고 슬롯이 비어 보이지만 첫 발 수신 유실과 구분 불가(f+2 복원 실패) → 개별 건은 "
    "보류, 선박 단위 비율(SLOT_CHAIN_BAD)로만 위반 판정",
    lambda e: (f"슬롯 {int(e.get('slot', -1))}에서 offset {int(e.get('sub', -1))} 예고 → 예약 슬롯 "
               f"{int(e.get('pred', -1))}. 다음 프레임 미관측 — 첫 발 유실과 구분 불가, 보류")))
_reg(Rule(
    "SLOT_SWITCH_FIRSTLOST", "슬롯 교체 — 첫 발 유실 추정", "R1-2", "hold",
    "-", "—",
    "예고 슬롯이 f+1 에 비어 보였지만 f+2 에 재초기화 timeout 체인이 이어짐 — 첫 발만 유실",
    lambda e: (f"예고 슬롯 {int(e.get('pred', -1))} f+1 미관측이나 f+2 에 timeout "
               f"{int(e.get('t2', -1))}로 등장 — 첫 발 유실로 보류")))
_reg(Rule(
    "TIMEOUT_REINIT_OUT_OF_RANGE", "timeout 재초기화 범위밖", "R1-2", "violation",
    "M.1371 SOTDMA / 상세설계서 5.2-4)②",
    "슬롯 교체 후 timeout 은 3~7 로 재초기화되어야 한다",
    "새 슬롯의 timeout ∉ [3,7]",
    lambda e: (f"교체한 슬롯 {int(e.get('pred', -1))}의 timeout {_f(e.get('next_to'), '{:.0f}')} — "
               f"재초기화 범위 [3,7] 벗어남")))
_reg(Rule(
    "SLOT_UNVERIF_NOISE", "슬롯 검증보류(환경성 유실 추정)", "R1-2", "hold",
    "-", "—", "다음 프레임에 선박 자체가 미수신 + 신호여유 부족 → 환경성 유실 추정",
    lambda e: f"다음 프레임 미수신(신호여유 {_f(e.get('margin'))}dB, 수신한계 근접) — 검증 보류"))
_reg(Rule(
    "SLOT_UNVERIF_PENDING", "슬롯 검증보류(원인 미상)", "R1-2", "hold",
    "-", "—", "다음 프레임에 선박 자체가 미수신(신호여유는 충분) → 원인 미상",
    lambda e: f"다음 프레임 미수신(신호여유 {_f(e.get('margin'))}dB) — 원인 미상, 검증 보류"))

# ── R1-3 예약 슬롯 침범 ──────────────────────────────────────
_reg(Rule(
    "INTRUSION_VICTIM", "예약 침범 피해", "R1-3", "hold",
    "M.1371 SOTDMA 예약 규칙 / 상세설계서 5.2-4)②",
    "예약된 슬롯은 예약자만 써야 한다",
    "예약 슬롯을 다른 선박이 점유 — 이 선박의 유실은 위반이 아니라 침범 피해",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} "
               f"({e.get('res_kind', '?')} 예약)을 MMSI {e.get('intruder', '?')} 가 점유 "
               f"(ΔRSSI {_f(e.get('drssi'), '{:+.1f}')}dB{', 물리충돌 확정' if e.get('proven') else ''}) "
               f"— 이 유실은 위반 아님")))
_reg(Rule(
    "INTRUSION_OFFENSE", "예약 침범 가해(근거리·충돌 확정)", "R1-3", "violation",
    "M.1371 SOTDMA 예약 규칙 / 상세설계서 5.2-4)②",
    "수신 범위 안의 다른 선박이 예약한 슬롯을 쓰면 안 된다",
    "선착순으로 후발 점유 + 두 선박 실거리 ≤ 15km(서로 들리는 거리) + 피해 선박의 그 "
    "프레임 송신이 timeout 카운트다운으로 확정 — 반박 여지가 없는 물리 충돌",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — "
               f"MMSI {e.get('victim', '?')} 의 예약({e.get('res_kind', '?')})을 침범. "
               f"선박 간 {_f(e.get('ship_dist'))}km, 물리 충돌 확정 "
               f"(피해 신호보다 {_f(e.get('drssi'), '{:+.1f}')}dB)")))
_reg(Rule(
    "INTRUSION_SUSPECT", "예약 침범 의심(근거리·충돌 미확정)", "R1-3", "hold",
    "M.1371 SOTDMA 예약 규칙",
    "수신 범위 안의 예약 슬롯을 쓰면 안 된다",
    "두 선박 간 실거리 ≤ 15km(서로 들리는 거리)에서 후발 점유했으나, 피해 선박의 그 "
    "프레임 송신이 미확정 — 예약 공지 한 발을 못 들은 정상 재선택일 수도 있어 개별 건은 "
    "보류. 선박 단위 비율(INTRUSION_HABITUAL)로 상습성을 따로 판정",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — "
               f"{e.get('victim', '?')} 예약 슬롯을 점유 (선박 간 "
               f"{_f(e.get('ship_dist'))}km, 충돌 미확정) → 개별 건 보류")))
_reg(Rule(
    "INTRUSION_REUSE_LIKELY", "침범 판정 불가(근거리 미확인)", "R1-3", "hold",
    "M.1371 SOTDMA (slot reuse by distance)",
    "—",
    "선박 간 거리가 15km 를 넘거나 위치 미상 — 원거리 슬롯 재사용일 수도, 실제 침범일 "
    "수도 있다. 원거리도 조건에 따라 상호 수신이 가능하므로(덕팅·안테나) '정상 재사용'으로 "
    "단정하지 않고 보류만 한다",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — "
               f"선박 간 거리 {_f(e.get('ship_dist'))}km(근거리 아님/미상) → 상호 수신 "
               f"여부 단정 불가, 보류")))
_reg(Rule(
    "INTRUSION_HABITUAL", "상습 예약 침범(선박 통계)", "R1-3", "violation",
    "M.1371 SOTDMA 예약 규칙",
    "예약 공지를 한두 번 놓치는 것은 정상 마찰이지만, 비율이 높으면 슬롯맵 관리 불량 장치",
    "근거리(≤15km) 침범 건수 / 자기 송신 건수 ≥ 0.5% 그리고 ≥ 20건",
    lambda e: (f"근거리 침범 {int(e.get('n_near', 0))}건 — 자기 송신 대비 "
               f"{_f(e.get('near_rate', 0), '{:.2%}')} (선단 중앙값 "
               f"{_f(e.get('fleet_med', 0), '{:.2%}')}) → 슬롯맵 관리 불량 의심")))
_reg(Rule(
    "INTRUSION_LATE_RESERVER", "후발 예약 충돌", "R1-3", "info",
    "-", "—",
    "점유자가 먼저부터 그 슬롯 체인을 갖고 있었음 — '피해자'가 이미 예약된 슬롯을 "
    "뒤늦게 예약한 사례(피해자 측 슬롯 선택 문제 가능)",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — 점유자 "
               f"{e.get('intruder', '?')} 의 체인이 먼저 시작(선점). 후발 예약 충돌로 분류")))
_reg(Rule(
    "INTRUSION_TIE", "동시 선택 충돌(보류)", "R1-3", "hold",
    "-", "—", "두 선박의 체인 시작이 같은 프레임 — 어느 쪽 잘못인지 단정 불가",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — "
               f"{e.get('victim', '?')} vs {e.get('intruder', '?')} 동시 선택, 판정 보류")))
_reg(Rule(
    "FATDMA_INTRUSION", "기지국 예약 슬롯 침범", "R1-3", "violation",
    "M.1371 msg 20 (FATDMA) / 상세설계서 5.2-5)③",
    "기지국이 msg 20 으로 공지한 FATDMA 예약 슬롯을 선박이 쓰면 안 된다",
    "msg 20 예약 블록(시작·개수·증분·timeout)으로 만든 예약 집합과 선박 점유 대조",
    lambda e: (f"채널 {e.get('channel', '?')} 슬롯 {int(e.get('slot', -1))} — 기지국 "
               f"{e.get('station', '?')} 의 FATDMA 예약 구간(msg 20 공지)을 점유")))

# ── R5 채널 교차 ─────────────────────────────────────────────
_reg(Rule(
    "CH_NO_ALTERNATION", "채널 교차 미준수", "R5", "violation",
    "M.1371 채널 접근 / 상세설계서 5.2-7)",
    "주기 보고는 A/B 채널을 번갈아 송신해야 한다",
    "유실 없는 연속 쌍(k=1)만 증거로 채택, 같은채널 비율 ≥ 임계",
    lambda e: (f"유실 없는 연속 쌍 {int(e.get('n_pairs', 0))}개 중 같은채널 "
               f"{int(e.get('n_same', 0))}개({_f(e.get('same_rate', 0), '{:.0%}')}) — 교차 미준수")))
_reg(Rule(
    "CH_SINGLE_CHANNEL", "단일 채널 고착", "R5", "violation",
    "M.1371 채널 접근 / 상세설계서 5.2-7)",
    "두 채널을 모두 사용해야 한다",
    "전체 수신의 채널 쏠림이 임계(95:5) 초과 — 한 채널 송신부 고장/오설정 의심",
    lambda e: (f"수신 {int(e.get('n_msg', 0))}건 중 채널 {e.get('dom_ch', '?')} 가 "
               f"{_f(e.get('dom_rate', 0), '{:.0%}')} — 단일 채널 고착(장비 이상 의심)")))
_reg(Rule(
    "CH_HOLD_RX_BIAS", "채널 판정 보류(수신기 편향)", "R5", "hold",
    "설계서 1.2 R5-3",
    "—",
    "같은채널 쏠림이 B-B 방향에 집중 — 우리 A 채널 검출률 열세(−12%p)로 인한 "
    "관측 편향일 수 있어 보류",
    lambda e: (f"같은채널 쌍의 {_f(e.get('bb_frac', 0), '{:.0%}')}가 B-B — "
               f"수신기 A 채널 열세로 인한 편향 가능, 판정 보류")))

RULES: dict[str, Rule] = _R
GROUPS = {
    "R1-1": "보고 간격",
    "R1-2": "슬롯 체인",
    "R1-3": "예약 침범",
    "R5": "채널 교차",
}


def rule(code: str) -> Rule:
    return _R[code]


def explain(code: str, evidence: dict) -> str:
    r = _R.get(code)
    if r is None:
        return code
    try:
        return r.explain(evidence)
    except Exception:
        return r.name
