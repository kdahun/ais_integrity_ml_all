# VDE-TER 파이프라인 — 적재 → 룰 → ML → 콘솔 (A7, 2026-11-06~07)

지시서 `2026-11-06-vde-pipeline-spec-A7.md` · 생성기 계약 `integrity_msg_generator/docs/refactor/2026-11-06-vde-violation-layer-spec-B.md` §3·§4.
다시 돌리는 명령은 `2026-11-06-vde-pipeline-RUN.md`. **커밋 안 함**(코디네이터가 사용자 확인 뒤).

## 0. 한 줄 결과

ds_025~032 VDE 층으로 학습해 **ds_033 VDE 층을 한 번 채점**(원장 `eval_scoring_log.jsonl` 6행째, `scope=VDE`) — 다섯 코드
전부 다섯 열 모두 **F1 ≥ 85**(사용자 합격선). 평균 F1 룰 98.4 · G XGB 98.6 · G kNN 97.5 · R XGB 98.4 · R kNN 97.6.
AIS·ASM 쪽은 한 행·한 바이트도 안 바뀌었다(§6).

| 코드 (ds_033, 정답 hold 제외) | 정답 행 | 송신원 | 룰 | G XGB | G kNN | R XGB | R kNN |
|---|---:|---:|---:|---:|---:|---:|---:|
| VDE_NO_ALLOC | 743 | 30 | 100.0 | 100.0 | 99.4 | 100.0 | 99.8 |
| VDE_RR_FLOOD | 575 | 27 | 97.3 | 98.2 | 97.4 | 97.3 | 97.3 |
| VDE_SLOT_MISUSE | 1,765 | 73 | 100.0 | 100.0 | 99.6 | 100.0 | 99.8 |
| VDE_BB_INVALID | 1,611 | 3 | 94.9 | 94.9 | 94.6 | 94.9 | 94.9 |
| VDE_SHORE_SPOOF | 4,197 | 23 | 99.8 | 100.0 | 96.6 | 99.8 | 96.4 |
| **평균** | | | **98.4** | **98.6** | **97.5** | **98.4** | **97.6** |

종류별 검출률·ID 본/처음 표는 `output/datagen/vde/model_compare_vde.json`, 콘솔 📊 아래 VDE 블록, 엑셀 [VDE 5코드].

## 1. 만든 것 (전부 새 파일 — 엔진 본체·core·contract 무변경)

| 무엇 | 파일 |
|---|---|
| 패킷 디코더 (M.2092-2 A4 표 35~51, CRC-32, 게시판 본문 표 43~48, 크기 계산 IEC 9.3.1 ⑧) | `src/aisint/vde/decode.py` |
| TEMP 문장 파서 — **여기 한 곳에 격리**(형식 확정 시 이 파일만) | `src/aisint/vde/sentence.py` |
| 슬롯맵 (기본 배치 그림 27·28 · 게시판 물리 채널 정의로 재구성) | `src/aisint/vde/slotmap.py` |
| 문장 → 판정 행 (적재기·시험 공용) | `src/aisint/vde/table.py` |
| VDE 엔진 5코드(룰·적재 조회·계약 어댑터) — `engines.register("vde")` | `src/aisint/engines/vde/{rules,data,adapter}.py` |
| 스키마 (기존 DDL 뒤에 덧붙임) `vde_messages`·`vde_shore_txlog`·`vde_shore_txlog_gaps` | `scripts/datagen/schema.py` |
| 적재 · 관문 B · Windows 묶음 | `load_vde_raw.py` · `verify_vde_load.py` · `load_vde.ps1` |
| 룰 실행·채점 · RSSI 문턱 | `run_vde.py` · `score_vde.py` · `vde_rssi_thr.py` |
| ML 표 · OOF·최종·1회 채점 | `build_vde_ml.py` · `vde_ml.py` |
| 콘솔 API `/api/vde_compare`·`/api/vde_rows` · 📊 VDE 블록 · 📡 VDE 판정 목록 | `apps/console/app.py` · `static/index.html` (덧붙임만) |
| 엑셀 `--vde --out` (인자 없으면 예전 그대로) | `scripts/datagen/export_ml_inputs_xlsx.py` → `output/datagen/ml_inputs_review_20261107_vde.xlsx` |
| 시험 | `tests/vde/decode_check.py` · `tests/vde/rules_gui_check.py` · `tests/datagen_view/vde_render_check.js` |

