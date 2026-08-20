# 모델 A 개선 계획 v2 (2026-08-11, Codex 적대적 리뷰 반영)

> v1 의 4개 항목이 Codex 리뷰에서 전부 유효한 반박을 받아 수정했다.
> 리뷰 원문 반영 내역은 §리뷰 수용 참조. 목표 지표: **코드별 F1** (정확도는
> 불균형 탓에 판단 지표로 쓰지 않는다).

## 목표와 현재 위치

| 계열 | 현재 test F1 | 원인 진단 | 기대 |
|---|---|---|---|
| RI 3개 | 0.52~0.72 | 건강 (규정 feature 사용) | 튜닝으로 소폭 ↑ |
| SLOT/TIMEOUT 4개 | 0.03~0.42 | 체인 비교 축 어긋남 | **수정 1이 승부처** |
| INTRUSION_OFFENSE | 0.00 | 점유·예고 feature 부재 | 수정 2a |
| FATDMA_INTRUSION | 0.01 | 예약(Msg20) feature 부재 | 수정 2b |

F1 이 낮은 근본 원인은 임계값이나 모델이 아니라 **분리 가능한 feature 의
부재**다 (학습 곡선: train↑ valid→). 따라서 순서는 feature → 평가 위생 →
삭제 → 튜닝.

## 수정 목록 v2

### 1. 슬롯 체인 — 두 메커니즘으로 분리 구현 (SLOT/TIMEOUT 4개 겨냥)

v1 의 "(mmsi,site,channel,slot) 그룹 lag 일괄 적용"은 **슬롯 전환을 추적할 수
없어 기각** (Codex high #1). 규정의 체인은 두 종류라 각각 만든다:

- **1a. 같은 슬롯 유지 검사** — (mmsi, site, channel, vsi_slot) 그룹에서
  1프레임(60초) 전 대비: `timeout_dec_chain`(1 감소했나), `timeout_reinit_chain`.
  → TIMEOUT_NOT_DECREMENTED, TIMEOUT_REINIT_OUT_OF_RANGE
- **1b. 슬롯 전환 약속 matcher** — timeout=0 인 메시지의 약속 슬롯
  `(vsi_slot + sub_message) % 2250` 을 상태로 보존, 다음 프레임의 실제 송신
  슬롯과 self-join 해 `promise_kept`·`promise_err` 계산.
  → SLOT_NUM_MISMATCH, SLOT_NUM_OFFSET_SYNC
- 합성 fixture 단위 테스트로 matcher 정확성을 먼저 증명한 뒤 투입.

### 2. 침범 2코드 — 서로 다른 처방 (Codex high #2 반영)

실측: INTRUSION_OFFENSE 양성 site 1/2/7 = 2,320/87/181 (여수 돌산에도 존재),
FATDMA 는 site 1/2 만 2,096/234. 두 코드는 메커니즘이 다르다.

- **2a. INTRUSION_OFFENSE (점유 기반, Msg20 불필요)** — 1b 의 약속 상태를
  재활용: `slot_promised_by_other`(다른 배가 예고해 둔 슬롯인가),
  `dist_to_owner_km`(선점 배와의 거리, INTR_NEAR_KM=15km 규칙 대응).
- **2b. FATDMA_INTRUSION (예약 기반)** — DB 에서 Msg20·Msg4 조인,
  `is_reserved` 는 여수에서 0 이 아니라 **NaN(unknown)** — Msg20 미관측을
  비예약으로 단정하지 않는다. 조인 후 site×코드 coverage 불변식 추가
  (FATDMA 양성인데 is_reserved 가 NaN/0 인 행 수 검사).

### 3. 평가 위생 (Codex high #3, medium #4 반영)

- **SHAP·permutation·feature 선택·임계값 선택은 전부 valid 에서만.**
  test 는 단계 완료 시 1회 평가 전용으로 복귀. shap_analysis.py 를 valid
  기반으로 수정하고 기존 test 기반 리포트는 폐기.
- 이미 test 를 분석에 한 번 쓴 오염은 인정하고, **최종 일반화 증거는
  교차 장소 평가(부산↔KMOU)** 로 삼는다 (분석에 쓴 적 없는 독립 축).
- permutation: n_repeats=10, importances_std 보고, "여러 시드에서 방향이
  안정적 + mean−2·std > 0" 만 신뢰. 삭제는 후보 지정 → **재학습 ablation
  (valid)** 으로 확정. 점 추정 3회로 확정하던 v1 방식 기각.

### 4. feature 삭제 → 튜닝 (순서 유지)

- 삭제 후보(예: RI_UNDER_REPORT 의 heading, FATDMA 의 hour)는 §3 절차로
  ablation 확정. 한 번에 한 그룹.
- 이후 RandomizedSearchCV + GroupKFold(mmsi), scoring=average_precision,
  `max_depth`↓ `min_child_weight`↑ `reg_lambda`↑ 방향. F1 은 마지막에 valid
  임계값 튜닝으로 확보.

## 리뷰 수용 내역

| Codex 지적 | 판정 | 반영 |
|---|---|---|
| high #1 같은슬롯 그룹이 슬롯 전환 추적 불가 | 타당 | 수정 1을 1a/1b 로 분리, matcher 별도 구현 |
| high #2 여수 is_reserved=0 가정이 site 7 양성 179건과 충돌 | 타당 (실측 재확인: site 7 INTRUSION_OFFENSE 181건) | 침범 2코드 처방 분리, 여수 is_reserved=NaN |
| high #3 test SHAP 사용 = holdout 오염 | 타당 | 분석·선택 전부 valid 로 이동, 최종 증거는 교차 장소 |
| medium #4 permutation 3회 점추정 | 타당 | n_repeats=10 + std + ablation 확정 절차 |
