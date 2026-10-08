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

### 3-4. 3회차 — 가족 4겹 OOF (feature 105 · 교차표로 다시 고른 selection) — `cv_eval.py` · `cv_compare.py`

겹 배정: 학습표 가족 824 를 희귀 라벨부터 md5 순서로 4겹에 균등 배정(`output/datagen/cv/folds.json`, 겹별 가족 208/204/208/204). 겹마다 나머지 3겹(그 안의 train/valid 로
조기 종료·문턱·게이트)으로 학습 → 그 겹 채점. **OOF F1** = 네 겹 예측을 모아 한 번에 계산, 괄호 = 겹별 F1 표준편차. "배" = 그 코드의 학습표 양성 배 전부. 학습 불가(룰 양성 < 30) 코드는
"—" 로 평균에서 뺀다. 조합별 소요(G+R, 다른 작업과 CPU 를 나눠 쓴 실측): XGB 기본 574+391초 · depth4·mcw5 621+346 · spw cap50 574+472 · 손 목록 809+… · kNN 유클리드 253+241초 ·
**코사인 2,381+1,456초(brute)** — k11·p99.5·코사인+p99.5 는 비용 때문에 건너뛰었다(단일 valid 참고값만 §3-2).

3회차 selection(교차표, feature 105): 11/29코드 추가 채택 — FATDMA 손 목록 11.5→**58.8**(정식 국 예약 수정 효과, 더하기 없음) · RI_INTERVAL_BAD 손 42.8→61.3(창 feature), +8 → 78.4 ·
RI_DIST_BAD +12 → 96.5 · RI_TOO_FAST +12 → 96.9 · SLOT_NUM_MISMATCH +12 → 96.1 · TIMEOUT_NOT_DECREMENTED +20 → 98.9 · SPOOF_POSITION_RSSI +2 → 99.0 · ON_LAND +3 · SPOOF_CLONE +12 → 83.5 ·
SPOOF_TELEPORT +5 → 94.9 · RI_UNDER_REPORT +12 → 73.2 · INTRUSION_OFFENSE +2(1.0→2.0, 무의미). kNN 36 → 60(gated 61.4 → 75.4, Unknown 7.4 → 2.3%).

**[G] xgb — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | d4m5 | hand | spw50 |
|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 80 |  99.8 (±0.4) |  99.8 (±0.4) |  99.8 (±0.4) |  99.8 (±0.4) |
| `SPOOF_BASE_STATION` | 4 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `SLOT_FLOOD` | 34 |  98.9 (±0.7) |  98.9 (±0.7) |  98.9 (±0.7) |  98.9 (±0.7) |
| `GHOST_FLEET` | 157 |  99.2 (±0.7) |  99.3 (±0.6) |  99.3 (±0.6) |  99.3 (±0.6) |
| `INTERROGATION_FLOOD` | 32 |  99.9 (±0.1) |  99.9 (±0.0) |  99.9 (±0.1) |  99.9 (±0.1) |
| `SPOOF_POSITION_RSSI` | 88 |  88.7 (±10.2) |  87.6 (±9.8) |  78.5 (±14.5) |  88.3 (±10.1) |
| `SPOOF_STATIC_DATA` | 80 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `ON_LAND` | 29 |  97.2 (±2.2) |  97.1 (±2.3) |  97.3 (±1.8) |  97.2 (±2.2) |
| `SLOT_RESELECT_OUT_OF_SI` | 31 |  80.3 (±12.8) |  80.5 (±12.1) |  80.3 (±12.8) |  82.7 (±13.4) |
| `SLOT_SYNC_OFFSET_DIST` | 27 |  98.5 (±6.8) |  98.3 (±6.5) |  98.5 (±6.8) |  98.5 (±6.8) |
| `TIMEOUT_DIST_BAD` | 36 |  55.6 (±0.4) |  54.5 (±1.2) |  55.6 (±0.4) |  55.9 (±0.3) |
| `RI_DIST_BAD` | 38 |  98.5 (±0.4) |  98.1 (±0.7) |  92.0 (±0.5) |  98.5 (±0.4) |
| `SPOOF_BASE_STATION:FOREIGN` | 3 |  68.1 (±43.3) |  68.1 (±43.3) |  68.1 (±43.3) |  68.1 (±43.3) |
| `UNAUTH_ASSIGNMENT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_CHANNEL_MGMT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_RESERVATION` | 80 |  99.9 (±0.2) |  99.9 (±0.2) |  99.9 (±0.2) |  99.9 (±0.2) |
| `SPOOF_CLONE` | 35 |  92.2 (±6.4) |  90.5 (±4.4) |  77.5 (±10.7) |  92.7 (±6.7) |
| `SPOOF_TELEPORT` | 47 |  93.3 (±2.2) |  92.1 (±3.2) |  90.5 (±2.5) |  93.0 (±3.5) |
| `CH_ALTERNATION_FAIL` | 33 |  89.9 (±9.2) |  74.5 (±35.5) |  89.9 (±9.2) |  89.9 (±9.2) |
| `RI_DIST_SLOW` | 25 |  53.6 (±10.6) |  60.1 (±13.5) |  53.6 (±10.6) |  49.8 (±9.0) |
| `RI_TOO_FAST` | 38 |  98.3 (±0.7) |  98.2 (±0.9) |  95.0 (±2.5) |  98.3 (±0.7) |
| `RI_INTERVAL_BAD` | 35 |  60.6 (±3.3) |  67.6 (±3.8) |  53.0 (±13.5) |  63.1 (±5.5) |
| `RI_UNDER_REPORT` | 25 |  65.3 (±20.1) |  70.1 (±18.6) |  59.9 (±15.5) |  64.8 (±18.3) |
| `SLOT_NUM_MISMATCH` | 44 |  90.7 (±8.5) |  96.4 (±2.7) |  86.8 (±17.1) |  97.2 (±2.2) |
| `SLOT_NUM_OFFSET_SYNC` | 27 |  98.5 (±6.8) |  98.4 (±6.8) |  98.5 (±6.8) |  98.5 (±6.8) |
| `TIMEOUT_NOT_DECREMENTED` | 27 |  92.6 (±8.2) |  94.6 (±1.6) |  85.6 (±11.8) |  94.9 (±3.9) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 36 |  53.8 (±0.9) |  54.5 (±1.2) |  53.8 (±0.9) |  54.1 (±0.7) |
| `INTRUSION_OFFENSE` | 36 |   0.8 (±0.4) |   0.8 (±0.3) |   2.7 (±1.1) |   1.6 (±0.7) |
| `FATDMA_INTRUSION` | 62 |  63.7 (±3.9) |  63.7 (±3.9) |  63.7 (±3.9) |  63.8 (±3.8) |
| **평균** | | ** 84.1** (574s) | ** 84.3** (621s) | ** 82.0** (809s) | ** 84.4** (574s) |

