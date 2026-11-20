# ASM 7코드 재학습(ds_025~032 → ds_033) + 「코드별 지표」 AIS·ASM·VDE 통합 표 (A8, 2026-11-18)

지시서 `2026-11-18-asm-retrain-and-unified-table-spec-A8.md` · 다시 돌리는 명령 `2026-11-18-asm-retrain-A8-RUN.md`.
**커밋 안 함**(코디네이터가 사용자 확인 뒤).

## 0. 한 줄 결과

ASM 7코드를 AIS·VDE 와 같은 회차(학습 ds_025~032 · 평가 ds_033 1회)로 룰 + XGBoost·kNN(G·R) 학습·채점했다. 채점 결과는
원장 `eval_scoring_log.jsonl` 의 7행째(`scope=ASM`)로 남았다. 평균 F1 은 룰 86.9 · G XGB 90.6 · G kNN 51.0 · R XGB 84.3 ·
R kNN 52.6 이다. 85 미만 칸이 있는 코드는 5개이고 숨기지 않고 ✗ 와 원인 한 줄로 표시했다(§4). 사용자 결정으로 룰
**QUIET_TIME_BAD 의 부하 정의 하나만** 고쳤고, 이 때문에 학습 8벌 룰 F1 이 54.7 → 96.7 로 올랐다. 다른 6코드의 판정은
9벌 모두 바뀐 행이 0이다(§2). 콘솔 「코드별 지표」 표(버전 G·R) 맨 앞에 메시지 열(AIS/ASM/VDE)을 더했고, 📶 ASM 판정
목록도 추가했다. AIS 15코드·VDE 5코드 숫자는 작업 전후 API 응답이 **바이트 단위로 같다**(§5).

## 1. ds_033 ASM 층 — 코드 × 판정기 (정확도* · 정밀도 · 재현율 · F1, %)

평가 표 = ds_033 site 1 이 받은 ASM 문장 188,731행(무리 B 188,378 · S 353)이다. 학습 표 = ds_025~032 의 944,033행
(무리 A 941,097 · S 2,936 · 가족 548)이다. ASM 정답지에는 hold 사유가 없어 hold 로 빠지는 행은 0이다. *정확도는
참고용이다(위반이 드물어 늘 높다).

| 코드 | 정답 행 | 송신국 | 룰 | G XGB | G kNN | R XGB | R kNN |
|---|---:|---:|---|---|---|---|---|
| ASM_INCREMENT_BAD | 11,379 | 22 | 100.0 · 100.0 · 100.0 · **100.0** | 100.0 · 100.0 · 100.0 · **100.0** | 93.2 · 44.8 · 56.3 · **49.9 ✗** | 100.0 · 100.0 · 100.0 · **100.0** | 92.9 · 43.0 · 54.5 · **48.1 ✗** |
| ASM_PREDICT_MISMATCH | 19,775 | 29 | 96.9 · 98.9 · 71.0 · **82.7 ✗** | 98.4 · 96.9 · 87.6 · **92.0** | 58.8 · 14.1 · 57.7 · **22.7 ✗** | 95.9 · 95.5 · 64.2 · **76.8 ✗** | 84.4 · 26.3 · 26.9 · **26.6 ✗** |
| ASM_CHAIN_OVERSIZE | 111,183 | 51 | 99.8 · 100.0 · 99.7 · **99.8** | 100.0 · 100.0 · 100.0 · **100.0** | 98.7 · 99.8 · 98.0 · **98.9** | 99.8 · 100.0 · 99.7 · **99.8** | 98.7 · 99.9 · 97.9 · **98.8** |
| ASM_BUDGET_EXCEEDED | 58,798 | 23 | 100.0 · 100.0 · 100.0 · **100.0** | 100.0 · 100.0 · 100.0 · **100.0** | 99.6 · 99.9 · 99.0 · **99.4** | 100.0 · 100.0 · 100.0 · **100.0** | 99.6 · 99.9 · 98.9 · **99.4** |
| ASM_QUIET_TIME_BAD | 20,429 | 25 | 98.9 · 99.6 · 89.9 · **94.5** | 99.6 · 99.2 · 97.1 · **98.2** | 49.6 · 14.0 · 71.4 · **23.5 ✗** | 99.0 · 99.5 · 91.0 · **95.1** | 46.5 · 13.1 · 70.1 · **22.1 ✗** |
| ASM_SLOT_INTRUSION_AIS | 7,789 | 20 | 94.6 · 37.2 · 44.5 · **40.5 ✗** | 96.1 · 52.0 · 80.4 · **63.2 ✗** | 85.2 · 11.1 · 37.2 · **17.1 ✗** | 94.6 · 37.1 · 44.5 · **40.5 ✗** | 94.7 · 37.4 · 43.0 · **40.0 ✗** |
| SPOOF_ASM_RSSI | 2,532 | 39 | 99.8 · 97.6 · 84.5 · **90.6** | 99.4 · 74.0 · 88.9 · **80.8 ✗** | 98.4 · 41.0 · 51.4 · **45.6 ✗** | 99.4 · 77.0 · 78.9 · **77.9 ✗** | 97.9 · 28.9 · 40.2 · **33.6 ✗** |
| **평균 F1** | | | **86.9** | **90.6** | **51.0** | **84.3** | **52.6** |

