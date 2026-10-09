# 코드 재정의 2 — ds_012~014 학습 · ds_015 평가 · 15코드 F1 ≥ 90 · 콘솔 — 변경 정리 (개발자 A2)

- 날짜: 2026-10-09 저녁 · 브랜치 `feat/datagen-viewer`(출발점 afd60cf = A1 끝) · 지시서 `2026-10-09-retrain-spec-A2.md`((d-2) 포함)
- 실행 안내 `2026-10-09-retrain-RUN.md` · 앞 단계 A1 `2026-10-09-code-redesign-CHANGES.md` · 어제 규약 `2026-10-08-retrain-CHANGES.md` · 커밋: §9

한 줄 요약 — ds_012~014 로 15코드를 재학습(항적 가족 분할 · 가족 4겹 OOF 로 XGB depth4·mcw5 · kNN 코사인 k7 + 코드별 관문 채택)하고 ds_015 를 **1회** 채점한 결과, 평균 F1 은 룰 70.5 · **G XGB 90.9(10/14 ≥ 90)** · G kNN 83.0 · R XGB 70.8 · R kNN 67.0 — 다섯 열 모두 90 은 SLOT_FLOOD·INTERROGATION_FLOOD·SPOOF_STATIC_DATA(+SPOOF_BASE_STATION 룰) 셋이고, 90 미만의 주원인은 ① TX_WEAK 라벨 입도 ② 가짜 주체 배의 부수 효과(생성기 과제) ③ 정식 국 가족 분할·kNN 공유 공간(§5). 콘솔은 ds_015·실해역 15코드(속성 필터·배지)로 바꿔 검사 4종 전부 통과(§7-2).

---

## 0. 결정·확인 (코디네이터 `ask`·status)

| 때 | 물음 | 결정 |
|---|---|---|
| 19:5x | 학습표 코드별 양성 배 30척 미만 4코드(FAST 29·OFFGRID 21·ON_LAND 25·SPOOF_BASE_STATION 1) — 가족 60% 그대로 가나, 0.5 로 내리나 | **그대로(가족 60%)** — 어제 규약과 같은 분할이라야 ds_011→ds_015 비교가 되고 조정은 가족 4겹 OOF 로 하므로 valid 수는 참고. §5 이유에 '학습 배 n척' 명기. `SPOOF_BASE_STATION` 은 ML '학습 불가(정식 국 1곳 = 배 1척, 구조적 상한)' 로 표기하고 평균·90 이상 집계에서 빼며 룰(100)만 정식 — 학습은 해 두되 결과는 참고 열에 '외운 것' |
| 적재 | 생성기 `verify.py` "국마다 70% 이상 \|잔차\| ≥ 4 dB" 1건이 네 벌 모두 실패 | B 가 CHANGES 'ds_012~015' 절에 기록한 **기존 결함**(C2 순간이동 복귀 점프 행·그 뒤 Msg 5, 벌당 34~70행, `known_bad_labels.json`) — ds_008·ds_009 선례(코디네이터 "시드 유지·코드 불변·기록만")대로 `-Force` 적재 |

## 1. 적재 · 룰 수정 · 배 무리 · 표 (지시서 (a) · (d-2) 12-4/12-5)

### 1-1. 적재 (관문 A·B)

| 벌 | 생성기 verify | 적재 행(AIS + ASM) | 관문 B (DB ↔ 정답지) | 구간(KST) |
|---|---|---|---|---|
| ds_012 | 1건 실패(기존 결함) → `-Force` | 905,922 + 312,809 | ✓ 일치 (AIS 686,736 · ASM 312,809) | 03-17 09:00 ~ 03-18 09:00 |
| ds_013 | 〃 | 843,549 + 313,416 | ✓ 일치 (633,245 · 313,416) | 03-18 09:00 ~ 03-19 09:00 |
| ds_014 | 〃 | 893,659 + 334,400 | ✓ 일치 (679,615 · 334,400) | 03-19 09:00 ~ 03-20 09:00 |
| ds_015 | 〃 | 906,126 + 365,705 | ✓ 일치 (671,847 · 365,705) | 03-20 09:00 ~ 03-21 09:00 |

적재 전 DB 7,873,560행(02-12 ~ 03-17) → 적재 후 11,422,816행(busan_station 8,065,034 · kmou 3,037,297, 02-12 09:00 ~ 03-21 09:00). `--rebuild` 안 씀.
정답지 `output/datagen/truth/ds_01x.parquet` 에 `track_mmsi`·새 라벨 7종(`NAV_INPUT_INVALID:*`·`TX_WEAK`·`POSITION_ABSENT`·`POSITION_FROZEN`)이 그대로 들어온다 —
`to_txt.py`·`verify_load.py` 수정 0(라벨은 문자열로만 다룬다).

### 1-2. 코디네이터 지시 3건 (status 답, 19:3x) — 룰 수정 허용 범위를 12-4 외 두 가지로 넓힘

| # | 지시 | 구현 | 전후 |
|---|---|---|---|
| ① | `TX_WEAK` 는 **배의 속성** — 조건(칸 2곳·2.5 SE·지속)을 만족한 배의 위치 보고 행 전부에 `slow_kind=TX_WEAK` | `rules.report_rate_slow`: `k_tx = d.mmsi.isin(txweak_ships)`(창 무관) · ENV_LOSS/CONFIRMED/UNKNOWN 은 `~k_tx` | ds_012: 룰 TX_WEAK 53행(창 안) → **3,949행(8척, 배 단위)** · 정답 TX_WEAK 12,270행(A+F 14척) — 룰은 여전히 정답의 1/3(§5 ① 라벨 입도) |
| ② | 정답 보정 — `POS_DEFAULT` 라벨이 공칭 3배 넘게 이어진 구간은 정답에도 `SPOOF_POSITION_RSSI(ABSENT)` 를 함께(가족 다른 코드 공존) | `build_ml_table._add_absent_for_pos_default`(별칭 단계, 룰 출력 아님): 같은 (수신소, 배) POS_DEFAULT 위치 보고 연속 구간(30 분 안) 길이 > 3 × 공칭(table1_nominal 구간 중앙값) | 행 수 §1-3 표 |
| ③ | 가짜 송신기(SPOOF_STATIC/RSSI 배)의 통신상태가 안 줄어 `NOT_DECREMENTED` 오탐 8,236행 — 룰은 그대로, **생성기 과제**(가짜 송신기도 SOTDMA 카운트다운 정상처럼) | `compare_models` 에 `b_only`(평가 가족 B 만 = 가짜 주체 F 제외) 집계 추가 → §5 참고 열 | §4·§5 |

### 1-3. 배 무리 — 항적 가족 (`ship_groups.py --train ds_012,ds_013,ds_014 --eval ds_015 --unit family --eval-share 0.6`)

- 네 벌은 각 1,809~1,836척(합성 1,244~1,259) — 시드 항적 492척의 회전·이동본이라 **ds_015 의 실측·합성 배는 전부 학습 벌의 가족에 속한다**(어제와 같은 구조).
  공유 가족 480: **A 198 / B 282**(희귀 라벨부터 md5 순서, B 비율 0.6) · 학습 벌에만 595 · 평가 벌에만(F, 가짜 주체) 192.

| 벌 | 배(MMSI) | 합성 | A | B | F | 표에 남김 |
|---|---|---|---|---|---|---|
| ds_012 | 1,830 | 1,259 | 873 | 957 | 0 | 873 (A+F) |
| ds_013 | 1,809 | 1,244 | 818 | 991 | 0 | 818 |
| ds_014 | 1,832 | 1,255 | 864 | 968 | 0 | 864 |
| ds_015 | 1,836 | 1,259 | 653 | 991 | 192 | **1,183 (B+F)** — 표에는 A 도 넣고 채점만 B+F |

(수신소 1·2 VDM 기준 배 수. 표는 수신소 1 행만이라 아래 §1-4 의 배 수가 더 작다.)

### 1-4. 표 (`build_ml_table.py --groups` → `merge_ml_tables.py`) · 코드별 양성 배 수

| 표 | 행 | 배 | 가족 | 비고 |
|---|---|---|---|---|
| ml_table_ds012 | 281,486 | 745 | 366 | A+F · 정답지 조인 100% · 정답 보정: NOT_DEC 앞 행 936행 뗌 · **POS_DEFAULT 지속 → ABSENT 10,889행(36척)** |
| ml_table_ds013 | 236,609 | 711 | 358 | 〃 · 1,103행 · 13,085행(33척) |
| ml_table_ds014 | 280,127 | 757 | 368 | 〃 · 1,270행 · 8,637행(34척) |
| **ml_table_train** (012~014 합침) | **798,222** | train 1,511 / valid 490 | train 566 / valid 192 | 가족 단위 재분할(희귀 라벨부터·시드 42) · 벌별 train/valid 배 012 559/186 · 013 540/171 · 014 571/186 |
| ml_table_xval (벌 교차) | 411,903 | train 759 / valid 341 | 304 / 173 | train = X 가족 ∩ ds_012+013 · valid = Y 가족 ∩ ds_014 — feature 더하기 판단용 |
| ml_table_ds015 (평가) | 620,490 | 1,537 (정식 B+F 1,001 · 397,609행) | | A·B·F 전부 · 정답 보정 14,378행(35척) ABSENT 추가 |

feature 148(A1 사전 그대로) · 정답 `y_truth__<15코드>` + `truth_<속성>` + `truth_env_loss_n` · 룰 `y_rule__<15코드>` + `rule_<속성>` + `code_primary`.
동결 룰베이스 참고 열(`y_rule__<EVENT9>`·`hold_*`·`rule_seen`)은 룰베이스 4벌이 끝난 뒤 `attach_rules`(= `build_ml_table.attach_rulebase`)로 붙였다(§1-1-b).

**코드별 양성 배 수 — train / valid / eval** (수신소 1 수신 주체. eval 정식 = ds_015 의 B+F, 전체 = A 포함 참고)

| 코드 | train 배 | valid 배 | eval 정식(B+F) 배 | eval 전체 배 | 벌별 train 배 012/013/014 | 비고 |
|---|---|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 290 | 97 | 133 | 136 | 131/131/131 |  |
| `SPOOF_BASE_STATION` | 1 | 0 | 2 | 3 | 1/1/1 | 거칠게 읽힘(<20) · train <30 · 구조적 상한(정식 국 3곳) — ML 학습 불가 표기 |
| `SLOT_FLOOD` | 35 | 7 | 27 | 42 | 14/12/16 |  |
| `INTERROGATION_FLOOD` | 35 | 15 | 19 | 32 | 17/13/20 | 거칠게 읽힘(<20) |
| `REPORT_RATE_FAST` | 29 | 12 | 20 | 35 | 17/16/8 | train <30 |
| `REPORT_INTERVAL_OFFGRID` | 21 | 10 | 16 | 31 | 7/11/14 | 거칠게 읽힘(<20) · train <30 |
| `REPORT_RATE_SLOW` | 72 | 18 | 47 | 61 | 25/32/33 |  |
| `NAV_INPUT_INVALID` | 121 | 40 | 91 | 139 | 58/52/54 |  |
| `SPOOF_POSITION_RSSI` | 132 | 40 | 73 | 98 | 55/59/59 |  |
| `SPOOF_POSITION_JUMP` | 78 | 29 | 60 | 101 | 40/30/40 |  |
| `SPOOF_STATIC_DATA` | 71 | 25 | 32 | 32 | 32/32/32 |  |
| `ON_LAND` | 25 | 8 | 23 | 34 | 10/12/11 | train <30 |
| `CH_ALTERNATION_FAIL` | 32 | 9 | 18 | 30 | 11/16/15 | 거칠게 읽힘(<20) |
| `SLOT_MAP_VIOLATION` | 116 | 40 | 102 | 164 | 50/53/56 |  |
| `SLOT_TIMEOUT_BAD` | 42 | 14 | 32 | 47 | 15/19/22 |  |

