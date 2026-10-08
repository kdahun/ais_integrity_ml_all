# ML 통합 2 — ds_007~010 학습 · ds_011 평가 · 29코드 F1 ≥ 90 — 변경 정리 (개발자 A)

- 날짜: 2026-10-08~09 · 브랜치 `feat/datagen-viewer`(HEAD bfe2e5c 에 이어서) · 지시서 `docs/datagen/2026-10-08-retrain-spec-A2.md`
- 실행 안내 `docs/datagen/2026-10-08-retrain-RUN.md` · 앞 단계 `2026-10-08-ml-unify-CHANGES.md`
- 커밋: §9

한 줄 요약 — 생성 벌 넷(ds_007~010)으로 29코드 XGBoost·kNN(G 정답·R 룰)을 다시 배우고 **안 본 벌 ds_011** 로 한 번 채점했다.
"같은 배"를 **항적 가족**(생성기 `track_mmsi`)으로 정의해 가족 60% 를 평가쪽에 두었고(코디네이터 결정), 조정은 학습표 안의
**가족 4겹 교차검증 OOF F1** 로만 했다. feature 는 손 목록 기본 + 배 단위 feature 를 뺀 후보에서 SHAP 으로 더한 것만 채택.
90 을 못 넘는 코드는 오답 배·행을 직접 보고 이유를 적었다(§5) — 가장 큰 원인은 **라벨이 사건 다음 송신 1건에만 붙는 생성기 라벨 배치**와
**단일 수신소가 피해 배를 못 보는 구조**, 둘 다 모델이 아니라 데이터 쪽 일이다.

---

## 0. 결정 사항 (코디네이터 `ask`·status 답)

| 때 | 물음 | 결정 |
|---|---|---|
| 10-08 23:05 | 배 무리 — ds_011 의 1,304척이 전부 학습 벌의 492 항적 가족에 속해 지시서 §1-2 글자대로면 ds_011 에 실제 항적 배 0척 | **(1) 항적 가족 단위 A/B 분할, 평가 가족 60%**. 조건 ① 희귀 라벨부터 해시 결정적·분할 표를 CHANGES 에, 평가 배 20척 미만 코드는 "거칠게 읽힘" ② 가짜 주체 코드는 가족 분할 무관 표기 ③ 같은 모델로 ds_011 을 "평가 가족만"(정식)과 "전체 배"로 두 번 집계해 나란히(외운 몫, 조정에 안 씀) |
| 10-09 00:15 | (status 지시) valid 양성 배 5~15척으로 설정을 고르는 것은 잡음 | **조정 판단은 학습표 안 가족 4겹 교차검증 OOF F1**(겹 간 표준편차 함께). 최종 모델은 824 가족 전부로 학습해 ds_011 1회. 단일 valid sweep 은 참고로만 |
| 10-08 (B 기록) | ds_009 생성기 verify 1건 실패(복귀 점프 뒤 Msg 5 의 묵은 SPOOF_TELEPORT 라벨 — ds_008 과 같은 기존 결함, `known_bad_labels.json` 18행) | ds_008 선례(코디네이터 "시드 유지·코드 불변·기록만")대로 `-Force` 적재. ds_010·011 은 verify 통과 |

## 1. 적재 · 배 무리 · 표 (지시서 §1 (a))

### 1-1. 적재 (관문 A·B)

| 벌 | 생성기 verify | 적재 행(AIS) | 관문 B (DB ↔ 정답지) | 구간(KST) |
|---|---|---|---|---|
| ds_009 | 1건 실패(위 §0) → `-Force` | 667,470 | ✓ 일치 (AIS 495,806 · ASM 209,828) | 03-14 09:00 ~ 03-15 09:00 |
| ds_010 | 통과 | 664,809 | ✓ 일치 (493,676 · 256,906) | 03-15 09:00 ~ 03-16 09:00 |
| ds_011 | 통과 | 691,473 | ✓ 일치 (531,487 · 255,201) | 03-16 09:00 ~ 03-17 09:00 |