TP·FP·FN·TN 은 `output/datagen/asm/model_compare_asm.json` 의 `codes[].<판정기>` 에 있고, 콘솔 F1 칸 툴팁에도 나온다.

**채택 조합**: 학습 8벌 가족 4겹 OOF 평균 F1 이 가장 높은 조합을 골랐다(`asm_ml.py pick` → `cv/chosen.json`).
결과는 G XGB **spw50**(89.9) · R XGB **base**(80.7) · G kNN **cos_cg**(54.2) · R kNN **cos_cg**(54.5)이다.

| OOF 평균 F1 (G / R) | rule | base | d4m5 | spw50 | r400e05 | d6m3 | kNN cos | kNN cos_cg |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| | 82.5 | 89.9 / 80.7 | 89.2 / 80.3 | **89.9** / 80.6 | 89.7 / 80.6 | 89.8 / 80.6 | 52.3 / 52.3 | **54.2 / 54.5** |

최종 모델은 전 학습 가족으로 다시 학습했다. XGB 의 트리 수는 1차 모델과 같게 두었다(`train_ml --refit-all` 규칙).
kNN 의 Unknown 비율은 G 1.0 % · R 1.1 % 이다.

## 2. 룰 — QUIET_TIME_BAD 부하 정의 수정 (사용자 결정 2026-11-18, 이 함수만 승인)

**결함**: 학습 벌 ds_025 에서 룰 오탐은 74,265행이었다. 그중 99.8 % 는 침묵 배수 ×1 이면 정상인 체인이다. 룰은 체인
자기 (프레임, 채널)에서 ASM 이 쓴 슬롯 비율을 부하로 쟀다. 이 값에 예산 위반 국의 100~200 슬롯 체인이 들어가면서
관측 부하가 10 % 를 넘었고(오탐의 90 %), 룰이 ×2·×3 침묵을 요구했다. 생성기 정답은 ×1 과 일치한다. 정답 체인 가운데
×1 여유가 0 이상인 것은 0.8 % 뿐이다.

**근거·정의**: A3-5.3.1 / Table 21 에 따르면 체인 송신 뒤 침묵 = 체인 슬롯 수 × 채널 부하 배수(<10 % ×1 · <30 % ×2 ·
그 이상 ×3)이다. 생성기는 이 배수를 `MemorySlotSpace.load()` 로 정한다. 그 값은 국이 체인을 계획하는 **프레임 시작
시점의 대장 점유 슬롯 / (2250 × 2채널)** 이다. 그 시점에 대장에 올라 있는 것은 기지국 ASM 예약(Msg 7, FATDMA)뿐이다.
선박 체인은 그 프레임 안에서 점유되고 다음 프레임에 풀린다. 그래서 관측자는 **그 프레임에 들린 Msg 7 행의 슬롯 수를
두 채널 합쳐 4,500 으로** 나눈다(`src/aisint/engines/asm/rules.py` `quiet_time_bad` 머리 주석). 생성 데이터에서 이 값은
최대 0.07 % 라 배수는 늘 ×1 이다.

