"""코드별 정책 — 등급(tier)·Fβ의 β·치명도 W.

**이 표는 모델 성능이 아니라 정책이다.** 원래 ais_integrity_ml 의
`scripts/build_judge_config.py` 안에 XGBoost 전용처럼 박혀 있었지만,
등급은 어느 엔진이 판정했는지와 무관한 값이므로 core 로 올려 세 엔진이
공유한다. 근거는 ML_RATIONALE §4(등급 배정)·§6(β·W).

등급이 왜 중요한가 — 위배 기준 §3 의 위험 점수가
  위협별 증거량 = Σ[ 확률가중 초과율(코드) × C_등급(코드) ]
이라서, 등급이 승격의 문지기 역할을 한다. C=0 인 C등급 코드는 증거량에
전혀 기여하지 못한다.

⚠ 경계 재보정 예정 — 위배 기준 §3 주석에 "PR-AUC 절대값이 아니라 무작위
대비 배수 기준으로 재보정" 이 남아 있다(희귀 코드 역차별 방지). 그때 이
표의 tier 값이 바뀐다.
"""
from __future__ import annotations

#                              tier  beta   W
POLICY: dict[str, tuple[str, float, float]] = {
    "RI_TOO_FAST":                  ("A", 0.5, 1.0),
    "RI_INTERVAL_BAD":              ("B", 0.5, 1.0),
    "RI_UNDER_REPORT":              ("B", 0.5, 1.0),
    "SLOT_NUM_MISMATCH":            ("A", 1.0, 2.0),
    "SLOT_NUM_OFFSET_SYNC":         ("A", 1.0, 2.0),
    "TIMEOUT_NOT_DECREMENTED":      ("C", 1.0, 2.0),
    "TIMEOUT_REINIT_OUT_OF_RANGE":  ("C", 1.0, 2.0),
    "INTRUSION_OFFENSE":            ("B", 2.0, 3.0),
    "FATDMA_INTRUSION":             ("A", 2.0, 3.0),
}

TIER_COEF = {"A": 1.0, "B": 0.3, "C": 0.0}   # 위배 기준 §3 의 C_등급
TIER_ORDER = {"A": 0, "B": 1, "C": 2}        # 강등 비교용 (작을수록 신뢰 높음)

DEFAULT_TIER = "A"
"""정책 표에 없는 코드(사람이 승격시킨 신규 카테고리)의 기본 등급.

A 로 두는 이유: 승격은 사람이 서류철을 보고 내린 판정이므로 근거가 있다.
다만 이건 잠정이며, 신규 카테고리의 등급 산정은 미해결 과제다.
"""


def tier_of(code: str) -> str:
    return POLICY.get(code, (DEFAULT_TIER, 1.0, 1.0))[0]


def beta_of(code: str) -> float:
    return POLICY.get(code, (DEFAULT_TIER, 1.0, 1.0))[1]


def weight_of(code: str) -> float:
    return POLICY.get(code, (DEFAULT_TIER, 1.0, 1.0))[2]


def coef_of(code: str) -> float:
    """C_등급 — 위험 점수에서 이 코드의 증거가 얼마나 세는가."""
    return TIER_COEF[tier_of(code)]


def demote(tier: str, to: str = "B") -> str:
    """보류(hold) 행의 등급 강등. 이미 더 낮으면 그대로 둔다."""
    return to if TIER_ORDER[tier] < TIER_ORDER[to] else tier