적재 전 DB 5,849,808행·8벌(fix_v5~ds_008) → 적재 후 **7,873,560행 / 648파일 / 5,261 MB**, 기간 02-12 09:00 ~ 03-17 09:00. `--rebuild` 안 씀.
`to_txt.py` 가 정답지 parquet 에 **`track_mmsi`** 를 보존한다(Int64, 합성 배 행만 값 — ds_009 820,116 · ds_010 841,437 · ds_011 883,366행, 로스터와 100% 정합은 B 보고).
적재기(`load_ais_raw.py`)는 TXT 만 읽고 `verify_load.py` 는 manifest 를 `dict.get` 으로 읽어 새 열에 영향 없음(수정 0).

### 1-2. 배 무리 — 항적 가족 (`ship_groups.py`, `output/datagen/ship_groups.json`)

로스터로 센 사실: ds_009~011 은 각 1,304척 = 실측 485 + 합성 819 이고 합성 배는 전부 492 시드 항적의 회전·이동본이라 **ds_011 의 모든 배(가짜 주체 제외)가
학습 벌의 가족에 속한다**(ds_011 에만 있는 가족 0). 그래서 §0 결정대로 가족을 나눴다.

- 단위 = 가족(`track_mmsi` 있으면 그것, 없으면 자기 MMSI). 학습 벌에만 → A, 평가 벌에만 → F(가짜 주체·벌 고유), 양쪽 → 희귀 라벨(정답지 anomaly_types ∪ vessel_labels)부터
  md5 순서로 B 비율 0.6 이 되게 번갈아 → **공유 가족 483: A 195 / B 288**. 학습 벌에만 815(가짜 주체 포함) · 평가 벌에만 301(가짜 주체).
- 벌별 배 수(수신소 1·2 VDM 기준):

| 벌 | 배(MMSI) | 합성 | A | B | F | 표에 남김 |
|---|---|---|---|---|---|---|
| ds_007 | 610 | 0 | 323 | 287 | 0 | 323 (A+F) |
| ds_008 | 648 | 0 | 363 | 285 | 0 | 363 |
| ds_009 | 1,487 | 749 | 774 | 713 | 0 | 774 |
| ds_010 | 1,461 | 756 | 744 | 717 | 0 | 744 |
| ds_011 | 1,514 | 750 | 488 | 725 | 301 | **1,026 (B+F)** — 표에는 A 도 넣고 채점만 B+F(§4 조건 ③) |

- 라벨별 공유 가족 A/B(일부): RI_TOO_FAST 51/78 · RI_UNDER_REPORT 43/85 · SLOT_INTRUSION_VESSEL 75/96 · SLOT_INTRUSION_FATDMA 103/160 · SPOOF_TELEPORT 63/83 ·
  TIMEOUT_OUT_OF_RANGE 67/83 · TIMEOUT_NOT_DECREMENTED 46/93 · SPOOF_BASE_STATION 4/7 · :FOREIGN 3/5 (전체는 JSON `labels_by_group`).

### 1-3. 표 (`build_ml_table.py --groups` → `merge_ml_tables.py`)

| 표 | 행 | 배 | 가족 | 비고 |
|---|---|---|---|---|
| ml_table_ds007 | 185,315 | 213 | 213 | A+F · 정답지 조인 100% · 룰이 본 위치 보고 행 100% |
| ml_table_ds008 | 188,436 | 282 | 282 | 〃 |
| ml_table_ds009 | 178,650 | 619 | 394 | 〃 · hold R1-2 319,845(수신소 전체) |
| ml_table_ds010 | 190,680 | 643 | 412 | 〃 |
| **ml_table_train** (007~010 합침, `run` 보존) | **743,081** | train 974 / valid 346 | train 611 / valid 213 | 가족 단위 재분할(희귀 라벨부터·시드 42) · 벌별 train/valid 배 007 157/56 · 008 201/81 · 009 457/162 · 010 475/168 |
| ml_table_xval (벌 교차) | 349,332 | train 357 / valid 385 | 234 / 260 | train = X 가족 ∩ ds_007+009 · valid = Y 가족 ∩ ds_008+010 — feature 거르기 판단용(§2) |
| ml_table_ds011 (평가) | (§4) | | | A·B·F 전부, 정식 채점은 B+F |