**바뀐 것**: `quiet_time_bad` 의 부하 두 줄과 배수 매핑 한 줄, 그리고 주석이다(`git diff src/aisint/engines/asm/rules.py`
= +20/−4). 다른 함수·문턱·코드 목록은 손대지 않았다. 기존 `asm_df.parquet`·`score_asm_ds00*.json` 은 그대로다.

**학습 8벌 룰 F1 (site 1)** — 수정 전 산출은 `output/datagen/asm/pre_quietfix/score_asm_rule.json`, 수정 후는
`output/datagen/asm/score_asm_rule.json` 이다.

| 코드 | 학습 8벌 정답 | 수정 전 | 수정 후 | 정밀도(후) | 재현율(후) |
|---|---:|---:|---:|---:|---:|
| ASM_INCREMENT_BAD | 176,495 | 100.0 | 100.0 | 100.0 | 100.0 |
| ASM_PREDICT_MISMATCH | 240,967 | 63.8 | 63.8 | 96.8 | 47.5 |
| ASM_CHAIN_OVERSIZE | 1,340,479 | 99.7 | 99.7 | 100.0 | 99.4 |
| ASM_BUDGET_EXCEEDED | 816,898 | 99.9 | 99.9 | 100.0 | 99.7 |
| **ASM_QUIET_TIME_BAD** | 429,245 | **54.7** | **96.7** | 99.9 | 93.7 |
| ASM_SLOT_INTRUSION_AIS | 171,922 | 33.4 | 33.4 | 42.6 | 27.4 |
| SPOOF_ASM_RSSI | 33,840 | 87.8 | 87.8 | 89.6 | 86.1 |

**다른 6코드 불변 증명**: `scripts/datagen/asm_rule_diff.py` 의 로그는 `_rule_diff_A8.log`, 결과는
`rule_diff_quietfix.json` 이다. 9벌 모두 메타 열(키·필드)이 같고, QUIET 외 6코드에서 바뀐 행은 **0** 이다(종료코드 0).
QUIET 에서 바뀐 행은 벌마다 89,560~115,683 이다. ds_028 은 행 위치가 2행 바뀌었는데, DB `ORDER BY mmsi, vsi_time` 의
동점 순서 차이일 뿐이다. 메타 열로 정렬해 맞추면 내용은 같다.

수정 전 산출은 엔진 조회 그대로(창 없이 전 테이블) 만들었고, 수정 후 산출은 `run_asm.py --runs` 의 `recv_time` 창 조회로
만들었다(§6-3). 6코드 diff 0 은 **창 조회가 판정을 안 바꾼다**는 증명이기도 하다.

## 3. 무엇을 만들었나 (엔진 본체는 `asm/rules.py` quiet_time_bad 외 무변경)

| 무엇 | 파일 |
|---|---|
| 벌별 룰 실행 `--runs`·`--out-dir`(인자 없으면 예전 그대로). AIS 는 recv_time 창 조회, 전 테이블은 `--full-scan` | `scripts/datagen/run_asm.py` |
| 벌 단위 표 `--dataset`·`--judged`·`--out`·`--evidence`(인자 없으면 예전 그대로 `asm_ml_table.parquet`) | `scripts/datagen/build_asm_ml.py` |
| 증거용 AIS 캐시(창만, 읽기만): AIS 점유 칸 6,541,298 · site 1 AIS 세기 5,648,567행 | `scripts/datagen/asm_ais_evidence.py` → `output/datagen/asm/_ais_slots|_ais_rssi.parquet` |
| 룰 채점 · 병합 · OOF · 채택 · 최종 · 1회 채점(VDE `vde_ml.py` 와 같은 모양·같은 함수) | `scripts/datagen/asm_ml.py` |
| QUIET 수정 전/후 대조 | `scripts/datagen/asm_rule_diff.py` |
| 콘솔 API `/api/layer_compare`(통합 표 ASM·VDE 줄) · `/api/asm_compare` · `/api/asm_rows` | `src/aisint/apps/console/app.py`(덧붙임만) |
| 「코드별 지표」 메시지 열·메시지별 평균 줄·✗+원인 · 📶 ASM 판정 목록 · `#asm`·`#compareR` 해시 | `src/aisint/apps/console/static/index.html` |
| 85 미만 원인 한 줄(콘솔이 읽음) | `output/datagen/asm/f1_causes.json` |
| 시험 | `tests/datagen_view/asm_render_check.js` |

