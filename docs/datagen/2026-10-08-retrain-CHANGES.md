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



## 4. 최종 채점 ds_011 (지시서 §1 (c)) — 2회 (1회차 결함 무효)

`compare_models.py --train-table ml_table_train --eval-table ml_table_ds011` · 채점 기준 생성기 정답 · 메시지(수신 행) 단위 · 수신소 1 · 룰베이스 9코드와 버전 R 은 hold 행 제외.
**정식 = 평가쪽 가족(B) + 가짜 주체(F) 911척 291,008행**, 괄호는 같은 예측을 **전체 배**(1,295척 451,342행, 학습쪽 가족 A 포함)로 집계한 참고값(코디네이터 조건 ③).
굵은 글씨 = 90 미만. 마지막 열은 90 미만인 모델.

**채점 횟수: 2회** (`output/datagen/eval_scoring_log.jsonl`, 📊 띠 "시험지 채점 2회").
1회차 02:39(커밋 da83bed)는 §3-5-0 의 XGB 결함(전 행 양성/음성)으로 **XGB 열 무효** — 결과 파일은 `output/datagen/_backup_20261008/ds011_r1_defect/` 에 그대로 두었다.
2회차 04:07(커밋 e1eb605, 원장 `note` 에 사유)에서 **룰·kNN 행 116개의 tp/fp/fn/tn 이 1회차와 완전히 같음**을 확인했다(`identity_check`, 다른 행 0 — 모델·예측 불변 증명, 조건 ③).
아래 표는 2회차. 조정은 전혀 하지 않았다(임계·feature·게이트·kNN 참조 모두 1회차 그대로, 바뀐 것은 XGB 재학습 라운드 수뿐).

| 코드 | 룰 | G XGB | G kNN | R XGB | R kNN | 90 미만 |
|---|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | — |
| `SPOOF_BASE_STATION` | 100.0 (100.0) | **18.4** (24.6) | **18.4** (24.6) | **18.4** (24.6) | **18.4** (24.6) | XGBG, kNNG, XGBR, kNNR |
| `SLOT_FLOOD` | 90.9 (93.7) | 99.6 (99.6) | **84.8** (89.4) | 93.2 (95.1) | **72.0** (81.0) | kNNG, kNNR |
| `GHOST_FLEET` | 91.5 (91.5) | **86.4** (86.1) | 99.5 (99.5) | 93.8 (93.8) | 96.0 (96.0) | XGBG |
| `INTERROGATION_FLOOD` | 91.5 (92.3) | **80.4** (85.5) | **80.4** (85.5) | **89.4** (91.3) | **80.2** (85.2) | XGBG, kNNG, XGBR, kNNR |
| `SPOOF_POSITION_RSSI` | **76.9** (58.0) | 94.8 (94.8) | 98.6 (98.4) | **89.3** (78.6) | 91.5 (90.4) | 룰, XGBR |
| `SPOOF_STATIC_DATA` | 98.6 (98.6) | 100.0 (100.0) | 100.0 (100.0) | 98.6 (98.6) | 98.3 (98.3) | — |
| `ON_LAND` | 91.4 (93.8) | 98.1 (98.7) | 99.1 (98.6) | 92.6 (94.8) | 92.5 (94.5) | — |
| `SLOT_RESELECT_OUT_OF_SI` | 98.5 (95.3) | 90.3 (83.3) | **78.2** (75.3) | **89.0** (77.7) | **81.5** (76.0) | kNNG, XGBR, kNNR |
| `SLOT_SYNC_OFFSET_DIST` | **85.3** (90.0) | 91.6 (95.1) | **82.6** (85.7) | 91.9 (95.2) | **86.6** (88.9) | 룰, kNNG, kNNR |
| `TIMEOUT_DIST_BAD` | **51.2** (51.5) | **55.8** (55.6) | **46.2** (46.0) | **51.2** (51.5) | **49.7** (48.4) | 룰, XGBG, kNNG, XGBR, kNNR |
| `RI_DIST_BAD` | 93.5 (93.9) | 97.1 (96.1) | 93.0 (93.6) | 93.9 (93.8) | **74.7** (66.9) | kNNR |
| `SPOOF_BASE_STATION:FOREIGN` | 100.0 (100.0) | **14.7** (19.4) | 100.0 (100.0) | **14.7** (19.4) | 100.0 (100.0) | XGBG, XGBR |
| `UNAUTH_ASSIGNMENT` | 100.0 (100.0) | 93.3 (93.3) | 100.0 (100.0) | 93.3 (93.3) | 100.0 (100.0) | — |
| `UNAUTH_CHANNEL_MGMT` | 100.0 (100.0) | 95.4 (95.4) | 100.0 (100.0) | 95.4 (95.4) | 100.0 (100.0) | — |
| `UNAUTH_RESERVATION` | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | 100.0 (100.0) | — |
| `SPOOF_CLONE` | **84.6** (89.7) | 97.8 (98.4) | 99.1 (99.2) | **75.0** (83.0) | **87.3** (91.0) | 룰, XGBR, kNNR |
| `SPOOF_TELEPORT` | **84.2** (88.5) | **52.3** (60.7) | 96.4 (91.9) | **53.3** (62.5) | **86.8** (86.4) | 룰, XGBG, XGBR, kNNR |
| `CH_ALTERNATION_FAIL` | 95.2 (94.5) | 93.8 (93.0) | **83.6** (82.1) | 95.2 (94.5) | **89.0** (86.5) | kNNG, kNNR |
| `RI_DIST_SLOW` | **35.7** (48.1) | **78.1** (73.6) | **55.9** (56.2) | **53.7** (54.8) | **50.1** (51.1) | 룰, XGBG, kNNG, XGBR, kNNR |
| `RI_TOO_FAST` | **3.7** (3.4) | 97.2 (96.1) | 93.0 (93.6) | **0.0** (0.0) | **3.0** (2.8) | 룰, XGBR, kNNR |
| `RI_INTERVAL_BAD` | **0.0** (0.0) | **42.2** (55.1) | **46.9** (54.2) | — | — | 룰, XGBG, kNNG |
| `RI_UNDER_REPORT` | **0.0** (0.0) | **81.9** (79.7) | **55.9** (56.2) | — | — | 룰, XGBG, kNNG |
| `SLOT_NUM_MISMATCH` | **18.5** (24.2) | **72.0** (82.5) | **50.1** (64.0) | **18.2** (23.8) | **13.2** (18.9) | 룰, XGBG, kNNG, XGBR, kNNR |
| `SLOT_NUM_OFFSET_SYNC` | **76.0** (76.4) | 91.6 (95.1) | **82.6** (85.7) | **80.0** (86.0) | **45.8** (64.3) | 룰, kNNG, XGBR, kNNR |
| `TIMEOUT_NOT_DECREMENTED` | — | **87.3** (89.3) | 94.0 (91.3) | — | — | XGBG |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | **0.0** (0.0) | **55.8** (54.9) | **46.2** (46.0) | — | — | 룰, XGBG, kNNG |
| `INTRUSION_OFFENSE` | **0.0** (0.0) | **2.9** (4.8) | **0.9** (1.0) | — | — | 룰, XGBG, kNNG |
| `FATDMA_INTRUSION` | **0.1** (0.5) | **51.2** (56.8) | **2.3** (2.4) | **0.0** (0.0) | **0.3** (0.4) | 룰, XGBG, kNNG, XGBR, kNNR |
| **평균** | **66.7** | **76.6** | **75.4** | **70.0** | **71.5** | |

