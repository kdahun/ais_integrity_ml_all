"""G1181 위협 분류 — 위배 기준 문서의 체계를 코드로 옮긴 것 (설계).

출처: Notion `(무결성) / ML 분석2 / 위배 기준` (2026-08-20 갱신본).

⚠ 혼동 주의 — 같은 워크스페이스의 `ML 설계 검증 / 탐지 기준 카탈로그`
(2026-08-11)에는 **A/B/C/D 군 + Tier 1/2/3** 이라는 다른 체계가 있는데
그건 폐기된 구버전이다. 현행은 아래 위협 5종 + 영향등급 H/M/L 이다.

증거량 계산과 승격 규칙은 `score.py` 에 명세만 있고 구현은 없다.

## 2026-10-09 코드 재정의 — 29 → 15

사용자가 29코드를 하나하나 리뷰해 15코드로 다시 정했다
(`docs/datagen/2026-10-09-feature-review-decisions.md` §7, 구현 지시 `2026-10-09-code-redesign-spec-A1.md`).
위협 엔진(`engines/threat/rules.py`)이 15코드 전부를 내고, 동결 룰베이스 EVENT9 는
**학습 목표에서 빠져** `y_rule__*` 참고 열로만 남는다. 옛 29코드 이름은 생성기 정답지
별칭 표(`scripts/datagen/label_alias.py`) 한 곳에만 남는다.

    위협 1 제어(H)   UNAUTH_CONTROL_MSG                 (예약 점거 패턴은 §4 승격 규칙으로 위협 2 — 2단계, 미구현)
    위협 2 DOS(H)    SLOT_FLOOD · INTERROGATION_FLOOD
    위협 3 스푸핑(M) SPOOF_BASE_STATION · SPOOF_POSITION_RSSI · SPOOF_POSITION_JUMP · SPOOF_STATIC_DATA · ON_LAND
    위협 5 설정·오작동(L)  REPORT_RATE_FAST · REPORT_INTERVAL_OFFGRID · REPORT_RATE_SLOW · NAV_INPUT_INVALID (㉡ 설정)
                     SLOT_MAP_VIOLATION · SLOT_TIMEOUT_BAD · CH_ALTERNATION_FAIL (㉠ 오작동) · REPORT_RATE_SLOW 의 TX_WEAK 갈래는 ㉠
    (2026-10-12 사용자 확정: ON_LAND 는 3 그대로, CH_ALTERNATION_FAIL 은 3→5 ㉠ — 잠정 코드 0)

새 탐지기는 `aisint.contract.Detector` 를 구현하고 `aisint.engines.register()` 로
등록하면 이 층과 뷰는 손대지 않아도 된다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..core.codes import EVENT9


@dataclass(frozen=True)
class Threat:
    """G1181 위협 하나.

    impact 가 왜 중요한가 — 위배 기준 §3 의 **R0 영향 상한** 때문이다.
    증거량이 아무리 쌓여도 그 위협의 영향 등급을 넘는 단계에는 도달할 수
    없다. 환경 탓 보고주기 폭주가 DOS 보다 위로 올라가지 못하게 하는 장치.
    """

    key: str
    rank: int                    # 위배 기준 §1 결과 우선순위표
    title: str
    impact: str                  # H / M / L  — R0 영향 상한
    likelihood: str              # H / M / L
    difficulty: str              # 완화 난이도. H 면 "사전 대응 계획" 플래그
    detector: str                # 어떤 성격의 탐지가 맞는가
    implemented: bool = False
    codes: tuple[str, ...] = ()
    note: str = ""


# ── 위협 5종 (위배 기준 §1 우선순위표 순서) ────────────────────────
THREATS: tuple[Threat, ...] = (
    Threat(
        key="UNAUTH_CONTROL", rank=1, title="비인가 시그널링·제어",
        impact="H", likelihood="L", difficulty="M", detector="rulebase",
        implemented=True,
        codes=("UNAUTH_CONTROL_MSG",),
        note="기지국 전용 메시지(4/16/20/22/23)를 보낸 주체가 정당하지 않음을 MMSI·등록 목록만으로 "
             "아는 경우(선박 형식 MMSI 또는 미등록·관할 밖 국). 결정적 규칙. 속성 sender_kind·"
             "ctrl_msg_type·ctrl_pattern — 예약 점거(RESERVATION_SQUAT)는 승격 규칙으로 위협 2 DOS 로 "
             "올릴 자리(명세만, 2단계). 2026-10-09 §1·§4.",
    ),
    Threat(
        key="DOS", rank=2, title="DOS 공격",
        impact="H", likelihood="L", difficulty="H", detector="rulebase",
        implemented=True,
        codes=("SLOT_FLOOD", "INTERROGATION_FLOOD"),
        note="⚑사전 대응 계획. SLOT_FLOOD = 위치 보고 간격 < 2 s 지속 또는 프레임당 점유 > Rr 30 "
             "(Table 1 에 없는 보고율, SOG·상태 무관). INTERROGATION_FLOOD = 한 국의 프레임당 질의 상한 초과 "
             "(응답 행은 라벨하지 않는다). 2026-10-09 §2.",
    ),
    Threat(
        key="SPOOFING", rank=3, title="스푸핑",
        impact="M", likelihood="L", difficulty="H", detector="ml+physics",
        implemented=True,
        codes=("SPOOF_BASE_STATION", "SPOOF_POSITION_RSSI", "SPOOF_POSITION_JUMP",
               "SPOOF_STATIC_DATA",
               "ON_LAND"),            # 2026-10-12 사용자 확정(육지에서 선박 형식으로 송신 = 가짜 선박)
        note="⚑사전 대응 계획. SPOOF_BASE_STATION 은 등록된 정식 국 MMSI 사칭(증거 기반: VDO 대조·좌표·"
             "예약 배치). SPOOF_POSITION_RSSI 는 모든 메시지의 보간 위치 세기 잔차(pos_kind REPORT/INTERP/"
             "ABSENT). SPOOF_POSITION_JUMP 는 허용 거리식(jump_kind CLONE/TELEPORT/FROZEN). 2026-10-09 §4·§5.",
    ),
    Threat(
        key="RF_INTERFERENCE", rank=4, title="무선 간섭",
        impact="M", likelihood="M", difficulty="M", detector="monitoring",
        note="FSR 실측 잡음층 시계열 + 수신국×방위 섹터 유실 지도. 조치 주체가 "
             "전파 관리 기관이라 탐지·기록·이첩 중심. 좌표 특정은 현 장비로 불가 "
             "(부록 A).",
    ),
    Threat(
        key="EQUIPMENT_FAULT", rank=5, title="오작동 장비·잘못된 설정·설치",
        impact="L", likelihood="M", difficulty="L", detector="rulebase+ml",
        implemented=True,
        codes=("REPORT_RATE_FAST", "REPORT_INTERVAL_OFFGRID", "REPORT_RATE_SLOW",
               "NAV_INPUT_INVALID", "SLOT_MAP_VIOLATION", "SLOT_TIMEOUT_BAD",
               "CH_ALTERNATION_FAIL"),   # 2026-10-12 사용자 확정: 3(잠정) → 5 ㉠ — 채널 교대 실패는 송신부 고장·오설정
        note="G1181 Table 1 에서 이 계층은 별개의 위협원 2개다 — ㉠오작동 장비 / ㉡잘못된 설정·설치 "
             "(SUBTHREAT). 보고주기 가족은 'Table 1 을 지키는가'(간격 ≥ 2 s 면 표의 주기 = 설정 오류), "
             "REPORT_RATE_SLOW 는 네 갈래(slow_kind)로 환경성 유실·미상은 위반이 아니다. 2026-10-09 §2·§3·§6.",
    ),
)

BY_KEY: dict[str, Threat] = {t.key: t for t in THREATS}

# ── 잠정 배정 — 사용자 확정 전. 화면은 이 코드 옆에 "잠정" 배지를 단다 ─────────
# 2026-10-12: 마지막 둘(ON_LAND → 3 유지, CH_ALTERNATION_FAIL → 5 ㉠)을 사용자가 확정해 비었다.
# 새 코드를 임시로 배정할 때만 여기에 넣는다.
PROVISIONAL_CODES: frozenset[str] = frozenset()

IMPACT_ORDER = {"L": 0, "M": 1, "H": 2}


# ── ML(XGBoost·kNN)이 배우는 코드 목록의 <b>한 곳</b> ─────────────────────────
# 2026-10-09 코드 재정의: 위협 엔진 15코드 전부이고 동결 룰베이스 EVENT9 는 <b>학습 목표가 아니다</b>
# (지시서 A1 §1 (a)-1). 룰베이스 판정은 학습표에 `y_rule__<EVENT9>` 참고 열로만 남는다(REFERENCE_RULE_CODES).
# 학습표(build_ml_table)·학습(train_ml·train_knn)·채점(compare_models)·예측(predict_ml)·
# 위험 해역 표(build_risk_map)·콘솔(risk.py)이 전부 ml_codes() 하나를 읽는다 — 코드 목록을 다른 곳에 또 적지 않는다.
RULE_ML_CODES: tuple[str, ...] = ()                 # 2026-10-09: 비움 — EVENT9 는 학습 목표에서 뺀다
REFERENCE_RULE_CODES: tuple[str, ...] = tuple(EVENT9)   # 참고 열(y_rule__*)로만 남는 동결 룰베이스 코드


def ml_codes() -> list[str]:
    """ML 학습 목표 코드 전부 — 위협 엔진 15코드(CODES 순서 = 결정 문서 §7 표 순서)."""
    from ..engines.threat.rules import CODES as THREAT_CODES    # 늦은 import — 순환 방지
    return list(THREAT_CODES) + [c for c in RULE_ML_CODES if c not in THREAT_CODES]


# ── 위협 5번의 하위 위협원 (위배 기준 §2.5) ────────────────────────
# ㉠과 ㉡을 나눠 둔 것이 §4 R1 승격 규칙의 전제다. 한 선박에서 둘이
# 동시에 발현하면 개별로는 Low 여도 장비 전반의 신뢰성 문제로 보고
# Medium 으로 올린다. REPORT_RATE_SLOW 는 갈래(slow_kind)에 따라 둘로 갈린다 —
# CONFIRMED(과소 보고 확정) ㉡ · TX_WEAK(송신기 약함) ㉠. 코드 단위 표에는 ㉡ 쪽에 둔다.
SUBTHREAT = {
    "MALFUNCTION": {          # ㉠ 장비가 규칙대로 동작하지 않음
        "title": "오작동 장비",
        "codes": ("SLOT_MAP_VIOLATION", "SLOT_TIMEOUT_BAD", "CH_ALTERNATION_FAIL"),
        "note": "SLOT_MAP_VIOLATION 의 INTRUSION_* kind 는 표적성·지속성이 보이면 상위 위협으로 승격 검토 "
                "(위배 기준 §4). REPORT_RATE_SLOW(slow_kind=TX_WEAK) 도 여기에 속한다. "
                "CH_ALTERNATION_FAIL 은 2026-10-12 사용자 확정으로 스푸핑(3)에서 옮겨 왔다(송신부 한쪽 고장·오설정).",
    },
    "MISCONFIG": {            # ㉡ 장비는 정상인데 설정값·설치가 틀림
        "title": "잘못된 설정·설치",
        "codes": ("REPORT_RATE_FAST", "REPORT_INTERVAL_OFFGRID", "REPORT_RATE_SLOW", "NAV_INPUT_INVALID"),
        "note": "보고주기가 Table 1 과 안 맞거나(장비가 보고한 status·SOG 기준), 항해 입력 자체가 실제와 다른 경우.",
    },
}
# slow_kind → 하위 위협원 (REPORT_RATE_SLOW 만 갈래로 갈린다)
SLOW_KIND_SUBTHREAT = {"CONFIRMED": "MISCONFIG", "TX_WEAK": "MALFUNCTION"}


def threat_of(code: str) -> Threat | None:
    """위반 코드 → 그 코드가 증거가 되는 위협."""
    for t in THREATS:
        if code in t.codes:
            return t
    return None


def subthreat_of(code: str, kind: str | None = None) -> str | None:
    """위반 코드 → 위협 5번의 하위 위협원 (㉠ MALFUNCTION / ㉡ MISCONFIG). REPORT_RATE_SLOW 는 kind 로 가른다."""
    if code == "REPORT_RATE_SLOW" and kind in SLOW_KIND_SUBTHREAT:
        return SLOW_KIND_SUBTHREAT[kind]
    for key, sub in SUBTHREAT.items():
        if code in sub["codes"]:
            return key
    return None


# ── ASM·VDE 층 코드 → 위협 (사용자 확정 2026-11-18, coast_ui 지시서 C3 §0-2) ─────────────────
# AIS 15코드와 **따로 둔다** — THREATS[].codes · threat_of() · PRIMARY_ORDER · ml_codes() 는 손대지 않는다
# (AIS 콘솔 위험군 API 가 바이트 단위로 같아야 한다). 영향 등급은 그 위협의 것을 따른다.
# 층 안 코드 순서 = 각 엔진 rules.CODES 순서. 화면(coast_ui)은 이 표를 import 만 한다.
#
#     위협 1 제어(H)       VDE_NO_ALLOC · VDE_BB_INVALID
#     위협 2 DOS(H)        VDE_RR_FLOOD
#     위협 3 스푸핑(M)     VDE_SHORE_SPOOF · SPOOF_ASM_RSSI
#     위협 4 간섭(M)       (없음 — 탐지기 미구현 그대로)
#     위협 5 오작동(L)     VDE_SLOT_MISUSE · ASM_SLOT_INTRUSION_AIS · ASM_INCREMENT_BAD · ASM_PREDICT_MISMATCH ·
#                          ASM_CHAIN_OVERSIZE · ASM_BUDGET_EXCEEDED · ASM_QUIET_TIME_BAD
#     (사용자가 코디네이터 제안에서 VDE_SLOT_MISUSE 2→5 · ASM_SLOT_INTRUSION_AIS 4→5 로 바꿈 — "오작동하는 장비")
LAYER_CODES: dict[str, tuple[str, ...]] = {
    "asm": ("ASM_INCREMENT_BAD", "ASM_PREDICT_MISMATCH", "ASM_CHAIN_OVERSIZE", "ASM_BUDGET_EXCEEDED",
            "ASM_QUIET_TIME_BAD", "ASM_SLOT_INTRUSION_AIS", "SPOOF_ASM_RSSI"),
    "vde": ("VDE_NO_ALLOC", "VDE_RR_FLOOD", "VDE_SLOT_MISUSE", "VDE_BB_INVALID", "VDE_SHORE_SPOOF"),
}
LAYER_THREAT: dict[str, str] = {
    "VDE_NO_ALLOC": "UNAUTH_CONTROL", "VDE_BB_INVALID": "UNAUTH_CONTROL",
    "VDE_RR_FLOOD": "DOS",
    "VDE_SHORE_SPOOF": "SPOOFING", "SPOOF_ASM_RSSI": "SPOOFING",
    "VDE_SLOT_MISUSE": "EQUIPMENT_FAULT", "ASM_SLOT_INTRUSION_AIS": "EQUIPMENT_FAULT",
    "ASM_INCREMENT_BAD": "EQUIPMENT_FAULT", "ASM_PREDICT_MISMATCH": "EQUIPMENT_FAULT",
    "ASM_CHAIN_OVERSIZE": "EQUIPMENT_FAULT", "ASM_BUDGET_EXCEEDED": "EQUIPMENT_FAULT",
    "ASM_QUIET_TIME_BAD": "EQUIPMENT_FAULT",
}
LAYER_NOTE = "ASM·VDE 층 위협 배정 — 2026-11-18 사용자 확정(coast_ui 지시서 C3 §0-2). AIS 15코드 우선순위와 별개."


def layer_threat_of(code: str) -> Threat | None:
    """ASM·VDE 층 코드 → 위협. AIS 코드에는 None (AIS 는 threat_of 를 쓴다)."""
    key = LAYER_THREAT.get(code)
    return BY_KEY[key] if key else None


def layer_of(code: str) -> str | None:
    """코드 → 'asm' | 'vde' | None."""
    for layer, codes in LAYER_CODES.items():
        if code in codes:
            return layer
    return None


assert set(LAYER_THREAT) == {c for cs in LAYER_CODES.values() for c in cs}, "LAYER_CODES·LAYER_THREAT 불일치"
