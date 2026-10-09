# 코드 재정의 2 — ds_012~014 학습 · ds_015 평가 · 15코드 F1 ≥ 90 · 콘솔 — 변경 정리 (개발자 A2)

- 날짜: 2026-10-09 저녁 · 브랜치 `feat/datagen-viewer`(출발점 afd60cf = A1 끝) · 지시서 `2026-10-09-retrain-spec-A2.md`((d-2) 포함)
- 실행 안내 `2026-10-09-retrain-RUN.md` · 앞 단계 A1 `2026-10-09-code-redesign-CHANGES.md` · 어제 규약 `2026-10-08-retrain-CHANGES.md` · 커밋: §9

한 줄 요약 — (채점 뒤 채움)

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
| ① | `TX_WEAK` 는 **배의 속성** — 조건(칸 2곳·2.5 SE·지속)을 만족한 배의 위치 보고 행 전부에 `slow_kind=TX_WEAK` | `rules.report_rate_slow`: `k_tx = d.mmsi.isin(txweak_ships)`(창 무관) · ENV_LOSS/CONFIRMED/UNKNOWN 은 `~k_tx` | ds_012: 룰 TX_WEAK 53행(창 안) → (재표 뒤 채움) · 정답 TX_WEAK 12,270행(A+F 14척) |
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
| ml_table_ds014 | 280,127 | 757 | 368 | 〃 · (채움) · 8,637행(34척) |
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

## 3. 조정 회차 — 가족 4겹 OOF — (채움)

## 4. 최종 채점 ds_015 (한 번) — (채움)

## 5. 90 미만 코드마다 이유와 필요한 것 — (채움)

## 6. 거리 공식 비교 — (채움)

## 7. 콘솔 (지시서 (d)) · 실해역 — (채움)

## 8. 불변·회귀 · 못 한 것 — (채움)

## 9. 커밋

| 커밋 | 내용 |
|---|---|
| bd69c1a | A2 준비 — SLOT_FLOOD 1.6 s 경계(12-4) · 실해역 B 경로만(12-1) · kNN 코드별 관문 · XGB 결함 검사 · kind 채점 · 콘솔 ds_015/15코드/속성 필터 · 검사 갱신 |