**[R] xgb — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | d4m5 | hand | spw50 |
|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 80 |  99.8 (±0.4) |  99.8 (±0.4) |  99.8 (±0.4) |  99.8 (±0.4) |
| `SPOOF_BASE_STATION` | 4 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `SLOT_FLOOD` | 34 |  89.8 (±2.0) |  89.8 (±2.0) |  89.8 (±2.0) |  89.8 (±2.0) |
| `GHOST_FLEET` | 157 |  91.9 (±1.2) |  91.9 (±1.2) |  78.8 (±17.1) |  91.9 (±1.2) |
| `INTERROGATION_FLOOD` | 32 |  98.3 (±0.7) |  98.2 (±0.6) |  98.3 (±0.7) |  98.3 (±0.7) |
| `SPOOF_POSITION_RSSI` | 88 |  88.0 (±3.5) |  88.4 (±3.1) |  69.4 (±13.2) |  87.0 (±7.1) |
| `SPOOF_STATIC_DATA` | 80 |  98.2 (±0.9) |  98.2 (±0.9) |  98.2 (±0.9) |  98.2 (±0.9) |
| `ON_LAND` | 29 |  89.4 (±7.3) |  90.7 (±6.0) |  91.2 (±7.6) |  89.6 (±7.3) |
| `SLOT_RESELECT_OUT_OF_SI` | 31 |  84.0 (±13.4) |  81.7 (±12.8) |  84.0 (±13.4) |  83.9 (±13.3) |
| `SLOT_SYNC_OFFSET_DIST` | 27 |  97.2 (±6.5) |  98.6 (±6.8) |  97.2 (±6.5) |  98.6 (±6.8) |
| `TIMEOUT_DIST_BAD` | 36 |  53.2 (±0.4) |  53.1 (±0.4) |  53.2 (±0.4) |  53.1 (±0.4) |
| `RI_DIST_BAD` | 38 |  92.8 (±2.4) |  92.9 (±2.4) |  88.7 (±2.5) |  92.8 (±2.4) |
| `SPOOF_BASE_STATION:FOREIGN` | 3 |  68.1 (±43.3) |  68.1 (±43.3) |  68.1 (±43.3) |  68.1 (±43.3) |
| `UNAUTH_ASSIGNMENT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_CHANNEL_MGMT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_RESERVATION` | 80 |  99.9 (±0.2) |  99.9 (±0.2) |  99.9 (±0.2) |  99.9 (±0.2) |
| `SPOOF_CLONE` | 35 |  83.1 (±10.8) |  80.8 (±10.3) |  66.7 (±12.3) |  85.5 (±8.5) |
| `SPOOF_TELEPORT` | 47 |  86.3 (±5.7) |  88.4 (±5.4) |  78.2 (±9.7) |  89.4 (±5.8) |
| `CH_ALTERNATION_FAIL` | 33 |  94.2 (±2.3) |  94.2 (±2.3) |  94.2 (±2.3) |  94.2 (±2.3) |
| `RI_DIST_SLOW` | 25 |  55.1 (±17.4) |  55.5 (±18.5) |  55.1 (±17.4) |  51.0 (±17.5) |
| `RI_TOO_FAST` | 38 |   0.3 (±0.2) |   0.2 (±0.3) |   0.5 (±0.3) |   0.3 (±0.2) |
| `RI_INTERVAL_BAD` | 35 |   0.0 (±0.0) |   0.0 (±0.0) |     — (±—) |     — (±—) |
| `RI_UNDER_REPORT` | 25 |   0.0 (±0.0) |   0.0 (±0.0) |     — (±—) |     — (±—) |
| `SLOT_NUM_MISMATCH` | 44 |  43.9 (±25.0) |  51.3 (±21.8) |  49.1 (±21.5) |  43.9 (±25.0) |
| `SLOT_NUM_OFFSET_SYNC` | 27 |  88.2 (±19.1) |  94.9 (±6.3) |  88.2 (±19.1) |  93.3 (±13.2) |
| `TIMEOUT_NOT_DECREMENTED` | 1 |   0.0 (±0.0) |   0.0 (±0.0) |     — (±—) |     — (±—) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 8 |   0.0 (±0.0) |   0.0 (±0.0) |     — (±—) |     — (±—) |
| `INTRUSION_OFFENSE` | 36 |   0.0 (±0.0) |   0.0 (±0.0) |     — (±—) |     — (±—) |
| `FATDMA_INTRUSION` | 62 |   0.1 (±0.1) |   0.1 (±0.1) |   0.1 (±0.1) |   0.1 (±0.1) |
| **평균** | | ** 79.2** (391s) | ** 79.9** (346s) | ** 77.0** (269s) | ** 79.5** (472s) |

