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


## 5. 90 미만 코드마다 이유와 필요한 것 — (채움)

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


## 8. 불변·회귀 · 못 한 것 — (채움)

## 9. 커밋

| 커밋 | 내용 |
|---|---|
| bd69c1a | A2 준비 — SLOT_FLOOD 1.6 s 경계(12-4) · 실해역 B 경로만(12-1) · kNN 코드별 관문 · XGB 결함 검사 · kind 채점 · 콘솔 ds_015/15코드/속성 필터 · 검사 갱신 |