train 30척 미만: `REPORT_RATE_FAST` 29 · `REPORT_INTERVAL_OFFGRID` 21 · `ON_LAND` 25 · `SPOOF_BASE_STATION` 1(구조적). 어젯밤(19~28척)과 같은 상황 — 코디네이터 답 §0.
eval 정식 20척 미만(거칠게 읽힘, 배 1척 ≈ 3~6%p): INTERROGATION_FLOOD 19 · OFFGRID 16 · CH_ALTERNATION_FAIL 18 · SPOOF_BASE_STATION 2.

### 1-5. (d-2) 12-5 유실 모델(margin) 확인 — ds_012 표

| 항목 | 옛 벌 ds_008(A1 §4-3) | ds_012 |
|---|---|---|
| ENV_LOSS 정답 창(직전 보고와 사이에 WEAK 유실이 낀 간격) | 86,089행 = 위치 보고의 **35%** | 21,034행 = **9.3%** |
| 룰 CONFIRMED 행 중 '유실이 낀 간격' | **87.6%** | **18.0%** (777행 중 — 정답 CONFIRMED 521 · ENV_LOSS 104) |
| 룰 UNKNOWN 행 중 '유실이 낀 간격' | 68.3% | 47.4% (6,474행 — 정답 ENV_LOSS 2,762 · TX_WEAK 385 · CONFIRMED 247) |
| 정답 CONFIRMED 행의 룰 kind | 313 CONFIRMED · 8 UNKNOWN · 225 없음 | 521 CONFIRMED · 247 UNKNOWN · 846 없음(창 비율 < 0.5) |

→ margin 모델이 "신호 여유 M ≥ 10 dB 인데 WEAK 유실"을 거의 없애(B 표: WEAK 중 여유 ≥ 10 dB 몫 78.9% → 0.2%) ENV_LOSS 정답 창·M ≥ 10 관문이 서로 맞게 됐다.
남는 문제는 룰이 정답 CONFIRMED 의 절반(846행)을 "창 비율 < 0.5" 로 안 보는 것과 UNKNOWN 6,474행 — §5.

### 1-6. (d-2) 12-4 SLOT_FLOOD 2 s 경계 → 1.6 s (`flood_dt_tol` 0.2, 설계값)

개발자 B 발견: 공칭 2 s 인 정상 배(SOG > 23 kn)도 SOTDMA 재선택 지터(SI ±10%·NI)로 간격이 1.6~2.4 s 를 오가 "간격 < 2 s 비율 ≥ 0.5" 에 걸린다.
→ `rules.flood_dt_lo(thr) = flood_dt_s × (1 − flood_dt_tol) = 1.6 s`. 홍수 증거는 1.6 s 미만만, 보고주기 가족(FAST/OFFGRID)의 "표 주기에 맞음" 경계도 같은
1.6 s(2 s 표 주기 ±20% 가 1.6~2.4 라 [1.6, 2.0) 은 "2 s 주기에 맞음" = 공칭 2 s 배는 정상, 그 밖은 FAST). 프레임당 > Rr 30 은 그대로. `ml_features.dt_lt2_rate_60` 도 같은 경계.

| 벌 | 경계 | 룰 SLOT_FLOOD 행 / 배 | 정답 배 | 오탐 배 | 미탐 배 |
|---|---|---|---|---|---|
| ds_011(옛 벌, 캐시) | 2.0 s | 85,254 / 43 | 41 | 2 (SOG 중앙 0.1·0.2 kn — 정박 배) | 0 |
| ds_011(옛 벌, 캐시) | **1.6 s** | 85,194 / 41 | 41 | **0** | 0 |
| ds_012(표, 정상 배 360척 중 SOG 중앙 > 23 kn **1척**) | 2.0 s 와 1.6 s 둘 다 | 14 척 | 14 | 0 | 0 |

→ ds_012~015 는 B 가 과속 주입에서 2 s 를 뺐고(결함 4) 정상 고속 배가 벌당 1척 남짓이라 **전후 차이가 없다**(2.0 s 로 다시 재도 오탐 0). 경계를 1.6 s 로 둔 효과는 옛 벌 ds_011 의 오탐 2척 → 0 으로만 보인다.

(ds_011 의 오탐 2척은 "정상 고속 배"가 아니라 정박 배인데 1.6~2.0 s 간격이 창의 절반을 넘던 배 — 1.6 s 경계가 그것도 걷어냈다. ds_012~015 의 정상 고속 배는 §1-6 표.)

### 1-7. (d-2) 12-1 실해역 SPOOF_POSITION_RSSI — (A) 절대 잔차 경로 미적용 (`pos_rssi_abs_path`, 잠정)

`build_ml_table --real` 이 `thr={"pos_rssi_abs_path": False}` 로 돌린다(생성 벌은 True). 적용 전후 배 수는 §7 실해역 표.

## 2. feature 고르기 (지시서 (b)-4) — `select_features.py --mode add` (손 목록 기본 · 배 단위 제외 · 벌 교차표 판단)

방법은 어제 규약 그대로: 손 목록(A1 `XGB_PER_CODE`, 15코드)이 기본, 후보 148 에서 **배 단위 feature** 51개(이름 `SHIP_LEVEL` 28 + 학습표에서 잰 상수 43 — 배별 표준편차 0 인 배 비율 ≥ 95%)를 뺀
97개를 TreeSHAP 순위로 상위 k ∈ {1,2,3,5,8,12,20} 더해 보고, **벌 교차표**(train = X 가족 ∩ ds_012+013 · valid = Y 가족 ∩ ds_014, 다른 벌·다른 배) valid F1 이 손 목록보다 +0.5%p 넘게 오를 때만 채택.
이상치 절단(정상 배 p0.1/p99.9)은 채택 목록에서 valid F1 이 좋아질 때만. kNN 은 `KNN_COMMON` 67 vs 67 ∪ 채택 추가(총 기여 순, 상한 **80** — 옛 60 은 손 목록 67 보다 작아 더하기 전에 잘렸다 → 올림).

뺀 배 단위 feature(51): callsign_foreign_kr, has_msg5, hdg_na, lossless_same_ch_rate, m20_layout_share, mid_korea, mmsi_base_fmt, mmsi_chA_share, mmsi_m20_frames, mmsi_n_msg4, mmsi_sends_pos_reports, mmsi_ship_fmt, mmsi_split_run, msg22_assigned_single, msg22_channel_std, msg4_accuracy, msg4_epfd, msg4_on_land, msg4_raim, msg4_slot_fixed, msg4_sync_state, mt_16, mt_2223, on_land_rate, pos_accuracy, pos_default, pos_default_run, resid_dist_slope, resid_std_24h, rssi_resid_mean_24h, rssi_resid_n_24h, rssi_resid_z_24h, slot_num_delta, slot_num_mismatch, slot_num_mismatch_rate, slot_occupancy_n, snr_resid_mean_24h, sog_na, sog_na_run, static_dest_n, static_dims_n, static_name_n, status15_run, status_undefined, sync_mult_dev, sync_mult_k, sync_mult_rate, to_reinit_bad, vdo_payload_same, wl_adjacent, wl_listed

| 코드 | 손 목록 | G: 교차표 valid F1 손 → 채택 (더한 feature) | R: 같은 것 |
|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 20 | 100.0 → 100.0 (손 목록 유지) | 100.0 → 100.0 (손 목록 유지) |
| `SPOOF_BASE_STATION` | 28 | 학습 불가(valid 양성 0) | 학습 불가(valid 양성 0) |
| `SLOT_FLOOD` | 8 | 99.9 → 99.9 (손 목록 유지) | 99.9 → 99.9 (손 목록 유지) |
| `INTERROGATION_FLOOD` | 4 | 99.2 → 99.7 (+5: pos_gap_s, slots_in_frame, snr_std_f20, rssi_resid_interp…) | 99.3 → 99.3 (손 목록 유지) |
| `REPORT_RATE_FAST` | 17 | 68.8 → 75.2 (+8: ri_p10_ratio_10, grid_dev_rate_20, dist_site_km, dt_lt2_rate_60…) · 절단 | 74.8 → 87.8 (+12: grid_dev_rate_20, ri_p10_ratio_10, dt_lt2_rate_60, ri_slow_rate_60…) |
| `REPORT_INTERVAL_OFFGRID` | 14 | 36.8 → 38.2 (+12: dist_site_km, frame_n_reports, snr_resid_mean_1h, ri_fast_rate_60…) | 61.3 → 76.7 (+20: pair_lossless, dt_lt2_rate_60, assign_window, ri_p10_ratio_10…) · 절단 |
| `REPORT_RATE_SLOW` | 24 | 39.8 → 54.2 (+3: snr_resid_mean_1h, pos_gap_s, to_chain_err_rate_40) | 81.6 → 82.5 (+2: snr_resid_mean_1h, timeout_hi_40) |
| `NAV_INPUT_INVALID` | 14 | 94.2 → 95.0 (+5: ri_fast_rate_60, anchor_dist_km, jump_allowed_m, dist_site_km…) · 절단 | 93.5 → 99.2 (+3: ri_fast_rate_60, dt_lt2_rate_60, jump_allowed_m) · 절단 |
| `SPOOF_POSITION_RSSI` | 20 | 90.5 → 99.3 (+12: grid_dev_med_10, speed, jump_ratio, jump_allowed_m…) · 절단 | 74.7 → 87.3 (+20: snr_resid_mean_1h, dt_lt2_rate_60, frame_n_reports, speed…) |
| `SPOOF_POSITION_JUMP` | 16 | 86.0 → 96.2 (+20: dist_site_km, rssi_resid_interp, pos_gap_s, rssi…) | 95.2 → 98.1 (+20: dt_lt2_rate_60, dist_site_km, status, timeout_hi_40…) |
| `SPOOF_STATIC_DATA` | 9 | 100.0 → 100.0 (손 목록 유지) | 100.0 → 100.0 (손 목록 유지) |
| `ON_LAND` | 10 | 99.7 → 99.7 (손 목록 유지) | 82.5 → 82.5 (손 목록 유지) |
| `CH_ALTERNATION_FAIL` | 9 | 98.7 → 98.7 (손 목록 유지) | 83.4 → 93.1 (+20: dt_next, assign_window, ri_fast_rate_60, grid_dev_med_10…) |
| `SLOT_MAP_VIOLATION` | 22 | 80.4 → 86.5 (+8: grid_dev_norm, status, grid_dev_rate_20, dist_site_km…) | 77.0 → 77.0 (손 목록 유지) |
| `SLOT_TIMEOUT_BAD` | 10 | 94.3 → 98.5 (+12: grid_dev_med_10, promise_keep_rate_20, dt_p10_10, dt_cv_20…) | 92.9 → 94.0 (+8: dt_lt2_rate_60, promise_kept, dt_p90_10, speed…) |