채점 원장: {'eval_truth': 'ds_011', 'count': 2, 'log': 'eval_scoring_log.jsonl'} · 정식 행 291008 배 911 · 전체배 행 451342 배 1295

- 29코드 × 5열 = 145칸 중 90 이상 **86칸**(59%). 다섯 열 모두 90 이상인 코드 **6개**(UNAUTH_BASE_STATION · SPOOF_STATIC_DATA · ON_LAND · UNAUTH_ASSIGNMENT · UNAUTH_CHANNEL_MGMT · UNAUTH_RESERVATION).
  G 기준(룰·G XGB·G kNN 셋) 모두 90 이상: 위 6 + SLOT_FLOOD 빼고… = **7개**(GHOST_FLEET 은 G XGB 86.4). 코드별 이유는 §5.
- 평가 가족 60% 로 잘라도 코드별 정식 양성 배가 20척 미만인 코드(SPOOF_BASE_STATION 7, SPOOF_CLONE 21 …)는 §1-4 표대로 "거칠게 읽힘" — 배 한 척이 F1 을 5~15p 움직인다.
- 전체배 괄호값이 정식보다 높은 칸(SLOT_FLOOD kNN 84.8→89.4, SLOT_NUM_MISMATCH XGB 72.0→82.5 등)은 학습쪽 가족(A)의 ds_011 복제본을 모델이 더 잘 맞힌다는 뜻 — **외운 몫**이 그만큼이다. 반대로 낮아지는 칸(SPOOF_POSITION_RSSI 룰 76.9→58.0)은 룰이 A 가족 배에서 더 틀린다는 것뿐(룰은 학습이 없다).
- 1회차(무효) XGB 열 평균은 G 43.0 · R 27.8 이었다 — 참고로만.


## 5. 90 미만 코드마다 이유와 필요한 것 (§0)

어떻게 봤나: 2회차 예측 parquet(`pred_ds011_G|R.parquet`)과 ds_011 표를 정식 행(B+F)에서 코드·모델별로 **배 단위 tp/fp/fn** 으로 세고
(순수 FP 배 = 정답 0인데 양성 예측, 정답 배 안 FP = 라벨 안 붙은 행에 양성, FN 배), 위 배들의 행과 feature 를 직접 봤다
(스크래치 `wrong_ships.py`, 수치는 모두 ds_011 정식 행). ds_011 을 보고 **아무것도 고치지 않았다** — 아래는 설명과 다음 할 일이다.

**먼저 알아야 할 사실 두 가지**

1. **정답 라벨이 완전히 같은 코드 쌍 4개** — 생성기가 한 고장에 두 코드를 같은 행에 붙인다(학습표·ds_011 모두 둘 다/한쪽만 = 0행):
   `RI_DIST_SLOW` = `RI_UNDER_REPORT` · `TIMEOUT_DIST_BAD` = `TIMEOUT_REINIT_OUT_OF_RANGE` · `SLOT_SYNC_OFFSET_DIST` = `SLOT_NUM_OFFSET_SYNC` · `RI_TOO_FAST` = `RI_DIST_BAD`.
   G 모델에게 두 코드는 같은 문제라 kNN 은 아예 같은 값이 나오고(같은 표 위 같은 투표), XGB 는 feature 목록 차이만큼만 다르다. 룰은 서로 다른 조건을 보므로 값이 갈린다.
   → 보고서에서 쌍의 한쪽만 올라가는 일은 없고, "필요한 것"도 한 번만 적는다.