(3회차 feature 추가 뒤 네 표를 다시 만들었다 — feature 105개. 행·배 수는 같다.)

### 1-4. 코드별 양성 배 수 — train / valid / eval (지시서 §1-3 "30척 미만 보고")

수신소 1 수신 주체(정답 양성 행이 있는 MMSI). eval 정식 = ds_011 의 B+F 무리, 전체 = A 포함(같은 예측의 참고 집계용).

| 코드 | train 배 | valid 배 | eval 정식(B+F) 배 | eval 전체 배 | 벌별 train 배 007/008/009/010 | 비고 |
|---|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 60 | 20 | 32 | 32 | 8/8/32/32 | 가짜 주체·가족 분할 무관 |
| `SPOOF_BASE_STATION` | 3 | 1 | 7 | 11 | 4/4/4/4 | 거칠게 읽힘(<20) · train <30 · 가짜 주체·가족 분할 무관 |
| `SLOT_FLOOD` | 24 | 10 | 19 | 33 | 1/8/11/15 | 거칠게 읽힘(<20) · train <30 |
| `GHOST_FLEET` | 118 | 39 | 109 | 109 | 0/60/43/54 | 가짜 주체·가족 분할 무관 |
| `INTERROGATION_FLOOD` | 27 | 5 | 16 | 25 | 4/5/9/15 | 거칠게 읽힘(<20) · train <30 |
| `SPOOF_POSITION_RSSI` | 66 | 22 | 32 | 32 | 12/12/32/32 | 가짜 주체·가족 분할 무관 |
| `SPOOF_STATIC_DATA` | 59 | 21 | 32 | 32 | 8/8/32/32 | 가짜 주체·가족 분할 무관 |
| `ON_LAND` | 21 | 8 | 23 | 39 | 4/6/10/10 | train <30 |
| `SLOT_RESELECT_OUT_OF_SI` | 20 | 11 | 16 | 29 | 2/4/11/14 | 거칠게 읽힘(<20) · train <30 |
| `SLOT_SYNC_OFFSET_DIST` | 22 | 5 | 23 | 34 | 3/5/13/7 | train <30 |
| `TIMEOUT_DIST_BAD` | 22 | 14 | 20 | 37 | 2/7/10/17 | train <30 |
| `RI_DIST_BAD` | 24 | 14 | 17 | 22 | 5/2/16/16 | 거칠게 읽힘(<20) · train <30 |
| `SPOOF_BASE_STATION:FOREIGN` | 2 | 1 | 5 | 8 | 3/3/3/3 | 거칠게 읽힘(<20) · train <30 · 가짜 주체·가족 분할 무관 |
| `UNAUTH_ASSIGNMENT` | 60 | 20 | 32 | 32 | 8/8/32/32 | 가짜 주체·가족 분할 무관 |
| `UNAUTH_CHANNEL_MGMT` | 60 | 20 | 32 | 32 | 8/8/32/32 | 가짜 주체·가족 분할 무관 |
| `UNAUTH_RESERVATION` | 60 | 20 | 32 | 32 | 8/8/32/32 | 가짜 주체·가족 분할 무관 |
| `SPOOF_CLONE` | 28 | 7 | 21 | 32 | 3/4/16/13 | train <30 |
| `SPOOF_TELEPORT` | 32 | 15 | 26 | 42 | 5/3/17/22 |  |
| `CH_ALTERNATION_FAIL` | 26 | 7 | 18 | 25 | 3/4/13/13 | 거칠게 읽힘(<20) · train <30 |
| `RI_DIST_SLOW` | 19 | 6 | 24 | 36 | 7/3/5/10 | train <30 |
| `RI_TOO_FAST` | 24 | 14 | 17 | 22 | 5/2/16/16 | 거칠게 읽힘(<20) · train <30 |
| `RI_INTERVAL_BAD` | 24 | 11 | 21 | 29 | 5/7/13/11 | train <30 |
| `RI_UNDER_REPORT` | 19 | 6 | 24 | 36 | 7/3/5/10 | train <30 |
| `SLOT_NUM_MISMATCH` | 31 | 13 | 15 | 30 | 7/6/16/16 | 거칠게 읽힘(<20) |
| `SLOT_NUM_OFFSET_SYNC` | 22 | 5 | 23 | 34 | 3/5/13/7 | train <30 |
| `TIMEOUT_NOT_DECREMENTED` | 19 | 8 | 17 | 27 | 4/3/10/10 | 거칠게 읽힘(<20) · train <30 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 22 | 14 | 20 | 37 | 2/7/10/17 | train <30 |
| `INTRUSION_OFFENSE` | 25 | 11 | 23 | 36 | 5/3/15/13 | train <30 |
| `FATDMA_INTRUSION` | 41 | 21 | 32 | 64 | 8/14/23/21 |  |

