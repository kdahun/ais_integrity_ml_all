# 0005 — 실험 히스토리 체계 + 슬롯 번호 주장 feature (SLOT 2코드 돌파)

- 날짜: 2026-08-11
- 관련 커밋: 9887c69

## 무엇을 바꿨나

- `scripts/train_model_a.py` — 실행마다 코드별 성적을
  `output/model_a/history.jsonl` 에 누적 기록 (ts, git 해시, feature 수,
  PR-AUC, F1). 학습 출력에 직전 기록 대비 Δ 를 함께 표시
- `scripts/show_history.py` (신규) — 코드별 시간순 성적 추이 표
- `src/integrity/features.py` — feature 3개 추가 (36→39):
  `slot_num_delta`(timeout 2/4/6 에서 sub_message = 자기가 주장하는 슬롯
  번호 — 실제 수신 슬롯과의 차이), `snd_med_15m`, `snd_dom_rate_15m`
- `scripts/train_model_a.py` — SLOT 2코드 규칙 근사를 새 feature 로 갱신
- `tests/test_chain_features.py` — 24 assert

## 왜 바꿨나

- 히스토리: 사용자 요구 — 실행마다 결과를 보존해 이전 대비 개선 여부를
  즉시 확인.
- slot_num_delta: OFFSET_SYNC 조사 결과 양성의 promise_err 가 90% 0
  (자기 약속은 지킴) — 문제는 **슬롯 번호 체계 자체의 어긋남**이었다.
  실측: SLOT 위반 이벤트는 전부 timeout∈{2,4,6}(sub=슬롯 번호 의미) 프레임
  에서 발생, 위반 배는 주장-실제 차이가 일관되게 75 등 비영, 정상 배는 66%
  가 0. promise matcher(0003~0004)로는 구조적으로 잡을 수 없는 신호.

## 리뷰 포인트

- sub_message 의 의미가 timeout 값에 따라 3가지로 바뀌는 것이 이 계열의
  핵심 함정 — timeout=0(이동 오프셋)은 promise matcher 가, 2/4/6(슬롯 번호)
  은 slot_num_delta 가 담당. 1/3/5/7 은 미사용 (UTC/수신국 수 의미).
- snd_dom_rate 의 ±2 는 registry SYNC_SLOT_TOL, 0.7 은 SYNC_DOM_FRAC 대응.
- 히스토리 백필: 0004(4c62f79) 성적을 첫 기록으로 수동 주입 — ts 는 근사값.

## 검증

- 단위 테스트 24 assert 통과, 불변식 통과
- test 성적 (0004 → 0005, history Δ):
  - **SLOT_NUM_MISMATCH PR-AUC 0.346 → 0.909, F1 0.460 → 0.710**
  - **SLOT_NUM_OFFSET_SYNC PR-AUC 0.164 → 0.883, F1 0.106 → 0.738**
  - INTRUSION_OFFENSE 0.252 → 0.287 (동반 상승), RI_TOO_FAST F1 0.753
  - TIMEOUT 2종·FATDMA 변화 미미 (표본 한계 / Msg20 대기)
- FATDMA 준비: DB 에 `ais_msg_20`(예약 블록 4개 파싱 완료, 3,604행)·
  `ais_msg_4`(기지국 위치, 4,939행) 존재 확인 — 다음 작업에서 조인 가능