**XGB 채택**: 네 조합의 평균 차이(G 84.1~84.4, R 79.2~79.9)는 겹 표준편차 안이다. G = **spw cap50 전역**(평균 최고, 손해 코드 없음) + RI_INTERVAL_BAD·RI_UNDER_REPORT·RI_DIST_SLOW 만
**depth4·mcw5**(OOF +5~7, 겹 std 3~4 — 얕은 나무가 "느린 보고" 계열의 과적합을 줄임). R = **depth4·mcw5 전역**(SLOT_NUM_MISMATCH 44→51·OFFSET_SYNC 88→95). 손 목록만(SHAP 더하기 없음)은 82.0 —
더하기의 몫 +2.1(교차표 판단이 OOF 에서도 확인). `output/datagen/xgb_params_G.json`.

**[G] knn — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | cos |
|---|---|---|---|
| `UNAUTH_BASE_STATION` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `SPOOF_BASE_STATION` | 4 |  69.3 (±40.7) | 100.0 (±0.0) |
| `SLOT_FLOOD` | 34 |  63.7 (±21.6) |  84.2 (±13.5) |
| `GHOST_FLEET` | 157 |  99.3 (±0.8) |  99.4 (±0.6) |
| `INTERROGATION_FLOOD` | 32 |  99.8 (±0.1) |  99.9 (±0.1) |
| `SPOOF_POSITION_RSSI` | 88 |  97.3 (±1.8) |  98.1 (±1.2) |
| `SPOOF_STATIC_DATA` | 80 |  98.6 (±1.4) |  99.1 (±1.5) |
| `ON_LAND` | 29 |  95.9 (±8.9) |  96.7 (±8.1) |
| `SLOT_RESELECT_OUT_OF_SI` | 31 |  81.3 (±16.8) |  83.7 (±15.3) |
| `SLOT_SYNC_OFFSET_DIST` | 27 |  92.8 (±9.9) |  89.8 (±9.7) |
| `TIMEOUT_DIST_BAD` | 36 |  47.1 (±7.1) |  46.8 (±6.9) |
| `RI_DIST_BAD` | 38 |  74.1 (±29.2) |  73.5 (±28.8) |
| `SPOOF_BASE_STATION:FOREIGN` | 3 |  98.6 (±43.3) |  68.1 (±43.3) |
| `UNAUTH_ASSIGNMENT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_CHANNEL_MGMT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_RESERVATION` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `SPOOF_CLONE` | 35 |  93.8 (±6.5) |  93.3 (±6.5) |
| `SPOOF_TELEPORT` | 47 |  70.6 (±9.7) |  89.8 (±3.5) |
| `CH_ALTERNATION_FAIL` | 33 |  55.6 (±29.0) |  53.8 (±29.9) |
| `RI_DIST_SLOW` | 25 |  15.3 (±7.5) |  18.1 (±7.6) |
| `RI_TOO_FAST` | 38 |  74.1 (±29.2) |  73.5 (±28.8) |
| `RI_INTERVAL_BAD` | 35 |  49.8 (±19.1) |  48.2 (±21.3) |
| `RI_UNDER_REPORT` | 25 |  15.3 (±7.5) |  18.1 (±7.6) |
| `SLOT_NUM_MISMATCH` | 44 |  68.5 (±5.2) |  67.9 (±3.3) |
| `SLOT_NUM_OFFSET_SYNC` | 27 |  92.8 (±9.9) |  89.8 (±9.7) |
| `TIMEOUT_NOT_DECREMENTED` | 27 |  63.6 (±27.7) |  59.8 (±21.0) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 36 |  47.1 (±7.1) |  46.8 (±6.9) |
| `INTRUSION_OFFENSE` | 36 |   0.2 (±0.2) |   0.3 (±0.3) |
| `FATDMA_INTRUSION` | 62 |   1.9 (±0.4) |   1.9 (±0.3) |
| **평균** | | ** 71.3** (253s) | ** 72.4** (2381s) |
  Unknown(겹 평균): base 6.9% · cos 3.6%