**feature 43개** = 기존 26 + 증거 17 이다. 증거는 모두 관측자가 잴 수 있는 측정값이고, 룰 판정값이 아니라 룰의
입력이다(VDE 와 같은 원칙). `merge` 가 금지 열(mmsi·vsi_slot·y_·truth_·hold_)을 검사해 0을 확인했다.
- 침묵: `chain_start_s`(프레임 안 체인 시작 초) · `prev_chain_gap_s`(앞 체인 프레임 끝 → 이번 시작) ·
  `prev_chain_slot_sum` · `prev_chain_load` · `prev_quiet_slack_x1` · `prev_quiet_slack_rule`
- AIS 점유: `row_ais_busy`·`row_ais_n` · `row_ais_nbr3`(앞뒤 ±3 프레임의 같은 슬롯 점유) · `chain_first_ais_busy`·
  `chain_first_ais_nbr3` · `chain_b0_seen` · `chain_ais_busy_frac`
- 세기: `ais_rssi_diff`(이 ASM 세기 − 같은 MMSI site 1 AIS 세기 최근 15개 중앙값, ±10 분) · `chain_ais_rssi_diff` ·
  `st_ais_rssi_diff_30m`(같은 MMSI 앞뒤 30 분 평균) · `ais_rssi_n`

OOF 로 본 효과(G XGB base): 26 feature 일 때 68.8 이 증거 17 을 넣은 뒤 89.9 가 됐다. QUIET 48→99, MISMATCH 90→92,
SPOOF 29→83, INTRUSION 14→55 이다. 수정 전 기준선은 `pre_quietfix/cv/xgb_base_noev.json`.

**분할**: `ship_groups.json` 은 읽기만 했다. ASM 송신 MMSI → 그 벌 `family_of` → 가족 → 무리로 매핑한다.
ship_groups 에 없는 송신 MMSI(벌마다 97~120개)는 VDE 와 같은 규칙대로 md5 로 A/B(평가 60 %)에 배정하고 경고를 남겼다
(`_merge_A8.log`). 학습·평가 양쪽에 같은 가족은 없다(merge 검사). 정식 국 무리 S 는 양쪽에 있으며(AIS·VDE 와 같음),
OOF 에서는 (벌, UTC 시) md5 로 겹을 나눴다.

## 4. 85 미만 원인 (✗ — 표·콘솔에 그대로)

1. **SLOT_INTRUSION_AIS — 룰·R 40.5, G XGB 63.2**: 관측 한계와 정의 차이 두 가지다(사용자 결정: 룰 그대로).
   ds_025 학습 벌 분석 결과는 다음과 같다.
   - 룰 FN 의 58 %는 블록 0 을 받았는데도 그 (프레임, 슬롯)에서 AIS 가 관측되지 않았다. site 1 이 AIS 를 못 들은 경우다.
   - 룰 FN 의 35 %는 Block ID 가 감긴 체인이다. 룰이 설계상 "첫 블록"을 정의하지 않는다.
   - 룰 FP 의 45 %는 무라벨 정상 체인의 첫 슬롯이 관측 AIS 와 겹친 경우다. 생성기는 자기 AIS 대장(예약 포함)으로 빈 칸을
     고르는데, 이것이 실제로 들린 AIS 와 다르다.
   - ±3 프레임 이웃 점유 feature 를 넣어도 정답 77.6 % · 정상 54.8 % 로 겹친다.