학습표 743081 행 · 배 {'train': 974, 'valid': 346} · 가족 {'train': 611, 'valid': 213} · ds_011 표 451342 행 · 정식 291008 행 · 배 911 / 1295

가짜 주체 코드(UNAUTH_*·SPOOF_BASE·STATIC·POSITION·GHOST)는 벌마다 새 MMSI 라 가족 분할의 영향이 없다(코디네이터 조건 ②). eval 정식 20척 미만은 F1 이 "거칠게 읽힘"(배 1척 ≈ 4~7%p).

train 양성 배(수신소 1 수신 주체)가 항적 기반 코드에서 **19~41척**으로, 30 미만인 코드: SLOT_FLOOD 24 · INTERROGATION_FLOOD 27 · ON_LAND 21 · SLOT_RESELECT 20 ·
SLOT_SYNC_OFFSET 22 · TIMEOUT_DIST_BAD/REINIT 22 · RI_DIST_BAD/RI_TOO_FAST 24 · SPOOF_CLONE 28 · CH_ALTERNATION_FAIL 26 · RI_DIST_SLOW/UNDER_REPORT 19 · RI_INTERVAL_BAD 24 ·
TIMEOUT_NOT_DECREMENTED 19 · INTRUSION_OFFENSE 25. 구조적 상한 SPOOF_BASE_STATION 3 · :FOREIGN 2. 가짜 주체 코드(UNAUTH_*·SPOOF_STATIC·POSITION) 60, GHOST 118.
(00:08 status 로 보고 — 코디네이터 답: 가족 60% 유지, 판단은 4겹 OOF 로.)

## 2. feature 고르기 (지시서 §1 (b)-4 · 메모 2) — `select_features.py --mode add`

방법(메모 2 그대로): 손 목록(XGB_PER_CODE)이 기본. 후보 100(→3회차 105)에서 **배 단위 feature** 를 뺀다 — 이름 목록 `ml_features.SHIP_LEVEL` 27개(재적 길이·행 수·24h 창·MMSI 자체 속성·배
전체 비율) + 학습표에서 잰 상수(배별 표준편차 0 인 배 비율 ≥ 95%: `callsign_foreign_kr`·`has_msg5`·`mid_korea`·`mmsi_*_fmt`·`mmsi_n_msg4`·`mmsi_m20_frames`·`mmsi_split_run` 0.98·
`on_land_rate` 0.96·`slot_num_mismatch_rate` 0.95·`static_*_n`·`station_has_vdo`·`sync_mult_rate` 0.96·`wl_*` + 이름에 없던 `mt_16`·`mt_2223`·`slot_occupancy_n`·`to_reinit_bad` —
뒤 넷은 드문 사건 지표라 "상수"로 잡힌 것인데 손 목록에 있는 코드는 그대로 쓰므로 무해). 남은 69개(3회차 74개)를 손 목록 ∪ 후보 모델의 TreeSHAP 몫으로 순위 매겨
상위 k ∈ {1,2,3,5,8,12,20} 를 더해 보고, **벌 교차표**(train = X 가족 ∩ 007+009 · valid = Y 가족 ∩ 008+010 — 다른 벌·다른 배) valid F1 이 손 목록보다 **+0.5%p 넘게** 오를 때만 채택.
이상치 절단(정상 배 p0.1/p99.9)은 채택 목록에서 전/후. kNN 은 KNN_COMMON 36 vs 36 ∪ 채택 추가(총 기여 순, 상한 60).