2. **버전 R 은 룰 판정을 목표로 배우므로 정답 기준 F1 은 룰의 한계를 물려받는다.** R 열이 룰 값과 거의 같으면(TIMEOUT_DIST_BAD 51.2 = 룰 51.2, RI_TOO_FAST 0.0 ≈ 룰 3.7)
   그건 "룰을 잘 따라 했다"는 뜻이고(§3-5-1 의 R 자기 목표 F1 참조), 룰보다 훨씬 낮으면(SLOT_NUM_MISMATCH R XGB 18.2 vs 룰 18.5 — 같음, FATDMA R XGB 0.0) 룰 판정 자체가 feature 로 재현이 안 되는 것.

### 5-1. 라벨 배치가 원인 (모델이 볼 수 있는 행과 라벨이 붙은 행이 다름)

| 코드 | 90 미만 | 데이터로 본 이유 | 필요한 것 |
|---|---|---|---|
| `SPOOF_BASE_STATION` | XGB·kNN G/R 전부 **18.4** | 정답 배 7척 중 합성 기지국 5척(4410xxx)은 전 행 라벨, **정식 기지국 2척(4400103·4403103, 화이트리스트)은 5,368·6,290행 중 98·176행만 라벨**(사칭 송신 순간만). 네 모델 모두 이 두 배의 **전 행**을 양성으로 찍어 FP 11,384행 = F1 18.4(FN 0). 학습 벌 4개에서 사칭당한 기지국은 전부 "전 행이 사칭"(4403102·4410xxx)이라 **"정식 국에 섞여 들어온 사칭 행"을 본 적이 없다**. 그런데 행 단위로는 구분이 된다 — 라벨 행은 `station_pos_km` 1.3~2.1 km(비라벨 0), `rssi_resid` +4~5 dB(비라벨 0~−1), `m20_layout_share` 0(비라벨 0.09~0.11). | 학습 벌에 "정식 국 사칭(일부 행)" 시나리오가 있어야 한다(생성기 시드 문제 — ds_011 에만 나왔다). 그때까지는 기지국 코드의 feature 에서 배 단위 상수(`wl_listed`·`mmsi_base_fmt`)보다 행 단위(`station_pos_km`·`rssi_resid`)가 이기도록 하는 수밖에 없는데, 지금 학습표로는 근거가 없다. |
| `SPOOF_BASE_STATION:FOREIGN` | XGB G/R **14.7** (kNN 100) | FP 11,658행 = 위 두 정식 국의 전 행. FOREIGN 손 목록 7개(`mmsi_base_fmt`·`wl_listed`·`wl_adjacent`·`mt_*`)엔 **외국 MID 를 보는 feature 가 없고**(kNN 60개 합집합엔 `mid_korea` 가 있어 100), 학습 벌의 사칭 국이 전부 화이트리스트 MMSI 형식이라 "기지국 형식 + 목록 있음 → 사칭"으로 외웠다. | FOREIGN 손 목록에 `mid_korea`·`callsign_foreign_kr` 추가(코드 정의가 "외국 MID 사칭"이므로 근거 있음) — ds_011 보고 고치는 게 되니 다음 회차 valid/OOF 로 확인 뒤. |
| `INTERROGATION_FLOOD` | XGB G **80.4** · kNN G/R 80 · XGB R 89.4 | FN 3,320행이 전부 **정식 기지국 2척(4403103·4400103)의 Msg 4·7·13**(1,069·1,135·1,110행) — 공격 질의에 **응답한 국의 행에 붙은 피해자 라벨**(feature 주석 "공격이 태운 응답 슬롯도 라벨"). 질의 행(Msg 6·10·12, 공격자 16척)은 6,844/6,855 맞힘. 응답 행에는 질의 feature(`query_in_frame` 0·`mt_query` 0)가 없다. Msg 15 는 표에 0행(적재 대상 아님). | 피해자(응답 국) 라벨을 이 코드에서 뺄지, 아니면 "같은 프레임에 질의 홍수가 있었나" 같은 응답 쪽 feature 를 둘지 결정(라벨 정의 문제). |
| `TIMEOUT_DIST_BAD` = `TIMEOUT_REINIT_OUT_OF_RANGE` | 룰 51 · XGB 56 · kNN 46 (G/R) | §3-3 그대로: 고장 배 20척의 **같은 구간 행이 물리적으로 같은데 79% 가 비라벨** — XGB FP 3,119행 중 3,115행이 정답 배 안(순수 FP 배 1척 4행), FN 은 81행뿐. 즉 모델은 고장 배·구간을 다 찾고 라벨만 못 맞춘다. 룰도 같은 모양(FP 2,286행이 정답 배 안). kNN 은 여기에 순수 FP 54척(281행)이 더 붙는다. | 라벨을 구간 전체로 넓히거나(time-out 재초기화가 한 번 어긋나면 그 체인 끝까지), 평가를 배·구간 단위로. 라벨 정의 결정 사항. |
| `SPOOF_TELEPORT` | XGB G/R **52** · kNN R 86.8 · 룰 84.2 | XGB FP 2,079행 중 **2,070행이 정답 배 안**(순수 FP 2척 9행) — 순간이동 뒤 돌아온 배의 Msg 1 을 계속 양성으로(라벨은 점프 행과 복귀 Msg 5 에만). kNN G 는 96.4 로 라벨 모양을 더 잘 따른다. 룰의 FP 367행은 SPOOF_CLONE 배 2척(441485000·440265667: 복제본 위치가 튀는 걸 순간이동으로). | XGB 손 목록에 "직전 점프로부터 몇 행 지났나" 류 복귀 feature(지금은 `step_km`·`implied_kn` 창 20) — 다음 회차 OOF 로. 룰 쪽은 복제·순간이동 우선순위(둘 다 켜지면 복제) 결정. |
| `SLOT_RESELECT_OUT_OF_SI` | kNN G **78.2** · R 81.5 · XGB R 89.0 | FN 의 2/3 가 **다중 고장 배 2척**(440002030: 재선택 327 + time-out 315 + 순간이동 102 · 440534536: 재선택 165 + time-out 160 + 슬롯 번호 115) — 한 배에 고장 3~4개가 겹쳐 재선택 행이 time-out 행과 같은 모양. kNN 순수 FP 11척 164행은 이웃이 재선택 배인 정상 배. | 다중 고장 배를 학습 벌에 더 넣거나 평가에서 분리. XGB G 는 90.3 으로 넘는다. |

