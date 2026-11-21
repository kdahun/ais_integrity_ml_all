# 재학습 회차 A9 — 결과와 판단 (2026-11-21)

- 실행 순서는 `2026-11-21-retrain-A9-RUN.md`. 비교 기준은 앞 회차 A6(`2026-10-30-retrain-ds025-033-*`).
- 숫자 출처: `output/datagen/model_compare.json`(A9), `output/datagen/_backup_20261120_preA9/model_compare.json`(A6),
  `real_sanity_real.json`, `signal_ds033_verify.json`. 원장 `eval_scoring_log.jsonl` 2026-11-21T16:00:08 한 줄.

## 한 줄 요약

규칙 (b)(좌표 기본값 지속 → 위협 5만) 를 학습에 반영했다. **ds_033 점수는 거의 그대로**(평균 ±0.4)이고,
**실해역에서 좌표 기본값 배 14척이 스푸핑(RSSI)으로 잘못 잡히던 28,915행이 0 이 됐다** — 고치려던 바로 그것.

## 1. ds_033 평균 F1 (정식 채점 = 평가 무리 B·F·S)

| 판정기 | A6 | A9 | 차이 | 90 이상 코드 수 |
|---|---|---|---|---|
| 룰 | 78.6 | 78.6 | 0 | 5/15 |
| XGB G (정답 학습) | 96.2 | 96.4 | +0.2 | 13/14 |
| kNN G | 90.5 | 90.3 | −0.2 | 7/14 |
| XGB R (룰 따라 하기) | 77.5 | 77.3 | −0.2 | 4/14 |
| kNN R | 75.8 | 75.4 | −0.4 | 6/14 |

## 2. 코드별로 1점 이상 바뀐 곳 (나머지는 ±0.3 이내)

| 코드 | 판정기 | A6 → A9 | 이유 |
|---|---|---|---|
| SPOOF_POSITION_RSSI | 룰 | 46.5 → 45.6 | 정답 보정이 바뀜(좌표 기본값 행이 스푸핑 정답에서 빠짐) |
| SPOOF_POSITION_RSSI | XGB G | 97.9 → **99.8** | 위치 미확인 feature 4개가 새 정의 → 정답과 더 맞음 |
| SPOOF_POSITION_RSSI | kNN G | 97.6 → 96.4 | 〃 |
| SPOOF_POSITION_RSSI | XGB R / kNN R | 55.5 → 50.3 / 60.2 → 62.3 | R 은 룰을 따라 하므로 정답 점수는 룰 쪽으로 |
| REPORT_RATE_SLOW | XGB G / XGB R | 91.7 → 92.8 / 55.3 → 57.5 | 같은 feature 공유 |
| REPORT_INTERVAL_OFFGRID | kNN R | 63.3 → 59.2 | kNN 이웃 바뀜(feature 고르기 다시 함) |
| SPOOF_POSITION_JUMP | kNN R | 63.1 → 59.3 | 〃 |
| CH_ALTERNATION_FAIL | kNN R | 57.3 → 58.5 | 〃 |

조정은 OOF 로만 했고 ds_033 을 보고 고친 것은 없다(채점 1회).

## 3. 실해역(2026-06 부산) 판정 행 수 변화 — 큰 것만

| 판정기 · 코드 | A6 | A9 | 해석 |
|---|---|---|---|
| XGB G · SPOOF_POSITION_RSSI | 28,915 (14척) | **0** | 빠진 행의 99.6 %(28,804)가 `POS_DEFAULT`(좌표 기본값). 규칙 (b) 의 목적대로 위협 5로만 감 |
| kNN G · SPOOF_POSITION_RSSI | 13,519 | 248 | 〃 |
| XGB R · SPOOF_POSITION_RSSI | 64,362 | 46,137 | 룰(57,330, 수신소 사건 분리 (a) 반영) 쪽으로 가까워짐 |
| XGB R · REPORT_RATE_SLOW | 137,565 | 109,711 | 룰(103,473) 쪽으로 가까워짐 |
| XGB G · SPOOF_POSITION_JUMP | 188 | 46 | 작음 |
| kNN R · SPOOF_POSITION_JUMP | 19 | 205 | 작음(룰 275) |
| kNN R · REPORT_INTERVAL_OFFGRID | 5,997 | 8,681 | kNN 이웃 바뀜 |

⚠ **열린 점**: XGB G 는 이제 실해역에서 RSSI 스푸핑을 **한 행도** 안 낸다(확률 최대 0.34). 룰은 57,330 행.
생성 데이터의 RSSI 스푸핑 모양이 실해역 룰 적중과 다르다는 뜻 — 실해역 적중이 진짜 스푸핑인지는 정답이 없어 모른다.
보고·발표에서 "G 모델이 실해역 스푸핑 0" 을 "실해역에 스푸핑 없음" 으로 쓰지 말 것.

## 4. 신호 원인 표(ds_033 검증) — 바뀌지 않음

송신 측 약함 배 단위 F1 0.611(식별된 배만 0.635), 옛 식별(격자 5칸만) 0.319. 기존 규칙 TX_WEAK 0.684.
실해역 선박: 정상 301 · 약함 151 · 셈 95 · 구분 불가 56 · 약함(간헐) 21.

## 5. 화면(coast_ui) 재검사

임시 포트 8899 에서 check_pages 144 · contours 112 · layers 167 · ships_at 78 · topology_sum 868 · icon 248 — 전부 통과, 서버 내림.
사용자 서버(8800, 14:25 시작)는 건드리지 않았다 — **새 모델 결과를 보려면 8800 을 한 번 다시 켤 것**.

## 6. 보관

A6 결과 전부 `output/datagen/_backup_20261120_preA9/`. 되돌리려면 그 폴더의 models_G·models_R·homes·pred·risk_map 을 제자리로 복사.
