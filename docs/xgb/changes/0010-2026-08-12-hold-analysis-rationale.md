# 0010 — 보류 구간 추론 분석 + ML 재설계 근거 문서

날짜: 2026-08-12 · 커밋: e11bfa8

## 무엇을

- `scripts/analyze_hold.py` 신규 — 학습된 XGB 9개로 보류(hold) 282,490행을
  추론하고, 보류 사유(hold 코드 15종)별 확률 분포를 산출.
  결과: `output/model_a/hold_analysis.json`
- `docs/ML_RATIONALE.md` 신규 — "왜 rulebase 대신 ML인가"를 처음 보는
  사람도 납득하도록 근거(실측·코드 위치·외부 출처) 명시로 정리.
  [사실]/[계획] 구분 표기. output 9코드 재검토(신뢰도 등급 A/B/C 배정),
  input 40개 근거표, 승격 공식, 보류 파이프라인, 스푸핑 로드맵
  (3계층 구조·창 동기화·모델 구성) 포함.

## 왜

재설계 결정(사용자, 2026-08-12): ML이 주가 되는 시스템으로 근거를 재정립
하고, 근거 없는 부분은 설계를 바꾼다. 첫 검증 대상은 가장 위험한 가정 —
"규칙이 포기한 보류 구간에 모델이 판단할 신호가 있는가".

## 리뷰 포인트

- 보류 분석은 **test 분할 선박만** 주 지표 (train 선박은 암기 오염 가능).
- 핵심 발견: 신호가 사유별로 갈린다 — INTRUSION_SUSPECT 92.0%가 확률 ≥0.9,
  RI_TURN_POSSIBLE 54.7%가 ≥0.9, RI_LOST_PENDING 79.7%가 ≤0.1(정상 추정).
  반면 RI_UNDER_REPORT 관련 보류·SLOT_UNVERIF 계열은 중간값에 뭉침(신호
  없음 — 판단 정보 부재 확인).
- 이 확률들은 미검증 추정 — 사람 표본 채점(ML_RATIONALE §7) 전까지 참고값.

## 검증

- `analyze_hold.py` 실행 성공, 사유별 분해가 labels.attach_hold_flags 와
  같은 조인 키(KEY_TIME/KEY_FRAME) 사용.
- 문서 수치는 report.md·cross_site.md·metrics_*.json·설계서 실측과 대조.