- G: **9/15코드 추가 채택**, 손 목록 유지 5 · kNN 지금 67개 gated 77.6 / Unknown 0.7% · +추가 80개 gated 76.6 → 유지 · 142초
- R(--no-write, 참고): 8/15 채택 · kNN 지금 67개 gated 76.4 / Unknown 0.9% · +추가 80개 gated 77.6 → 채택. 학습은 두 버전 다 G 의 selection(설정 파일)을 쓴다(어제와 같은 원칙 — 같은 feature 목록).
- 교차표에서 손 목록으로도 낮은 코드: `REPORT_INTERVAL_OFFGRID`(G 36.8), `REPORT_RATE_SLOW`(39.8), `REPORT_RATE_FAST`(68.8), `SLOT_MAP_VIOLATION`(80.4) — §5 의 1순위 후보.

## 3. 조정 회차 (지시서 (b)-5·6) — 가족 4겹 OOF (`cv_eval.py` → `cv_compare.py`)

겹 배정: 학습표 가족 758 을 희귀 라벨부터 md5 순서로 4겹에 균등 배정(`output/datagen/cv/folds.json`). 겹마다 나머지 3겹(그 안의 train/valid 로 조기 종료·문턱·게이트)으로
학습 → 그 겹 채점. OOF F1 = 네 겹 예측을 모아 한 번. 괄호 = 겹별 F1 표준편차. 학습 불가(양성 < 30 행) 코드는 "—". ds_015 는 전혀 보지 않았다.

### 3-1. XGB — base(depth 6·mcw 1·spw auto) · d4m5(depth 4·mcw 5) · spw50(spw cap 50)

**[G] xgb — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | d4m5 | spw50 |
|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 387 |  72.8 (±26.2) |  72.8 (±26.2) |  72.8 (±26.2) |
| `SPOOF_BASE_STATION` | 1 |   0.0 (±0.0) |   0.0 (±0.0) |   0.0 (±0.0) |
| `SLOT_FLOOD` | 42 |  99.6 (±0.3) |  99.5 (±0.3) |  99.6 (±0.3) |
| `INTERROGATION_FLOOD` | 50 |  99.9 (±0.1) |  99.9 (±0.0) |  99.9 (±0.1) |
| `REPORT_RATE_FAST` | 41 |  88.2 (±3.1) |  89.5 (±4.4) |  88.2 (±3.1) |
| `REPORT_INTERVAL_OFFGRID` | 31 |  31.2 (±14.5) |  28.6 (±19.2) |  31.1 (±12.7) |
| `REPORT_RATE_SLOW` | 90 |  43.6 (±22.1) |  45.4 (±21.1) |  43.6 (±22.1) |
| `NAV_INPUT_INVALID` | 161 |  93.2 (±6.6) |  94.8 (±3.6) |  93.2 (±6.6) |
| `SPOOF_POSITION_RSSI` | 172 |  98.9 (±0.3) |  98.8 (±0.5) |  98.9 (±0.3) |
| `SPOOF_POSITION_JUMP` | 107 |  91.8 (±3.9) |  92.1 (±3.3) |  91.7 (±3.9) |
| `SPOOF_STATIC_DATA` | 96 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `ON_LAND` | 33 |  93.1 (±14.6) |  93.1 (±14.6) |  93.1 (±14.6) |
| `CH_ALTERNATION_FAIL` | 41 |  98.2 (±5.3) |  97.3 (±3.9) |  98.6 (±2.5) |
| `SLOT_MAP_VIOLATION` | 156 |  86.9 (±8.4) |  89.9 (±6.6) |  86.9 (±8.4) |
| `SLOT_TIMEOUT_BAD` | 56 |  96.6 (±2.0) |  97.0 (±1.5) |  96.5 (±2.0) |
| **평균** | | ** 79.6** (116s) | ** 79.9** (120s) | ** 79.6** (110s) |

**[R] xgb — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | base | d4m5 | spw50 |
|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 387 |  72.8 (±26.2) |  72.8 (±26.2) |  72.8 (±26.2) |
| `SPOOF_BASE_STATION` | 1 |   0.0 (±0.0) |   0.0 (±0.0) |   0.0 (±0.0) |
| `SLOT_FLOOD` | 42 |  99.3 (±0.3) |  99.3 (±0.3) |  99.3 (±0.3) |
| `INTERROGATION_FLOOD` | 50 |  99.9 (±0.0) |  99.9 (±0.0) |  99.9 (±0.0) |
| `REPORT_RATE_FAST` | 41 |  80.6 (±7.9) |  83.8 (±2.9) |  80.6 (±7.9) |
| `REPORT_INTERVAL_OFFGRID` | 31 |  36.2 (±11.7) |  35.0 (±10.6) |  36.3 (±10.9) |
| `REPORT_RATE_SLOW` | 90 |  12.1 (±12.9) |  12.7 (±13.0) |  12.6 (±14.4) |
| `NAV_INPUT_INVALID` | 161 |  87.6 (±7.3) |  88.2 (±10.3) |  87.6 (±7.3) |
| `SPOOF_POSITION_RSSI` | 172 |  66.5 (±3.5) |  66.6 (±5.3) |  66.5 (±3.5) |
| `SPOOF_POSITION_JUMP` | 107 |  43.0 (±8.5) |  42.4 (±9.0) |  43.0 (±8.5) |
| `SPOOF_STATIC_DATA` | 96 | 100.0 (±0.0) | 100.0 (±0.0) | 100.0 (±0.0) |
| `ON_LAND` | 33 |  80.6 (±16.5) |  87.3 (±15.1) |  88.3 (±14.2) |
| `CH_ALTERNATION_FAIL` | 41 |  87.8 (±7.5) |  81.2 (±15.0) |  84.7 (±12.2) |
| `SLOT_MAP_VIOLATION` | 156 |  73.2 (±8.0) |  78.2 (±9.2) |  73.2 (±8.0) |
| `SLOT_TIMEOUT_BAD` | 56 |  42.9 (±6.7) |  43.2 (±6.3) |  42.9 (±6.7) |
| **평균** | | ** 65.5** (109s) | ** 66.0** (97s) | ** 65.8** (109s) |

- **채택**: G·R 모두 **depth 4·mcw 5 전역**(G 79.9 / R 66.0 — 평균 최고, FAST·NAV·SLOT_MAP·SLOW(G), FAST·SLOT_MAP·ON_LAND(R) 이득) + `CH_ALTERNATION_FAIL` 만 기본
  depth 6·mcw 1(G 는 spw cap50 98.6 > d4m5 97.3, R 은 base 87.8 > 81.2) — `output/datagen/xgb_params_G|R.json`. 조합 간 평균 차이는 겹 표준편차 안이다(어제와 같은 결론).
- `UNAUTH_CONTROL_MSG` G/R 72.8(±26.2)은 **교차검증 인공물**: 화이트리스트 정식 국 3곳이 희귀 라벨(SPOOF_BASE_STATION 대상) 때문에 같은 겹(0)에 몰려,
  그 겹을 시험할 때 학습 풀에 "등록 국의 정당한 Msg 4/20/22/23"(음성)이 하나도 없어 모델이 정식 국 행 33,604행을 양성으로 찍었다(겹 1~3 은 100). 최종 모델은
  정식 국이 학습에 들어가므로 해당 없음 — ds_015 §4 로 확인.
- `SPOOF_BASE_STATION` 0.0 = 양성 배 1척(한 겹에만) — 구조적, §0.
- 낮은 코드(OOF): `REPORT_INTERVAL_OFFGRID` 31 · `REPORT_RATE_SLOW` 44~45 · R `SPOOF_POSITION_JUMP` 43 · R `SLOT_TIMEOUT_BAD` 43 · R `REPORT_RATE_SLOW` 12 — R 은 룰 OOF(§3-3)를 물려받는다.

### 3-2. kNN — cos(k7·코사인·p99, 어제 채택값) · cos_cg(+ 코드별 관문, 지시서 (b)-5)

**[G] knn — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | cos | cos_cg |
|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 387 |  72.8 (±26.2) |  72.8 (±26.2) |
| `SPOOF_BASE_STATION` | 1 |   0.0 (±0.0) |   0.0 (±0.0) |
| `SLOT_FLOOD` | 42 |  77.4 (±22.7) |  89.4 (±11.0) |
| `INTERROGATION_FLOOD` | 50 |  99.9 (±0.0) |  99.9 (±0.0) |
| `REPORT_RATE_FAST` | 41 |  87.1 (±7.6) |  86.8 (±7.7) |
| `REPORT_INTERVAL_OFFGRID` | 31 |  19.3 (±8.6) |  19.5 (±8.1) |
| `REPORT_RATE_SLOW` | 90 |  27.8 (±8.4) |  31.9 (±10.0) |
| `NAV_INPUT_INVALID` | 161 |  64.3 (±7.2) |  69.1 (±5.5) |
| `SPOOF_POSITION_RSSI` | 172 |  98.3 (±0.4) |  98.3 (±0.4) |
| `SPOOF_POSITION_JUMP` | 107 |  78.9 (±9.6) |  77.7 (±9.1) |
| `SPOOF_STATIC_DATA` | 96 |  99.9 (±0.2) |  99.9 (±0.2) |
| `ON_LAND` | 33 |  95.3 (±4.2) |  95.9 (±3.3) |
| `CH_ALTERNATION_FAIL` | 41 |  81.4 (±10.4) |  81.4 (±10.4) |
| `SLOT_MAP_VIOLATION` | 156 |  58.5 (±5.8) |  68.1 (±6.8) |
| `SLOT_TIMEOUT_BAD` | 56 |  69.4 (±4.8) |  68.9 (±7.1) |
| **평균** | | ** 68.7** (1056s) | ** 70.6** (862s) |
  Unknown(겹 평균): cos 6.8% · cos_cg 3.2%

**[R] knn — 코드별 OOF F1 (겹 표준편차)**

