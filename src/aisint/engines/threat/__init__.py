"""위협 1~3 탐지기 — 제어 · DOS · 스푸핑.

기존 `rulebase` 엔진은 위협 5(오작동 장비·잘못된 설정)만 본다. 여기는 그 밖의
11개 위배 기준을 맡는다. **별도 엔진으로 두는 이유**는 CLAUDE.md 불변 규칙이다 —
`rulebase` 는 동결본 대비 골든 테스트의 기준선이라 손대면 v8 재현 보장이 사라진다.

    from aisint.engines import get
    det = get("threat")
    result = det.detect(rows)

여기 규칙은 전부 **결정적**이다(확률 없음). 위배 기준 §4 R3 경로로 들어간다 —
"결정적 검출 1건 이상이면 즉시 그 위협의 영향 등급".
"""
from .rules import CODES, detect_all  # noqa: F401