### 5-2. kNN 의 Unknown 관문·공유 공간이 원인

| 코드 | 90 미만 | 데이터로 본 이유 | 필요한 것 |
|---|---|---|---|
| `SLOT_FLOOD` | kNN G **84.8** · R 72.0 (XGB G 99.6·R 93.2·룰 90.9) | FN 10,328행 중 **홍수 배 2척이 통째로**(440319740 3,979행 · 477550900 2,062행) — 두 배의 행 **99.2%·99.7% 가 Unknown**(관문 p99 = 0.200 밖, 투표는 0.94·0.39 로 양성이었음). 홍수 배는 `frame_n_reports` 356~374(정상 4)로 참조 집합과 멀어 관문이 통째로 버린다. | 관문을 코드별로 두거나 "투표가 높으면 Unknown 이어도 양성" 규칙 — 조정이라 다음 회차 OOF 로. |
| `CH_ALTERNATION_FAIL` | kNN G **83.6** · R 89.0 (XGB 93.8~95.2·룰 95.2) | 순수 FP 109척 983행 — 절반이 **과속 보고 배 1척**(441860138, RI_TOO_FAST 4,057행)의 516행. 이 배의 채널 feature 는 정상(`single_ch_run` 0·`mmsi_chA_share` 0.50)인데 60개 공유 공간에서 과속 행의 이웃이 채널 고장 배 행이었다. 코드별 feature 를 쓰는 XGB 는 문제없다. | kNN 을 코드군별 공간으로 나누거나(지금은 29코드 한 공간) 이 코드는 XGB 로. |
| `RI_DIST_SLOW` = `RI_UNDER_REPORT` | 룰 36/0 · XGB G 78/82 · kNN 56 · R 54/50 | **룰**: 라벨 배 36척 중 SNR 중앙 25 이하 18척은 룰 적중 0(룰은 SNR 이 높아야 "유실 아님 = 과소 보고"로 본다 — §3-3) → FN 1,662행. `RI_UNDER_REPORT` 는 룰에 없다(0). **XGB G**: FP 581행 중 562행이 정답 0인 42척 — `ri_slow_rate_60` 0.98 인 느린 정상 배(정박·저속), FN 은 SNR 낮은 배(440406750·440140234 전부 놓침). **kNN** 순수 FP 174척 1,139행(느린 정상 배 전부가 이웃). | 유실과 과소 보고를 가르는 건 SNR 뿐이라 **SNR 낮은 배에서는 원리상 못 가른다**. 라벨을 "수신소가 들을 수 있었던 행"으로 제한하거나 SNR 하한을 라벨 조건에 넣는 결정 필요. |
| `RI_INTERVAL_BAD` | 룰 0 · XGB G **42** · kNN G 47 | **룰** 적중 0(위협 엔진 RI_INTERVAL_BAD 는 7행 FP 뿐 — Table 1 간격 위반을 못 잡는 조건, §3-3). **XGB** FP 1,742행 중 1,705행이 정답 0인 55척 — 대부분 `RI_DIST_SLOW` 배(441453181·440410267·440714100·441987232·441417273…): 느린 보고와 "간격 나쁨"이 같은 feature(`ri_p10_ratio_10`·`ri_slow_rate_60`)로 보인다. FN 1,148행 중 970행이 한 배(440200113, 1,022행 중 52행만 적중). | 두 코드의 정의 차이(간격이 Table 1 과 다름 vs 느림)를 feature 로 쓰려면 "기대 간격 대비 비율의 부호·크기"가 따로 있어야 한다(`ri_p10_ratio_10` 은 크기만). 라벨 정의가 겹치는지 생성기 쪽 확인. |
| `SLOT_NUM_MISMATCH` | 룰 **18.5** · XGB G 72 · kNN 50 · R 18/13 | **룰** FP 10,570행 중 10,465행이 **SLOT_FLOOD 배 10척**(홍수 배의 슬롯 번호가 당연히 어긋남) — 룰은 홍수와 번호 불일치를 구분 안 한다. **XGB G** FP 840행이 정답 0인 6척 — 전부 `SLOT_SYNC_OFFSET_DIST` 배(440804412·440713754·440326761…: 동기 오프셋 고장의 슬롯 번호도 어긋나 보임). **R** 은 룰의 홍수 FP 를 그대로 배운다(R XGB 순수 FP 613척 — 룰 판정을 feature 로 재현 못 해 OOF 51±22). | 코드 정의에 우선순위(홍수 > 동기 오프셋 > 번호 불일치)를 두고 라벨·룰 모두 그 순서로. |
| `SLOT_SYNC_OFFSET_DIST` = `SLOT_NUM_OFFSET_SYNC` | 룰 85/76 · kNN 83 · R kNN 87/46 · R XGB 80 | 룰 FP 589행 중 496행이 **다중 고장 배 1척**(440534536) · 룰 FN 12척(완전 놓침 12척, 657행)은 오프셋이 룰 문턱 아래인 배(`SLOT_NUM_OFFSET_SYNC` 룰은 3,061행 FN). kNN FN 1,234행 중 368행은 1척(440120270)을 통째로 놓침(Unknown). XGB G 는 91.6. | 룰 문턱은 근거 없이 못 내린다(동결 룰베이스 아님, 위협 엔진 — 표준 근거 필요). kNN 은 5-2 SLOT_FLOOD 와 같은 관문 문제. |