| 코드 | 배 | cos | cos_cg |
|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 387 |  72.8 (±26.2) |  72.8 (±26.2) |
| `SPOOF_BASE_STATION` | 1 |   0.0 (±0.0) |   0.0 (±0.0) |
| `SLOT_FLOOD` | 42 |  77.6 (±22.2) |  90.8 (±9.2) |
| `INTERROGATION_FLOOD` | 50 |  99.9 (±0.0) |  99.9 (±0.0) |
| `REPORT_RATE_FAST` | 41 |  87.0 (±3.4) |  86.7 (±3.8) |
| `REPORT_INTERVAL_OFFGRID` | 31 |  30.4 (±7.3) |  30.8 (±6.8) |
| `REPORT_RATE_SLOW` | 90 |   5.7 (±8.1) |   6.9 (±8.8) |
| `NAV_INPUT_INVALID` | 161 |  58.9 (±10.0) |  60.4 (±8.4) |
| `SPOOF_POSITION_RSSI` | 172 |  64.6 (±8.2) |  64.5 (±8.2) |
| `SPOOF_POSITION_JUMP` | 107 |  36.7 (±7.2) |  36.5 (±7.1) |
| `SPOOF_STATIC_DATA` | 96 |  99.8 (±0.2) |  99.8 (±0.2) |
| `ON_LAND` | 33 |  80.3 (±14.8) |  81.1 (±13.4) |
| `CH_ALTERNATION_FAIL` | 41 |  74.9 (±12.8) |  74.9 (±12.8) |
| `SLOT_MAP_VIOLATION` | 156 |  54.1 (±7.1) |  63.3 (±10.3) |
| `SLOT_TIMEOUT_BAD` | 56 |  23.9 (±3.2) |  24.5 (±3.8) |
| **평균** | | ** 57.8** (839s) | ** 59.5** (837s) |
  Unknown(겹 평균): cos 6.6% · cos_cg 3.1%

- **채택: 코사인 k7 p99 + 코드별 관문(`--code-gate`)** — G 68.7 → **70.6**, R 57.8 → **59.5**, Unknown 6.8 → 3.2% / 6.6 → 3.1%. 오른 코드: `SLOT_FLOOD` 77 → 89/91(어제 ds_011 의 "홍수 배 2척 99% Unknown" 처방 그대로 — 홍수 행은 정상 참조 구름에서 멀어 공통 관문이 버렸다),
  `SLOT_MAP_VIOLATION` 58 → 68, `NAV_INPUT_INVALID` 64 → 69, `REPORT_RATE_SLOW` 28 → 32. 내린 코드는 없다(차이 전부 겹 표준편차 안). 코드별 관문 = max(공통 p99, valid 그 코드 양성 행 평균 거리 p99); 양성 판정 뒤 남는 Unknown 만 Unknown.
- kNN 이 XGB 보다 크게 낮은 코드(공유 공간 67차원의 한계): `REPORT_INTERVAL_OFFGRID` 19 · `REPORT_RATE_SLOW` 32 · `NAV_INPUT_INVALID` 69 · `SLOT_MAP_VIOLATION` 68 · `SLOT_TIMEOUT_BAD` 69 — 코드별 feature 를 쓰는 XGB(§3-1)와 대조.
- k=11·p99.5 는 어제처럼 비용(코사인 brute 한 조합 15~18 분)으로 뺐다.

### 3-4. 최종 XGB 의 valid 표 (참고 — 전 가족 재학습이라 valid 도 학습에 들어감 · "모델이 깨지지 않았다" 확인용, `valid_report.py --round 1 --no-knn`)

| 코드 | valid 배 | 룰 | G xgb | R xgb |
|---|---|---|---|---|
| UNAUTH_CONTROL_MSG | 97 | 100.0 | 100.0 | 100.0 |
| SPOOF_BASE_STATION | 0 | — | — | — |
| SLOT_FLOOD | 7 | 98.9 | 99.1 | 99.0 |
| INTERROGATION_FLOOD | 15 | 99.9 | 99.9 | 99.9 |
| REPORT_RATE_FAST | 12 | 88.0 | 89.3 | 87.1 |
| REPORT_INTERVAL_OFFGRID | 10 | 62.2 | 86.9 | 55.0 |
| REPORT_RATE_SLOW | 18 | 10.6 | 77.1 | 11.6 |
| NAV_INPUT_INVALID | 40 | 95.8 | 95.8 | 95.6 |
| SPOOF_POSITION_RSSI | 40 | 62.7 | 99.3 | 69.5 |
| SPOOF_POSITION_JUMP | 29 | 47.4 | 98.7 | 47.2 |
| SPOOF_STATIC_DATA | 25 | 100.0 | 100.0 | 100.0 |
| ON_LAND | 8 | 66.1 | 94.7 | 66.7 |
| CH_ALTERNATION_FAIL | 9 | 72.5 | 98.9 | 76.0 |
| SLOT_MAP_VIOLATION | 40 | 83.4 | 90.2 | 86.0 |
| SLOT_TIMEOUT_BAD | 14 | 47.5 | 97.2 | 45.4 |
| **평균** | | 73.9 | 94.8 | 74.2 |

**valid 2회차(최종 — kNN 포함, `valid_report.py --round 2`)**: G kNN / R kNN 열 = 코사인 k7 p99 + 코드별 관문(참조는 전 가족).

| 코드 | valid 배 | 룰 | G xgb | G knn | R xgb | R knn |
|---|---|---|---|---|---|---|
| UNAUTH_CONTROL_MSG | 97 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| SPOOF_BASE_STATION | 0 | — | — | — | — | — |
| SLOT_FLOOD | 7 | 98.9 | 99.1 | 99.1 | 99.0 | 99.0 |
| INTERROGATION_FLOOD | 15 | 99.9 | 99.9 | 100.0 | 99.9 | 99.9 |
| REPORT_RATE_FAST | 12 | 88.0 | 89.3 | 97.5 | 87.1 | 90.4 |
| REPORT_INTERVAL_OFFGRID | 10 | 62.2 | 86.9 | 78.9 | 55.0 | 62.0 |
| REPORT_RATE_SLOW | 18 | 10.6 | 77.1 | 74.4 | 11.6 | 11.1 |
| NAV_INPUT_INVALID | 40 | 95.8 | 95.8 | 86.0 | 95.6 | 82.1 |
| SPOOF_POSITION_RSSI | 40 | 62.7 | 99.3 | 99.4 | 69.5 | 67.1 |
| SPOOF_POSITION_JUMP | 29 | 47.4 | 98.7 | 98.1 | 47.2 | 42.3 |
| SPOOF_STATIC_DATA | 25 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| ON_LAND | 8 | 66.1 | 94.7 | 99.5 | 66.7 | 66.7 |
| CH_ALTERNATION_FAIL | 9 | 72.5 | 98.9 | 98.2 | 76.0 | 71.0 |
| SLOT_MAP_VIOLATION | 40 | 83.4 | 90.2 | 92.7 | 86.0 | 85.6 |
| SLOT_TIMEOUT_BAD | 14 | 47.5 | 97.2 | 88.1 | 45.4 | 32.8 |
| **평균** | | 73.9 | 94.8 | 93.7 | 74.2 | 72.1 |

kNN 최종: G 참조 131,736행(양성 71,736·정상 60,000) · 공통 관문 p99 0.197 · valid Unknown 3.0% · 코드별 관문 0.25~0.30(SLOT_FLOOD 0.258 …) / R 참조 131,300행 · 관문 0.202 · Unknown 2.8%. ds_015 지도(dossiers) Unknown G 0.8% · R 1.1%.

재학습 라운드 = 1차 모델 트리 수(best_iteration + 20, 어제 결함 수정 그대로) — 트리 21~200개, 전 행 양성/음성 코드 0(`compare_models` 결함 검사도 ds_015 채점 때 자동). R 열이 룰과 비슷한 것은 R 이 룰을 목표로 배우기 때문(정상).

### 3-3. 룰 OOF (참고 — 학습이 없어 학습표 전체 룰 F1 과 같다)

| 코드 | 배 | OOF | 코드 | 배 | OOF |
|---|---|---|---|---|---|
| UNAUTH_CONTROL_MSG | 387 | 100.0 | SPOOF_POSITION_RSSI | 172 | 56.7 |
| SPOOF_BASE_STATION | 1 | 100.0 | SPOOF_POSITION_JUMP | 107 | 43.6 |
| SLOT_FLOOD | 42 | 99.3 | SPOOF_STATIC_DATA | 96 | 100.0 |
| INTERROGATION_FLOOD | 50 | 99.9 | ON_LAND | 33 | 83.7 |
| REPORT_RATE_FAST | 41 | 85.3 | CH_ALTERNATION_FAIL | 41 | 74.3 |
| REPORT_INTERVAL_OFFGRID | 31 | 39.7 | SLOT_MAP_VIOLATION | 156 | 79.1 |
| REPORT_RATE_SLOW | 90 | 11.5 | SLOT_TIMEOUT_BAD | 56 | 46.5 |
| NAV_INPUT_INVALID | 161 | 83.3 | **평균** | | **73.5** |


## 4. 최종 채점 ds_015 (지시서 (c)) — 1회

`compare_models.py --train-table ml_table_train --eval-table ml_table_ds015 --note "코드 재정의 2026-10-09 리뷰"` · 채점 기준 생성기 정답(별칭·보정 포함) · 메시지(수신 행) 단위 · 수신소 1 VDM.
**정식 = 평가쪽 가족(B) + 가짜 주체(F) 1,001척 397,609행**(표 전체 1,537척 620,490행). 굵은 글씨 = 90 미만. ᵃ = `SPOOF_BASE_STATION` ML 은 '학습 불가(구조적)'(§0) — 값은 외운 것(참고), 평균·90 이상 집계에서 제외.
**채점 횟수: 1회**(원장 `eval_scoring_log.jsonl` 3행째, `eval_truth=ds_015`, 22:40, 커밋 ab771cf). 그 전 22:09 의 첫 실행은 예측·채점까지 끝낸 뒤 **원장 기록 전** `known_bad` 블록(옛 코드 이름 `SPOOF_TELEPORT`)의 KeyError 로 멈춰 결과 파일·원장에 아무것도 남기지 않았다 — 코드 이름만 고치고(커밋 ab771cf) 다시 돌린 것이라 모델·임계·feature·관문은 같다. XGB·kNN 결함 검사(전 행 양성/음성) 통과(해당 코드 0).
kNN Unknown: G 0.8% · R 1.1%(코드별 관문).