**[R] knn — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | cos |
|---|---|---|---|
| `UNAUTH_BASE_STATION` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `SPOOF_BASE_STATION` | 4 |  70.1 (±39.2) | 100.0 (±0.0) |
| `SLOT_FLOOD` | 34 |  59.8 (±20.8) |  78.2 (±15.2) |
| `GHOST_FLEET` | 157 |  94.9 (±1.1) |  95.2 (±1.5) |
| `INTERROGATION_FLOOD` | 32 |  99.4 (±0.2) |  99.5 (±0.1) |
| `SPOOF_POSITION_RSSI` | 88 |  89.7 (±1.2) |  90.6 (±2.6) |
| `SPOOF_STATIC_DATA` | 80 |  96.8 (±1.8) |  97.1 (±1.6) |
| `ON_LAND` | 29 |  93.5 (±8.5) |  92.5 (±6.7) |
| `SLOT_RESELECT_OUT_OF_SI` | 31 |  80.2 (±18.2) |  84.4 (±16.6) |
| `SLOT_SYNC_OFFSET_DIST` | 27 |  93.7 (±10.2) |  91.8 (±10.3) |
| `TIMEOUT_DIST_BAD` | 36 |  47.3 (±7.4) |  47.6 (±7.1) |
| `RI_DIST_BAD` | 38 |  68.1 (±30.1) |  66.0 (±29.4) |
| `SPOOF_BASE_STATION:FOREIGN` | 3 |  97.7 (±43.3) |  68.1 (±43.3) |
| `UNAUTH_ASSIGNMENT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_CHANNEL_MGMT` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `UNAUTH_RESERVATION` | 80 | 100.0 (±0.0) | 100.0 (±0.0) |
| `SPOOF_CLONE` | 35 |  85.5 (±10.1) |  85.9 (±9.6) |
| `SPOOF_TELEPORT` | 47 |  70.0 (±7.7) |  84.0 (±8.4) |
| `CH_ALTERNATION_FAIL` | 33 |  63.2 (±28.3) |  63.3 (±28.6) |
| `RI_DIST_SLOW` | 25 |   9.2 (±8.7) |  11.5 (±9.7) |
| `RI_TOO_FAST` | 38 |   2.1 (±1.9) |   3.2 (±5.0) |
| `RI_INTERVAL_BAD` | 35 |   0.0 (±0.0) |     — (±—) |
| `RI_UNDER_REPORT` | 25 |   0.0 (±0.0) |     — (±—) |
| `SLOT_NUM_MISMATCH` | 44 |  58.5 (±11.1) |  51.1 (±11.4) |
| `SLOT_NUM_OFFSET_SYNC` | 27 |  88.2 (±16.8) |  86.1 (±17.3) |
| `TIMEOUT_NOT_DECREMENTED` | 1 |   0.0 (±0.0) |     — (±—) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 8 |   0.0 (±0.0) |     — (±—) |
| `INTRUSION_OFFENSE` | 36 |   0.0 (±0.0) |     — (±—) |
| `FATDMA_INTRUSION` | 62 |   0.4 (±0.2) |   0.5 (±0.2) |
| **평균** | | ** 73.7** (241s) | ** 74.9** (1456s) |
  Unknown(겹 평균): base 6.3% · cos 2.6%

**kNN 채택**: **코사인 k7 p99** — G 72.4 / R 74.9 (유클리드 71.3 / 73.7), SLOT_FLOOD 64→84 · SPOOF_TELEPORT 71→90(std 밖), Unknown 6.9→3.6% / 6.3→2.6%. 손해는 :FOREIGN(배 3척 — 잡음)·SLOT_SYNC −3·
TIMEOUT_NOT_DEC −4(std 안). 2026-10-06 거리 공식 비교(ds_008 +5.8%p)와 같은 방향. 게이트 p99.5 는 코사인에서 못 쟀다(80분) — p99 유지.