### 5-3. 단일 수신소 · 동결 룰 설계가 원인

| 코드 | 90 미만 | 데이터로 본 이유 | 필요한 것 |
|---|---|---|---|
| `INTRUSION_OFFENSE` | 룰 0 · XGB **2.9** · kNN 0.9 | §3-3 그대로: 침범은 **피해자(슬롯 임자) 선언을 같은 프레임에서 봐야** 아는데 수신소 1 에선 같은 프레임 0%, 피해자 선언 자체가 보이는 행 10%. XGB FN 689행(완전 놓침 19/23척), FP 372행은 정상 배 77척의 우연 겹침. 룰(동결)은 23척 전부 놓침. | 수신소 2곳 이상(여수 site 7·8 합치기)이나 생성기 측 "피해자 선언" 메시지. 지금 데이터로는 원리상 불가. |
| `FATDMA_INTRUSION` | 룰 **0.1** · XGB G 51 · kNN 2 · R 0 | **룰**(동결) FP 9,573행 — 480척(아무 라벨 없는 배 233척 3,777행): 동결 룰이 Msg 20 offset 을 절대 슬롯으로 봐 사칭 국의 가짜 예약까지 자리로 친다(ml-unify CHANGES §7). **XGB G**: 3회차 feature(정식 국 예약만)로 11.5→51 까지 왔으나 FN 315행 — 양성 670행 중 **Msg 20 을 수신소가 못 받은 예약 자리(42%)** 는 feature 가 0. **kNN** 은 60개 공간에서 FATDMA 행이 정상 행과 섞여 2.3. R 은 룰 FP 를 따라 하려다 0. | 예약표를 수신소가 받은 Msg 20 이 아니라 **생성기/운영 예약 원장**에서 받아야 한다(실운영은 그렇게 한다). 동결 룰 수정은 금지. |
| `RI_TOO_FAST` (= `RI_DIST_BAD`) | 룰 **3.7** · R XGB 0 · R kNN 3 (G XGB 97·kNN 93) | 룰 FP 29,140행 중 **28,736행이 SLOT_FLOOD 배 19척**(홍수 = 당연히 너무 빠름), FN 21,780행은 라벨 배 17척의 구간 전체 중 룰이 첫 간격 위반만 찍는 행. `RI_DIST_BAD`(같은 라벨)는 룰 93.5 — 룰 둘의 조건이 달라 한쪽만 맞는다. R 은 그 룰을 배운 것. | 룰 RI_TOO_FAST 에 홍수 배제·구간 확장은 "문턱 근거" 문제가 아니라 설계 — 위협 엔진 수정 금지라 두었다. 보고용으로는 `RI_DIST_BAD` 를 쓰면 된다(같은 라벨). |
| `SPOOF_POSITION_RSSI` | 룰 **76.9** · R XGB 89.3 | 룰 FP 841행이 정답 0인 7척(440401790 296행·440714100 288행…) — RSSI 잔차가 큰 정상 배(먼 거리·낮은 SNR). 룰 FN 9척(완전 놓침, 전부 F = 사칭 송신기 356행)은 잔차가 문턱 안. G 모델은 94.8·98.6 으로 넘는다. | 룰 문턱(잔차 z) 근거는 표준에 없고 실해역 분포뿐이라 손대지 않았다. ML 로 대체되는 코드. |
| `SPOOF_CLONE` | 룰 **84.6** · R XGB 75 · R kNN 87 | 룰 FN 1,139행 = **6척 완전 놓침**(413564860·441520000·440009501·441485000·440265667·…): 복제본과 원본이 같은 순간 양쪽에서 보이지 않는 배(수신소 1 이 한쪽만 들음). 룰 FP 0. G 모델 97.8·99.1. | 수신소 2곳. ML 로 대체. |
| `GHOST_FLEET` | XGB G **86.4** (kNN 99.5·룰 91.5) | FN 161행 = **가짜 주체 9척 완전 놓침**(F 무리, 17~23행짜리 짧은 유령: 440976265·440884260…) — `residency_min`·`birth_crowd` 창이 차기 전에 끝나는 배. FP 160행은 B 3척(441778928 100/105행: 새로 나타난 정상 배). | 짧은 유령용 feature(첫 n행 내 동시 출현 수) — 다음 회차 OOF 로. |
| `TIMEOUT_NOT_DECREMENTED` | XGB G **87.3** (kNN 94) | FP 1,344행 중 1,222행이 정답 0인 151척(477550900 154행·440240294 103행…: 홍수·복제 배의 time-out 이 줄지 않는 것처럼 보임). FN 33행. | 홍수 배 제외 조건(§5-2 SLOT_NUM_MISMATCH 와 같은 우선순위 문제). |
| `RI_DIST_BAD` | R kNN **74.7** | R 목표(룰 RI_DIST_BAD)의 FN 8,230행 중 4,622행이 1척(620800467) — 룰이 찍은 행 5,165 중 543 만 이웃 투표로 재현. G 는 93~97. | — (G 로 대체) |