| 코드 | 정답 행(배) | 룰 | G XGB | G kNN | R XGB | R kNN | 90 미만 | 가짜 주체 제외(B 만) 룰/G XGB/G kNN | 전체배 룰/G XGB/G kNN |
|---|---|---|---|---|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 15,455 (133) | 100.0 | **78.2** | 100.0 | **78.2** | 100.0 | XGBG, XGBR | 100.0/21.7/100.0 | 100.0/79.6/100.0 |
| `SPOOF_BASE_STATION` | 1,733 (2) | 100.0 | (100.0)ᵃ | (100.0)ᵃ | (100.0)ᵃ | (100.0)ᵃ | — | 100.0/100.0/100.0 | 100.0/100.0/100.0 |
| `SLOT_FLOOD` | 46,822 (27) | 99.1 | 99.6 | 98.7 | 99.4 | 98.5 | — | 99.1/99.6/98.7 | 99.2/99.6/98.6 |
| `INTERROGATION_FLOOD` | 12,348 (19) | 99.9 | 99.8 | 99.9 | 99.9 | 99.9 | — | 99.9/99.8/99.9 | 99.9/99.7/99.9 |
| `REPORT_RATE_FAST` | 26,372 (20) | 90.0 | 92.8 | **87.1** | **89.0** | **85.0** | kNNG, XGBR, kNNR | 90.0/92.8/87.1 | 86.6/89.4/87.2 |
| `REPORT_INTERVAL_OFFGRID` | 1,129 (16) | **30.5** | **68.6** | **31.3** | **25.5** | **27.2** | 룰, XGBG, kNNG, XGBR, kNNR | 30.5/68.6/31.3 | 29.4/45.3/44.8 |
| `REPORT_RATE_SLOW` | 18,888 (47) | **10.1** | **76.4** | **63.1** | **7.6** | **17.2** | 룰, XGBG, kNNG, XGBR, kNNR | 11.2/76.4/63.1 | 9.4/74.0/59.8 |
| `NAV_INPUT_INVALID` | 63,634 (91) | **82.8** | 97.0 | **80.5** | **88.1** | **67.3** | 룰, kNNG, XGBR, kNNR | 82.8/97.0/80.5 | 78.8/96.2/78.0 |
| `SPOOF_POSITION_RSSI` | 18,977 (73) | **40.7** | 99.3 | 97.5 | **55.7** | **52.7** | 룰, XGBR, kNNR | 23.2/98.3/94.2 | 38.8/97.2/95.2 |
| `SPOOF_POSITION_JUMP` | 11,253 (60) | **41.3** | 95.3 | **78.7** | **41.9** | **39.4** | 룰, kNNG, XGBR, kNNR | 57.3/95.3/78.7 | 47.4/96.2/81.4 |
| `SPOOF_STATIC_DATA` | 10,437 (32) | 100.0 | 100.0 | 99.9 | 100.0 | 100.0 | — | —/—/0.0 | 100.0/100.0/99.9 |
| `ON_LAND` | 9,663 (23) | **55.9** | 99.4 | 94.2 | 96.7 | **74.5** | 룰, kNNR | 55.9/99.5/94.3 | 72.2/99.4/93.5 |
| `CH_ALTERNATION_FAIL` | 9,483 (18) | **63.9** | **75.9** | **68.2** | **67.3** | **59.4** | 룰, XGBG, kNNG, XGBR, kNNR | 63.9/75.9/68.2 | 66.7/79.5/70.6 |
| `SLOT_MAP_VIOLATION` | 12,927 (102) | **85.6** | 91.5 | **79.3** | **88.1** | **79.4** | 룰, kNNG, XGBR, kNNR | 85.7/91.5/79.3 | 83.0/89.0/72.4 |
| `SLOT_TIMEOUT_BAD` | 7,409 (32) | **58.0** | 98.4 | **83.6** | **54.5** | **36.8** | 룰, kNNG, XGBR, kNNR | 79.6/98.5/83.6 | 62.4/98.4/80.1 |
| **평균**(학습 불가·구조적 제외) | | **70.5** (6/15 ≥ 90) | **90.9** (10/14 ≥ 90) | **83.0** (6/14 ≥ 90) | **70.8** (4/14 ≥ 90) | **67.0** (4/14 ≥ 90) | | | |

- 15코드 × 5열 = 75칸(구조적 제외 71칸) 중 90 이상 **30칸**. 다섯 열 모두 90 이상 4코드: `SPOOF_BASE_STATION`(룰 100 정식) · `SLOT_FLOOD` · `INTERROGATION_FLOOD` · `SPOOF_STATIC_DATA`. G(룰·G XGB·G kNN) 기준 전부 90 이상: 위 넷(+ `UNAUTH_CONTROL_MSG` 는 G XGB 78.2 만 미달).
- 어제 ds_011(29코드)과 대조(참고): 평균 룰 66.7 → **70.5**, G XGB 76.6 → **90.9**, G kNN 75.4 → **83.0**, R XGB 70.0 → 70.8, R kNN 71.5 → 67.0. 90 이상 수 G XGB 15/29 → 10/14.
- "가짜 주체 제외(B 만)" 열은 코디네이터 ③(§1-2) — 가짜 송신기(SPOOF_STATIC/RSSI 배·가짜 국)의 행을 뺀 값. "전체배" 는 학습쪽 가족(A)까지 넣은 참고값(외운 몫 대조).
- 알려진 라벨 결함(`ds_015` known_bad_labels.json, 평가 행 63건) 뺀 `SPOOF_POSITION_JUMP`: rule 41.3 · knn G 78.8 · xgb G 95.5 · knn R 39.4 · xgb R 42.0.

### 4-1. 속성(kind)별 F1 — 참고 (정식은 코드별). 판정 kind = 룰의 속성(ML 은 룰 것을 빌림), 정답 kind = 생성기 라벨(+보정)

