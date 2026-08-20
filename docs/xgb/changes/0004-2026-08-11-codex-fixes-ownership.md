# 0004 — Codex 리뷰 3건 수정 + 점유 창(ownership window) feature

- 날짜: 2026-08-11
- 관련 커밋: 4c62f79

## 무엇을 바꿨나

- `src/integrity/features.py`
  - **P1-1**: 같은 슬롯 재사용이라도 `gap > 이전 timeout` 이면 만료된 옛
    체인이므로 `timeout_chain_err`·`timeout_reinit_chain` 을 NaN (비교 금지)
  - **P1-2**: 약속 matcher 를 1:1 배정으로 — |err| 오름차순 정렬 후 약속당
    1행, 행당 1약속만 남김. `had_promise_prev_frame`/`promise_err` 는 배정된
    행에만 기록
  - **P2**: 약속 matcher 의 모든 키에 `segment_id` 추가
  - **신규**: `slot_owned_by_other`·`owned_dist_km` — timeout=T 로 슬롯을 쓴
    배는 T 프레임 더 점유하므로, 그 점유 창 안에 다른 배가 송신하면 침범.
    소유 행을 timeout 만큼 프레임 전개(repeat) 후 조인
- `tests/test_chain_features.py` — 14→22 assert (만료 체인, 1:1 배정,
  세그먼트 경계, 점유 침범/자기점유/동시프레임 케이스 추가)
- `scripts/train_model_a.py` — INTRUSION_OFFENSE 규칙 근사를 점유 기반으로
- `docs/FEATURES.md`·`HOW_IT_WORKS.md` — 36개 반영

## 왜 바꿨나

Codex 리뷰(P1×2, P2) 실측 검증 결과: P1-2 가 본체(약속의 92.8% 가 2행 이상에
전파, 평균 3.5행), P1-1 은 8,867행 err 오염(중앙값 −108), P2 는 site 8 한정
저영향이나 수정 비용 0. 점유 창은 침범 양성의 0.4% 만 "약속 슬롯" 침범이라는
실측에서 나온 본질 feature (규칙엔진 `_occupancy` 개념 대응).

## 리뷰 포인트

- **점유 창은 의도적으로 세그먼트 경계를 무시한다** — 예약은 VDL 의 물리적
  상태고 수신 단절은 관측자 사정이라는 판단. 약속 matcher(P2 적용)와 비대칭
  인 것은 설계 결정이며, 이견이 있으면 여기부터 재검토.
- 1:1 배정은 greedy 2단계(drop_duplicates p_id → _i)라 전역 최적 매칭
  (헝가리안)은 아님 — 프레임당 약속 수가 작아 실질 차이 없다고 판단.
- SLOT_NUM_OFFSET_SYNC 성적 하락(아래)은 회귀가 아니라 **오염 제거의 결과**
  일 가능성 — 이전 수치는 P1-2 오염 feature 로 낸 것이라 신뢰 불가.

## 검증

- 단위 테스트 22 assert 통과, build_dataset 불변식 전부 통과
- test 성적 (0003 → 0004):
  - **INTRUSION_OFFENSE PR-AUC 0.014 → 0.252, F1 0.034 → 0.342** (점유 창 효과.
    베이스라인 사다리 정상화: 규칙근사 0.055 < 트리 0.201 < XGB 0.252)
  - RI_TOO_FAST F1 0.722→0.733, RI_UNDER_REPORT F1 0.533→0.598
  - SLOT_MISMATCH PR-AUC 0.400→0.346 (오염 제거 후 정직한 수치로 재조정)
  - SLOT_OFFSET_SYNC 0.243→0.164 — 동일 사유 추정, 별도 조사 필요
  - TO_REINIT·FATDMA 변화 없음 (표본 한계 / Msg20 대기)
- SHAP(valid): INTRUSION_OFFENSE 1위 owned_dist_km(7.24), 3위
  slot_owned_by_other — 성공 판정 기준(인과 feature 로 교체) 충족