### 5-4. 90 넘은 코드 (참고)

다섯 열 모두 90 이상: `UNAUTH_BASE_STATION` · `SPOOF_STATIC_DATA` · `ON_LAND` · `UNAUTH_ASSIGNMENT`(XGB 93.3) · `UNAUTH_CHANNEL_MGMT`(XGB 95.4) · `UNAUTH_RESERVATION`.
G 셋(룰·XGB·kNN) 기준으로는 여기에 `SLOT_FLOOD`(룰 90.9·XGB 99.6, kNN 84.8 만 관문) · `RI_DIST_BAD` · `SPOOF_STATIC_DATA` 가 더 들어간다.

## 6. 거리 공식 비교 (§1 (c)-9)

`compare_knn_metrics.py --fresh`(학습 `ml_table_train` · 평가 `ml_table_ds011` 정식 B+F, 04:33~05:15) — 6종 공식을 **같은 feature·같은 k7·같은 관문 규칙(valid 정상 p99)** 으로
학습표의 train 행만 참조로 다시 만들어 ds_011 에 댄 것. §4 의 최종 kNN(전 가족 재학습 참조, cosine)과는 참조 집합이 달라 숫자가 §4 보다 낮다 — **공식끼리 비교용**이다.
`output/datagen/knn_metric_compare.json`, 콘솔 📐 탭.

| 버전 · 모드 | 유클리드 | 맨해튼 | 체비쇼프 | **코사인** | 마할라노비스 | NCA |
|---|---|---|---|---|---|---|
| G gated 평균 F1 | 62.5 | 61.6 | 59.3 | **68.5** | 62.6 | 50.2 |
| G ungated 평균 F1 | 65.9 | 66.3 | 63.9 | 65.6 | 65.6 | 50.3 |
| G macro F1(위반·정상, gated) | 80.9 | 80.4 | 79.3 | **83.9** | 80.9 | 74.7 |
| G Unknown 비율 | 15.1 | 15.1 | 15.3 | **11.1** | 17.7 | 17.7 |
| R gated 평균 F1 | 65.6 | 67.2 | 62.8 | **72.9** | 65.5 | 57.6 |
| R ungated 평균 F1 | 68.6 | 69.4 | 67.5 | 68.6 | 68.3 | 60.9 |
| R Unknown 비율 | 14.5 | 13.1 | 13.6 | **9.4** | 17.6 | 11.7 |
| 소요(초, G/R) | 38/36 | 251/228 | 315/292 | 534/487 | 38/37 | 651/335 |

- **코사인이 관문을 켠 상태에서 가장 좋고(G 68.5 · R 72.9) Unknown 도 가장 적다(11.1 · 9.4%)** — §3-4 의 4겹 OOF 결론(euclid 71.3 → cosine 72.4, Unknown 6.9 → 3.6%)과 같은 방향. 관문을 끄면 맨해튼이 0.7p 앞서지만 관문 없는 kNN 은 계약(§3 Unknown 비율)에 못 쓴다.
- NCA 는 어느 모드에서도 10p 이상 뒤진다(학습 시간도 가장 김). 마할라노비스는 유클리드와 같고 Unknown 만 는다.
- 코드별로는 공식이 바꾸는 게 아니다: SPOOF_BASE_STATION 18.4(전 공식 동일 — §5-1 라벨 배치), RI_TOO_FAST·RI_DIST_SLOW·SLOT_NUM_MISMATCH·FATDMA 는 전 공식 10 이하(R). 공식 차이는 SLOT_FLOOD(79~95)·RI_DIST_BAD(21~60)·SLOT_RESELECT(79~91)에서 난다.


## 7. 콘솔 (§1 (d))

바뀐 것(커밋 589fedb·4c75157): `risk.py` DATASETS 에 **ds_011** 을 맨 앞("생성 데이터 ds_011 (평가 — 학습 ds_007~010)"), `TRUTH_DATASETS` 로 정답 있는 벌 일반화 ·
`app.py` `_band(meta)` 가 `/api/compare`·`/api/knn_metrics` 에 띠(`band.text`)를 붙임 · `index.html` 📊 머리에 띠, F1 칸 아래 **"전체배"** 집계(`r.all_ships`), 거리 공식 탭도 띠 ·
`risk.js` 생성 벌 문구 일반화 · RUN_COMMANDS 에 A2 순서.

확인(임시 :8799, 2026-10-09 04:35, 최종 model_compare·pred·risk_map 으로):