| 코드 | 갈래 | 정답 행(배) | 룰 | G XGB | G kNN | R XGB | R kNN |
|---|---|---|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | sender_kind=SHIP_MMSI | 14,265 (128) | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_CONTROL_MSG` | sender_kind=UNLISTED_STATION | 1,190 (5) | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_CONTROL_MSG` | ctrl_msg_type=16 | 817 (32) | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_CONTROL_MSG` | ctrl_msg_type=20 | 6,125 (32) | **85.9** | **85.9** | **85.9** | **85.9** | **85.9** |
| `UNAUTH_CONTROL_MSG` | ctrl_msg_type=22 | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `UNAUTH_CONTROL_MSG` | ctrl_msg_type=23 | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `UNAUTH_CONTROL_MSG` | ctrl_msg_type=4 | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `UNAUTH_CONTROL_MSG` | ctrl_pattern=RESERVATION_SQUAT | 6,125 (32) | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `SPOOF_BASE_STATION` | sbs_basis=VDO | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `SPOOF_BASE_STATION` | sbs_basis=VDO+M20 | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `SPOOF_BASE_STATION` | sbs_basis=VDO+POS | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `REPORT_RATE_SLOW` | slow_kind=CONFIRMED | 2,012 (25) | **60.6** | **43.8** | **59.4** | **49.0** | **25.3** |
| `REPORT_RATE_SLOW` | slow_kind=ENV_LOSS (위반 아님) | 28,703 (640) | **0.1** | **0.1** | **0.1** | **0.1** | **0.1** |
| `REPORT_RATE_SLOW` | slow_kind=TX_WEAK | 16,876 (24) | **2.6** | **3.4** | **1.9** | **0.0** | **0.0** |
| `REPORT_RATE_SLOW` | slow_kind=UNKNOWN (위반 아님) | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `NAV_INPUT_INVALID` | nav_input_kind=POS_DEFAULT | 7,633 (24) | **58.2** | **58.2** | **58.1** | **58.2** | **57.7** |
| `NAV_INPUT_INVALID` | nav_input_kind=SOG_NA | 15,332 (19) | **53.5** | **53.5** | **47.7** | **53.5** | **46.3** |
| `NAV_INPUT_INVALID` | nav_input_kind=STATUS_STUCK | 23,214 (24) | 91.2 | 91.3 | **39.1** | 91.2 | **38.3** |
| `NAV_INPUT_INVALID` | nav_input_kind=STATUS_UNDEFINED | 17,455 (24) | 97.5 | 97.5 | 97.4 | 97.5 | 96.7 |
| `SPOOF_POSITION_RSSI` | pos_kind=ABSENT | 8,044 (41) | **50.6** | **60.2** | **56.0** | **50.3** | **50.8** |
| `SPOOF_POSITION_RSSI` | pos_kind=INTERP | 0 (0) | **0.0** | — | — | **0.0** | **0.0** |
| `SPOOF_POSITION_RSSI` | pos_kind=REPORT | 10,933 (32) | **38.0** | 99.7 | 99.0 | **55.3** | **49.6** |
| `SPOOF_POSITION_JUMP` | jump_kind=CLONE | 5,312 (21) | **14.0** | **29.3** | **28.2** | **13.8** | **16.9** |
| `SPOOF_POSITION_JUMP` | jump_kind=FROZEN | 4,728 (12) | **2.5** | **2.5** | **1.7** | **2.5** | **0.0** |
| `SPOOF_POSITION_JUMP` | jump_kind=TELEPORT | 1,213 (27) | **22.5** | **29.4** | **25.7** | **23.0** | **25.4** |
| `SLOT_MAP_VIOLATION` | slot_map_kind=INTRUSION_FATDMA | 774 (35) | **19.3** | **16.3** | **0.0** | **18.0** | **0.0** |
| `SLOT_MAP_VIOLATION` | slot_map_kind=INTRUSION_VESSEL | 565 (17) | **2.8** | **0.0** | **0.0** | **0.0** | **0.0** |
| `SLOT_MAP_VIOLATION` | slot_map_kind=NUM_MISMATCH | 2,252 (16) | 98.8 | 93.4 | **27.6** | 91.9 | **28.5** |
| `SLOT_MAP_VIOLATION` | slot_map_kind=OFFSET_NOT_KEPT | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `SLOT_MAP_VIOLATION` | slot_map_kind=RESELECT_OUT_OF_SI | 1,009 (14) | 93.0 | 93.8 | 91.4 | 92.5 | 92.5 |
| `SLOT_MAP_VIOLATION` | slot_map_kind=UTC_SYNC_OFFSET | 8,327 (24) | 92.0 | 94.2 | 92.8 | 93.3 | 92.6 |
| `SLOT_TIMEOUT_BAD` | slot_timeout_kind=NOT_DECREMENTED | 4,684 (17) | **52.0** | 99.2 | 96.4 | **52.0** | **55.5** |
| `SLOT_TIMEOUT_BAD` | slot_timeout_kind=REINIT_OUT_OF_RANGE | 2,725 (15) | **73.0** | 98.4 | **89.9** | **72.4** | **63.6** |
| `SLOT_TIMEOUT_BAD` | slot_timeout_basis=direct | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |
| `SLOT_TIMEOUT_BAD` | slot_timeout_basis=window | 0 (0) | **0.0** | **0.0** | **0.0** | **0.0** | **0.0** |


## 5. 90 미만 코드마다 이유와 필요한 것 (§0) — 오답 배·행을 직접 본 것

어떻게 봤나: 예측 parquet(`pred_ds015_G|R.parquet`, §4 와 tp/fp/fn 완전 일치 확인)과 ds_015 표를 **정식 행(B+F)** 에서 코드·판정기별로 배 단위 tp/fp/fn 으로 세고
(순수 FP 배 = 정답 0 인데 양성, 정답 배 안 FP = 라벨 안 붙은 행에 양성, FN 배 · 완전 놓침), 오답 배의 라벨·메시지 종류·속성(kind)을 봤다(`output/datagen/_wrong_ships_ds015.txt`).
ds_015 를 보고 **아무것도 고치지 않았다** — 아래는 설명과 다음 할 일. "학습 배 n척" 은 §1-4.

**먼저 알아야 할 사실 세 가지**
1. **라벨 입도가 다른 코드**: 생성기 `TX_WEAK`(배 속성)는 그 배의 **모든 메시지**(Msg 5·12·10·6 포함)에 붙지만 `REPORT_RATE_SLOW` 룰·feature 는 위치 보고 행만 본다 → 비위치 행은 어떤 판정기도 못 집는다(G XGB FN 6,143 중 Msg 5/12/10 1,660행).
2. **가짜 주체 배(F)의 부수 효과**: 가짜 송신기(SPOOF_STATIC_DATA·SPOOF_POSITION_RSSI 배)의 위치열·통신상태가 SOTDMA 처럼 움직이지 않아 룰 `SPOOF_POSITION_JUMP`(FP 7,754행 전부 F 배)·`SLOT_TIMEOUT_BAD`(FP 10,548행 중 F 배 다수)가 걸린다 — 코디네이터 ③, "가짜 주체 제외(B 만)" 열(§4)이 그 몫. 생성기 과제.
3. **버전 R 은 룰 한계를 물려받는다**(R XGB 가 룰과 거의 같은 값: SLOW 7.6 ≈ 10.1, JUMP 41.9 ≈ 41.3, TIMEOUT 54.5 ≈ 58.0).

### 5-1. 라벨 입도·정의 차이가 원인

| 코드 | 90 미만 | 데이터로 본 이유 | 필요한 것 |
|---|---|---|---|
| `REPORT_RATE_SLOW` | 룰 **10.1** · G XGB **76.4** · G kNN **63.1** · R 7.6/17.2 | 정답 18,888행 중 **TX_WEAK 16,876**(CONFIRMED 2,012). 룰 TX_WEAK 는 "칸·시간 안 그 배 ≥ 25 행 · 칸 2곳" 통계 조건 — 송신기 약한 배는 수신 자체가 드물어(47척 중 30척 완전 놓침, 배당 7~300행) 조건을 못 채운다. 배 단위로 바꾼 뒤(§1-2 ①)에도 룰 TX_WEAK F1 2.6. G XGB 는 배 단위 feature(`ship_resid_z`·`rssi_resid_mean_24h`)로 TX_WEAK 배를 집지만 FN 6,143 중 **비위치 메시지 1,660행**(Msg 5·12·10 — SLOW 는 위치 보고 행에만 정의)·SOG_NA 배 1,594행(공칭 10 s 가정이 어긋남)·CONFIRMED 656. FP 1,736 은 홍수·OFFGRID·NAV 배의 느린 창. kNN 은 순수 FP 489척(느린 정상 배가 이웃). 룰 CONFIRMED 는 kind F1 60.6(정답 CONFIRMED 2,012 중 룰이 "창 비율 < 0.5" 로 안 보는 행 절반) | ① TX_WEAK 라벨을 위치 보고 행으로 좁히거나 코드를 "배 속성" 코드로 분리(채점 단위 = 배) — 사용자 결정 ② 룰 TX_WEAK 의 최소 행 25·칸 2곳은 약한 배가 못 채우는 조건 — 배 전체 잔차 평균(24 h)의 2.5 SE 로 바꾸는 안(설계값, OOF 로 확인) ③ SOG_NA 배의 공칭 가정 |
| `SPOOF_POSITION_RSSI` | 룰 **40.7** · R XGB 55.7 · R kNN 52.7 (G 99.3/97.5) | 룰 FP 18,967행 = **TX_WEAK 배**(440234532 2,972 · 441487167 2,321 · 440200113 2,221 …) — 생성 벌은 (A) 절대 잔차 경로가 켜져 있고 송신기 약함 후보 제외(기울기 ≤ 5·표준편차 ≤ 12·n ≥ 25)가 이 배들을 못 거른다(행이 적거나 기울기가 큼). 룰 FN 9,280 = ABSENT 4,497(POS_DEFAULT 지속 정답 보정분 — 룰 ABSENT 가 그 구간을 다 못 덮음) + REPORT 4,783(사칭 송신기 2척 441587110·440139439 완전 놓침 — 잔차가 4 dB 안). G 모델은 넘는다 | 룰: TX_WEAK 배를 먼저 떼고(§1-2 ① 배 단위 결과를 세기 사칭 제외 집합으로) 재판정 — 순서만 바꾸는 것이라 다음 회차 룰 변경 후보. 실해역은 이미 B 경로만(§7-1) |
| `SPOOF_POSITION_JUMP` | 룰 **41.3** · G kNN **78.7** · R 41.9/39.4 (G XGB 95.3) | 룰 FP 7,754행 전부 **가짜 주체(F) 배 132척**(SPOOF_STATIC_DATA·SPOOF_POSITION_RSSI 송신기 — 위치열이 허용 거리식을 넘게 튄다, 사실 2). 룰 FN 6,313 = **FROZEN 4,668**(룰 FROZEN kind F1 2.5 — "SOG ≥ 2 kn 인데 이동 < 0.3×" 10건 연속 조건을 정답(창 전체 라벨)이 안 채움) + CLONE 1,119(복제본·원본이 같은 프레임에 함께 안 들려 TELEPORT 로 감 — kind F1 CLONE 14.0) + TELEPORT 526. kNN FN 3,674 은 FROZEN·CLONE 배 50척 | 생성기: 가짜 송신기 위치열 연속성(F 배 제외 시 룰 F1 §4 열) · FROZEN 라벨 정의(연속 조건) 맞추기 · CLONE 은 수신소 2곳 |
| `UNAUTH_CONTROL_MSG` | G/R XGB **78.2** (룰·kNN 100) | FP 8,605행 = **정식 국 2곳(4400103 7,420 · 4403102 1,185)의 전 행**. 화이트리스트 국 3곳 중 가족 분할로 **2곳이 평가쪽(B)** 에 가 학습에는 "등록 국의 정당한 Msg 4/20/22/23"(음성)이 1국뿐 → XGB 가 `wl_listed`=1 음성을 거의 못 배웠다(§3-1 CV 인공물과 같은 구조). kNN 은 같은 feature 공간에서 1국의 음성 이웃만으로 100 | 정식 국은 가족 분할 대상에서 빼고 학습·평가 양쪽에 두는 규칙(국은 "항적 가족"이 아니다) — 다음 분할 규칙 후보(사용자 확정) |
| `NAV_INPUT_INVALID` | 룰 **82.8** · G kNN **80.5** · R XGB 88.1 · R kNN 67.3 (G XGB 97.0) | 룰 FN 17,542 = SOG_NA 9,725(kind F1 53.5 — 룰은 "SOG 102.3 연속 ≥ 10 분·10 건" 인데 정답은 끊겨도 라벨) + POS_DEFAULT 4,497(58.2) + STATUS_STUCK 2,458. kNN 은 STATUS_STUCK kind 39.1 — 공유 공간에서 "상태 0 & SOG < 0.5 지속" 이 정박 배(상태 1)와 안 갈린다. XGB 는 `status_stuck_run` 류 창 feature 로 97 | 룰 "지속" 창(10 분·10 건)과 정답의 지속 정의를 맞추기(설계값 — B 와 합의) · kNN 은 XGB 로 대체 |
| `SLOT_TIMEOUT_BAD` | 룰 **58.0** · G kNN **83.6** · R 54.5/36.8 (G XGB 98.4) | 룰 FP 10,548행(순수 FP 배 215) 중 F 배(SPOOF_STATIC/RSSI 송신기, 통신상태가 안 줄어듦 — 사실 2)와 정상 배(440888464 469행 …)의 NOT_DECREMENTED. FN 73행뿐(재현율 99). kNN FN 792·FP 1,799(순수 31척) | 생성기 과제(가짜 송신기 SOTDMA 카운트다운) — 코디네이터 ③. "가짜 주체 제외" 열 §4 |
| `REPORT_INTERVAL_OFFGRID` | 룰 **30.5** · G XGB **68.6** · G kNN 31.3 · R 25.5/27.2 | 정답 1,129행 16척(가장 적다). 룰 FP 2,130 = **RI_TOO_FAST 배**(440425232·441683828 …: 한 단계 빠른 주기 ±20% 밖으로 흔들리는 행이 OFFGRID 로)와 TX_WEAK/ON_LAND 배 — FAST ∪ OFFGRID 를 하나로 보면 룰은 90(FAST). FN 542(4척 완전 놓침). G XGB FP 250 은 RESELECT·UNDER_REPORT 배의 격자 밖 행. 학습 배 21척 | FAST 와 OFFGRID 의 경계(±20%)가 생성기 지터와 안 맞음 — 사용자가 둘을 한 코드의 kind 로 둘지 결정. 학습 배 21척 |
| `CH_ALTERNATION_FAIL` | 룰 **63.9** · G XGB **75.9** · G kNN 68.2 · R 67.3/59.4 | FN 4,858 중 **TX_WEAK 겹친 배 3,445행**(440234532 2,915 — 약한 배는 수신이 끊겨 "유실 없는 쌍"이 거의 없다) → 룰 6척 완전 놓침. G XGB FN 3,363 도 같은 배(TX_WEAK 3,343). FP 는 CH 배 자신의 라벨 밖 행(440204299 263~287행)과 OFFGRID 배 | 쌍 방식의 구조적 한계(유실이 많으면 증거가 없다) — 정의상 수용(A1 §4-2) · 학습 배 32척 |
| `ON_LAND` | 룰 **55.9** · R kNN 74.5 (G XGB 99.4 · G kNN 94.2 · R XGB 96.7) | 룰 FN 5,913 = **9척 완전 놓침** — 전부 TX_WEAK·STATUS_STUCK 를 겹친 배(440200113 2,137 · 440623937 2,123 …): 룰이 "스푸핑 판정 배 제외" 를 하는데 그 배들이 (A) 절대 잔차 경로에서 SPOOF_POSITION_RSSI 로 찍혀(위 RSSI 행) 육지 판정에서 빠졌다 | RSSI 룰의 TX_WEAK 선제외(위)가 되면 같이 풀린다 · 학습 배 25척 |
| `SLOT_MAP_VIOLATION` | 룰 **85.6** · G kNN **79.3** · R 88.1/79.4 (G XGB 91.5) | 룰 FN 1,783 = INTRUSION_FATDMA 643(kind 19.3) + INTRUSION_VESSEL 547(2.8, 단일 수신소) + UTC_SYNC 582(배 단위 비율 < 0.3 인 배). FP 1,973 중 1척(441813252 680행, SLOT_SYNC 배의 전 행 — 배 단위 라벨 vs 정답 2·4·6 행). kNN FN 4,093(NUM_MISMATCH kind 27.6 — 공유 공간) | 침범 둘은 수신소 2곳·예약 원장(어제 그대로). kNN 은 XGB 로 대체 |
| `REPORT_RATE_FAST` | G kNN **87.1** · R XGB 89.0 · R kNN 85.0 (룰 90.0 · G XGB 92.8) | kNN 순수 FP 268척 5,209행(이웃이 과속 배인 정상 행) · FN 1,986(TX_WEAK 겹친 배). 룰 FN 4,304 = TX_WEAK·ENV_LOSS 겹친 간격(유실로 격자가 깨짐) | kNN 공유 공간 한계 · 학습 배 29척 |

### 5-2. 90 넘은 코드 (참고)

다섯 열 모두 90 이상: `SPOOF_BASE_STATION`(룰 100 정식, ML 구조적) · `SLOT_FLOOD`(99.1/99.6/98.7/99.4/98.5) · `INTERROGATION_FLOOD`(99.9~) · `SPOOF_STATIC_DATA`(100). G 셋 기준: + `UNAUTH_CONTROL_MSG`(G XGB 만 78.2) 와 `SPOOF_POSITION_RSSI`·`SPOOF_POSITION_JUMP`·`ON_LAND`·`SLOT_TIMEOUT_BAD`·`NAV_INPUT_INVALID`·`SLOT_MAP_VIOLATION` 은 **G XGB 는 넘고 룰 또는 kNN 이 미달**.

### 5-3. 룰 수정 후보 (ds_015 를 본 뒤 생긴 것 — 이번 회차에 적용하지 않음, 사용자·코디네이터 결정)

1. `SPOOF_POSITION_RSSI`: TX_WEAK 배(§1-2 ① 배 단위 판정)를 세기 사칭의 제외 집합으로(지금은 기울기·표준편차 후보 제외만) → RSSI 룰 FP 1.9만 행·ON_LAND 룰 FN 9척이 같이 풀린다.
2. `REPORT_RATE_SLOW` TX_WEAK: 칸·시간 n ≥ 25 → 배 전체 24 h 잔차 평균 기준(2.5 SE)으로 — 약한 배가 조건을 채울 수 있게(설계값 교체, OOF 로).
3. `NAV_INPUT_INVALID` "지속" 창(10 분·10 건)을 생성기 라벨 창과 맞추기.
4. 가족 분할에서 정식 국은 제외(학습·평가 양쪽).


## 6. 거리 공식 비교 (지시서 (c)-8) — `compare_knn_metrics.py --fresh --eval-table ml_table_ds015`

학습 `ml_table_train` 의 train 행만 참조로 6종 공식을 **같은 feature 67·같은 k7·같은 관문 규칙(valid 정상 p99, 공통 관문만)** 으로 다시 만들어 ds_015 정식(B+F)에 댄 것 — §4 의 최종 kNN(전 가족 참조·코드별 관문)과는 조건이 달라 숫자가 낮다. 공식끼리 비교용. `output/datagen/knn_metric_compare.json`, 콘솔 📏 탭(띠 갱신).

| 버전 · 모드 | 유클리드 | 맨해튼 | 체비쇼프 | **코사인** | 마할라노비스 | NCA |
|---|---|---|---|---|---|---|
| G gated 평균 F1 | — | — | — | — | — | — |
| G ungated 평균 F1 | — | — | — | — | — | — |
| G macro F1(위반·정상, gated) | 78.6 | 78.7 | 77.8 | 79.7 | 77.5 | 72.4 |
| G Unknown 비율 | 5.4 | 4.4 | 4.3 | 3.8 | 0.7 | 10.5 |
| R gated 평균 F1 | — | — | — | — | — | — |
| R ungated 평균 F1 | — | — | — | — | — | — |
| R macro F1(위반·정상, gated) | 66.1 | 67.5 | 65.9 | 67.7 | 65.7 | 61.2 |
| R Unknown 비율 | 5.6 | 4.3 | 4.3 | 3.3 | 0.6 | 7.2 |
| 소요(초, G/R) | — | — | — | — | — | — |

- **코사인이 관문을 켠 상태에서 가장 좋고(G 79.7 · R 67.7) Unknown 도 적다(3.8 / 3.3%)** — 어제 ds_011(G 68.5 · R 72.9)과 같은 결론, 4겹 OOF(§3-2)와도 같은 방향. 마할라노비스는 Unknown 이 가장 적지만(0.7%) F1 은 낮고, NCA 는 7~10p 뒤진다.
- 관문을 끄면(ungated) 유클리드가 G 82.9 로 코사인 83.1 에 붙지만, 관문 없는 kNN 은 계약(Unknown 비율)에 못 쓴다.

## 7. 콘솔 (지시서 (d)) · 실해역

### 7-1. 실해역 (부산 site 1, DB 전 기간) — 15코드 룰, (d-2) 12-1 적용 전후

`build_ml_table.py --real --name real --site 1 --rules-dir output/datagen/rules_real` (808,487행 · 650척 · 620초). A1 과 다른 점: `SPOOF_POSITION_RSSI` 는 (A) 절대 잔차 경로를 끄고 (B) 자기 중앙값 뺀 1 h 국소 경로만(12-1, 잠정) · `TX_WEAK` 배 단위(§1-2 ①) · `SLOT_FLOOD` 1.6 s(12-4).

| 코드 | A1(10-09 오후) 행 / 배 | **A2(지금) 행 / 배** | kind(행) | 읽는 법 |
|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 0 / 0 | 0 / 0 | — | 실측 국 전부 목록 안, 선박 형식 기지국 메시지 없음 — 실해역에서도 판정·표시(배지) |
| `SPOOF_BASE_STATION` | 0 / 0 | 0 / 0 | **대조 불가(VDO_NA) 7,045행 · 정식 국 6** | VDO 없음 → 배지 "대조 불가" |
| `SLOT_FLOOD` | 31,231 / 12 | **2,341 / 9** | — | 1.6 s 경계: 실해역 2 s 안팎 간격 배 3척이 빠짐(정상 고속 배 또는 2.0 s 경계 과속 배) |
| `INTERROGATION_FLOOD` | 297 / 3 | 297 / 3 | — | 그대로 |
| `REPORT_RATE_FAST` | 12,103 / 87 | 14,433 / 89 | — | 1.6~2.0 s 간격이 "2 s 표 주기에 맞음"(FAST)으로 들어옴 |
| `REPORT_INTERVAL_OFFGRID` | 8,002 / 104 | 8,483 / 106 | — | 〃 |
| `REPORT_RATE_SLOW` | 10,164 / 79 (CONFIRMED 9,565 · TX_WEAK 599) | **73,532 / 87** (CONFIRMED 9,565 · **TX_WEAK 63,967**) | slow_kind | TX_WEAK 배 단위 → 해당 배(§1-2 ①)의 위치 보고 전부. 실해역 배별 세기 편차(24 h 잔차 중앙값 p5 −13.5 dB)가 그대로 "송신기 약함"으로 — 통계 기준(2.5 SE·칸 2곳)이라 실해역에선 저출력 배가 많이 걸린다(지도 환경 지표와 함께 볼 것) |
| `NAV_INPUT_INVALID` | 466,937 / 256 | 467,100 / 257 | STATUS_STUCK 301,303 · UNDEFINED 136,777 · POS_DEFAULT 28,989 · SOG_NA 31 | 가장 흔하다(그대로) |
| `SPOOF_POSITION_RSSI` | **487,756 / 418** | **214,873 / 280** | REPORT 177,640 · ABSENT 30,483 · INTERP 6,750 | **A 경로 미적용(배지)**: 절대 잔차가 집던 138척·27만 행이 빠졌다. 남은 280척은 (B) 국소 1 h 창이 자기 중앙값에서 4 dB·2.5 SE 넘게 벗어난 구간 — 실해역 배의 세기가 시간에 따라 흔들리는 몫(가림·안테나 방향·덕팅)이 여전히 걸린다 → 배별 기준선 보정은 사용자 확정 항목(NEXT_SESSION) |
| `SPOOF_POSITION_JUMP` | 275 / 19 | 275 / 19 | CLONE 180 · TELEPORT 95 | 그대로 |
| `SPOOF_STATIC_DATA` | 5,048 / 1 | 5,048 / 1 | — | 〃 |
| `ON_LAND` | 0 / 0 | 0 / 0 | — | 스푸핑 판정 배 제외 뒤 0 |
| `CH_ALTERNATION_FAIL` | 0 / 0 | 72 / 1 | — | 홍수 배 3척이 풀리면서 1척(72행)이 쌍 조건에 들어옴 |
| `SLOT_MAP_VIOLATION` | 213,446 / 453 | 213,558 / 455 | UTC_SYNC_OFFSET 184,576 · NUM_MISMATCH 21,516 · INTRUSION_VESSEL 3,128 · OFFSET_NOT_KEPT 2,043 · RESELECT 1,887 · FATDMA 408 | 그대로 |
| `SLOT_TIMEOUT_BAD` | 1,013 / 159 | 1,035 / 160 | NOT_DEC 670 · REINIT 365 (direct 872 · window 163) | 〃 |

`code_primary`: SPOOF_POSITION_RSSI 214,873 · NAV_INPUT_INVALID 187,281 · SLOT_MAP 146,941 · SLOW 22,679 · OFFGRID 3,707 · FAST 3,693 · STATIC 3,340 · FLOOD 2,341 · INTERR 297 · JUMP 275 · TIMEOUT 161 · CH 72.
표 `output/datagen/ml_table_real.parquet`(808,487 × 204), meta `pos_rssi_abs_path=false`. ML 예측·지도용 표는 §7-2.

### 7-2. 콘솔 — "표출은 이전과 그대로" + 15코드·속성 (지시서 (d) 10~12 · 12-3)

바뀐 것(커밋 bd69c1a·f1159a1·63145ea): `risk.py` DATASETS = **ds_015(평가) · 실해역**(ds_011·ds_008 은 코드 체계가 달라 목록에서 뺌, 옛 결과 파일은 `output/datagen/_backup_20261009/`) ·
속성(kind) 필터 `CODE:속성=값`(`kind_of`·`flags_matrix` — 지도·산점도·칸 상세·배 점·분 모드 요약표의 kind 비트 열 `krule_/ktruth_`·`risk_window`) · 표에 갈래 열·갈래 필터·위반 아닌 갈래 행 ·
📋 코드별 갈래 행·배 · 실해역 배지(`band_meta` 의 `pos_rssi_abs_path`·`sbs_vdo_na`) · `app.py` 띠 "코드 15(2026-10-09 재정의)"·`/api/compare` 에 `kind_rows` · `index.html` 📊 kind 참고 표·"학습 불가(구조적)" ·
`build_risk_map.py` 에 속성 열·`code_primary`·배지 meta · 예측 parquet 15코드 재예측(12-3: ds_015·실해역 G/R).

**기능별 전/후 동작 확인** (임시 :8799, 데이터 ds_015·실해역):

| 탭 | 기능 | 전(ds_011·29코드) | 후(ds_015·15코드) | 확인 |
|---|---|---|---|---|
| 📊 | 띠·G/R 버튼·코드별 F1 표·전체배 소칸·hold 표시·핵심 feature 표(SHAP)·룰 따라 하기·알려진 결함 참고 | 29코드 | **15코드** + 속성(kind)별 참고 표 105행 + `SPOOF_BASE_STATION` "학습 불가(구조적)" | `compare_render_check.js` **전부 통과**(G·R 각 13항목) · 캡처 `console_r2_compare.png` |
| 📏 | 거리 공식 6종 × G/R × gated/ungated · macro F1 · 1등 횟수 · 코드별 표 · 띠 | ds_011 | **ds_015** 로 갱신(§6) | `/api/knn_metrics` 6공식 · 캡처 `console_r2_metrics.png` |
| 🌊 | 층 전부(위반 비율·영향 점수·Unknown·FP/FN · SNR 중앙·문턱 미만·RSSI 잔차·환경 지수·SNR 잔차·위치 효과) · 룰/XGB/kNN/정답 전환 · 칸 진하기 · 배 점·항적 · 시간/분 모드·창·재생 · 원인 나누기 · PNG/CSV | 29코드 | 15코드 + **필터에 `↳ 속성 = 값` 항목**(위반 아닌 갈래는 "위반 아님" 문구·영향 0) + 실해역 배지 | `risk_render_check.js`(ds_015·real, kind 필터 브라우저=서버 오차 0 포함) — 결과 아래 · `cause_share_check.py` **전부 통과** · `minute_vs_hour_check.py --dataset ds_015` 실행(표 아래) · 캡처 `console_r2_risk.png` |
| 📋 | 위협×등급 표·코드별 표·막대·CSV/PNG·수동 확인 대비·룰 일치율 | 29코드 | 15코드 + 코드별 **갈래 행·배**(알약: 위반 갈래 붉은 테두리, 환경성 유실·미상·대조 불가 회색) + 실해역 배지 | 캡처 `console_r2_summary.png` · `/api/risk_summary` ds_015·real |
| 📄 표 | 필터(판정기·위협·코드·확률·날짜·시간·차이·미확인)·정렬·페이지·CSV·확인 표시 | | + **갈래 필터·갈래 열**(룰 kind, 정답 kind 가 다르면 작은 글씨) · 위반 아닌 갈래 행은 갈래 필터일 때만 | 위 검사에 포함 |

(채점 뒤 고친 콘솔 결함 2건 — 속성 열 결측 `pd.NA` 비교로 분 요약표·📋 집계 500 · `let RSMD` 선언이 주석에 묻힘 → 커밋 63145ea.)

`minute_vs_hour_check.py --dataset ds_015`(시간 모드 vs 분 창 60분, 격자 1 km): 칸 짝 9,663 · 배 집합이 다른 칸 짝 65.9% · 분 안에 칸 경계를 넘는 배×분 6.5%. (가) 모든 칸 짝 |차이| 중앙값 SNR 0.50 / RSSI 잔차 0.54 / SNR 잔차 0.57 dB, 90분위 2.4~2.5 dB · (나) 배 집합이 같은 칸 짝 0.38 / 0.25 / 0.26 dB, 90분위 1.7~2.0 dB — 어제 실해역과 같은 수준("중앙값의 중앙값" 효과).

`risk_render_check.js http://127.0.0.1:8799`(ds_015 룰·XGB·kNN·정답 × 층·필터·칸 상세·배 점·분 모드·원인 나누기 + 실해역 룰·XGB·kNN): **129항목 전부 통과** — 속성 필터 `CODE:속성=값` 의 브라우저 집계 = 서버 집계 오차 0, 실해역 배지 3종(대조 불가 · A 경로 미적용 · 실해역 판정)·정답 없음 띠·잠정 배지 포함. 처음 돌릴 때 1항목(실해역 띠의 코드 체계 문구가 `15코드(…)` 로 달라) 실패 → `risk.py band_meta.code_scheme` 를 "코드 15(2026-10-09 재정의)" 로 통일한 뒤 전부 통과.

