# 0016 — judge.py 단위 테스트 + 코드 리뷰 반영 (클론 합성 버그 수정 포함)

날짜: 2026-08-12 · 커밋: cc82576

## 무엇을

- `tests/test_judge.py` 신규 — 판정 층 단위 테스트 (가짜 모델 주입):
  점수 산식(C등급 기여 0), hold 강등(A→B, 타 규칙군 무영향), 표본부족
  관문 우선, 캘리브레이션 반영, **msg 행 뒤섞기 방어**, **hold 컬럼 누락
  시 에러** — 8개 시나리오
- 코드 리뷰(에이전트, REQUEST CHANGES) 반영:
  - **중요1** `spoof_baseline.py` 클론 합성의 스트림 키 불일치 수정 —
    두 소스의 site/segment 를 통일해야 교차 속력 쌍이 형성됨.
    수정 전 50쌍 중 22쌍만 우연히 신호 형성 → 수정 후 클론 탐지
    p99 39%→**79%**, p95 55%→**85%** (기존 수치는 아티팩트였음)
  - **중요2** `judge.py` judge_vessels 에 `msg.loc[rows.index]` 정렬 강제 —
    호출자가 msg 를 재배열해도 오귀속 불가
  - **중요3** `judge.py` hold 컬럼 누락 시 침묵 생략 → 기본 에러
    (`require_hold=False` 명시적 opt-out)
  - 사소: build_judge_config 임계를 저장용 반올림 곡선 기준으로 탐색
    (경계 확률 뒤집힘 방지), valid 양성 0 가드, sensitivity C_B 하드코딩
    제거, frac_impossible 분모 통일, docstring 3건 수정
- `docs/ML_RATIONALE.md` §6.2·§8.7 수치 갱신 (승격 기준 16척,
  클론 79%/85%, 개선과제 원인 정정)

## 왜

스킬 점검에서 확인된 완료 조건 미비(테스트·리뷰 부재) 해소. 리뷰가
문서에 [사실]로 기록된 클론 수치가 합성 버그의 아티팩트임을 실행 검증으로
밝혀냄 — 수치·원인 진단·개선과제 우선순위를 정정.

## 리뷰 포인트

- 임계-보정 일관성 수정으로 판정이 미세 변동 (SLOT_NUM_MISMATCH
  precision 0.70→0.56/recall 0.87→0.90, 승격 6→16척). **수정 후가 valid
  선택과 일관된 올바른 동작** — 이전 수치는 반올림 경계의 우연 이득.
- 민감도 분석 구조적 결론은 불변 (β·C_B·W배수 둔감, W플랫 0척, 컷 최민감).
- 리뷰 사소 항목 중 보류: sog_mean fillna 왜곡(플래그 추가 검토),
  analyze_hold 의 labels.py 키 중복(import 통일) — 추후.

## 검증

- test_judge 8개 + test_chain_features 27개 assert 전부 통과.
- build_judge_config → eval_judge → sensitivity_judge → spoof_baseline
  전체 재실행 성공, 문서 수치와 산출물 일치 확인.