| 탭 | 확인 방법 | 결과 |
|---|---|---|
| 📊 모델 성능 | `/api/compare?version=G` · `node tests/datagen_view/compare_render_check.js` | 띠 **"학습 ds_007·ds_008·ds_009·ds_010 · 평가 ds_011 · 시험지 채점 2회"**, 정식 911척/전체 1,295척 · G/R 모두 29/29 코드 행 · 룰베이스 9행 · F1 77칸 + 전체배 소칸 · SHAP 표 · 룰 따라 하기 표 — **전부 통과** |
| 📐 거리 공식 | `/api/knn_metrics` | 같은 띠(채점 2회). 6종 결과는 §6 |
| 🌊 위험 해역 | `/api/risk_state` · `/api/risk_summary`·`risk_map`·`risk_table` (dataset=ds_011·real × 룰·XGB·kNN × G/R) · `node tests/datagen_view/risk_render_check.js`(ds_008·real 고정) | ds_011 ready(451,342행 · 1,295척 · 위치 90%) · 29코드 격자 2,494칸 · real 격자 2,438칸 · 렌더 검사 전부 통과 |
| 📋 표 | `/api/risk_table?dataset=ds_011` · `=real` | ds_011 행에 `truth` 열(정답 있음), real 은 `truth: null` + "정답 없음" 띠 |

화면 캡처: 브라우저 도구가 `localhost:8799` 를 열지 못해(확장 쪽 오류 페이지, 셸에서는 `/` 200·60 KB) **캡처 파일은 못 남겼다** — 위 API·node 렌더 검사로 대신했다.
:8799 는 확인 뒤 내렸다.

실해역(부산 site 1, 2026-06-09 17:56 ~ 06-10 08:30, 650척 808,487행 · 동결 룰베이스 `run_rules.py --real` → `build_ml_table --real` → 예측 → `risk_map_real`) 의 29코드 판정 수 — **정답이 없으므로 수만 센다**(참고).
kNN 은 실해역 행의 **77%(G)·72%(R) 가 Unknown**(cosine 관문이 생성 벌 기준이라 실해역 분포와 멀다) — kNN 열은 그만큼 비어 있다.

실해역 표 808,487행 · 배 650 · 기간 2026-06-09 17:56 ~ 2026-06-10 08:30 · kNN Unknown G 77.4% · R 72.1%

| 코드 | 룰 행(배) | G XGB 행(배) | G kNN 행(배) | R XGB 행(배) | R kNN 행(배) |
|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| `SPOOF_BASE_STATION` | 0 (0) | 7,108 (6) | 0 (0) | 7,108 (6) | 3,127 (1) |
| `SLOT_FLOOD` | 0 (0) | 0 (0) | 1,062 (25) | 0 (0) | 1,246 (30) |
| `GHOST_FLEET` | 4 (1) | 4,967 (3) | 0 (0) | 35 (2) | 0 (0) |
| `INTERROGATION_FLOOD` | 364 (4) | 925 (6) | 904 (5) | 364 (4) | 55 (1) |
| `SPOOF_POSITION_RSSI` | 458,612 (344) | 14 (4) | 940 (68) | 8,893 (75) | 4,777 (178) |
| `SPOOF_STATIC_DATA` | 0 (0) | 5,048 (1) | 0 (0) | 0 (0) | 0 (0) |
| `ON_LAND` | 28,788 (8) | 0 (0) | 1 (1) | 0 (0) | 3 (1) |
| `SLOT_RESELECT_OUT_OF_SI` | 3,307 (71) | 3,226 (116) | 2,011 (63) | 3,572 (74) | 2,243 (66) |
| `SLOT_SYNC_OFFSET_DIST` | 192,896 (114) | 168,567 (118) | 19,725 (62) | 189,324 (126) | 27,609 (62) |
| `TIMEOUT_DIST_BAD` | 557 (3) | 927 (8) | 595 (69) | 557 (3) | 264 (40) |
| `RI_DIST_BAD` | 129,756 (52) | 149,230 (289) | 6,053 (95) | 132,281 (114) | 4,468 (39) |
| `SPOOF_BASE_STATION:FOREIGN` | 0 (0) | 7,108 (6) | 0 (0) | 7,108 (6) | 3,127 (1) |
| `UNAUTH_ASSIGNMENT` | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| `UNAUTH_CHANNEL_MGMT` | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| `UNAUTH_RESERVATION` | 0 (0) | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| `SPOOF_CLONE` | 0 (0) | 47 (2) | 13 (1) | 2 (1) | 29 (1) |
| `SPOOF_TELEPORT` | 0 (0) | 698 (15) | 1 (1) | 396 (3) | 95 (2) |
| `CH_ALTERNATION_FAIL` | 9,492 (46) | 10,673 (90) | 260 (57) | 9,492 (46) | 30 (2) |
| `RI_DIST_SLOW` | 4,278 (14) | 7,572 (70) | 1,159 (144) | 2,098 (5) | 0 (0) |
| `RI_TOO_FAST` | 122,265 (237) | 171,470 (323) | 6,053 (95) | 1,162 (98) | 1,149 (22) |
| `RI_INTERVAL_BAD` | 19,322 (399) | 1,217 (48) | 223 (51) | 0 (0) | 0 (0) |
| `RI_UNDER_REPORT` | 11,357 (131) | 771 (11) | 1,159 (144) | 0 (0) | 0 (0) |
| `SLOT_NUM_MISMATCH` | 43,165 (108) | 41,995 (139) | 997 (44) | 429,661 (549) | 7,070 (168) |
| `SLOT_NUM_OFFSET_SYNC` | 45,501 (97) | 167,622 (116) | 19,725 (62) | 51,943 (116) | 5,463 (40) |
| `TIMEOUT_NOT_DECREMENTED` | 804 (104) | 321 (32) | 319 (9) | 0 (0) | 0 (0) |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 304 (88) | 785 (7) | 595 (69) | 0 (0) | 0 (0) |
| `INTRUSION_OFFENSE` | 2,320 (177) | 55,309 (276) | 5,776 (140) | 0 (0) | 0 (0) |
| `FATDMA_INTRUSION` | 2,096 (152) | 1,120 (76) | 3,201 (71) | 363,756 (535) | 43,400 (329) |
| `SLOT_CHAIN_BAD` | 23,710 (10) | — | — | — | — |
| `INTRUSION_HABITUAL` | 464,966 (86) | — | — | — | — |
| `CH_NO_ALTERNATION` | 45,936 (4) | — | — | — | — |
| `CH_SINGLE_CHANNEL` | 3,478 (6) | — | — | — | — |