**[-] rule — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | rule |
|---|---|---|
| `UNAUTH_BASE_STATION` | 80 | 100.0 (±0.0) |
| `SPOOF_BASE_STATION` | 4 | 100.0 (±0.0) |
| `SLOT_FLOOD` | 34 |  89.8 (±2.3) |
| `GHOST_FLEET` | 157 |  91.9 (±1.2) |
| `INTERROGATION_FLOOD` | 32 |  96.7 (±1.3) |
| `SPOOF_POSITION_RSSI` | 88 |  79.0 (±4.4) |
| `SPOOF_STATIC_DATA` | 80 |  98.2 (±0.9) |
| `ON_LAND` | 29 |  90.5 (±6.4) |
| `SLOT_RESELECT_OUT_OF_SI` | 31 |  95.9 (±7.1) |
| `SLOT_SYNC_OFFSET_DIST` | 27 |  97.7 (±6.5) |
| `TIMEOUT_DIST_BAD` | 36 |  52.5 (±0.8) |
| `RI_DIST_BAD` | 38 |  92.7 (±2.4) |
| `SPOOF_BASE_STATION:FOREIGN` | 3 | 100.0 (±0.0) |
| `UNAUTH_ASSIGNMENT` | 80 | 100.0 (±0.0) |
| `UNAUTH_CHANNEL_MGMT` | 80 | 100.0 (±0.0) |
| `UNAUTH_RESERVATION` | 80 | 100.0 (±0.0) |
| `SPOOF_CLONE` | 35 |  91.7 (±1.9) |
| `SPOOF_TELEPORT` | 47 |  86.3 (±7.0) |
| `CH_ALTERNATION_FAIL` | 33 |  93.9 (±2.1) |
| `RI_DIST_SLOW` | 25 |  42.8 (±22.3) |
| `RI_TOO_FAST` | 38 |   6.2 (±2.2) |
| `RI_INTERVAL_BAD` | 35 |   0.0 (±0.0) |
| `RI_UNDER_REPORT` | 25 |   0.0 (±0.0) |
| `SLOT_NUM_MISMATCH` | 44 |  47.9 (±24.6) |
| `SLOT_NUM_OFFSET_SYNC` | 27 |  60.0 (±20.1) |
| `TIMEOUT_NOT_DECREMENTED` | 1 |   0.0 (±0.0) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 8 |   0.0 (±0.0) |
| `INTRUSION_OFFENSE` | 36 |   0.0 (±0.0) |
| `FATDMA_INTRUSION` | 62 |   0.1 (±0.1) |
| **평균** | | ** 66.0** (1s) |

(룰 OOF 는 학습이 없어 "학습표 전체 룰 F1" 과 같다 — 참고.)

**최종 모델** — train/valid 로 라운드(조기 종료)·임계·게이트를 정한 뒤 **743,081행(824 가족 전부)으로 다시 학습**(`--refit-all`, 코디네이터 지시). XGB 는 같은 라운드 수로 재학습(spw 는 전체 비율로
다시 계산), kNN 은 참조만 전 가족으로(임계·게이트는 1차 값 — valid 행이 참조에 들어가면 자기 이웃이라 다시 잴 수 없다; 참조가 촘촘해져 게이트는 보수 쪽). 회차 3 valid 표(§3-5)는 이 모델을 **valid 행에 적용한 값이라
학습에 쓴 행을 다시 본 것** — OOF 가 정직한 수치다.

### 3-5. 최종 모델의 valid 표 (참고 — 전 가족 재학습이라 valid 도 학습에 들어감)

#### 3-5-0. 결함과 수정 — `train_ml.py --refit-all` 의 재학습 라운드 (2026-10-09 03:20, 코디네이터 승인 뒤 ds_011 재채점)

- **증상**: 최종 모델(전 가족 재학습)의 valid 3회차 표에서 XGB 열이 무너졌다 — G xgb 평균 **47.0**, R xgb **29.5**(1·2회차 85 안팎).
  쉬운 코드가 **전 행 양성**(UNAUTH_BASE_STATION valid F1 1.6 · 예측 = 전 행, SPOOF_STATIC 5.4, GHOST 26.5 …) 또는 **전 행 음성**(SLOT_FLOOD R 0.0,
  SLOT_NUM_MISMATCH R 0.0, FATDMA R 0.0). 재학습에 쓴 valid 행에서조차 그러니 모델 자체가 깨진 것.
- **원인**: 재학습 라운드를 `best_iteration + 1` 로 잡았다. 1차 모델(train 만, 조기 종료 20)은 `best_iteration + 20` 그루까지 다 갖고 있고,
  임계(`best_threshold`)와 4겹 OOF(`cv_eval`)는 모두 `iteration_range` 없이 **그 트리 전부**로 예측해 정한 값이다. xgboost 3.4 의 `Booster.predict` 는
  `best_iteration` 을 자동 적용하지 않는다. 그래서 조기 종료가 0~9 라운드에서 걸린 쉬운 코드는 재학습본이 트리 1~10개가 되어 확률이
  0.30~0.41(UNAUTH_BASE_STATION, 임계 0.10) 또는 0.16~0.27(SPOOF_BASE_STATION, 임계 0.05)에 뭉쳤고 — 임계보다 전부 위(전 행 양성)거나,
  반대로 전부 아래(전 행 음성)가 됐다.