2. **PREDICT_MISMATCH — 룰 82.7 · R XGB 76.8**: 학습 벌 룰 FN 의 95 %가 Block ID 가 감긴(과다) 체인이다. 룰은 이 체인의
   예고↔실제 대조를 설계상 건너뛴다(`_broken_chains`, 사용자 결정으로 유지). R 은 그 룰을 배우므로 같다. G XGB 는 예고
   편차 feature(`announce_dev`)로 92.0 이다.
3. **SPOOF_ASM_RSSI — ML ✗(G XGB 80.8 · R XGB 77.9), 룰 90.6**: 세기 차는 여러 행을 모아야 잡음 위로 올라온다. 룰은
   24 h 창 평균과 거리 모델을 쓰지만, ML 의 행 단위 feature(±30 분 평균)로는 정밀도가 74~77 % 에 그친다. 이 코드는 룰이
   더 좋다. 룰 전담 전환은 권고만 하고 하지 않았다(사용자 결정 사항).
4. **kNN — INCREMENT 49.9 · MISMATCH 22.7 · QUIET 23.5 · INTRUSION 17.1 · SPOOF 45.6**: 공유 공간 문제다. 학습 행의 59 %가
   CHAIN_OVERSIZE·BUDGET 라벨이라 이웃이 그쪽으로 채워진다. 한 코드를 가르는 축(SI 대역 · 침묵 여유)은 43축 중 1~2개뿐이라
   거리에서 묻힌다. 같은 데이터에서 XGB 는 100·92·98 이다. AIS 쪽에도 같은 원인("kNN 공유 공간")이 기록돼 있다. 코드별
   kNN 공간은 다음 회차 후보다.

## 5. AIS·VDE 불변 · 원장

- **원장**: 작업 전 6행(sha256 `ce8049c8…`)이 작업 후 첫 6행과 바이트 단위로 같다. 7행째로 `{"eval_truth": "ds_033",
  "scope": "ASM", "out": "asm/model_compare_asm.json", "commit": "6ed268a", …}` 하나만 덧붙었다. `score` 는 1회만 돌렸다.
- **산출물 sha256**: `output/datagen` · `output/knn` 파일 1,288개를 작업 전후로 비교했다(`asm/` 폴더 제외).
  **바뀐 것은 원장 1개뿐**이다(`output/datagen/asm/_sha256_diff.txt`). `model_compare.json`(AIS) · `vde/*` · 기존
  `asm_df.parquet` · `score_asm_ds00*.json` · `asm_ml_table*` · `output/knn/test_eval_log.jsonl` 은 모두 그대로다.
  `run_test_eval.py` 는 실행하지 않았다.
- **API 응답**: 작업 전후 `/api/compare?version=G`·`R`, `/api/vde_compare` 응답이 **바이트 단위로 같다**
  (`output/datagen/asm/_api_before|_api_after/`). 통합 표의 VDE 칸 180개(정밀도·재현율·F1·TP·FP·FN)도 작업 전
  `/api/vde_compare` 와 모두 같다(`_vde_layer_vs_before.txt`).
- **VDE 정확도**: `model_compare_vde.json` 에는 정확도가 없어 TN = (평가 행 76,508 − 그 코드 정답 hold) − TP − FP − FN 으로
  계산했다. 평가 표에서 직접 센 TN 과 25칸 모두 같다(`_vde_accuracy_check.txt`).
- **DB**: 읽기(SELECT)만 했고, 쓰기·적재·삭제는 없다.
- **골든 테스트**: `tests/golden/probe.py` 는 `aisint.core.config` 와 `aisint.engines.knn` 만 import 하고, ASM 엔진은
  `engines.__init__` 의 지연 로더라 import 경로에 없다. 따라서 이번 수정(asm/rules.py)과 무관하다. 동결본 venv 가 mac 에만
  있어 이 PC 에서는 실행할 수 없다(기존 메모와 같음).

