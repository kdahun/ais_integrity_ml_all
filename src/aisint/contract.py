"""판정 계약 — 엔진이 무엇이든 위험군 층이 같은 것을 받게 하는 한 겹.

**이 파일이 통합 구조의 중심이다.** 왜 여기가 중심인지부터.

위배 기준 §3 의 위험 점수 계산식은

    위협별 증거량(배) = Σ[ 확률가중 초과율(코드) × C_등급(코드) ]
    확률가중 초과율   = Σ(임계 초과 메시지의 보정확률 p) ÷ 전체 메시지
    미분류 반영       = Unknown 발생 비율·이상도도 합산

이므로, 위험군 층이 판정 엔진에게 요구하는 것은 정확히 넷이다 —
**확률 · 임계 초과 · 등급 · Unknown 비율.** 그 넷을 여기서 못 박으면,
엔진이 규칙이든 XGBoost 든 kNN 이든, 나중에 붙을 스푸핑 탐지기든
위험군 층은 손대지 않아도 된다.

세 엔진의 현재 출력은 이미 이 모양에 가깝다:

  · XGBoost `judge_messages` → `prob_{code}` · `over_{code}` · `tier_{code}`
  · kNN     `judge`          → `p_{code}` · `{code}`(0/1) · `is_unknown` · `gate_score`
  · 규칙엔진 `events`        → 결정적 판정 (확률 없음, `kind` = violation|hold)

즉 계약은 새로 발명한 것이 아니라 **코드 안에 이미 잠재해 있던 것을 꺼내
이름 붙인 것**이다. 그래서 어댑터가 얇고, 엔진 내부를 건드리지 않는다.

## 결정적 엔진의 자리

규칙엔진에는 확률이 없다. 이걸 p=1 로 밀어넣으면 규칙 증거가 ML 증거보다
항상 무거워지는데, 위배 기준 §4 **R3** 이 이미 이 경우를 따로 다룬다 —
"결정적 검출 1건 이상 확인 → 즉시 해당 위협의 영향 등급 부여. 비율 산출
없음. 확률적(ML) 탐지는 제외." 그래서 결정적 엔진은 §3 의 비율 경로가
아니라 R3 경로로 들어가야 하고, 그 구분을 위해 `deterministic` 플래그가
계약에 있다.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import pandas as pd

# ── 컬럼 이름 규약 ────────────────────────────────────────────────
# 접두사를 함수로 감싸는 이유: 문자열 조립이 코드 곳곳에 흩어지면
# 오타가 조용한 버그가 된다. 이름은 XGBoost 쪽 규약을 따랐다.


def prob_col(code: str) -> str:
    """보정된 위반 확률 (0~1). 결정적 엔진은 1.0/0.0 만 낸다."""
    return f"prob_{code}"


def over_col(code: str) -> str:
    """코드별 임계 초과 여부 (bool)."""
    return f"over_{code}"


def tier_col(code: str) -> str:
    """이 행에서의 유효 등급 (A/B/C). 보류 행이면 강등된 값."""
    return f"tier_{code}"


META_COLS = ("mmsi", "site_id", "vsi_time")
"""판정 결과를 원본 행에 되붙이고 선박 단위로 묶기 위한 최소 메타."""

UNKNOWN_COL = "is_unknown"
"""참조 지도 밖이라 판정을 보류한 행. 위배 기준 §3 의 '미분류 반영' 재료."""

GATE_SCORE_COL = "gate_score"
"""Unknown 게이트 점수(이웃 거리 평균). 이상도로 쓰인다. 없으면 생략 가능."""

_EPS = 1e-9
"""확률 범위 검사의 허용오차. 부동소수점 정규화 잔차를 위반으로 보지 않는다."""


@runtime_checkable
class Detector(Protocol):
    """판정 엔진이 지켜야 할 최소 약속.

    구현체는 `engines/*/adapter.py` 에 있다. 엔진 본체는 이 프로토콜을
    모른다 — 어댑터가 번역한다. 엔진 내부를 건드리지 않기 위한 선택이며,
    그 덕에 v8 성적 재현 위험이 없다.
    """

    name: str
    deterministic: bool
    """True 면 확률이 없는 규칙 기반. 위배 기준 §4 R3 경로로 들어간다."""

    def codes(self) -> list[str]:
        """이 엔진이 판정할 수 있는 코드 목록."""
        ...

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        """행별 판정. 반환 프레임은 `rows.index` 와 정렬되어야 한다."""
        ...


def validate(frame: pd.DataFrame, codes: list[str], *,
             deterministic: bool = False, require_meta: bool = False) -> None:
    """계약 위반을 조용한 버그가 아니라 에러로 만든다.

    어댑터를 새로 쓸 때 여기서 걸리게 하는 것이 목적이다. 위험군 층이
    받은 뒤에 틀린 걸 알면 원인을 되짚기 어렵다.
    """
    missing = []
    for c in codes:
        for col in (prob_col(c), over_col(c), tier_col(c)):
            if col not in frame.columns:
                missing.append(col)
    if missing:
        raise ValueError(
            f"계약 위반 — 없는 컬럼 {len(missing)}개: {missing[:6]}"
            f"{' …' if len(missing) > 6 else ''}")

    if require_meta:
        lack = [c for c in META_COLS if c not in frame.columns]
        if lack:
            raise ValueError(f"계약 위반 — 메타 컬럼 없음: {lack}")

    for c in codes:
        p = frame[prob_col(c)]
        # 허용오차를 두는 이유: kNN 의 거리 가중 투표는 가중치 합이 1 이
        # 되도록 정규화하는데, 부동소수점 누적으로 1.0000000000000002 같은
        # 값이 나온다. 그건 계약 위반이 아니라 float 의 성질이다.
        if p.notna().any() and (p.min() < -_EPS or p.max() > 1 + _EPS):
            raise ValueError(
                f"계약 위반 — {prob_col(c)} 가 0~1 밖이다 "
                f"(min {p.min()}, max {p.max()})")
        if deterministic and not p.dropna().isin((0.0, 1.0)).all():
            raise ValueError(
                f"계약 위반 — 결정적 엔진인데 {prob_col(c)} 에 0/1 이 아닌 값이 있다")
        bad = set(frame[tier_col(c)].dropna().unique()) - {"A", "B", "C"}
        if bad:
            raise ValueError(f"계약 위반 — {tier_col(c)} 에 알 수 없는 등급 {bad}")


def empty(index: pd.Index, codes: list[str]) -> pd.DataFrame:
    """계약을 만족하는 빈 판정 프레임 (해당 없음 = 확률 0).

    엔진이 어떤 코드를 아예 판정하지 못할 때 '없음'을 명시적으로 내기
    위한 것. 컬럼을 빠뜨리는 것과 0 을 내는 것은 다르다.
    """
    out = pd.DataFrame(index=index)
    for c in codes:
        out[prob_col(c)] = 0.0
        out[over_col(c)] = False
        out[tier_col(c)] = "A"
    return out