(마지막 4행은 동결 룰베이스에만 있는 코드 — ML 29코드 밖.)


## 8. 불변·회귀 · 못 한 것

**불변 확인 (2026-10-09 04:10, HEAD e1eb605 vs 출발점 bfe2e5c)**

| 항목 | 확인 방법 | 결과 |
|---|---|---|
| 엔진 본체 `engines/knn·rulebase·xgb·threat` · `core/` · `contract.py` · `run_test_eval.py` | `git diff --stat bfe2e5c HEAD -- …` | **변경 0** |
| `output/knn/homes/realsea` · `output/knn/test_eval_log.jsonl` | 수정 시각 · git status | 손대지 않음(원장 9/2 그대로) |
| 동결본 3개 · 생성기 저장소 | 읽기만(ds_009~011 `out/` 와 `known_bad_labels.json` 만 읽음) | 변경 없음 |
| 코드에 호스트·절대경로·비밀번호 | 변경 파일 grep(`password`·`192.168`·사용자 홈 경로) | 없음 — `AIS_DB_PASSWORD=_dsn["password"]` 는 `.env.local` 값을 자식 프로세스 env 로 넘기는 기존 방식 |
| `output/` · `src/aisint/data_cache` · `.claude/` 커밋 | `git diff --name-only` | 없음 |
| `src/aisint/data_cache` | 룰엔진이 지운 뒤 `data/datagen_old/data_cache_backup_20261008/`(24개)에서 복원 + 사용자 실해역 캐시 8개(`*_993290_20260731093508`) 그대로 | 32개, 내 작업 창 캐시 남김 없음 |
| 임시 콘솔 | :8799 확인 뒤 내림 · :8765 는 사용자 것 | 백그라운드 남김 없음 |
| 생성기 `--rebuild` | 쓰지 않음(누적 적재, `load_datagen.ps1 ds_009 -Force`·`ds_010 ds_011`) | — |

**못 한 것 · 다음으로 넘기는 것**

- kNN `k=11` · 관문 `p99.5` 의 4겹 교차검증(§3-4 에서 참고 sweep 만 있음) — cosine 한 조합이 64분이라 시간상 뺐다.
- 골든 테스트 본체(`tests/golden/golden_check.py`)는 mac 동결본 venv 가 필요해 못 돌렸다. 엔진 본체 diff 0 이 대신하는 근거.
- 위협 엔진 문턱(`engines/threat/rules.py THRESHOLDS`)은 건드리지 않았다 — §5 의 룰 90 미만은 모두 "라벨 배치·단일 수신소·동결 룰 설계" 문제라 문턱 근거가 없다.
- §5 의 "필요한 것" 중 생성기·라벨 쪽(한 고장 두 코드, 피해자 라벨, 사칭당한 정식 기지국 시나리오의 학습 벌 부재)은 사용자·코디네이터 결정 사항.


## 9. 커밋 (feat/datagen-viewer, 출발점 bfe2e5c)

- `57b6f4b` docs(datagen): A2 — CHANGES §4 ds_011 2회 채점 표·§5 코드별 원인(라벨 배치·kNN 관문·단일 수신소)·§7 콘솔·실해역 표·§8 불변 · RUN 재채점 사유·실해역 순서 · NEXT_SESSION ⓪-5
- `e1eb605` fix(datagen): A2 — train_ml --refit-all 재학습 라운드 = 1차 모델 트리 수(best_iteration+1 이면 쉬운 코드가 1트리 모델이 되어 전 행 양성) · compare_models --note(채점 원장 사유) · CHANGES §3-5 결함·수정·valid 3회차·OOF 대조
- `da83bed` feat(datagen): A2 — run_rules.py --real(실해역 DB 에 동결 룰베이스, --out-dir 필수) · CHANGES §3-4 4겹 OOF 표·채택 근거 · RUN 최종 명령
- `e10fdf6` feat(datagen): A2 — cv_compare.py(조합별 OOF 표) · cv_eval 겹 안 전부 결측 열 보정·학습 불가 코드 평균 제외 · train_ml/train_knn --refit-all(전 가족 재학습) · CHANGES 배 수 표·1회차 분석
- `6a65e19` feat(datagen): A2 3회차 feature(정식 국 FATDMA 예약·예약 배치 합집합·체인 첫 time-out·격자 편차 창) · 가족 4겹 교차검증 cv_eval.py · RUN/CHANGES 초안
- `589fedb` feat(datagen): A2 준비 2/2 — SHAP '더하기' 모드(배 단위 feature 제외·벌 교차표 판단) · XGB/kNN 조정 옵션 · valid 회차 표 · 채점 횟수 원장 · 콘솔 ds_011
- `4c75157` feat(datagen): A2 (a) 1/2 — 정답지 track_mmsi 보존 · 항적 가족 단위 배 무리(ship_groups.py, 평가 60%) · 5벌 학습표 합치기 · ds_011 정식/전체배 이중 집계
- (마지막) 이 문서 §6·§9 마무리 커밋