## 6. 시험 · 콘솔

1. **렌더 검사**(임시 :8799 로 띄웠다가 내림, 8765·8800 은 건드리지 않음):
   - `asm_render_check.js` **✔75 ✘0**: 통합 표 G·R 메시지 열·AIS 15 → ASM 7 → VDE 5 순서·메시지별 평균 줄 3개, AIS 칸
     43개 = /api/compare, ASM·VDE 칸 = /api/layer_compare, ✗·"전체배 –" 표시, ASM 목록 7코드 × 판정기 5 의 TP·FP·FN 이
     채점표와 같음, 보기 필터 조건을 만족
   - 기존 `compare_render_check.js` ✔29 · `vde_render_check.js` ✔39 · `risk_render_check.js` ✔162 모두 통과
   - 로그: `output/datagen/asm/_*_render_check_A8.txt`
2. **스크린샷**(headless Chrome — 브라우저 확장은 localhost 를 못 염): `output/datagen/asm/screens/`
   `console_unified_table_G.png`·`console_unified_table_R.png`(통합 표) · `console_asm_list.png`(📶 ASM 판정 목록) ·
   `full_G|R.png`(전체 화면).
3. **run_asm 재실행이 멈췄던 건(코디네이터 확인)**: 엔진의 AIS 조회(`load_ais_slots` DISTINCT·`threat.load`)는 창 없이
   ds_003~033 전 테이블을 읽는다. 첫 실행은 약 70분에 끝났지만, 재실행에서는 디스크 임시파일 정렬로 1시간 35분 넘게
   멈췄다. 그래서 `run_asm.py --runs` 에 recv_time 창 조회를 넣었다(엔진 SQL 분기 모양 그대로 + 분기마다 창 조건, 창 =
   선택 벌 ±1 h, 슬롯은 DISTINCT 대신 같은 결과의 GROUP BY). 판정 불변은 §2 에서 증명했다. 엔진 그대로 읽으려면
   `--full-scan`.
4. 사용자가 띄워 둔 8765 콘솔은 `--reload` 없이 돈다. `index.html` 은 디스크에서 읽으므로 새 표·버튼은 바로 보인다.
   하지만 새 API 는 **8765 를 한 번 내렸다 다시 띄워야** 붙는다. 그 전에는 AIS 줄만 나오고 ASM·VDE 줄은 비며, 📶 목록은
   "서버에 ASM 목록 API 가 없습니다" 안내를 띄운다.

## 7. 남은 문제 · 결정 거리

1. INTRUSION 의 정의 차이(생성기 AIS 대장 ↔ 관측 AIS) — 생성기가 "들린 AIS" 기준으로 고르게 할지, 라벨을 대장 기준으로
   둘지(생성기 과제 후보).
2. MISMATCH 의 감긴 체인 — 룰이 블록 반복 주기로 나눠 대조할지(사용자 결정으로 이번엔 유지).
3. SPOOF_ASM_RSSI 의 룰 전담 여부(룰 90.6 > ML) — 권고만.
4. kNN 코드별 공간(코드군별 feature 부분집합) — 다음 회차 OOF 후보.
5. 기본 `run_asm.py`(인자 없음)도 이제 수정된 QUIET 를 쓴다. 옛 산출(`asm_df.parquet`, ds_007 채점)은 수정 전 엔진의
   결과로 남아 있다.

## 8. 환경

- 백그라운드에 남긴 것 없음. 임시 콘솔 :8799 는 내렸고, 감시 작업도 모두 끝났다. 사용자 8765 는 그대로 떠 있다(PID 41020).
- 산출물: `output/datagen/asm/` — `asm_df|asm_events_<벌>` · `score_asm_rule.json` · `asm_ml_<벌>` · `ml_table_train|eval` ·
  `cv/` · `models/` · `pred_eval.parquet` · `final_report.json` · `model_compare_asm.json` · `rule_diff_quietfix.json` ·
  `pre_quietfix/` · 로그.
- 커밋 안 함.
