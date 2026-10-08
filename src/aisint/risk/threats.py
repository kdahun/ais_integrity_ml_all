"""G1181 위협 분류 — 위배 기준 문서의 체계를 코드로 옮긴 것 (설계).

출처: Notion `(무결성) / ML 분석2 / 위배 기준` (2026-08-20 갱신본).

⚠ 혼동 주의 — 같은 워크스페이스의 `ML 설계 검증 / 탐지 기준 카탈로그`
(2026-08-11)에는 **A/B/C/D 군 + Tier 1/2/3** 이라는 다른 체계가 있는데
그건 폐기된 구버전이다. 현행은 아래 위협 5종 + 영향등급 H/M/L 이다.

여기까지가 이번 통합의 범위다(사용자 확정: "설계만, 구현은 나중").
증거량 계산과 승격 규칙은 `score.py` 에 명세만 있고 구현은 없다.

## 지금 어디까지 와 있나

룰베이스 9코드는 **전부 위협 5번(오작동 장비·잘못된 설정, 영향 Low)**
하나에 속한다. 위배 기준 문서가 "영향 Low인 5번을 왜 먼저 구현했나"에
직접 답하고 있다 — 발생확률이 가장 높고 라벨 확보가 쉬워서, 라벨링·검증·
판정 파이프라인이라는 **기반**을 여기서 만들었고 그 위에 1~4번이 꽂힌다.

2026-09-30 — threat·asm 엔진의 사칭·무허가 11라벨을 위협 1·2·3 에 매핑했다
(지시서 `docs/datagen/2026-09-30-spoof-rules-spec-A.md` §2-13, 생성기 설계 §6).
**표만** 갱신한 것이다 — 이 코드들의 §3 점수 구현은 별도 일감(`score.py`).

    위협 1 제어  U1 UNAUTH_BASE_STATION · U2 UNAUTH_ASSIGNMENT · U3 UNAUTH_CHANNEL_MGMT
    위협 2 DOS   U4 UNAUTH_RESERVATION
    위협 3 스푸핑 S1 SPOOF_POSITION_RSSI · S2 SPOOF_STATIC_DATA · S4 SPOOF_ASM_RSSI ·
                C1 SPOOF_CLONE · C2 SPOOF_TELEPORT · U0 SPOOF_BASE_STATION(:FOREIGN)

새 탐지기는
`aisint.contract.Detector` 를 구현하고 `aisint.engines.register()` 로
등록하면 이 층과 뷰는 손대지 않아도 된다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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
        codes=("UNAUTH_BASE_STATION", "UNAUTH_ASSIGNMENT", "UNAUTH_CHANNEL_MGMT"),
        note="권한·절차 위반은 예/아니오가 명확한 결정적 규칙이라 ML 보다 "
             "규칙이 정확하고 설명 가능하다. 대상 AIS 4/15/16/20/22/23 · "
             "VDES #4/#90 (G1181 §6.2). 선박 형식 MMSI 의 기지국 메시지를 "
             "종류별로 가른다(threat 엔진, 2026-09-30).",
    ),
    Threat(
        key="DOS", rank=2, title="DOS 공격",
        impact="H", likelihood="L", difficulty="H", detector="rulebase",
        implemented=True,
        codes=("UNAUTH_RESERVATION",
               # 잠정(2026-10-08, PROVISIONAL_CODES) — rules.py "위협 2 · DOS" 절의 셋
               "SLOT_FLOOD", "INTERROGATION_FLOOD", "GHOST_FLEET"),
        note="⚑사전 대응 계획. 선박×시간창 요청 빈도 카운터, 슬롯 점유 절대량, "
             "신규 MMSI 출현률, 채널 load 감시(G1181 §6.1). 2026-09-30 매핑은 "
             "예약 점거(Msg 4 없는 Msg 20) 하나. SLOT_FLOOD·GHOST_FLEET·"
             "INTERROGATION_FLOOD 은 2026-10-08 잠정 배정(PROVISIONAL_CODES).",
    ),
    Threat(
        key="SPOOFING", rank=3, title="스푸핑",
        impact="M", likelihood="L", difficulty="H", detector="ml+physics",
        implemented=True,
        codes=("SPOOF_POSITION_RSSI", "SPOOF_STATIC_DATA", "SPOOF_ASM_RSSI",
               "SPOOF_CLONE", "SPOOF_TELEPORT",
               "SPOOF_BASE_STATION", "SPOOF_BASE_STATION:FOREIGN",
               # 잠정(2026-10-08, PROVISIONAL_CODES) — rules.py "위협 3 · 스푸핑" 절
               "ON_LAND", "CH_ALTERNATION_FAIL"),
        note="⚑사전 대응 계획. 이동 물리량 검사(속도·거리 정합)와 RSSI-거리 "
             "정합 검사. ⚠ 실해역 3일치에서 SPOOF_POSITION_RSSI 는 정상 선박 "
             "396척을 잡는다(배별 세기 편차) — 등급 산정 전 재검토 필요.",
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
        codes=tuple(EVENT9) + (
            # 잠정(2026-10-08, PROVISIONAL_CODES) — rules.py "위협 5 · 룰베이스가 못 잡는 셋" 절
            "SLOT_RESELECT_OUT_OF_SI", "SLOT_SYNC_OFFSET_DIST",
            "TIMEOUT_DIST_BAD", "RI_DIST_BAD", "RI_DIST_SLOW"),
        note="룰베이스 9코드가 전부 여기. G1181 Table 1 에서 이 계층은 별개의 "
             "위협원 2개다 — ㉠오작동 장비 / ㉡잘못된 설정·설치. 위협 엔진의 분포 기반 "
             "4코드는 2026-10-08 잠정 배정(PROVISIONAL_CODES).",
    ),
)

BY_KEY: dict[str, Threat] = {t.key: t for t in THREATS}

# ── 2026-10-08 콘솔 위협 집계용 잠정 배정 — 사용자 확정 전 ─────────────
# 위협 엔진 19코드 중 아래 9개는 위배 기준 문서(2026-08-20)에 배정이 없었다. 위험 해역
# 지도·ML 결과 집계 탭이 19코드 전부에 위협을 요구해 `engines/threat/rules.py` 의 절
# 머리글(위협 2 DOS · 위협 3 스푸핑 · 위협 5)을 그대로 따라 넣었다(코디네이터 결정,
# 지시서 2026-10-08-risk-map-spec-A §0 보정). CH_ALTERNATION_FAIL 은 2026-09-30 사칭 룰
# 지시서 (d)가 "한 채널만 쓰는 사칭 송신기의 지문"으로 넣은 룰이라 위협 3 이다.
# 화면은 이 코드들 옆에 "잠정" 배지를 단다. 확정되면 이 집합을 비운다.
PROVISIONAL_CODES: frozenset[str] = frozenset({
    "SLOT_FLOOD", "INTERROGATION_FLOOD", "GHOST_FLEET",            # 위협 2 DOS
    "ON_LAND", "CH_ALTERNATION_FAIL",                               # 위협 3 스푸핑
    "SLOT_RESELECT_OUT_OF_SI", "SLOT_SYNC_OFFSET_DIST",            # 위협 5 오작동·설정
    "TIMEOUT_DIST_BAD", "RI_DIST_BAD", "RI_DIST_SLOW",              # RI_DIST_SLOW: 2026-10-08 §4-2 신설(㉡ 잘못된 설정)
})

IMPACT_ORDER = {"L": 0, "M": 1, "H": 2}


# ── 2026-10-08 ML 통합 — ML(XGBoost·kNN)이 배우는 코드 목록의 <b>한 곳</b> ─────────
# 위협 엔진 19코드 + 동결 룰베이스 이벤트형 9코드(EVENT9). 생성기 정답지에 라벨이 있는
# 룰베이스 코드가 정확히 EVENT9 다(지시서 2026-10-08-ml-unify-spec-A §0·§1). 학습표
# (build_ml_table)·학습(train_ml·train_knn)·채점(compare_models)·예측(predict_ml)·
# 위험 해역 표(build_risk_map)·콘솔(risk.py)이 전부 이 함수 하나를 읽는다 — 코드 목록을
# 다른 곳에 또 적지 않는다. 룰베이스 코드 목록 자체는 `core.codes.EVENT9`(동결)다.
RULE_ML_CODES: tuple[str, ...] = tuple(EVENT9)


def ml_codes() -> list[str]:
    """ML 학습 목표 코드 전부 — 위협 엔진 CODES 순서 + EVENT9 순서."""
    from ..engines.threat.rules import CODES as THREAT_CODES    # 늦은 import — 순환 방지
    return list(THREAT_CODES) + [c for c in RULE_ML_CODES if c not in THREAT_CODES]


# ── 위협 5번의 하위 위협원 (위배 기준 §2.5) ────────────────────────
# ㉠과 ㉡을 나눠 둔 것이 §4 R1 승격 규칙의 전제다. 한 선박에서 둘이
# 동시에 발현하면 개별로는 Low 여도 장비 전반의 신뢰성 문제로 보고
# Medium 으로 올린다.
SUBTHREAT = {
    "MALFUNCTION": {          # ㉠ 장비가 규칙대로 동작하지 않음
        "title": "오작동 장비",
        "codes": ("SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC",
                  "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE",
                  "INTRUSION_OFFENSE", "FATDMA_INTRUSION"),
        "note": "INTRUSION 2종의 ㉠ 배정은 잠정 — 표적성·지속성이 보이면 "
                "상위 위협으로 승격 검토 (위배 기준 §4).",
    },
    "MISCONFIG": {            # ㉡ 장비는 정상인데 설정값·설치가 틀림
        "title": "잘못된 설정·설치",
        "codes": ("RI_TOO_FAST", "RI_INTERVAL_BAD", "RI_UNDER_REPORT"),
        "note": "보고주기가 NAVSTATUS·속도 설정과 안 맞는 경우.",
    },
}


def threat_of(code: str) -> Threat | None:
    """위반 코드 → 그 코드가 증거가 되는 위협."""
    for t in THREATS:
        if code in t.codes:
            return t
    return None


def subthreat_of(code: str) -> str | None:
    """위반 코드 → 위협 5번의 하위 위협원 (㉠ MALFUNCTION / ㉡ MISCONFIG)."""
    for key, sub in SUBTHREAT.items():
        if code in sub["codes"]:
            return key
    return None
