# 작업 목록 (2026-08-18 작성)

## M10 — 리뷰 결함 수정 + git 저장소화 (2026-08-18 완료, 커밋 8be86d4)
- [x] code-review 10건 중 9건 수정 (커밋 메시지 참조), 스모크 + 재학습
      전체 경로 검증 통과. 게이트 재보정 실측 6.028→5.949 (모델 v6)
- [ ] 이관 1건: 승격 신규 카테고리의 코드별 엔진 통합 (percode 일반화)
      — 90% 로드맵의 구조 작업과 함께
- [ ] 다음: Codex 로드맵 순위 0(자연분포 평가·분할 재설계) →
      1(슬롯 계층 판정) → 2(INTERVAL A팔) — docs/reviews/
      2026-08-18-codex-90pct-strategy.md 참조

## M7 — F1 개선 + 버전별 리포트 (2026-08-18 완료)
- [x] XGBoost 트랙 개선 이력 조사: A/B 방향 실험(변경기록 0021·0028 —
      **B(판정 지연) 승자**) + 코드별 feature 선택(0019·0020)
- [x] forward.py — B팔 전방 feature 이식 (ni_rule·dt_next 계열·fwd_*·promise)
- [x] percode.py — 코드별 kNN: feature 선택 + 균형 참조(양성 전부+음성 3배)
- [x] SLOT 2종 거리 희석 발견 → 슬롯 전용 21개 부분공간 (0.16→0.52, 0.44→0.73)
- [x] output/vN 버전 저장 + metrics.json + 그림 3종(히트맵·손실·버전 비교)
- [x] v4 재학습 · 서버 재기동 · INVALID_NAV_DEVICE 검증 86% 유지 확인
- [ ] 남은 과제: RI_INTERVAL_BAD(0.52)·INTRUSION_OFFENSE(0.45) —
      XGBoost 도 같은 자리가 약함(0.518/0.360). 규칙 정의 차이(Codex 지적
      §3)와 얽혀 있어 본 트랙과 공동 과제

## M9 — 성능 진단 3분법 + test 개봉 채점 (2026-08-18 완료)
- [x] **test 개봉 (사용자 지시)** — 임계는 valid 고정, test 로 튜닝 안 함.
      scripts/run_test_eval.py, 산출 output/vN/test_metrics.json + 그림
- [x] 진단: 하이퍼(k 스윕 3~31 — 부수적, INTRUSION 만 k=31 +0.08 채택) /
      모델(트리 대비 feature 자동 선별 부재 — 전용 공간을 주면 극복) /
      **데이터 표현이 주범** (v4 TOO_FAST: valid PR-AUC 0.986 → test 0.435
      = feature 희석에 의한 선박 암기. RI 전용 17개 공간에서 0.990 회복)
- [x] v5 채택: RI 3종 전용 공간 + INTRUSION k=31 →
      **test F1: REINIT 1.000 · FATDMA 0.996 · TOO_FAST 0.960 · NOT_DEC 0.916
      · OFFSET_SYNC 0.874 · UNDER 0.852 · INTERVAL 0.821 · MISMATCH 0.753
      · INTRUSION 0.549** (매크로 0.858 — 9개 중 7개 XGBoost 기록 추월)
- [ ] 90% 잔여 경로: ①INTERVAL·UNDER — A팔 채택 시 +0.03~0.07 (본 트랙
      결정 대기) ②MISMATCH — valid/test 분포 비대칭(임계 이전) 보정
      ③INTRUSION — 관계형 라벨 vs 단일 행 feature 구조 한계 → 판정 단위를
      선박으로 올리는 것이 근본 해법 (XGBoost 트랙도 배 단위 0.75~0.79)

## M8 — kNN 판 A/B 방향 실험 (2026-08-18 완료 · 채택 보류)
- [x] scripts/run_ab_experiment.py — 영향권 5코드 × base/A/B (XGBoost
      실험 0021의 kNN 재현) → output/ab_knn/{results.json, fig_ab.png}
- [x] 결과: A 승 — INTERVAL_BAD 0.726(B 0.575)·UNDER 0.938·NOT_DEC 0.973 /
      B 승 — REINIT 1.000(A 0.293 — 조합 조건은 거리 공간에서 희석,
      연속 편차는 kNN 친화). XGBoost 와 승부처가 다름을 실측
- [ ] **채택 결정 보류 (2026-08-18 사용자)**: 본 트랙(ais_integrity_ml)의
      A/B 결정을 기다려 함께 적용. 그때까지 v4(전 코드 B) 유지.
      하이브리드(코드별 승자) 채택 시 예상 이득: INTERVAL_BAD +0.15

