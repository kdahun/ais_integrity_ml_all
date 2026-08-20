# 0020 — 환경 문맥 feature 3종 구현·검증, 판정용으로는 기각

날짜: 2026-08-12 · 커밋: 4a7e2be

## 무엇을

- `src/integrity/features.py`: `_context_features()` — 설계서 §5.7 문맥 3종
  - `concurrent_loss_rate` 같은 수신국 직전 120초(자기 행 제외) 유실률
  - `vessel_loss_rate_hist` (선박,수신국) 누적 유실률 (자기 행 제외)
  - `site_sector_loss_rate` 수신국×방위 30° 섹터 음영 지도
  - FEATURE_COLS 40→43, `CONTEXT_FEATURES`·`SITE_COORDS` 상수 신설
- **판정 feature 로는 전 코드 제외** (FEATURE_EXCLUDE) — 아래 검증 결과.
  테이블에는 계산·보존: 사람 라벨링 증거 패널(§7.1) 재료 + 다지점 확장 시
  재평가용
- 데이터 재빌드 (989,129행, 불변식 통과). 모델·판정 무변화 확인
  (eval_judge 수치 동일, 테스트 8+27 통과)

## 왜

사용자 지적: "주변 환경·타 선박의 영향이 feature 에 없다" — 유실 vs 위반
구분의 직접 재료라 기대 효과 1순위였다. 사용자의 반문("rulebase 에 없는
정보라 오히려 나빠지지 않나")에 대해 "라벨 제작에 쓰인 숨은 정보(decode_
margin)의 복원이라 나빠질 이유가 없고, 나빠지면 프로토콜이 거른다"고
답했다 — 실제로 프로토콜이 걸렀다.

## 리뷰 포인트 — 기각 근거

3단 프로토콜 중 2단에서 탈락:
1. 그룹 5겹 CV: TOO_FAST −0.000, INTERVAL_BAD −0.005(기각),
   **UNDER_REPORT +0.037 (4/5승)**, INTRUSION +0.006 — 후보 2개
2. **교차 장소: 후보 전부 양방향 악화** — UNDER −0.058/−0.008,
   INTRUSION −0.107/−0.041
해석: 문맥(특히 섹터 음영 지도)이 장소의 지문으로 작용 — 같은 장소 안
(CV)에선 돕지만 새 장소 이식성을 해친다. 0019에서 끊은 "장소 암기"의
재발 경로. CV 단독이었으면 채택 사고 — 교차 장소 관문의 존재 가치 실증.

교훈 (ML_RATIONALE §5 기록): 환경 정보는 판정 feature 보다 검증·설명
층(라벨링 증거)에서 먼저 가치를 갖는다.

## 검증

- test_chain_features 27 assert (신규 feature 계산 포함 빌드 경로) +
  test_judge 8종 통과
- 재빌드 후 eval_judge 수치가 기존과 동일 — 저장 모델·판정 무변화 확인
- 실험: scratchpad exp_context.py + 교차 장소 인라인 (test 봉인 유지)