## 2. 결정 (근거와 함께 — 사용자·코디네이터 확인 대상은 ★)

1. **디코더는 생성기 코드를 옮기지 않고 표만 보고 독립으로** 짰다 — GUI 기록 2,860패킷·게시판 50건과 필드·CRC·문장·LC·기능 100 % 일치.
2. **칸 기능은 문장의 LC 가 아니라 슬롯맵으로 다시 계산**(관측자 관점).
3. **할당 창** — IEC 63514 9.3.5.3: #4 한 건이 조각을 덮는 TDMA 프레임 = [F+d, F+d+n−1] (주소 n=4 · 방송 1). 9.3.4: 그 DC 를 RAC 로 못 쓰는 프레임 = [F+1, F+n].
   처음엔 "F+d 한 프레임"만 봤다가 생성기(B7) 구현을 읽고 표준대로 고쳤다.
4. ★ **표준에 숫자가 없는 두 창은 가정 30 s**: 재시도 사슬 공백(`rr_chain_gap_s`)·"요청은 했다" 되돌아보기(`request_lookback_s`) — 생성기
   `VdeRules.ASSUMED_*` 와 같은 값. 7 s·최대 4번·60 분·4 TDMA 프레임은 표준 숫자.
5. ★ **전파 수평선 안테나 높이** = 해안국 120 m · 수신소 40 m (생성기 `vde-layer.properties` 가정과 같게). 수평선 71 km — 울산 53·통영 63 km 안, 관할 밖 국 107 km~ 밖. 높이를 몇 배 바꿔도 결론 같음.
6. ★ **SHORE_SPOOF:RSSI 문턱 = 국별, 학습 8벌 진짜 국 송신(txlog 로 확인된 패킷) 잔차의 p99.9** (정답지 안 씀, 평가 벌 안 봄):
   통영 4400103 +25.0 dB · 울산 4403103 +27.0 · 부산 4403102 +33.0 · 목록 밖 국 합친 p99.9 +31.0 (`output/datagen/vde/rssi_thr.json`).
   잔차 = 관측 RSSI − 그 국 기준 세기(그 벌 txlog 확인분 중앙값). 선박 거리 모델을 안 쓴 이유: 해안국 안테나가 높아 같은 거리에서도 세다.
   국별로 둔 이유: 먼 국은 감도(−111 dBm) 근처라 흩어짐 σ≈6, 부산 σ≈10 — 한 값이면 한쪽이 무르거나 오경보(ds_025 건식: 15 dB 한 값 → 오경보 1,487행).
   행 하나로는 가짜와 진짜가 겹친다(가짜 잔차 중앙값 +38, 하위 10 % +24) — 문턱을 못 넘은 RSSI 사칭은 TXLOG 대조가 코드 단위로 잡아 **코드 F1 에는 영향 없음**(종류 표시만 TXLOG 로 바뀜: ds_033 RSSI 종류 일치 81 %).
7. **게시판은 두 레그 사본을 합쳐 재조립** — 같은 본문이 하향·상향 BBSC 에 한 벌씩 온다. 한 판 = 같은 국·버전, 5 s 넘게 끊기거나 본문 다른 #20 이 오면 새 판
   (20 s 로 묶었더니 10 s 뒤 같은 ID 의 가짜 게시판이 섞여 오경보 40행 → 5 s 로 0). ds_025 BB F1 90.0 → 93.3.