1회차 결과(버전 G, 192초): 13/29코드 추가 채택 — ON_LAND +3(track_bend_deg·dist_site_km·frame_pos_spread_km 99.2→99.7) · SLOT_RESELECT +3(94.4→95.6) · RI_DIST_BAD +20(73.7→97.2) ·
SPOOF_CLONE +1(dist_site_km 64.2→82.0) · SPOOF_TELEPORT +8(93.4→94.6) · CH_ALTERNATION_FAIL +3(86.8→87.4) · RI_TOO_FAST +12(82.2→96.8) · RI_INTERVAL_BAD +8(42.8→49.5) ·
RI_UNDER_REPORT +12(59.0→70.7) · SLOT_NUM_MISMATCH +12(79.2→96.1) · TIMEOUT_NOT_DECREMENTED +12(94.1→98.8) · FATDMA +12(11.5→25.8) · SPOOF_POSITION_RSSI(R) 등.
손 목록 유지 16코드. "전부 넣기"가 손 목록보다 나쁜 코드(SLOT_RESELECT 94→74 · SLOT_SYNC_OFFSET 99→96 · CH_ALT 87→59)가 여전히 있다 — 1단계의 발견이 교차표에서도 재현.
kNN: 36개 gated 61.4 / ungated 68.8 / Unknown 7.4% → 60개 gated **73.6** / 73.3 / 2.0% → 채택. 버전 R 비교표는 `feature_selection_R.json`(10코드 채택, kNN 71.1→77.9).
3회차(feature 105) 결과는 §3.

## 3. 조정 회차 (지시서 §1 (b)-6) — 1·2회차는 단일 valid(참고), 3회차부터 가족 4겹 OOF

### 3-1. 1회차 — 기본값 (손 목록 + SHAP 더하기 13코드 · XGB depth 6·eta 0.1·spw auto · kNN k7 유클리드 p99) · 학습표 valid

| 코드 | valid 배 | 룰 | G xgb | G knn | R xgb | R knn |
|---|---|---|---|---|---|---|
| UNAUTH_BASE_STATION | 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| SPOOF_BASE_STATION | 1 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| SLOT_FLOOD | 10 | 90.7 | 99.3 | 62.3 | 90.7 | 56.9 |
| GHOST_FLEET | 39 | 91.0 | 99.1 | 99.6 | 91.0 | 93.6 |
| INTERROGATION_FLOOD | 5 | 95.3 | 100.0 | 99.9 | 97.1 | 97.9 |
| SPOOF_POSITION_RSSI | 22 | 76.2 | 99.4 | 98.7 | 85.3 | 92.7 |
| SPOOF_STATIC_DATA | 21 | 95.6 | 100.0 | 99.8 | 95.6 | 96.4 |
| ON_LAND | 8 | 93.1 | 99.8 | 93.2 | 97.2 | 93.0 |
| SLOT_RESELECT_OUT_OF_SI | 11 | 96.4 | 76.9 | 70.2 | 75.9 | 68.7 |
| SLOT_SYNC_OFFSET_DIST | 5 | 99.8 | 99.5 | 98.1 | 99.7 | 98.2 |
| TIMEOUT_DIST_BAD | 14 | 53.2 | 53.9 | 45.3 | 54.6 | 46.6 |
| RI_DIST_BAD | 14 | 91.0 | 99.0 | 93.6 | 91.0 | 78.2 |
| SPOOF_BASE_STATION:FOREIGN | 1 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| UNAUTH_ASSIGNMENT | 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| UNAUTH_CHANNEL_MGMT | 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| UNAUTH_RESERVATION | 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| SPOOF_CLONE | 7 | 85.1 | 91.5 | 97.8 | 84.6 | 90.5 |
| SPOOF_TELEPORT | 15 | 96.7 | 95.7 | 62.8 | 95.0 | 66.8 |
| CH_ALTERNATION_FAIL | 7 | 75.8 | 96.6 | 38.2 | 90.0 | 49.9 |
| RI_DIST_SLOW | 6 | 32.5 | 68.4 | 9.2 | 71.1 | 1.0 |
| RI_TOO_FAST | 14 | 8.2 | 98.8 | 93.6 | 1.6 | 3.9 |
| RI_INTERVAL_BAD | 11 | 0.0 | 36.4 | 23.4 | — | — |
| RI_UNDER_REPORT | 6 | 0.0 | 82.9 | 9.2 | — | — |
| SLOT_NUM_MISMATCH | 13 | 59.9 | 98.4 | 80.1 | 48.2 | 58.5 |
| SLOT_NUM_OFFSET_SYNC | 5 | 94.1 | 99.8 | 98.1 | 97.2 | 64.1 |
| TIMEOUT_NOT_DECREMENTED | 8 | — | 97.6 | 83.3 | — | — |
| TIMEOUT_REINIT_OUT_OF_RANGE | 14 | 0.0 | 53.8 | 45.3 | — | — |
| INTRUSION_OFFENSE | 11 | 0.0 | 4.5 | 0.5 | — | — |
| FATDMA_INTRUSION | 21 | 0.0 | 17.9 | 2.2 | 0.6 | 0.3 |
| **평균** | | 69.1 | 85.2 | 72.6 | 81.9 | 73.2 |