**실해역 15코드 재예측(12-3, 808,487행·650척, G/R)**: kNN Unknown **G 24.0%**(194,403행) · **R 27.0%**(218,196행) — ds_015 의 3.2% 보다 훨씬 큼(실해역은 학습 분포 밖이라 "모름"이 많은 것이 정상 동작, 문턱은 실해역으로 손대지 않음). XGB `UNAUTH_CONTROL_MSG` G·R 모두 7,045행·6국 = 정식 국의 VDO 없는 행(SPOOF_BASE_STATION 과 같은 구조적 문제 — 콘솔 "실해역 판정" 배지) · `SPOOF_POSITION_RSSI` G XGB 29,681행·23척 / R XGB 66,724행·245척 / R kNN 81,787행·284척(룰 B 경로 280척) · `SLOT_FLOOD` G XGB 346행·4척 / G kNN 1,100행·27척(룰 9척) · `SPOOF_BASE_STATION` 0(대조 불가). 📋 실해역 룰 등급: T1 0척 · T2 12척 · T3 289척 · T5 492척.

`minute_vs_hour_check.py --dataset real`(시간대 16 · 격자 1 km): 칸 짝 6,977 · 배 집합이 다른 칸 짝 48.9% · 분 안에 칸 경계를 넘는 배×분 3.3%. (가) 모든 칸 짝 |차이| 중앙값 SNR 0.50 / RSSI 잔차 0.37 / SNR 잔차 0.39 dB, 90분위 1.6~1.8 dB · (나) 배 집합이 같은 칸 짝 174: 중앙값 0.00, 90분위 0.75~0.89 dB, 1 dB 초과 칸 4.0~6.3% — ds_015 와 같은 수준(시간 모드와 분 창은 서로 바꿔 써도 되는 정도의 차이).

