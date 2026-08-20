# 0001 — 초기 파이프라인 (Phase 0~2)

- 날짜: 2026-08-11
- 관련 커밋: de77da5 (소급 기록 — 변경 기록 체계 도입 전 커밋)

## 무엇을 바꿨나

- `scripts/get_events.py` — 규칙엔진 헤드리스 실행(설계서 §3.1) + registry 메타 덤프
- `scripts/build_dataset.py` — 전처리(§4) + 라벨 결합(§3.2) + hold 마스크(§3.3), 불변식 게이트
- `scripts/train_model_a.py` — 4단계 베이스라인(§8.2), 코드별 scale_pos_weight(§7.2)
- `scripts/summarize_model_a.py` — 성적표(§8.1·8.4) + 선박 집계(§6.4)
- `src/integrity/{codes,features,labels,splits,verdict}.py` — 핵심 로직 모듈

## 왜 바꿨나

설계서 기반 신규 구축. Step 1(모델 A) + Step 2(선박 집계) = 동작하는 최소 시스템.

## 리뷰 포인트 (설계서와 다르게 확정한 것 — README 에도 기재)

1. **침범 2코드 EXPECT 를 2,588/2,330 으로 변경** — 설계서 §3.2 의 기대값
   (1,831/2,295)은 선박×분 유일값이라 같은 절의 프레임 키 조인과 모순.
   사용자 확인 후 메시지별 라벨로 확정. 설계서 원본은 아직 미수정.
2. **라벨 조인 validate 를 one_to_one → many_to_one 완화** — A/B 동시수신
   중복 키(시각 키 1쌍, 프레임 키 16행)가 실존. 유일 키 기준 불변식이 게이트.
3. **DB 재로딩(§4.2) 생략, df.parquet 만 사용** — 필요 컬럼이 이미 있음.
   대가로 sync_state·radio·turn·maneuver·Msg20 예약 feature 보류.
4. **세그먼트는 규칙엔진의 df.segment_id 재사용** (§4.4 재계산 안 함).
5. timeout lag 가 "직전 메시지" 기준 — 규정의 체인은 "같은 슬롯 1분 뒤" 기준이라
   어긋남. R1-2 성능 저조의 유력 원인 (다음 커밋들에서 수정 예정).

## 검증

- Phase 0: df 989,129 / events 619,558 / vessels 1,042 — 설계서 완료판정과 일치
- Phase 1: 불변식 전부 통과 (행 수 + 9개 코드 유일 키 양성 수)
- Phase 2: test PR-AUC — RI 계열 0.51~0.73, SLOT/TIMEOUT 0.006~0.29, 침범 ~0.005
