"""G1181 위협 분류 — 위배 기준 문서의 체계를 코드로 옮긴 것 (설계).

출처: Notion `(무결성) / ML 분석2 / 위배 기준` (2026-08-20 갱신본).

⚠ 혼동 주의 — 같은 워크스페이스의 `ML 설계 검증 / 탐지 기준 카탈로그`
(2026-08-11)에는 **A/B/C/D 군 + Tier 1/2/3** 이라는 다른 체계가 있는데
그건 폐기된 구버전이다. 현행은 아래 위협 5종 + 영향등급 H/M/L 이다.

여기까지가 이번 통합의 범위다(사용자 확정: "설계만, 구현은 나중").
증거량 계산과 승격 규칙은 `score.py` 에 명세만 있고 구현은 없다.

## 지금 어디까지 와 있나

현재 구현된 9코드는 **전부 위협 5번(오작동 장비·잘못된 설정, 영향 Low)**
하나에 속한다. 위배 기준 문서가 "영향 Low인 5번을 왜 먼저 구현했나"에
직접 답하고 있다 — 발생확률이 가장 높고 라벨 확보가 쉬워서, 라벨링·검증·
판정 파이프라인이라는 **기반**을 여기서 만들었고 그 위에 1~4번이 꽂힌다.

Tier 1 에 해당하는 위협(제어·DOS)은 아직 탐지기가 없다. 새 탐지기는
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
        note="권한·절차 위반은 예/아니오가 명확한 결정적 규칙이라 ML 보다 "
             "규칙이 정확하고 설명 가능하다. 대상 AIS 4/15/16/20/22/23 · "
             "VDES #4/#90 (G1181 §6.2). 필요 데이터: 해안국 간 수신 공유 · "
             "VDO 로그 · 기지국 등록부 — 현재 없음.",
    ),
    Threat(
        key="DOS", rank=2, title="DOS 공격",
        impact="H", likelihood="L", difficulty="H", detector="rulebase",
        note="⚑사전 대응 계획. 선박×시간창 요청 빈도 카운터, 슬롯 점유 절대량, "
             "신규 MMSI 출현률, 채널 load 감시(G1181 §6.1).",
    ),
    Threat(
        key="SPOOFING", rank=3, title="스푸핑",
        impact="M", likelihood="L", difficulty="H", detector="ml+physics",
        note="⚑사전 대응 계획. 이동 물리량 검사(속도·거리 정합)와 RSSI-거리 "
             "정합 검사가 1호 기구현 후보. 좌표는 움직이는데 RSSI 가 그대로면 "
             "송신기는 안 움직였다는 뜻.",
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
        implemented=True, codes=tuple(EVENT9),
        note="현재 9코드가 전부 여기. G1181 Table 1 에서 이 계층은 별개의 "
             "위협원 2개다 — ㉠오작동 장비 / ㉡잘못된 설정·설치.",
    ),
)

BY_KEY: dict[str, Threat] = {t.key: t for t in THREATS}

IMPACT_ORDER = {"L": 0, "M": 1, "H": 2}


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