("—" = 룰 양성 0 이라 R 학습 불가. valid 배 20 미만은 전부 "거칠게 읽힘". XGB 2분×2 · kNN 1분×2 · valid 표 1분.)

### 3-2. 2회차 — 단일 valid sweep (참고로만, 코디네이터 지시로 채택은 §3-3 OOF 로)

XGB 5변형(G 29코드 valid F1 평균): 기본 85.15 · depth4·mcw5 **85.60** · depth8 85.08 · eta0.05/400 85.31 · spw cap50 85.25 · 손 목록(selection 없음) 83.51.
R: 88.39 / 88.95 / 88.61 / 88.41 / 89.22(손) / 88.85. 변형 간 차이 ≤ 0.5%p 로 valid 잡음 수준; 코드별로 크게 갈린 곳은 SPOOF_CLONE(G 91.5→95.9 depth4), RI_DIST_SLOW(68→75), RI_INTERVAL_BAD(36→43 depth8).
kNN 6변형(코사인·k11·p99.5·조합·맨해튼)은 `output/datagen/_sweep/knn_valid_*.json` — (§3-3 에 OOF 로 다시).

### 3-3. 1회차 오답 분석 → 3회차 feature (오답 배·행을 직접 본 것)

| 코드 | 본 것 | 원인 | 3회차 조치 |
|---|---|---|---|
| TIMEOUT_DIST_BAD / TIMEOUT_REINIT | valid G xgb TP 1,965 · FP 3,332 · FN 28 — 오탐 배 = **양성 배 자신**(440155350 라벨 783행 vs 같은 기간 무라벨 1,200행, timeout 0·1·2 똑같음). 생성기: 재초기화 값을 1·2 로 주입(`AnomalyInjector.reinitTimeout`), 라벨은 `commitSotdma`(송신 **뒤**) 의 `tamper.note` → `pendingLabels` 에 들어가 **다음 송신 1건**에 붙고 송신마다 비워진다(`NormalDataGenerator:1282`). 주입 기간 행의 79% 가 무라벨. 체인 첫 관측 time-out ≤2 는 라벨 행 92% / 같은 기간 무라벨 행 91% 로 못 가른다 | **라벨 배치**(사건 다음 송신 1건) — 행 단위 F1 상한 ≈ 55 | `chain_start_timeout`·`chain_start_bad_rate_20` 추가(물리량으로는 정당, 라벨 상한은 못 넘음). 생성기 수정 요청(§5) |
| INTRUSION_OFFENSE | 양성 행 1,670 중 `slot_owned_by_other`=1 은 4%. 양성 600행 표본: 같은 (채널,슬롯)을 다른 배가 직전 1~8프레임에 쓴 것이 수신소 1 에 보이는 행 **10.3%**, 같은 프레임에 둘 다 복호 0% | 생성기는 자기 장부(전 선박)로 라벨을 붙이지만 **단일 수신소는 피해 배의 선언을 못 본다**(충돌이면 한쪽만 복호·먼 배는 미수신) | feature 로 못 푼다 → §5 |
| FATDMA_INTRUSION | 양성 행의 `is_reserved_fatdma` 평균 0.58(42% 는 0), **정상 위치 보고 14,534행(647척)이 예약 자리로 표시** — UNAUTH_RESERVATION 가짜 Msg 20(선박 형식 MMSI)까지 펼쳤기 때문. 42% 는 그 프레임의 Msg 20 이 유실 | feature 결함 + Msg 20 유실 | 정식 국(화이트리스트) Msg 20 만 펼침 + 구간 내 정식 국 배치 합집합 `is_reserved_fatdma_any` |
| RI_INTERVAL_BAD | FP 배 = 과소 보고(RI_UNDER_REPORT) 배·유실 많은 정상 배(간격이 3× 공칭, 격자 편차 0.07~0.18) · 양성 배 440133490 재현 40%(행마다 편차가 오락가락) | 한 행의 격자 편차는 유실 때문에도 커진다 | `grid_dev_med_10`·`grid_dev_rate_20`(창 버전) |
| RI_DIST_SLOW | FP 배 = SNR 10~23 dB 의 유실 배(간격 통계는 과소 보고 배와 같음) · FN 440133540(snr 22)·440101970(snr 21)은 진짜 과소 보고인데 SNR 낮음 | "느린 보고"와 "못 받은 보고"는 SNR 로만 갈리고 그 둘이 겹치는 배가 있다 | (원리상 한계) → §5 |
| SLOT_RESELECT_OUT_OF_SI | 라벨은 재선택 송신(time-out 0)에만 붙고 정확히 거기다(라벨 행 timeout 분포 {0: 100%}). FN 배 440105720 197행 중 12 적중 — `resel_dev_ni` 0.29(NI 추정이 그 배에서 어긋남) | NI 추정 | (조정 범위 밖) |
| SLOT_NUM_MISMATCH · TIMEOUT_NOT_DECREMENTED | 라벨 행에서 `slot_num_mismatch` 1.00 / `to_chain_err≠0` 67%(33% 는 직전 체인 미수신) — G xgb 98 | — | — |