실해역 캡처: `output/datagen/screenshots/console_r2_risk_real.png` · `console_r2_summary_real.png`.

ds_015 재예측(`predict_ml.py --verify`, verify 를 정식 무리 B+F 기준으로 고친 뒤): G·R 모두 **대조 30행 · 불일치 0 · F1 까지 같은 행 30 — 완전 일치**(`pred_ds015_G/R.meta.json["verify"]["ok"]=true`), `risk_map_ds015.parquet` 재생성(620,490행 · 15코드, 23:53). 콘솔 :8799 는 같은 값이라 검사 재실행 불필요.



## 8. 불변·회귀 · 못 한 것

**불변 확인 (HEAD vs 출발점 afd60cf)**

| 항목 | 확인 방법 | 결과 |
|---|---|---|
| 엔진 본체 `engines/knn·rulebase·xgb` · `core/` · `contract.py` · `run_test_eval.py` | `git diff --stat afd60cf HEAD -- …` | **변경 0** |
| 위협 엔진 `engines/threat/rules.py` | 〃 | 37줄(+26/−11) — 12-4 `flood_dt_tol`/`flood_dt_lo` · 12-1 `pos_rssi_abs_path` · 코디네이터 ① TX_WEAK 배 단위. 그 밖 0 |
| `output/knn/homes/realsea` · `output/knn/test_eval_log.jsonl` | mtime · git status | 손대지 않음(원장 9/2 그대로) |
| 동결본 3개 · 생성기 저장소 | 읽기만(`out/ds_012~015` manifest·known_bad) | 변경 0 |
| 코드에 호스트·절대경로·비밀번호 | 변경 diff grep(`192.168`·`password`·홈 경로) | 없음(기존 `AIS_DB_PASSWORD=_dsn["password"]` 전달 방식 그대로) |
| `output/` · `src/aisint/data_cache` · `.claude/` 커밋 | `git diff --name-only` | 없음 |
| `src/aisint/data_cache` | 룰엔진이 지운 뒤 `data/datagen_old/data_cache_backup_20261009/`(32개)로 복원, 내 작업 창 캐시(ds_015 창 8개) 삭제 | 32개 그대로 |
| 임시 콘솔 :8799 · 백그라운드 | 확인 뒤 내림 | 남긴 것 없음 |
| 문턱 | `audit_thresholds.py`: 실해역 분포로 정한 값 0(규격 9 · 설계값 50 · 논리 4 · 통계 3 · 생성측정 9) | 통과 |

**못 한 것 · 다음으로 넘기는 것**
- 골든 테스트 본체(`tests/golden/golden_check.py`)는 mac 동결본 venv 가 필요해 못 돌렸다(엔진 본체 diff 0 이 근거).
- 15코드 × 5열 중 90 미만 칸(§4·§5) — 라벨 입도(TX_WEAK)·가짜 주체 배 부수 효과·정식 국 분할·kNN 공유 공간. 룰 수정 후보 §5-3 은 사용자·코디네이터 결정 뒤 다음 회차.
- 브라우저 확장이 localhost 를 못 열어 캡처는 **헤드리스 Edge**(`msedge --headless --screenshot`)로 찍었다(`output/datagen/screenshots/console_r2_*.png`) — 클릭 조작 장면(칸 상세·분 모드)은 node 검사로 대신.
- 12-5 는 ds_012 표로 확인(§1-5). 12-4 전후는 ds_012~015 에 정상 고속 배가 벌당 1척이라 ds_011 캐시 수치가 근거(§1-6).

## 9. 커밋 (feat/datagen-viewer, 출발점 afd60cf)

| 커밋 | 내용 |
|---|---|
| bd69c1a | A2 준비 — SLOT_FLOOD 1.6 s(12-4) · 실해역 B 경로만(12-1) · kNN 코드별 관문 · XGB 결함 검사 · kind 채점 · 콘솔 ds_015/15코드/속성 필터 · 검사 갱신 |
| 0eddb53 | 코디네이터 지시 3건 — TX_WEAK 배 단위 룰 · POS_DEFAULT 지속 → 정답 ABSENT · b_only · 입력 검토표 15코드 · RUN/CHANGES 초안 |
| f1159a1 | (a)(b) 가족 분할·4벌 표·학습표·feature 더하기(kNN 상한 80) · SPOOF_BASE_STATION 구조적 표기 · CHANGES §0~§2 |
| 5280479 · 063c2b1 | CHANGES §3 XGB/kNN OOF 채택 · valid r1 · §7-1 실해역 |
| ab771cf | compare_models known_bad 15코드 이름(1회차 채점 KeyError 수정) · valid r2 |
| f14fe72 · 7b20fce · 2e1d144 | CHANGES §4 ds_015 표 · §6 거리 공식 · §5 90 미만 이유 · predict_ml verify 정식 무리 |
| b1ad8ce | NEXT_SESSION ⓪-7 · RUN 최종 · attach_rules.py |
| 63145ea | 콘솔 결함 2건(pd.NA 비교 · RSMD) |
| 5100fc7 | CHANGES §7-2 콘솔 전/후 표 · §8 불변 · §9 커밋 |
| (마지막) | `risk.py` 띠 code_scheme 통일 · CHANGES 한 줄 요약·§7-2 검사·실해역 결과·실해역 캡처 |

`output/`·`data_cache`·`.claude/` 는 커밋하지 않았다. 표·모델·예측·지도·채점·OOF·검토표는 전부 `output/datagen/`(옛 것은 `_backup_20261009/`).