8. ★ **hold 대응**: 생성기 `ALLOC_UNHEARD` 는 조각 행(NO_ALLOC)과 DSCH·DC_AS_RAC 행(SLOT_MISUSE)에 같이 붙는다 → 두 코드에서 뺀다. `TXLOG_GAP` → SHORE_SPOOF.
   룰 자체 보류(`BB_START_UNHEARD`·`BB_FRAGMENT_UNHEARD`·DSCH 의 `ALLOC_UNHEARD` 추정)는 정답 hold 가 아니라 채점에 남고 **룰 음성**으로 센다(룰이 어려운 행을 스스로 빼서 점수를 올리지 못하게).
9. ★ **R(룰 학습)의 룰 보류 행 = 라벨 0** — 처음엔 R 학습에서 뺐는데, 채점에 남는 그 행(#20 못 들은 게시판 조각 5.4만)을 모델이 본 적 없어 R BB_INVALID OOF 정밀도 47.5 %·F1 62.3.
   "룰이 판정하지 않은 행의 룰 판정은 위반 아님"으로 두니 94.4. 정답 hold 는 G·R 둘 다 뺀다(CLAUDE.md).
10. ★ **가족 4겹 OOF 에서 무리 S(정식 해안국 3곳)는 가족으로 나누지 않고 (벌, UTC 시) md5 로** 겹·train/valid 를 나눴다. 최종 규약에서 S 는 학습·평가 양쪽에 있다
    (ship_groups `--stations both`). 가족으로 나누면 한 겹에서 국 하나가 학습에서 통째로 빠져(그 국 ID 를 쓴 가짜 송신까지) 최종보다 훨씬 어려운 시험이 됐다
    (첫 시도 G XGB SHORE_SPOOF OOF 49.4 · BB 겹 표준편차 31). 배·가짜 ID 는 그대로 가족 단위.
11. **배 무리**: `ship_groups.json` 읽기만. 없는 송신 단위(벌마다 가짜 해안국 ID 25개 — 벌마다 새 ID)는 MMSI md5 로 A/B(평가 60 %) 배정·경고. 학습 표 A·S, 평가 표 B·F·S,
    학습·평가 양쪽에 같은 가족 없음(병합 때 검사). 평가 표 76,508행 = S 47,937 · B 28,571 (F 0 — VDE 에만 나오는 ID 는 F 가 아니라 해시 A/B).
12. **ML 스크립트를 따로 둠**(`vde_ml.py`) — AIS `cv_eval`·`train_ml`·`train_knn` 은 15코드 설정(`ml_features`)에 묶여 VDE 를 넣으려면 AIS 기본 동작을 건드려야 한다.
    대신 그 함수(`assign_folds`·`best_threshold`·`select_reference`·`_probs`·`pick_thresholds`·`code_gates`·`make_nn`)를 그대로 가져다 써서 식이 같다.

## 3. 적재·관문 B

| 벌 | manifest | site 1 수신 = DB | 송신 기록 | 빠진 구간 | 키 일치 | 불일치·CRC·디코드 실패 |
|---|---:|---:|---:|---:|---:|---:|
| ds_025 | 122,862 | 99,287 | 61,324 | 13 | 100.000 % | 0 |
| ds_026 | 129,181 | 104,895 | 62,984 | 11 | 100.000 % | 0 |
| ds_027 | 116,575 | 93,081 | 59,194 | 11 | 100.000 % | 0 |
| ds_028 | 123,646 | 99,836 | 61,369 | 13 | 100.000 % | 0 |
| ds_029 | 122,187 | 98,399 | 60,846 | 12 | 100.000 % | 0 |
| ds_030 | 121,547 | 97,975 | 60,847 | 13 | 100.000 % | 0 |
| ds_031 | 120,412 | 97,000 | 60,254 | 11 | 100.000 % | 0 |
| ds_032 | 125,256 | 101,356 | 61,975 | 13 | 100.000 % | 0 |
| ds_033 | 121,492 | 97,831 | 60,703 | 13 | 100.000 % | 0 |

수신 행수는 코디네이터 READY 표와 같다. 키 = (mmsi, frame, vsi_slot, leg). 내용 대조 = 메시지 종류·수신 국·Link ID·RSSI·SNR
(ESI 문장은 RSSI·SNR 을 정수로 싣는다 — `round(manifest)` 와 비교).

## 4. 룰 (학습 8벌 합계, 정답 hold 제외)

| 코드 | 정답 | 검출률 | 정밀도 | F1 | 정답 hold | 룰 hold |
|---|---:|---:|---:|---:|---:|---:|
| VDE_NO_ALLOC | 8,358 | 100.0 | 100.0 | 100.0 | 10,953 | 4,332 |
| VDE_RR_FLOOD | 9,092 | 94.7 | 100.0 | 97.3 | 0 | 0 |
| VDE_SLOT_MISUSE | 22,766 | 100.0 | 100.0 | 100.0 | 10,953 | 1 |
| VDE_BB_INVALID | 12,405 | 89.6 | 99.8 | 94.4 | 0 | 53,966 |
| VDE_SHORE_SPOOF | 42,469 | 99.8 | 99.6 | 99.7 | 6,809 | 6,905 |

종류별(학습 8벌): NO_ALLOC START/REJECTED 100/100 · RR_FLOOD INTERVAL 96.1 · COUNT 93.3 · SLOT_MISUSE 6종 전부 100 · BB EXPIRED 92.4 · STALE 93.5 · SIZE 83.1 ·
SPOOF UNKNOWN_ID·OUT_OF_RANGE·TXLOG 100 · RSSI 99.2. 놓친 것의 원인 — RR_FLOOD: site 1 이 못 들은 #90(사슬 안 순번·간격을 못 셈) · BB: 두 레그 모두 #20 을 못 들은 판(시작 시각 모름)과 조각이 빠져 크기를 못 잰 판.
**룰 결함·생성기 결함 의심 없음**(건식 단계에서 고친 것은 §2-3·6·7 — 모두 내 쪽 해석).

## 5. ML — 가족 4겹 OOF (학습 8벌, 542,102행 · 가족 259 + S)

평균 OOF F1 (G / R):

| 조합 | G | R |
|---|---:|---:|
| 룰 | 98.1 (같은 값) | 98.1 |
| XGB base | 98.2 | 98.1 |
| XGB d4m5 | 98.1 | 98.1 |
| **XGB spw50 (채택)** | **98.3** | **98.1** |
| XGB r400e05 | 98.0 | 98.1 |
| XGB d6m3 | 98.2 | 98.1 |
| kNN cos | 96.0 | 95.7 |
| **kNN cos_cg (채택)** | **97.3** | **97.6** |
| (점검) XGB base 신원 축 뺌 | 98.2 | 98.1 |

feature 56개(전부 관측 증거 — `build_vde_ml.py` 머리말). 금지 열 0(mmsi·룰 판정·정답 전용 열 검사). 채택 = 버전×모델별 평균 OOF F1 최대(`vde_ml.py pick` → `cv/chosen.json`).
최종 = 전 학습 가족으로 재학습(XGB 는 1차 모델 트리 수 그대로 — train_ml `--refit-all` 규칙).

## 6. AIS·ASM 불변 확인

- 산출물 294개 sha256 (작업 전 `output/datagen/vde/_ais_baseline_sha256.txt`): **바뀐 것은 채점 원장 1개뿐** — 앞 5행 바이트 그대로(앞 5행 sha256 = 작업 전 파일 sha256),
  6행째 `scope=VDE` 만 덧붙음. `model_compare.json`(AIS 15코드, ds_033 G XGB 96.2 등)·models_G/R·ml_table_*·truth/·cv/ 전부 같음.
- `output/knn/test_eval_log.jsonl` 무변경 · `run_test_eval.py` 실행 안 함.
- DB: 기존 테이블 33개 행수 작업 전후 **전부 같음**(`ais_messages` 29,869,385 · `asm_messages` 9,734,579 …, `output/datagen/vde/_ais_baseline_dbcounts.txt` ↔ `_ais_after_dbcounts.txt`). 새 테이블만 생김: `vde_messages` 889,660(= 9벌 합) · `vde_shore_txlog` 549,496 · `vde_shore_txlog_gaps` 110.
- 금지 경로(`engines/knn|rulebase|xgb|threat|asm`·`core`·`contract.py`) git 변경 0. 골든 테스트 대상(core) 안 건드림.
- 콘솔 기존 검사 `compare_render_check.js`·`risk_render_check.js` 전부 통과 + `vde_render_check.js` 전부 통과(임시 :8799 로 띄웠다가 내림).

## 7. 85 미만·룰 전담 권고

**85 미만 없음** → 룰 전담 전환 권고 없음(전환은 사용자 결정 사항이라 하지도 않음).

SPOOF 의 "ID 외우기" 평가: 평가 벌의 사칭 송신 ID 중 학습에 한 번도 안 나온 ID(가짜 해안국 ID 는 벌마다 새로 뽑힘) 1,392행·20 ID —
**XGB(G·R) 100.0 · 룰 100.0 · kNN 90.3**. 학습에서 본 ID(정식 3국 ID 를 쓴 RSSI·TXLOG 사칭) 2,805행 — XGB 100 · kNN 99.5/99.2.
XGB 는 ID 를 외운 것이 아니라 증거(화이트리스트 유무·거리·txlog 대조·세기 잔차)를 쓴다 — 신원 축(화이트리스트 유무·인접·거리·수평선 여유)을 빼도 OOF 100 그대로(§5 점검 줄).
kNN 은 처음 보는 관할 밖 국 ID(OUT_OF_RANGE, 송신원 5)에서 67 % — 이웃이 "그 ID 의 거리값"을 못 봐서. kNN 코드 F1 은 96.4~96.6 으로 합격.

## 8. 남은 문제

1. **BB_INVALID 재현율 90 %(SIZE 81 %)** — 두 레그 모두 #20 을 못 들었거나 조각이 빠진 판은 관측자가 판정 근거를 못 가진다. ML 도 같은 값(94.9). 개선하려면 게시판 반복 송신(같은 판 다음 주기)과 묶는 규칙이 필요한데, 위반 판은 반복되지 않아 근거가 없다 — 사용자 확인 사항(보류로 둘지 위반으로 셀지).
2. **RR_FLOOD 재현율 95 %** — 못 들은 #90 때문. 관측 한계.
3. SLOT_MISUSE:RAC·BB·RSSI/TXLOG 사칭의 송신원이 3국(정식 국 ID)뿐 — 양은 300 행 이상이지만 "송신원 ≥ 20"은 구조적으로 못 채움(생성기 CHANGES 에 이유).
4. RSSI 종류 표시는 81 % 만 RSSI(나머지 TXLOG) — 코드는 맞음. 종류 단위 성능을 올리려면 같은 ID 의 짧은 창 평균 세기(여러 패킷)로 판정하는 규칙이 필요 — 다음 회차 후보.
5. TEMP 문장 형식 확정 시 `src/aisint/vde/sentence.py` 만 바꾸고 `tests/vde/decode_check.py` 재실행.
6. coast_ui 는 범위 밖(안 건드림). 실해역 VDE 데이터 없음 — 실해역 재예측 없음.

## 9. 환경

- 백그라운드에 남긴 것 없음(임시 콘솔 :8799 내림, 감시 작업 끝남).
- 산출물: `output/datagen/vde/`(룰 `<벌>/vde_df.parquet`·`vde_events.parquet` · ML 표 · `cv/` · `models/` · `pred_eval.parquet` · `model_compare_vde.json` · `rssi_thr.json` · 로그) · 정답지 `output/datagen/truth_vde/`.
- 커밋 안 함.