- **발견 경로**: ds_011 1회 채점(02:39) 결과를 코디네이터 검토용으로 정리하다 XGB 열이 1~3 인 것을 보고 → valid 3회차 표(ds_011 보기 전 단계)를
  다시 확인하니 같은 증상 → 모델 파일의 트리 수(1·1·10·8)와 확률 분포로 원인 확정.
- **수정**(한 줄): 재학습 라운드 = `bst.num_boosted_rounds()`(1차 모델의 실제 트리 수). 보고 JSON 에 `best_iteration` 과 `n_trees` 를 따로 적는다.
  ds_011 의 어떤 정보도 쓰지 않았다(어느 코드가 틀렸는지가 아니라 "모델이 전 행 양성"이라는 valid 상의 사실만 봄).
- **코디네이터 답(ask, 03:25)**: 조정이 아니라 결함 수정으로 인정. 조건 ① 재학습 뒤 valid 3회차 XGB 가 OOF(겹 std) 안인지 먼저 보이고 ds_011 로 간다
  ② 원장 2회, 사유 명기, 1회차 결과는 `_backup_20261008/ds011_r1_defect/` 에 보존 ③ 2회차의 룰·kNN 행은 1회차와 tp/fp/fn/tn 완전 동일해야 한다
  ④ 그 외 모델·임계·feature·게이트 불변 ⑤ CHANGES 에 원인·증상·발견 경로 기록. → 아래 3-5-1 · §4.
- kNN 의 `--refit-all` 은 이 결함과 무관하다(참조 집합만 다시 만들고 임계·게이트는 1차 값 유지 — valid 표에서 G kNN 평균 89.8 로 정상).

#### 3-5-1. 수정 뒤 valid 3회차 표 (XGB 재학습 · kNN 그대로) — 조건 ①

valid_report_r3.json(`--round 3 --note "최종(결함 수정 뒤)"`) — 채점 기준은 두 버전 모두 생성기 정답. 전 가족 재학습이라 valid 행도 학습에 들어갔으므로
**이 표는 "모델이 깨지지 않았다"는 확인용**이지 일반화 성능이 아니다(그건 §3-4 OOF 와 §4 ds_011).

```
코드                           valid 배 │      룰 │  G xgb  G knn │  R xgb  R knn  (90 미만 *)
UNAUTH_BASE_STATION               20 │  100.0 │  100.0  100.0 │  100.0  100.0
SPOOF_BASE_STATION                 1 │  100.0 │  100.0  100.0 │  100.0  100.0 (거칠게 읽힘)
SLOT_FLOOD                        10 │   90.7 │   99.3   99.4 │   90.7   90.6 (거칠게 읽힘)
GHOST_FLEET                       39 │   91.0 │   99.1  100.0 │   91.0   95.2
INTERROGATION_FLOOD                5 │   95.3 │  100.0   99.9 │   97.5   98.9 (거칠게 읽힘)
SPOOF_POSITION_RSSI               22 │   76.2 │  100.0  100.0 │   81.0   80.3 *
SPOOF_STATIC_DATA                 21 │   95.6 │  100.0  100.0 │   95.6   95.4
ON_LAND                            8 │   93.1 │   99.9   99.9 │   93.1   93.3 (거칠게 읽힘)
SLOT_RESELECT_OUT_OF_SI           11 │   96.4 │   86.6   97.3 │   82.8   92.8 * (거칠게 읽힘)
SLOT_SYNC_OFFSET_DIST              5 │   99.8 │   99.9   99.9 │   99.7   99.7 (거칠게 읽힘)
TIMEOUT_DIST_BAD                  14 │   53.2 │   56.7   61.1 │   53.2   54.2 * (거칠게 읽힘)
RI_DIST_BAD                       14 │   91.0 │   99.1   99.1 │   91.4   88.1 * (거칠게 읽힘)
SPOOF_BASE_STATION:FOREIGN         1 │  100.0 │  100.0  100.0 │  100.0  100.0 (거칠게 읽힘)
UNAUTH_ASSIGNMENT                 20 │  100.0 │  100.0  100.0 │  100.0  100.0
UNAUTH_CHANNEL_MGMT               20 │  100.0 │  100.0  100.0 │  100.0  100.0
UNAUTH_RESERVATION                20 │  100.0 │  100.0  100.0 │  100.0  100.0
SPOOF_CLONE                        7 │   85.1 │  100.0  100.0 │   85.2   85.5 * (거칠게 읽힘)
SPOOF_TELEPORT                    15 │   96.7 │   96.8   97.7 │   95.4   96.6 (거칠게 읽힘)
CH_ALTERNATION_FAIL                7 │   75.8 │   95.2   94.5 │   75.8   73.1 * (거칠게 읽힘)
RI_DIST_SLOW                       6 │   32.5 │   78.4   87.2 │   71.1   57.7 * (거칠게 읽힘)
RI_TOO_FAST                       14 │    8.2 │   98.4   99.1 │    0.9    7.5 * (거칠게 읽힘)
RI_INTERVAL_BAD                   11 │    0.0 │   80.6   96.8 │      —      — * (거칠게 읽힘)
RI_UNDER_REPORT                    6 │    0.0 │   94.1   87.2 │      —      — * (거칠게 읽힘)
SLOT_NUM_MISMATCH                 13 │   59.9 │   99.9   98.6 │   59.4   59.3 * (거칠게 읽힘)
SLOT_NUM_OFFSET_SYNC               5 │   94.1 │   99.9   99.9 │   97.2   94.1 (거칠게 읽힘)
TIMEOUT_NOT_DECREMENTED            8 │      — │   88.0   99.7 │      —      — * (거칠게 읽힘)
TIMEOUT_REINIT_OUT_OF_RANGE       14 │    0.0 │   55.3   61.1 │      —      — * (거칠게 읽힘)
INTRUSION_OFFENSE                 11 │    0.0 │    8.4   11.5 │      —      — * (거칠게 읽힘)
FATDMA_INTRUSION                  21 │    0.0 │   59.8   15.0 │    0.0    0.3 *

평균: rule  69.1 · G_xgb  89.5 · G_knn  89.8 · R_xgb  81.7 · R_knn  81.8 · 90 미만 코드 15: SPOOF_POSITION_RSSI, SLOT_RESELECT_OUT_OF_SI, TIMEOUT_DIST_BAD, RI_DIST_BAD, SPOOF_CLONE, CH_ALTERNATION_FAIL, RI_DIST_SLOW, RI_TOO_FAST, RI_INTERVAL_BAD, RI_UNDER_REPORT, SLOT_NUM_MISMATCH, TIMEOUT_NOT_DECREMENTED, TIMEOUT_REINIT_OUT_OF_RANGE, INTRUSION_OFFENSE, FATDMA_INTRUSION
```