**라벨 배치 측정**(양성 배-run 의 [첫 라벨, 끝 라벨] 안 위치 보고 행 중 무라벨 비율): TIMEOUT_DIST_BAD **0.79** · SLOT_RESELECT 0.85(재선택 행만 라벨 — 정당) · SPOOF_TELEPORT 0.73(떠 있는 동안만 — 정당) ·
SLOT_NUM_MISMATCH 0.70(time-out 2·4·6 행만 — 정당) · TIMEOUT_NOT_DECREMENTED 0.60 · INTRUSION_OFFENSE 0.93·FATDMA 0.98(남의 자리 행만 — 정당) · RI_DIST_SLOW 0.40 · SPOOF_CLONE 0.47(복제본 행만) ·
나머지 ≤ 0.12.

### 3-4. 3회차 — 가족 4겹 OOF (feature 105 · 교차표로 다시 고른 selection)

(채움 — cv/*.json)

## 4. 최종 채점 ds_011 (지시서 §1 (c)) — 1회

(채움)

## 5. 90 미만 코드마다 이유와 필요한 것 (§0)

(채움 — §3-3 의 측정을 ds_011 오답 배로 다시 확인)

## 6. 거리 공식 비교 (§1 (c)-9)

(채움)

## 7. 콘솔 (§1 (d))

(채움)

## 8. 불변·회귀 · 못 한 것

(채움)

## 9. 커밋

| 커밋 | 내용 |
|---|---|
| `4c75157` | (a) 1/2 — track_mmsi 보존 · ship_groups.py · build_ml_table --groups · merge_ml_tables.py · compare_models 이중 집계 |
| `589fedb` | 준비 2/2 — select_features mode add · train_ml/train_knn 조정 옵션 · valid_report · 채점 횟수 원장 · 콘솔 ds_011 |
| `6a65e19` | 3회차 feature 5개 · cv_eval.py · RUN/CHANGES 초안 |
