# 0003 — 슬롯 체인 2메커니즘 재구현 + 평가 위생 (계획 v2 §1·§2a·§3)

- 날짜: 2026-08-11
- 관련 커밋: (커밋 후 기입)

## 무엇을 바꿨나

- `src/integrity/features.py` — 체인 feature 전면 교체 (30→34개):
  - 삭제: `timeout_dec`·`timeout_reinit`·`slot_offset_err` (직전 메시지 기준 — 비교 축이 틀렸음)
  - 1a 같은 슬롯 유지: `chain_gap_frames`·`timeout_chain_err`·`timeout_reinit_chain`
    — (mmsi, site, segment, channel, slot) 그룹에서 이전 프레임과 비교
  - 1b 약속 matcher: `had_promise_prev_frame`·`promise_err` — timeout=0 예고
    `(슬롯+sub)%2250` 을 상태로 보존해 다음 프레임 실제 송신과 self-join
  - 2a 남의 약속: `slot_promised_by_other`·`owner_dist_km` (haversine)
- `tests/test_chain_features.py` (신규) — 합성 fixture 로 유실·재시작·약속
  이행·침범 시나리오 14개 assert
- `scripts/train_model_a.py` — 규칙근사 베이스라인을 새 feature 로 갱신
- `scripts/shap_analysis.py` — **분석을 test→valid 로 이동** (holdout 오염 방지),
  permutation n_repeats 3→10 + std 보고, 의심 판정 mean−2·std≤0 기준
- `docs/FEATURES.md`·`docs/HOW_IT_WORKS.md` — 34개 반영
- `docs/IMPROVEMENT_PLAN.md` — v2 (Codex 적대적 리뷰 4건 전부 수용)

## 왜 바꿨나

SOTDMA 체인 규정은 "같은 슬롯의 1프레임 뒤" 기준인데 기존 lag 는 "직전 메시지"
기준이라 비교 축이 어긋나 있었다 (SLOT/TIMEOUT 저성능의 유력 원인, SHAP 로
확인). Codex 리뷰 high #1 이 v1 의 단일 그룹 lag 안을 기각 — 약속 이행은 같은
슬롯 그룹 안에서 계산 불가능하므로 matcher 를 분리했다.

## 리뷰 포인트

- matcher 는 "예고한 행"이 아니라 **이행 시점 행이 과거를 돌아보는** 방향 —
  미래 정보 누수(§5.8) 방지의 핵심. 방향을 뒤집으면 조용한 누수가 된다.
- `timeout_chain_err` 는 유실 강건: k 프레임 건너뛰면 timeout 도 k 감소 기대.
  재시작(reinit) 시에는 NaN — 의미가 없어서.
- 약속 커버리지 실측: 자기 약속은 SLOT_MISMATCH 양성의 38% 에서 관측,
  **남의 약속은 INTR_OFFENSE 양성의 0.4% 뿐** — 침범은 "다음 프레임 이동
  예고"가 아니라 "timeout 잔여 점유"를 침범하는 것. 다음 단계는 점유 창
  (ownership window) feature 다.
- shap_analysis 가 valid 를 쓰므로 이후 feature 선택은 test 와 독립.

## 검증

- 단위 테스트 14 assert 통과 (유실 2프레임 건너뛰기, 미감소, 재시작, 약속
  이행 err=0, 타선박 침범 플래그, haversine ≈14.4km)
- build_dataset 불변식 전부 통과 (라벨 로직 무변경)
- test 성적 변화 (전→후): SLOT_MISMATCH PR-AUC 0.294→0.400 · F1 0.422→0.469,
  TO_NOT_DEC F1 0.049→0.082, INTR_OFFENSE PR-AUC 0.003→0.014 · F1 0.000→0.034,
  RI 3개 ±0.02 내 유지, TO_REINIT·FATDMA 변화 없음 (전자: 양성 73건 한계,
  후자: Msg20 조인 대기)
- SHAP(valid): INTR_OFFENSE 1위가 dist_km→chain_gap_frames 로 교체.
  SLOT 계열 1위 slot_timeout 은 유지지만 perm 기여가 0→+0.20 으로 실질화