- 재학습 전(결함) 같은 표: G xgb 47.0 · R xgb 29.5 → 재학습 뒤 **89.5 · 81.7**. 룰·kNN 열은 두 표가 완전히 같다(모델 불변).
- R xgb 의 valid 값이 룰 값과 거의 같은 것(CH_ALTERNATION_FAIL 75.8 = 룰 75.8 등)은 버전 R 이 룰 판정을 목표로 배우므로 당연 — 정답 기준으로는 룰의 한계를 그대로 물려받는다.

**조건 ① — OOF(겹 std) 대조.** G 는 생성기 정답 기준, R 은 **자기 목표(룰 판정) 기준**으로 cv_eval 과 같은 잣대로 비교했다(valid_report 의 R 열은 정답 기준이라 OOF 와 직접 비교하면 안 된다).

G (`spw50`, 세 코드는 `d4m5` — 최종 설정과 같은 조합):

| 코드 | valid F1 | OOF F1 (조합) | 겹 std | 판정 |
|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 100.0 | 99.8 (spw50) | ±0.4 | OK |
| `SPOOF_BASE_STATION` | 100.0 | 100.0 (spw50) | ±0.0 | OK |
| `SLOT_FLOOD` | 99.3 | 98.9 (spw50) | ±0.7 | OK |
| `GHOST_FLEET` | 99.1 | 99.3 (spw50) | ±0.6 | OK |
| `INTERROGATION_FLOOD` | 100.0 | 99.9 (spw50) | ±0.1 | OK |
| `SPOOF_POSITION_RSSI` | 100.0 | 88.3 (spw50) | ±10.1 | OK |
| `SPOOF_STATIC_DATA` | 100.0 | 100.0 (spw50) | ±0.0 | OK |
| `ON_LAND` | 99.9 | 97.2 (spw50) | ±2.2 | OK |
| `SLOT_RESELECT_OUT_OF_SI` | 86.6 | 82.7 (spw50) | ±13.4 | OK |
| `SLOT_SYNC_OFFSET_DIST` | 99.9 | 98.5 (spw50) | ±6.8 | OK |
| `TIMEOUT_DIST_BAD` | 56.7 | 55.9 (spw50) | ±0.3 | OK |
| `RI_DIST_BAD` | 99.1 | 98.5 (spw50) | ±0.4 | OK |
| `SPOOF_BASE_STATION:FOREIGN` | 100.0 | 68.1 (spw50) | ±43.3 | OK |
| `UNAUTH_ASSIGNMENT` | 100.0 | 100.0 (spw50) | ±0.0 | OK |
| `UNAUTH_CHANNEL_MGMT` | 100.0 | 100.0 (spw50) | ±0.0 | OK |
| `UNAUTH_RESERVATION` | 100.0 | 99.9 (spw50) | ±0.2 | OK |
| `SPOOF_CLONE` | 100.0 | 92.7 (spw50) | ±6.7 | OK |
| `SPOOF_TELEPORT` | 96.8 | 93.0 (spw50) | ±3.5 | OK |
| `CH_ALTERNATION_FAIL` | 95.2 | 89.9 (spw50) | ±9.2 | OK |
| `RI_DIST_SLOW` | 78.4 | 60.1 (d4m5) | ±13.5 | OK |
| `RI_TOO_FAST` | 98.4 | 98.3 (spw50) | ±0.7 | OK |
| `RI_INTERVAL_BAD` | 80.6 | 67.6 (d4m5) | ±3.8 | OK |
| `RI_UNDER_REPORT` | 94.1 | 70.1 (d4m5) | ±18.6 | OK |
| `SLOT_NUM_MISMATCH` | 99.9 | 97.2 (spw50) | ±2.2 | OK |
| `SLOT_NUM_OFFSET_SYNC` | 99.9 | 98.5 (spw50) | ±6.8 | OK |
| `TIMEOUT_NOT_DECREMENTED` | 88.0 | 94.9 (spw50) | ±3.9 | **아래** |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 55.3 | 54.1 (spw50) | ±0.7 | OK |
| `INTRUSION_OFFENSE` | 8.4 | 1.6 (spw50) | ±0.7 | OK |
| `FATDMA_INTRUSION` | 59.8 | 63.8 (spw50) | ±3.8 | **아래** |

