"""위험 점수·승격 규칙 — **명세만 있고 구현은 없다.**

이번 통합의 범위는 "설계만"이다(사용자 확정 2026-08-20). 구현을 미룬
이유는 게으름이 아니라, 아래 미해결 결정 두 개가 계산식의 모양을 바꾸기
때문이다. 정하지 않고 짜면 두 번 짠다.

이 파일이 존재하는 이유는 **계약을 구속하기 위해서**다. 아래 명세가
요구하는 입력이 정확히 `aisint.contract` 의 네 컬럼(prob·over·tier·
unknown)이고, 그래서 어댑터들이 그 넷을 내도록 짜여 있다.

────────────────────────────────────────────────────────────────
위배 기준 §3 — 위협별 증거량

    증거량(배, 위협) = Σ_코드 [ 확률가중 초과율(코드) × C_등급(코드) ]

    확률가중 초과율 = Σ(임계 초과 메시지의 보정확률 p) ÷ 전체 메시지
        → 0/1 카운트가 아니다. 0.52 무더기와 0.95 무더기는 다르다.
        → 입력: contract.prob_col / contract.over_col
    C_등급        = A 1.0 / B 0.3 / C 0.0   (core.policy.TIER_COEF)
        → 입력: contract.tier_col  (보류 행은 이미 강등된 값)
    미분류 반영    = Unknown 발생 비율·이상도 + 추정·잠정 귀속분(낮은 C)
        → 입력: contract.UNKNOWN_COL / contract.GATE_SCORE_COL
        → Unknown 많은 배가 깨끗해 보이는 구멍을 막는 장치

    단계 = 증거량 ≥ θ_H → High / ≥ θ_M → Medium / > 0 → Low
    R0 영향 상한 = 증거량 경로로 도달 가능한 최고 단계는 그 위협의
        영향 등급(threats.Threat.impact)을 넘지 못한다.

위배 기준 §4 — 동시발생 승격 (판정 단위: 선박)

    발현 판정: 하위 위협에 배정된 코드들의 증거량 ≥ θ_evid
    R1  ㉠오작동 ∧ ㉡설정          → Medium 으로 승격
    R2  스푸핑 ∧ (㉠ 또는 ㉡)      → High 로 승격
    R3  결정적 검출 1건 이상 확인   → 즉시 해당 위협의 영향 등급 부여
        (비율 산출 없음. 확률적(ML) 탐지는 제외 — 오탐 폭탄 방지)
        → 입력: Detector.deterministic

    선박 종합 위험 = 발현 위협 중 최고 단계(승격 반영)
    정렬 = 단계 1순위 → 같은 단계 안에서는
           (High 증거량, Medium 증거량, Low 증거량) 사전식 비교
        → Low 폭주가 DOS 를 밀어내지 못하고, DOS 가 같은 두 배는
           부수 위반이 많은 쪽이 위로 온다.
────────────────────────────────────────────────────────────────

## 구현 전에 정해야 하는 것

1. **θ_H · θ_M · θ_evid 캘리브레이션.** 위배 기준 문서에도 "base 분포의
   백분위로 캘리브레이션 — 구현 시 산정" 으로 남아 있다. 이 값이 없으면
   단계 경계가 임의값이 된다.
2. **등급 경계 재보정.** 같은 문서에 "PR-AUC 절대값이 아니라 무작위 대비
   배수 기준으로 재보정 예정(희귀 코드 역차별 방지)" 이 적혀 있다.
   `core.policy.POLICY` 의 tier 값이 바뀌면 C_등급이 바뀌고, 증거량이
   통째로 달라진다.

## 참고 — 이미 있는 구현

XGBoost 트랙의 `engines/xgb/judge.py::judge_vessels` 와 `verdict.py` 가
이것의 **단순한 선행 버전**이다 (위험 점수 = Σ 초과율 × W × C). 위협
5종 매핑·R0 상한·승격 규칙·사전식 정렬이 없다. 구현할 때 처음부터 짜지
말고 저기서 출발하는 편이 낫다.
"""
from __future__ import annotations

import pandas as pd

__all__ = ["evidence_by_threat", "vessel_risk"]

_NOT_YET = (
    "위험군 계산은 이번 통합 범위 밖이다(설계만). 구현 전에 θ 캘리브레이션과 "
    "등급 재보정이 먼저다 — 이 모듈의 docstring 참조."
)


def evidence_by_threat(detection: pd.DataFrame, *,
                       deterministic: bool = False) -> pd.DataFrame:
    """위배 기준 §3 — 선박×위협별 증거량. (미구현)

    Args:
        detection: `aisint.contract` 를 지킨 판정 프레임.
        deterministic: 결정적 엔진의 결과인가. True 면 §3 비율 경로가
            아니라 §4 R3 경로로 가야 한다.
    """
    raise NotImplementedError(_NOT_YET)


def vessel_risk(evidence: pd.DataFrame) -> pd.DataFrame:
    """위배 기준 §4 — 승격 규칙 적용 후 선박 종합 위험과 정렬. (미구현)"""
    raise NotImplementedError(_NOT_YET)