> 각 마일스톤은 "실행 가능 + 검증 통과" 단위. 순서대로 진행하되
> M4(웹앱 골격)는 M3와 병행 가능.

## M1 — ingest: DB → 특징 테이블 (2026-08-18 완료, DB 연결만 보류)
- [x] venv 구성 + requirements 설치 (Python 3.12)
- [x] config.py: secrets.toml 로드, 경로·파라미터 일원화
- [x] DB 연결 검증 스크립트 — **현 네트워크에서 timeout (사내망 필요).**
      `--source parquet` 우회 경로 추가, DB 경로는 사내망에서 재검증할 것
- [x] 메시지 로드 쿼리 (ais_msg_1/3 UNION + ais_messages 조인) — 미실행, 코드만
- [x] events.parquet 라벨 조인 (labels.py 이식) + 불변식 통과
- [x] features.py 적용 → data/table.parquet (989,129행 × 66열)
- [ ] 순환값 sin/cos·status 원-핫 확장 — **M2 표준화 단계로 이동** (거리 계산
      직전에 변환하는 게 구조상 맞음)
- [x] 검증: 표본 10만 행에서 특징 43개·라벨 9개가 ais_integrity_ml 과 완전 일치

## M2 — 참조 지도 + 멀티라벨 분류 (2026-08-18 완료)
- [x] MMSI 분할 (splits.py, seed 42)
- [x] 전처리: 순환값 sin/cos·status 원-핫·결측 지표 + train fit 표준화 → 74차원
- [x] 참조 인덱스 구축 + 저장 (라벨 196,035 + 정상 60,000 = 256,035행)
- [x] 멀티라벨 투표 분류기 (거리 가중) + 코드별 임계 튜닝 (valid F1)
- [x] Unknown 게이트 보정 (valid 정상 p99 = 6.028)
- [x] 검증: valid 기준선 — FATDMA 0.999 · RI_TOO_FAST 0.930 ·
      UNDER_REPORT 0.630 … TIMEOUT 2종 실패(시선 방향 문제, 예상대로).
      SLOT 계열이 데모 때보다 낮음 — M3 이후 전처리 ablation 후보로 기록
- [x] judge()/evidence() 스모크: test 2,000행 → NORMAL 1,274 ·
      VIOLATION 667 · UNKNOWN 59 + 이웃 근거 조회 동작

## M3 — Unknown 창고 + DBSCAN 서류철 (2026-08-18 완료)
- [x] 창고 적재: 풀 100,000행(라벨 없음·train 제외) → Unknown 2,801행(2.8%)
- [x] DBSCAN 배치 + eps 자동 조정 (최종 eps 재클러스터 — Codex 수정 반영)
- [x] 서류철 12건: 프로파일(정상 기준 z)·샘플·활동일·유효 MMSI·체크리스트
- [x] 검증: 라벨 오염 0% (풀 조건이 보장) — 슬롯 충돌 계열(D0005·D0007)·
      무효 항법데이터(D0002) 등 해석 가능한 군집 재현

## M4 — 웹앱 (2026-08-18 완료)
- [x] FastAPI + 단일 페이지 (localhost:8765)
- [x] 서류철 목록/상세 (프로파일 막대·무효값 하이라이트·체크리스트·보류 출처)
- [x] 판정 API·UI + 조건식 미리보기 (해당 행 수 표시)
- [x] 검증: 브라우저 실화면 확인 — 판정 저장·상태 배지·재학습 버튼 동작

## M5 — 재학습 루프 (2026-08-18 완료)
- [x] definition/rows 라벨 부여 + 카테고리 레지스트리 + 버전 관리
- [x] 재학습 실행기 (웹 버튼 = CLI 동일 경로) — 참조 재구축 수 분 내
- [x] 설계 수정: 승격 행은 절반만 참조 편입, 절반은 검증용 보존
      (승격 행이 전부 비train 이라 train 제한 참조에 못 들어가는 결함 발견·수정)

## M6 — end-to-end 검증 (2026-08-18 완료 — 성공 기준 달성)
- [x] D0002(무효 항법데이터, MMSI 0 + pos/sog 무효) 승격
      → 정의 `mmsi == 0 and pos_valid == 0 and sog_valid == 0` (342행)
- [x] 재학습 → 모델 v2, INVALID_NAV_DEVICE 카테고리 10종째 등록
- [x] 검증: 참조 밖 171행 중 **86%가 신규 카테고리로 자동 분류**
      (평균 확률 0.935, 나머지 14%는 게이트가 여전히 Unknown 판정)
- [x] 웹 화면 검증 스크린샷 확보 (특허 실시예 증거)