→ 27/29 OK. TIMEOUT_NOT_DECREMENTED(valid 8척·거칠게 읽힘) 와 FATDMA_INTRUSION(0.2p 초과) 둘이 std 를 조금 넘지만 2σ 안이고, 결함 증상(전 행 양성 1~3 / 전 행 음성 0)과는 무관.

R (`d4m5`, 예측 vs 룰 판정):

| 코드 | valid F1(vs 룰) | OOF F1 | 겹 std | 판정 |
|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 100.0 | 99.8 | ±0.4 | OK |
| `SPOOF_BASE_STATION` | 100.0 | 100.0 | ±0.0 | OK |
| `SLOT_FLOOD` | 100.0 | 89.8 | ±2.0 | OK |
| `GHOST_FLEET` | 100.0 | 91.9 | ±1.2 | OK |
| `INTERROGATION_FLOOD` | 97.6 | 98.2 | ±0.6 | OK |
| `SPOOF_POSITION_RSSI` | 89.5 | 88.4 | ±3.1 | OK |
| `SPOOF_STATIC_DATA` | 100.0 | 98.2 | ±0.9 | OK |
| `ON_LAND` | 99.9 | 90.7 | ±6.0 | OK |
| `SLOT_RESELECT_OUT_OF_SI` | 86.1 | 81.7 | ±12.8 | OK |
| `SLOT_SYNC_OFFSET_DIST` | 99.7 | 98.6 | ±6.8 | OK |
| `TIMEOUT_DIST_BAD` | 100.0 | 53.1 | ±0.4 | OK |
| `RI_DIST_BAD` | 99.4 | 92.9 | ±2.4 | OK |
| `SPOOF_BASE_STATION:FOREIGN` | 100.0 | 68.1 | ±43.3 | OK |
| `UNAUTH_ASSIGNMENT` | 100.0 | 100.0 | ±0.0 | OK |
| `UNAUTH_CHANNEL_MGMT` | 100.0 | 100.0 | ±0.0 | OK |
| `UNAUTH_RESERVATION` | 100.0 | 99.9 | ±0.2 | OK |
| `SPOOF_CLONE` | 100.0 | 80.8 | ±10.3 | OK |
| `SPOOF_TELEPORT` | 98.5 | 88.4 | ±5.4 | OK |
| `CH_ALTERNATION_FAIL` | 100.0 | 94.2 | ±2.3 | OK |
| `RI_DIST_SLOW` | 42.1 | 55.5 | ±18.5 | OK |
| `RI_TOO_FAST` | 83.4 | 0.2 | ±0.3 | OK |
| `RI_INTERVAL_BAD` | — | — | — | 학습 불가 |
| `RI_UNDER_REPORT` | — | — | — | 학습 불가 |
| `SLOT_NUM_MISMATCH` | 98.5 | 51.3 | ±21.8 | OK |
| `SLOT_NUM_OFFSET_SYNC` | 96.9 | 94.9 | ±6.3 | OK |
| `TIMEOUT_NOT_DECREMENTED` | — | — | — | 학습 불가 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | — | — | — | 학습 불가 |
| `INTRUSION_OFFENSE` | — | — | — | 학습 불가 |
| `FATDMA_INTRUSION` | 6.6 | 0.1 | ±0.1 | OK |

R: OOF−std 보다 낮은 코드: 0

→ 24/24 OK (학습 불가 5코드 제외). 코디네이터에게 이 표를 보이고(ask 03:50) ds_011 재채점 승인을 받았다 → §4.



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
