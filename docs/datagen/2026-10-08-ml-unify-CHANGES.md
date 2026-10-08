# ML 통합 1 — 룰베이스 9코드 합치기 · feature 전부+SHAP 거르기 · 문턱 근거 감사 · 룰 보완 — 변경 정리 (개발자 A)

- 날짜: 2026-10-08 · 브랜치 `feat/datagen-viewer`(HEAD 773953c 에 이어서) · 지시서 `docs/datagen/2026-10-08-ml-unify-spec-A.md`
- 실행 안내 `docs/datagen/2026-10-08-ml-unify-RUN.md` · feature 정의 `docs/datagen/2026-10-01-model-features.md` §5(갱신)
- 커밋: `06de510`(1단계) · 이 문서 커밋(2단계) — §8

한 줄 요약 — 위협 엔진 19코드에 **동결 룰베이스 9코드**를 학습 목표로 더해 **28코드**를 XGBoost·kNN 두 버전(G 정답·R 룰)이 배우고 ds_008 정답으로
룰(위협 엔진 + 동결 룰베이스)·XGBoost·kNN 을 같은 시험지에서 채점했다. feature 는 후보 100개를 **전부 넣고 XGBoost TreeSHAP 으로 거른다**
(cutoff 는 90/95/99 를 valid F1 로 비교해 고름). 위협 엔진 문턱 52항목에 출처를 달고, RI_DIST_BAD 의 세 값(0.5·60·0.5)은 분포와 룰 F1 로
근거를 만들었다. 룰은 Table 1 전체(정박 180 s·변침)로 보완했다. 동결본·엔진 본체(knn·core·rulebase·xgb)는 수정 0.

---

## 1. 룰베이스 9코드 합치기 (지시서 §1)

### 1-1. 대응표 — 동결 룰베이스 13코드 ↔ 생성기 라벨 ↔ 위협 19코드 ↔ 처리

출처: `score_rules.CRITERION_TO_CODES`(기준 → 룰 코드), `score_threat.CODE_TO_CRITERION`(위협 코드 → 기준), ds_007·ds_008 정답지 라벨 수.
처리 (ㄱ) 라벨 있음 → 학습 목표 / (ㄴ) 생성기에 시나리오 없음 → 보고만(개발자 B 후속 후보) / (ㄷ) 위협 19코드와 같은 기준 → 둘 다 두되 중복 표기.

| 동결 룰베이스 코드 | 규칙군 | 생성기 라벨(기준) · ds_007 / ds_008 배 수 | 같은 기준의 위협 19코드 | 처리 |
|---|---|---|---|---|
| `RI_TOO_FAST` | R1-1 | RI_TOO_FAST · 16 / 14척 | `RI_DIST_BAD`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) RI_DIST_BAD 와 같은 정답 — 둘 다 채점 |
| `RI_UNDER_REPORT` | R1-1 | RI_UNDER_REPORT · 15 / 16척 | 없음 → §4-2 `RI_DIST_SLOW` 검토 | (ㄱ) 학습 목표 |
| `RI_INTERVAL_BAD` | R1-1 | RI_INTERVAL_BAD · 16 / 15척 | 없음 | (ㄱ) 학습 목표 |
| `TIMEOUT_NOT_DECREMENTED` | R1-2 | TIMEOUT_NOT_DECREMENTED · 13 / 15척 | 없음 | (ㄱ) 학습 목표 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | R1-2 | TIMEOUT_OUT_OF_RANGE · 13 / 14척 | `TIMEOUT_DIST_BAD`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) 같은 정답 |
| `SLOT_NUM_MISMATCH` | R1-2 | SLOT_OFFSET_MISMATCH · 15 / 12척 (기준은 SLOT_SYNC_OFFSET 에도 대응) | 없음 (사용자 질문 4 의 "예고 슬롯 대조" 축) | (ㄱ) 학습 목표 |
| `SLOT_NUM_OFFSET_SYNC` | R1-2 | SLOT_SYNC_OFFSET · 15 / 16척 | `SLOT_SYNC_OFFSET_DIST`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) 같은 정답 |
| `SLOT_CHAIN_BAD` | R1-2 (선박 단위 1행) | SLOT_OFFSET_MISMATCH 의 둘째 대응 코드 | 없음 | (ㄴ/참고) 선박 단위 판정이라 행 라벨이 아니다 — `y_rule__SLOT_CHAIN_BAD` 참고 열로만(그 배 위치 보고 행 전개), 학습 목표 아님 |
| `CH_NO_ALTERNATION` | R5 (선박 단위) | CH_ALTERNATION_FAIL · 15 / 15척 | `CH_ALTERNATION_FAIL` | (ㄷ) 위협 코드가 이미 목표 — 참고 열 `y_rule__CH_NO_ALTERNATION` 만(중복) |
| `CH_SINGLE_CHANNEL` | R5 (선박 단위) | CH_ALTERNATION_FAIL | `CH_ALTERNATION_FAIL` | (ㄷ) 위와 같음 |
| `INTRUSION_OFFENSE` | R1-3 (프레임 키) | SLOT_INTRUSION_VESSEL · 16 / 16척 | 없음 | (ㄱ) 학습 목표 |
| `INTRUSION_HABITUAL` | R1-3 (선박 단위) | SLOT_INTRUSION_VESSEL 의 둘째 대응 | 없음 | (ㄴ/참고) 참고 열만 — 상습 판정은 선박 통계 |
| `FATDMA_INTRUSION` | R1-3 (프레임 키) | SLOT_INTRUSION_FATDMA · 36 / 39척 | 없음 | (ㄱ) 학습 목표 (옛 LABEL_EXCLUDE 사유였던 생성기 Msg 20 644슬롯 결함은 ds_005 에서 고쳐짐 — 11슬롯) |

- **빠진 룰(= 생성기에 시나리오가 없는 룰)**: 동결 룰베이스 29규칙 중 위반 13코드 가운데 라벨이 없는 것은 선박 단위 넷(SLOT_CHAIN_BAD·INTRUSION_HABITUAL·
  CH_NO_ALTERNATION·CH_SINGLE_CHANNEL)뿐이고, 앞의 둘은 "행 라벨이 있는 코드의 선박 통계판"이라 별도 시나리오가 필요 없다. CH 둘은 위협 코드
  CH_ALTERNATION_FAIL 과 같은 기준이다. 즉 **생성기에 시나리오가 아예 없는 룰베이스 위반 코드는 없다** — 보류(hold) 코드 12종은 판정이 아니라 보류라 라벨 대상이 아니다.
- 학습 목표 코드 목록의 한 곳: `src/aisint/risk/threats.py` `ml_codes()` = `engines/threat/rules.CODES`(19) + `core/codes.EVENT9`(9). `RULE_ML_CODES = EVENT9`.

### 1-2. 어떻게 (파일:줄)

| 파일:줄 | 내용 |
|---|---|
| `src/aisint/risk/threats.py:143` `RULE_ML_CODES` · `:146` `ml_codes()` | 코드 목록의 한 곳 = 위협 엔진 `CODES` + `core.codes.EVENT9`. 늦은 import 로 순환 없음 |
| `scripts/datagen/run_rules.py:106` `_safe` · `:121` `--out-dir` | 동결 룰베이스를 벌마다 따로 산출(`rules_<벌>/df·events·vessels·registry`). 시각까지 준 구간(공백·콜론)이 캐시 파일 이름을 깨뜨리던 것을 `20200312T0900` 꼴로. 엔진 본체 무변경 |
| `scripts/datagen/build_ml_table.py:59` `--rules-dir` · `:426` `_status_sql` · `:441` `_m20_timeout_sql` · `:499` `attach_rulebase` | `--name` 모드가 `rules_<name>/events.parquet` 를 **동결 `core/labels.attach_labels`·`attach_hold_flags` 로** 조인(시각 키 7코드·프레임 키 침범 2코드, 학습 라벨을 만들던 코드 그대로) → `y_rule__<EVENT9>`·`hold_R1-1/R1-2/R1-3(/R5)`·`rule_seen`(룰이 본 행). 선박 단위 4코드는 `RULE_VESSEL_REF`(`:493`)로 참고 열. 규칙군 표가 registry 와 다르면 멈춤. 항해 상태(`status`)·Msg 20 timeout 은 엔진 조회에 없어 스크립트 부가 조회로 붙인다(엔진 `threat/data.py` 무변경; 실해역 DB 의 `ais_msg_2` 부재는 `_existing` 로 분기) |
| `scripts/datagen/ml_features.py:42` `CODES` · `:48` `TRUTH_CRITERION` · `:67` `HOLD_GROUP` | 29코드(아래 §4-2 로 위협 20 + 룰베이스 9) · 코드→정답 기준 이름(`score_threat.CODE_TO_CRITERION` 과 어긋나면 표 만들기가 멈춤) · 규칙군 |
| `scripts/datagen/train_ml.py:211` · `train_knn.py:111` `held_matrix` · `compare_models.py:135` `keep_mask`·`:145` `both` | hold 정책 — 룰 채점·버전 R 은 hold 제외(primary), 버전 G 는 포함(primary)이고 다른 쪽 수치를 `hold_included`/`hold_excluded` 로 나란히(코디네이터 잠정 결정, §6) |
| `src/aisint/apps/console/app.py:187` `_feature_summary` · `static/index.html:560` `featureTable` · `:552` | 📊 탭: 코드 수 자동(29), hold 안내, F1 칸 아래 "hold 포함/제외" 값, 핵심 feature 표 |
| `src/aisint/apps/console/risk.py:57` `CODES = TH.ml_codes()` · `:209` `absent_codes` · `scripts/datagen/build_risk_map.py` | 🌊·📋 탭이 29코드. 표에 없는 코드 열은 0 으로 채우고 meta 에 적는다(실해역 표는 동결 룰베이스를 안 돌려 9코드가 없다) |

ds_007 표(A+F 무리, 278,310행·254척): 정답지 조인 100.00%, **룰이 본 위치 보고 행 100.00%**(동결 df 와 키 일치), hold 행 R1-1 319 · R1-2 386,150(수신소 전체 기준) ·
R1-3 (표 meta). 코드별 정답/룰 양성과 hold 제외 후 정답은 `ml_table_ds007.meta.json`.

## 2. feature 전부 넣고 SHAP 으로 거르기 (지시서 §2)

### 2-1. 후보 100개 (기존 65 + 새 35) — 뜻은 feature 문서 §5·사전

새 35개: 보고주기 12(`status`·`turning`·`nominal_t1`·`nominal_ratio_t1`·`k_multiple`·`grid_dev_norm`·`dt_med_10`·`dt_p10_10`·`dt_p90_10`·`ri_p10_ratio_10`·
`ri_slow_rate_60`·`dt_cv_20`), 통신상태 11(`to_chain_err`·`to_chain_err_rate_40`·`to_reinit_bad`·`promise_kept`·`promise_err_slots`·`promise_keep_rate_20`·
`promise_kept_next`▶·`slot_num_mismatch`·`slot_num_delta`·`slot_num_mismatch_rate`·`resel_dev_ni`), 점유·침범 5(`slot_occupancy_n`·`slot_owned_by_other`·
`owned_dist_km`·`slot_promised_by_other`·`is_reserved_fatdma`), 위치 3(`frame_rssi_spread`·`heading_rate`·`track_bend_deg`), 세기 3(`snr_resid`·`_mean_1h`·`_mean_24h`),
채널 1(`single_ch_run_share`). 금지 검사(`check_features`)는 후보·핵심·절단 경계·kNN 목록 전부에 건다. 2시간 스모크(`feat_smoke`)에서 뜻대로 갈리는지 확인:
`is_reserved_fatdma` 정답 FATDMA 행 평균 0.73 vs 음성 0.002(Msg 20 offset 을 송신 슬롯 기준 상대값으로 펼친 것이 맞음), `slot_num_mismatch` 1.00 vs 0.07,
`to_chain_err_rate_40` 1.00 vs 0.01, `nominal_ratio_t1` RI_TOO_FAST 0.31 vs 2.17, `ri_p10_ratio_10` RI_UNDER_REPORT 2.1 vs 0.92, `grid_dev_norm` RI_INTERVAL_BAD 0.25 vs 0.09.
`slot_occupancy_n` 은 수신소 하나의 복호 행에서는 늘 1(충돌이면 한쪽만 복호) — 무정보라 SHAP 이 거른다.

### 2-2. 거르기 결과 (버전 G 기준 — 두 버전은 같은 feature 를 쓴다는 원칙, 버전 R 비교표는 `feature_selection_R.json`)

- 방법: xgboost pred_contribs(TreeSHAP) · cumulative share cutoff · revert if valid F1 drop > 0.5%p · winsorize p0.1/p99.9 of normal-ship train rows adopted per code if valid F1 improves · 표 ml_table_ds007.parquet · 버전 G(hold include) · SHAP 표본 60,000행 · XGBoost 200라운드(조기 종료 20) · 97.4초

| cutoff | 거른 뒤 − 전부 valid F1 평균(%p) | 평균 feature 수 | 0.5%p 넘게 나빠진 코드 |
|---|---|---|---|
| 0.9 | -11.43 | 8.9 | 11 |
| 0.95 | -6.00 | 12.8 | 10 |
| 0.99 | -4.55 | 20.3 | 8 |

→ 채택 cutoff **0.99**(세 값 모두 평균이 떨어졌고 가장 덜 떨어진 값; 코드별로 0.5%p 넘게 떨어지면 되돌린다).

| 코드 | train/valid 양성 | 핵심 / 후보 | 핵심 몫 | valid F1 전부 → 핵심 → 절단 | 상위 5 feature (SHAP 몫 %) |
|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 534/239 | 100 / 100 (되돌림) | 100% | 100.0 → 100.0 → 100.0 | mmsi_n_msg4 66.4, mmsi_m20_frames 30.0, mmsi_ship_fmt 3.0, mmsi_base_fmt 0.5, m20_layout_share 0.1 |
| `SPOOF_BASE_STATION` | 447/462 | 12 / 100 | 99% | 50.7 → 50.7 → 50.7 | mmsi_ship_fmt 66.2, mmsi_base_fmt 12.4, rssi_resid_mean_1h 7.8, vdo_gap_ms 3.1, mmsi_n_msg4 3.0 |
| `SLOT_FLOOD` | 11,372/5,419 | 28 / 100 | 99% | 99.9 → 100.0 → 93.6 | frame_n_reports 63.6, anchor_dist_km 9.7, dt_p10_10 5.4, slot_num_mismatch 3.4, slots_in_frame 3.0 |
| `GHOST_FLEET` | 0/0 | 학습 불가 — train 양성 0행 < 30 | | | |
| `INTERROGATION_FLOOD` | 4,357/4,939 | 29 / 100 | 99% | 94.9 → 94.9 → 97.2 ✔ | dist_site_km 38.2, slots_in_frame 11.0, mt_pos 8.3, snr_resid_mean_1h 6.8, frame_query_max 4.3 |
| `SPOOF_POSITION_RSSI` | 609/139 | 6 / 100 | 100% | 100.0 → 100.0 → 100.0 | residency_min 44.8, has_msg5 42.7, rssi_resid_n_24h 4.7, timeout_hi_40 4.6, static_dims_n 1.9 |
| `SPOOF_STATIC_DATA` | 1,918/705 | 100 / 100 (되돌림) | 100% | 72.0 → 72.0 → 72.0 | residency_min 42.7, speed 20.6, snr_resid_mean_24h 18.8, rssi_resid_z_24h 4.7, timeout_hi_40 4.2 |
| `ON_LAND` | 8,404/535 | 24 / 100 | 99% | 74.9 → 74.9 → 74.9 | on_land_rate 78.4, on_land_cell 9.6, frame_pos_spread_km 3.0, implied_kn 1.7, dt_prev 0.8 |
| `SLOT_RESELECT_OUT_OF_SI` | 877/541 | 100 / 100 (되돌림) | 100% | 97.7 → 97.7 → 97.7 | resel_hidev_rate 78.3, residency_min 9.1, timeout_hi_all 2.1, mmsi_chA_share 2.1, rssi_resid_n_24h 1.6 |
| `SLOT_SYNC_OFFSET_DIST` | 455/12,775 | 25 / 100 | 99% | 0.0 → 0.0 → 0.0 | rssi_resid_n_24h 21.6, slot_num_mismatch_rate 20.6, timeout_hi_all 15.4, snr_resid_mean_24h 10.6, mmsi_chA_share 7.6 |
| `TIMEOUT_DIST_BAD` | 560/284 | 45 / 100 | 99% | 49.9 → 51.1 → 50.6 | timeout_hi_all 51.5, timeout_hi_40 7.4, rssi_resid_n_24h 7.1, residency_min 5.7, snr_resid_mean_24h 4.2 |
| `RI_DIST_BAD` | 30,387/16,226 | 23 / 100 | 99% | 27.9 → 27.9 → 46.5 ✔ | ri_p10_ratio_10 32.4, mmsi_chA_share 17.3, snr_resid_mean_24h 11.2, ri_fast_rate_60 7.1, residency_min 6.7 |
| `SPOOF_BASE_STATION:FOREIGN` | 260/63 | 4 / 100 | 100% | 100.0 → 100.0 → 100.0 | mmsi_ship_fmt 76.9, mmsi_base_fmt 18.3, wl_adjacent 3.3, station_has_vdo 1.3 |
| `UNAUTH_ASSIGNMENT` | 517/166 | 4 / 100 | 99% | 100.0 → 100.0 → 100.0 | mt_16 83.5, birth_crowd 14.3, mmsi_ship_fmt 0.9, mmsi_m20_frames 0.7 |
| `UNAUTH_CHANNEL_MGMT` | 691/144 | 3 / 100 | 99% | 100.0 → 100.0 → 100.0 | mt_2223 93.4, birth_crowd 5.0, mmsi_ship_fmt 1.0 |
| `UNAUTH_RESERVATION` | 1,080/285 | 4 / 100 | 99% | 100.0 → 100.0 → 100.0 | m20_layout_share 64.3, mt_20 21.9, mmsi_m20_frames 11.8, mmsi_n_msg4 1.3 |
| `SPOOF_CLONE` | 607/568 | 11 / 100 | 99% | 100.0 → 100.0 → 100.0 | anchor_dist_km 47.7, mmsi_split_run 33.6, to_chain_err_rate_40 6.0, dist_site_km 4.8, ri_fast_rate_60 2.4 |
| `SPOOF_TELEPORT` | 129/163 | 100 / 100 (되돌림) | 100% | 31.8 → 31.8 → 31.6 | dist_site_km 28.8, residency_min 25.8, on_land_rate 11.0, anchor_dist_km 9.3, snr_resid_mean_1h 4.6 |
| `CH_ALTERNATION_FAIL` | 1,048/1,834 | 14 / 100 | 99% | 4.6 → 4.6 → 4.6 | single_ch_run_share 29.6, residency_min 17.0, snr_resid_mean_24h 10.7, frame_nch 9.6, rssi_resid_n_24h 8.5 |
| `RI_DIST_SLOW` | 2,860/183 | 100 / 100 (되돌림) | 100% | 48.8 → 48.8 → 48.4 | ri_slow_rate_60 45.2, rssi_resid_n_24h 6.8, dist_site_km 6.6, ri_p10_ratio_10 4.2, promise_keep_rate_20 4.0 |
| `RI_TOO_FAST` | 30,387/16,226 | 23 / 100 | 99% | 27.9 → 27.9 → 46.5 ✔ | ri_p10_ratio_10 32.4, mmsi_chA_share 17.3, snr_resid_mean_24h 11.2, ri_fast_rate_60 7.1, residency_min 6.7 |
| `RI_INTERVAL_BAD` | 10,365/989 | 100 / 100 (되돌림) | 100% | 4.1 → 4.1 → 0.0 | mmsi_chA_share 68.2, rssi_resid_n_24h 11.5, rssi_resid_z_24h 8.0, rssi_resid_mean_24h 3.6, timeout_hi_all 3.4 |
| `RI_UNDER_REPORT` | 2,860/183 | 100 / 100 (되돌림) | 100% | 48.8 → 48.8 → 48.4 | ri_slow_rate_60 45.2, rssi_resid_n_24h 6.8, dist_site_km 6.6, ri_p10_ratio_10 4.2, promise_keep_rate_20 4.0 |
| `SLOT_NUM_MISMATCH` | 1,494/879 | 11 / 100 | 99% | 100.0 → 100.0 → 100.0 | slot_num_mismatch_rate 41.6, slot_num_delta 25.0, sync_mult_rate 11.8, slot_num_mismatch 4.9, residency_min 4.8 |
| `SLOT_NUM_OFFSET_SYNC` | 455/12,775 | 25 / 100 | 99% | 0.0 → 0.0 → 0.0 | rssi_resid_n_24h 21.6, slot_num_mismatch_rate 20.6, timeout_hi_all 15.4, snr_resid_mean_24h 10.6, mmsi_chA_share 7.6 |
| `TIMEOUT_NOT_DECREMENTED` | 5,072/13 | 9 / 100 | 99% | 100.0 → 100.0 → 0.0 | timeout_hi_40 40.3, timeout_hi_all 29.9, to_chain_err_rate_40 17.5, promise_keep_rate_20 5.9, residency_min 2.1 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 560/284 | 45 / 100 | 99% | 49.9 → 51.1 → 50.6 | timeout_hi_all 51.5, timeout_hi_40 7.4, rssi_resid_n_24h 7.1, residency_min 5.7, snr_resid_mean_24h 4.2 |
| `INTRUSION_OFFENSE` | 377/5 | 30 / 100 | 99% | 0.0 → 0.0 → 0.0 | residency_min 21.9, birth_crowd 20.0, rssi_resid_n_24h 12.0, timeout_hi_all 6.4, promise_keep_rate_20 5.4 |
| `FATDMA_INTRUSION` | 372/412 | 100 / 100 (되돌림) | 100% | 20.5 → 20.5 → 18.1 | residency_min 23.4, is_reserved_fatdma 17.0, dist_site_km 15.6, snr_resid_mean_24h 3.5, rssi_resid_z_24h 3.2 |

kNN 공통: 지금 36개 — gated 평균 F1 55.1 · ungated 63.8 · Unknown 9.4% (52차원) | 핵심 합집합 60개 — gated 52.9 · ungated 65.2 · Unknown 24.0% (112차원) → **36개 유지**(gated 평균 기준, 채점 코드 28개).

- **주의(발견)**: 여러 코드에서 배 단위 상수(`residency_min`·`rssi_resid_n_24h`·`mmsi_chA_share`)가 상위에 온다(예 SPOOF_POSITION_RSSI 는 `residency_min` 45% +
  `has_msg5` 43%). 이것은 "그 코드의 물리량"이 아니라 **주입된 배를 외우는 축**일 수 있다 — ds_007 valid 는 같은 벌의 다른 배라 걸러지지 않는다. ds_008(B 무리) 채점이
  이 의심을 가르는 시험이고(§5 표), 외우기로 확인되면 A2 에서 그 feature 를 후보에서 빼야 한다(금지 목록 확장 후보).
- valid F1 이 분할에 민감하다: 같은 표에서 정답 열이 29개로 늘자 `split_mmsi` 의 층화 순서가 바뀌어 train/valid 배가 달라졌고, RI_DIST_BAD 의 "전부" valid F1 이 99.0 → 27.9
  로 움직였다(코드당 양성 배 5~8척, valid 2척 수준). 그래서 §2-3 되돌림 기준 0.5%p 는 보수적이며, 최종 판단은 ds_008 로 한다.
- 이상치 절단(정상 배 p0.1/p99.9)은 3코드에서 채택(INTERROGATION_FLOOD·RI_DIST_BAD/RI_TOO_FAST) — 경계는 설정 JSON `selection.per_code[코드].winsorize.bounds` 와
  `models_G|R/report.json` 에 코드별로 남고 예측이 같은 값을 쓴다.

## 3. 문턱 근거 감사 (지시서 §3)

스크립트 `scripts/datagen/audit_thresholds.py` — (1) `THRESHOLDS` 전 항목의 출처 표(`SOURCES`, rules.py 주석·DESIGN §5-4·RESULTS §13·09-30 CHANGES 에서 모음),
(2) 문턱마다 짝 feature 의 **배 단위** 분포(ds_007+ds_008 정상 배 = 정답지 라벨이 하나도 없는 배 vs 그 코드 주입 배, 실해역 site 1 전 배)와 갈림 구간
(정상 p99 ↔ 주입 p1), (3) RI_DIST_BAD 세 값은 룰을 실제로 바꿔 돌린 F1. 산출 `output/datagen/threshold_audit/threshold_audit.json`·그림 25장.

### 3-1. RI_DIST_BAD 0.5·60·0.5 — 반드시 측정

**세 값의 뜻**: 과속 배율 0.5 = "간격이 Table 1 공칭의 절반 미만이면 과속"(생성기 주입은 공칭의 0.2~0.4배 → 격자 2/6/10 으로 맞춤, `AnomalyInjector`), 창 60건 =
공칭 10 s × 60 ≈ 10분(판정 지연은 중심창이라 그 절반 5분), 비율 0.5 = 창의 절반이 과속이면 위반.

(가) 룰 F1 sweep (룰 실행, 수신소 1 VDM 위치 보고 행, 정답 RI_TOO_FAST, 38조합 중 상위 12 + 현행):

| 과속 배율 | 창(건) | 비율 | Table 1 상태·변침 | F1 ds_007 | F1 ds_008 | 평균 | 오탐 배(두 벌 합) | 판정 지연(공칭 10 s 기준 창 절반) |
|---|---|---|---|---|---|---|---|---|
| 0.5 | 120 | 0.3 | 켬 | 95.3 | 96.8 | 96.1 | 36 | 600 s |
| 0.5 | 60 | 0.3 | 켬 | 95.2 | 96.6 | 95.9 | 50 | 300 s |
| 0.4 | 120 | 0.3 | 켬 | 94.6 | 95.6 | 95.1 | 33 | 600 s |
| 0.7 | 120 | 0.3 | 켬 | 92.4 | 97.4 | 94.9 | 44 | 600 s |
| 0.6 | 120 | 0.3 | 켬 | 92.1 | 97.4 | 94.7 | 37 | 600 s |
| 0.4 | 60 | 0.3 | 켬 | 94.3 | 95.0 | 94.7 | 46 | 300 s |
| 0.5 | 20 | 0.3 | 켬 | 94.1 | 95.1 | 94.6 | 131 | 100 s |
| 0.7 | 60 | 0.3 | 켬 | 91.9 | 97.2 | 94.6 | 74 | 300 s |
| 0.6 | 60 | 0.3 | 켬 | 91.9 | 97.2 | 94.5 | 52 | 300 s |
| 0.6 | 20 | 0.3 | 켬 | 91.0 | 95.8 | 93.4 | 138 | 100 s |
| 0.5 | 120 | 0.5 | 켬 | 94.3 | 92.5 | 93.4 | 26 | 600 s |
| 0.4 | 20 | 0.3 | 켬 | 93.3 | 93.4 | 93.3 | 128 | 100 s |
| 0.5 | 60 | 0.5 | 켬 | 94.1 | 92.1 | 93.1 | 29 | 300 s |
| 0.5 | 60 | 0.5 | 끔 | 90.7 | 85.9 | 88.3 | 56 | 300 s |

(나) 배 단위 분포 — Table 1 공칭 기준 "과속 비율(60건 창 최댓값)": (§3-1 표는 chain2 감사 결과로 아래에 붙임)

| 배율 | ds 정상 배 p50 / p90 / p99 / max | 주입 배 min / p1 / p10 / p50 | 실해역 p50 / p90 / p99 | 비율 0.3/0.5/0.7 넘는 정상 배 | 비율 이하 주입 배 | 실해역 넘는 배 |
|---|---|---|---|---|---|---|
| 0.4 | 0.02 / 0.15 / 0.32 / 0.83 | 0.52 / 0.52 / 0.69 / 0.93 | 0.00 / 0.44 / 1.00 | {'0.3': 5, '0.5': 2, '0.7': 2} | {'0.3': 0, '0.5': 0, '0.7': 2} | {'0.3': 85, '0.5': 44, '0.7': 20} |
| 0.5 | 0.02 / 0.15 / 0.32 / 0.83 | 0.65 / 0.66 / 0.79 / 0.98 | 0.00 / 0.50 / 1.00 | {'0.3': 5, '0.5': 2, '0.7': 2} | {'0.3': 0, '0.5': 0, '0.7': 2} | {'0.3': 92, '0.5': 52, '0.7': 28} |
| 0.6 | 0.03 / 0.16 / 0.32 / 0.83 | 0.70 / 0.71 / 0.85 / 1.00 | 0.00 / 0.53 / 1.00 | {'0.3': 5, '0.5': 2, '0.7': 2} | {'0.3': 0, '0.5': 0, '0.7': 1} | {'0.3': 100, '0.5': 57, '0.7': 30} |
| 0.7 | 0.03 / 0.19 / 0.40 / 0.95 | 0.82 / 0.82 / 0.87 / 1.00 | 0.00 / 0.64 / 1.00 | {'0.3': 10, '0.5': 2, '0.7': 2} | {'0.3': 0, '0.5': 0, '0.7': 0} | {'0.3': 108, '0.5': 76, '0.7': 44} |

**결론**: **세 값은 그대로 둔다(0.5 · 60 · 0.5), 단 공칭 주기는 Table 1 전체로(§4-1).** 근거 —
① 비율 0.5: 과속 배율 0.5 기준 "창 과속 비율 최댓값"이 정상 배 p99 **0.32** ↔ 주입 배 p1 **0.66** 으로 갈라지고 0.5 는 그 한가운데다(정상 배 중 0.5 를 넘는 배 2척 = 오탐 후보, 주입 7척은 전부 0.5 초과).
sweep 에서 비율 0.3 이 F1 평균 95.9(현행 93.1)로 더 높지만 0.3 은 정상 p99(0.32) 바로 밑이라 정상 배 5척·실해역 92척(0.5 는 52척)이 걸린다 — 재현율을 사려고 갈림 구간 밖으로 나가는 값이라
채택하지 않았다(A2 에서 valid 로 다시 볼 후보로만 남김). ② 과속 배율 0.5: 생성기 주입이 공칭의 0.2~0.4배(격자 2/6/10 으로 맞춤)라 0.5 는 주입(≤0.4)과 정상(1.0, 변침 0.33 은 이제 공칭에
반영)을 가르는 중간값이고, 0.4~0.7 어느 값에서도 분포 갈림(정상 p99 ≤ 0.40 ↔ 주입 p1 ≥ 0.52)이 유지된다. ③ 창 60: 공칭 10 s × 60 = 10분, 중심창이라 **판정 지연 5분**. 창 120 은 F1 +0.2
(96.1 vs 95.9 at 비율 0.3) 에 지연 10분, 창 20 은 오탐 배가 2~3배(131 vs 50) — 60 이 지연·오탐의 균형점이다. 룰 F1 전후: Table 1 반영으로 ds_007 90.7→94.1, ds_008 85.9→92.1(§4-1 표).

### 3-2. 전 항목 출처 표

값마다 출처 종류 — 규격 조항 / 측정(어떤 데이터로) / 근거 없음 / 미사용·제외용·참고값. "ds 정상 배"는 ds_007+ds_008 에서 정답지 라벨이 하나도 없는 배, "주입 배"는 그 코드가 주입된 배,
배 통계는 그 배 행의 최댓값(max)·최솟값(min)·p90 또는 행 단위(row). 갈림 구간 = 정상 p99 ~ 주입 p1(작으면 위반인 문턱은 반대). 판단: 유지(갈림 안) / 검토(갈림 밖) / 겹침(룰 F1 로 판단) / 측정 불가(한쪽 표본 없음).
그림: `output/datagen/threshold_audit/<문턱>.png`.

| 문턱 | 값 | 출처 종류 | 근거·측정 | feature(배 통계) | ds 정상 배 p50/p99 | ds 주입 배 p1/p50 | 실해역 p50/p99 | 갈림 구간 | 판단 |
| `sync_unit` | 37.5 | 규격 | ITU-R M.1371-6 §3.3.7.2.2 — 1 프레임 60 s = 2250 슬롯 → 1 s = 37.5 슬롯 | – | – | – | – | – | – |
| `sync_unit_tol` | 4.0 | 근거없음 | 주석은 '규격' 이라 하나 규격에 허용오차는 없다. 4 슬롯 ≈ 0.107 s. 아래 sync_mult_dev 분포로 본다 | `sync_mult_dev` row | 0 / 0 | 0 / 0 | 0 / 17.5 | 17 ~ 0 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `slot_flood_per_frame` | 50 | 측정 | 규격 Rr 30(§4.2.1 Table 1 최단 2 s) → 실측 오탐을 줄여 50 (DESIGN §5-4) | `slots_in_frame` max | 6 / 17 | 55.6 / 145 | 7 / 31 | 17 ~ 55.6 | 유지 — 갈림 구간 안 |
| `timeout_window` | 40 | 근거없음 | 이동창 40건 — 문서에 근거 없음(TIMEOUT_DIST_BAD 신설 때 임의) | – | – | – | – | – | – |
| `timeout_high_ratio` | 0.02 | 측정 | RESULTS §13 라벨 수리 때 정한 값. 아래 timeout_hi_40 분포 | `timeout_hi_40` min | 0.35 / 0.602 | 0 / 0 | 0.325 / 0.613 | 0.338 ~ 0.225 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `interrogation_per_frame` | 2 | 측정 | 정상은 망 전체 프레임당 1회 남짓(rules.py 주석) — 아래 query_in_frame 분포 | `query_in_frame` max | 1 / 2 | 2 / 78 | 0 / 1 | 2 ~ 2 | 검토 — 갈림 구간 밖 |
| `ghost_new_mmsi_per_frame` | 8 | 측정 | 실측 프레임당 새 MMSI 중앙 1·상위 25% 도 1(rules.py 주석) — 아래 birth_crowd 분포 | `birth_crowd` max | 1 / 6 | 1 / 20 | 1 / 57 | 6 ~ 1 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `ghost_max_residency_min` | 20 | 측정 | 가짜 선박은 몇 분 떠 있다 사라진다 — 아래 residency_min 분포 | `residency_min` max | 1.12e+03 / 1.44e+03 | 3 / 7 | 285 / 874 | 8 ~ 10 | 검토 — 갈림 구간 밖 |
| `static_window` | 20 | 미사용 | 고정 송신기(옛 SPOOF_STATIC_TX) 창 — 현재 룰이 쓰지 않는다 | – | – | – | – | – | – |
| `static_rssi_std` | 1.0 | 미사용 | 위와 같음 | – | – | – | – | – | – |
| `teleport_knots` | 60.0 | 측정 | 배가 낼 수 없는 속도. 2026-09-30 CHANGES: 30 km/5분(360 km/h)은 놓쳐 60 kn. 아래 implied_kn 분포 | `implied_kn` max | 7.97 / 239 | 198 / 1.3e+03 | 9.52 / 41.6 | 239 ~ 198 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `kinematic_ratio` | 2.5 | 제외용 | 옛 spoof_position — 라벨이 아니라 ON_LAND 제외 집합에만 쓴다(2026-08-26) | – | – | – | – | – | – |
| `spoof_jump_min` | 3 | 제외용 | 위와 같음 | – | – | – | – | – | – |
| `spoof_kin_ratio` | 0.2 | 제외용 | 위와 같음 | – | – | – | – | – | – |
| `sync_min_msgs` | 20 | 근거없음 | 동기 판정 최소 관측 20 — 문서에 근거 없음 | – | – | – | – | – | – |
| `sync_same_ratio` | 0.3 | 측정 | RESULTS §13(정밀 99%). 아래 sync_mult_rate 분포 | `sync_mult_rate` max | 0 / 0 | 0.0224 / 1 | 0 / 1 | 0 ~ 0.0224 | 검토 — 갈림 구간 밖 |
| `reselect_dev_rel` | 0.22 | 규격+측정 | §A2-3.3.1.2 SI = ±0.1·NI → 0.22 는 그 2배(여유). RESULTS §13 | `resel_dev_ni` p90 | 0.0504 / 0.101 | 0.0858 / 0.54 | 0.0923 / 6 | 0.101 ~ 0.0858 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `reselect_dev_min` | 30 | 근거없음 | 절대 하한 30 슬롯 — 문서에 근거 없음 | – | – | – | – | – | – |
| `reselect_window` | 16 | 근거없음 | t0 이동창 16건 — 문서에 근거 없음 | – | – | – | – | – | – |
| `reselect_rate` | 0.25 | 측정 | RESULTS §13(정밀 87%). 아래 resel_hidev_rate 분포 | `resel_hidev_rate` max | 0 / 0.125 | 0.581 / 0.875 | 0 / 1 | 0.125 ~ 0.581 | 유지 — 갈림 구간 안 |
| `land_ratio` | 0.6 | 측정 | fix_v5 진짜 육지 배 최소 52%, 조작 좌표 배는 그보다 낮다(rules.py 주석). 아래 on_land_rate 분포 | `on_land_rate` max | 0 / 0 | 0.266 / 1 | 0 / 1 | 0 ~ 0.266 | 검토 — 갈림 구간 밖 |
| `ri_fast_factor` | 0.5 | 근거없음→측정(이 감사) | THRESHOLDS 주석 '데이터에서 잰 값' 이나 문서 어디에도 측정이 없다. §3 sweep | `ri_fast_rate_60` max | 0.0167 / 0.76 | 0.671 / 0.983 | 0 / 1 | 0.76 ~ 0.671 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `ri_window` | 60 | 근거없음→측정(이 감사) | 60건 = 공칭 10 s × 60 = 10분 창. §3 sweep(20/60/120) | – | – | – | – | – | – |
| `ri_rate` | 0.5 | 근거없음→측정(이 감사) | 창 안 과속 비율 0.5. §3 sweep | – | – | – | – | – | – |
| `ri_table1_status` | True | 규격 | M.1371-6 Table 1 정박·계류 ≤3 kn 3분 (2026-10-08 §4-1) | – | – | – | – | – | – |
| `ri_table1_turning` | True | 규격 | M.1371-6 Table 1 변침 3⅓·2 s (2026-10-08 §4-1) | – | – | – | – | – | – |
| `ri_slow_factor` | 1.5 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `ri_slow_p10` | 1.5 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `ri_slow_rate` | 0.5 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `ri_slow_dom_share` | 0.4 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `ri_slow_snr_min` | 15.0 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `ri_slow_grid_dev` | 0.2 | 근거없음 | (출처 표에 없음) | – | – | – | – | – | – |
| `vdo_tol_s` | 0.01 | 측정 | ds_006 진짜 송신 VDM↔VDO 최대 4 ms, 사칭 최소 24 ms(rules.py 주석). 아래 vdo_gap_ms 분포 | `vdo_gap_ms` row | – | 0 / 4 | – | – | 측정 불가 |
| `station_pos_km` | 2.0 | 근거없음 | Msg 4 좌표 ↔ 화이트리스트 2 km — 문서에 근거 없음. 아래 station_pos_km 분포 | `station_pos_km` row | – | 0 / 3.34e-05 | 0.0012 / 0.00618 | – | 측정 불가 |
| `m20_rare_share` | 0.01 | 측정 | 실해역 4310704 하루 18가지 배치 각 5% 안팎 → 1% 미만만 드문 배치(rules.py 주석) | `m20_layout_share` row | – | 0.000135 / 0.0996 | 0.578 / 0.88 | – | 측정 불가 |
| `rssi_resid_db` | 4.0 | 측정 | 2026-09-30 CHANGES (위치 사칭 F1 창 비교). 아래 |rssi_resid_mean_24h| 분포 | `rssi_resid_mean_24h` absmax | 1.01 / 4.9 | 1.18 / 5.5 | 5.8 / 23.5 | 4.9 ~ 1.18 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `rssi_resid_se` | 2.5 | 통계 | 표준오차 2.5배 ≈ 양측 1.2% 유의 수준(행 σ≈10 dB, rssi.NOISE_STD_DB) | – | – | – | – | – | – |
| `station_rssi_enabled` | False | 측정 | 실해역 3일치 문턱 4/6/8/10 dB 오탐 1,065/631/109/94행, ds_006 정답 0 → 끔(rules.py 주석) | – | – | – | – | – | – |
| `station_rssi_min_n` | 25 | 근거없음 | 기지국 창 최소 25행 — pos_rssi_min_n 과 같은 값 | – | – | – | – | – | – |
| `station_rssi_window` | 60min | 근거없음 | 60분 — 꺼진 근거라 미측정 | – | – | – | – | – | – |
| `reservation_min_frames` | 3 | 근거없음 | Msg 4 없는 Msg 20 ≥3 프레임 — 문서에 근거 없음. 아래 mmsi_m20_frames 분포 | `mmsi_m20_frames` max | 0 / 0 | 33.3 / 81.5 | 0 / 0 | 0 ~ 33.3 | 유지 — 갈림 구간 안 |
| `clone_km` | 20.0 | 근거없음 | 같은 프레임 두 극 20 km — 문서에 근거 없음. 아래 frame_pos_spread_km 분포 | `frame_pos_spread_km` max | 0.0527 / 0.463 | 0.00496 / 31.3 | 0.159 / 0.506 | 0.463 ~ 0.00496 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `clone_min_frames` | 3 | 측정 | 순간이동 출발·복귀는 떨어진 프레임 둘뿐(ds_007 실측, rules.py 주석). 아래 mmsi_split_run 분포 | `mmsi_split_run` max | 0 / 0 | 0 / 16 | 0 / 0 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `teleport_km` | 30.0 | 생성기 | 생성기 C2 순간이동 거리 30~150 km(AnomalyInjector tpDistKm) 의 하한. 아래 step_km 분포 | `step_km` max | 8.63 / 43.3 | 41.8 / 121 | 0.574 / 30 | 43.3 ~ 41.8 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `teleport_window_s` | 300 | 참고값 | 판정에 안 쓴다(rules.py 주석) | – | – | – | – | – | – |
| `pos_rssi_window` | 24h | 측정 | ds_007 F1: 60분 75.9 · 2h 78.2 · 4h 83.0 · 24h 85.7 (rules.py 주석) | – | – | – | – | – | – |
| `pos_rssi_min_n` | 25 | 근거없음 | 창 안 최소 25행 — 문서에 근거 없음 | – | – | – | – | – | – |
| `static_callsign_min` | 1 | 결정적 | 국적 모순 호출부호 1건이면 모순(정의) | – | – | – | – | – | – |
| `static_change_window` | 24h | 근거없음 | 24시간 칸 — 문서에 근거 없음 | – | – | – | – | – | – |
| `static_distinct_min` | 4 | 측정 | 실해역 3일치 한 필드 최대 3가지 → 4(rules.py 주석). 아래 static_*_n 분포 | `static_dest_n` max | 0 / 0 | 0 / 0 | 0.5 / 2 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `ch_fail_frames` | 6 | 측정 | ds_006 F1 최대, 4 는 실해역 240척(rules.py 주석). 아래 single_ch_run 분포 | `single_ch_run` max | 3 / 6 | 2 / 15 | 2 / 48.4 | 6 ~ 2 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `ch_fail_min_reports` | 1 | 근거없음 | 프레임당 최소 보고 1 — 사실상 꺼진 값 | – | – | – | – | – | – |
| `asm_rssi_window` | 24h | 측정 | ds_007 F1 1h 55.8 · 24h 73.0(rules.py 주석) | – | – | – | – | – | – |
| `asm_rssi_db` | 6.0 | 측정 | ds_007 F1 4 dB 73.0 · 6 dB 89.0 · 8 dB 85.4; 생성기 보장 ≥8 dB 안쪽(rules.py 주석) | – | – | – | – | – | – |
| `asm_rssi_se` | 2.5 | 통계 | rssi_resid_se 와 같다 | – | – | – | – | – | – |
| `asm_rssi_min_n` | 25 | 근거없음 | 25행 — pos_rssi_min_n 과 같은 값 | – | – | – | – | – | – |
| `asm_pos_tol` | 2min | 측정 | 10분이면 이동 거리 오차(rules.py 주석) → 2분 | – | – | – | – | – | – |C:\Develop\integrity_program\ais_integrity_ml_all\scripts\datagen\audit_thresholds.py:191: UserWarning: Glyph 44284 (\N{HANGUL SYLLABLE GWA}) missing from font(s) DejaVu Sans.

읽는 법·요점:
- **근거 없음으로 남은 값**(문서·측정 모두 없음): `timeout_window` 40 · `sync_min_msgs` 20 · `reselect_dev_min` 30 · `reselect_window` 16 · `station_pos_km` 2 · `station_rssi_*` · `reservation_min_frames` 3 ·
  `clone_km` 20 · `pos_rssi_min_n` 25 · `static_change_window` 24h · `ch_fail_min_reports` 1 · `asm_rssi_min_n` 25 · `sync_unit_tol` 4. 이 중 분포로 갈림이 보이는 것은 표에 "유지"(예 `reservation_min_frames`
  정상 0 ↔ 주입 33, `clone_km` 정상 0.46 ↔ 주입 31 km 는 겹침으로 나오나 주입 배의 p1 이 낮은 것은 복제 전 정상 구간 행 때문 — 룰 F1 86 으로 판단), 나머지는 룰 F1 이 이미 85 를 넘어(SPOOF_BASE_STATION 100·
  SLOT_RESELECT 95·UNAUTH_RESERVATION 100) 값을 바꿀 이유가 없다 — **"근거 없음"이지만 "틀렸다"는 증거도 없다**고 적는다.
- **검토로 나온 값**: `interrogation_per_frame` 2(정상 p99 2 = 문턱 — 정상 배가 프레임당 2건까지 질의; 주입은 15/40/90 이라 3~4 로 올려도 재현율 손실 0, 룰 F1 94.5), `ghost_max_residency_min` 20(주입 재적 p50 7분·max 20 미만 ↔ 정상 min 8분:
  갈림이 8~10 으로 좁다 — 재적만으로는 못 가르며 `ghost_new_mmsi_per_frame` 와 함께 쓰는 값), `sync_same_ratio` 0.3(주입 p1 0.02 — 주입 배 중 일부가 수신소 1 에 time-out 2·4·6 행이 거의 없어 비율이 낮다, 정상 p99 0 이라 0.3 은 안전),
  `land_ratio` 0.6(주입 p1 0.27 — 육지 주입 배의 일부 행만 격자 밖; 룰 F1 98.5 라 유지), `static_distinct_min` 4(생성 데이터 주입 배의 가짓수 통계가 수신소 1 에서 0 — 이 축은 호출부호 모순(i)이 잡는다, 룰 F1 100),
  `clone_min_frames` 3(정상 0 ↔ 주입 0~16 — p1 이 0 인 것은 복제 배의 정상 구간; 룰 86). 즉 "검토"는 대개 **주입 배의 정상 구간 행이 p1 을 끌어내린 것**이고 룰 F1 이 그 값을 뒷받침한다.
- `rssi_resid_db` 4: 정상 배 |24h 평균 잔차| p99 4.9 ↔ 주입 p1 1.2 — 겹친다. 룰은 SE 2.5배 유의성을 함께 요구해 이를 보완한다(F1 94.3). 실해역은 p99 23.5 로 전혀 다른 분포(§3 의 실해역 과검출 344척 원인).
- 이번 감사로 **값을 바꾼 문턱은 없다** — 바꾼 것은 공칭 주기 해석(§4-1)과 RI_DIST_SLOW 신설(§4-2)뿐이다. 위협 11라벨의 ds_007 F1 ≥ 85 유지 여부는 §5 표(ds_008) 참조.

## 4. 룰 보완 (지시서 §4)

### 4-1. RI_DIST_BAD 에 항해 상태·변침 — 생성기와 룰이 같은 Table 1 해석

- 생성기 `ReportIntervalTable.lookup(sog, navStatus, changingCourse)`: 정박·계류(nav status 1·5) & SOG ≤ 3 kn(또는 속도 없음) → 3분, 정박·계류 & >3 kn → 10 s,
  ≤14 kn → 10 s(변침 3⅓ s), ≤23 kn → 6 s(변침 2 s), >23 kn → 2 s. 변침 = COG 변화율 ≥ 5°/s(IEC 62287 관행값). 동결 룰베이스 `logic.expected_interval_sec`
  도 같은 분기(변침은 선수 30 s 원형 평균에서 5° 초과). **위협 엔진 `ri_dist_bad` 만 SOG 구간(10·6·2)만 봤다** — 정박 배의 180 s 분기와 변침 분기가 없었다.
  (`AnomalyInjector.GRID = {2, 6, 10, 180}` 은 잘못된 *설정*을 고를 격자이고, 정상 배의 주기는 위 lookup 이다 — 3⅓ s 는 정상 배에만 나온다.)
- 수정 `engines/threat/rules.py:1103` `table1_nominal` + `:1080` `_turning_flag`(동결 logic 과 같은 식) — `ri_dist_bad` 가 이것을 쓴다. 항해 상태 열은 엔진
  조회(`threat/data.py`, 수정 금지 범위)에 없어 `build_ml_table.load_window` 가 부가 조회로 붙이고, 룰은 열이 있을 때만 쓴다(`THRESHOLDS["ri_table1_status"]`·
  `["ri_table1_turning"]`). `run_threat.py` 경로(열 없음)는 변침만 반영된다 — 그 차이를 §7 에 적었다.
- 전/후 (같은 문턱 0.5·60·0.5, 수신소 1 VDM 위치 보고 행, 정답 RI_TOO_FAST):

| | F1 ds_007 | 정밀 / 재현 | 오탐 배 | F1 ds_008 | 정밀 / 재현 | 오탐 배 | 실해역 룰 양성 배 / 행 |
|---|---|---|---|---|---|---|---|
| 전 (SOG 만) | 90.7 | 94.2 / 87.4 | 28 | 85.9 | 94.3 / 78.8 | 28 | 79 / 132,879 |
| 후 (Table 1 전체) | **94.1** | 98.0 / 90.6 | **13** | **92.1** | 97.7 / 87.0 | **16** | **52 / 129,756** |

오탐 배가 절반으로 준 것은 정박 배(공칭 180 s 를 10 s 로 본 것)와 변침 배(3⅓ s 를 과속으로 본 것)가 빠진 몫이다. 실해역에서 사라진 27척도 같은 종류다. 다른 18코드의 실해역 양성은 변하지 않았다(격리 확인).

### 4-2. RI_DIST_SLOW — 동결 RI_UNDER_REPORT 의 분포 기반 짝 (신설, 코드 20번째)

- 동결 RI_UNDER_REPORT 의 생성 데이터 재현율: **ds_007 양성 0행 / 정답 3,043행(10척) → 0%**, ds_008 도 0 (§1 표). §A2-3.3.5.5 확인 창 전제(같은 기대주기
  표본 10개·p10)가 생성 데이터의 유실(WEAK 94.9%)과 어긋나기 때문이다. 85% 미만이므로 지시서대로 분포 기반 짝을 위협 엔진에 둔다: `rules.py:1161` `ri_dist_slow`.
- **수신 손실("못 받은 것")과 가르는 근거** — ds_007 표에서 정상 배(라벨 없는 120척)의 "느린 창"(p10 ≥ 1.5·비율 ≥ 0.5 를 넘는 창 1,045행·30척 = 유실이 90% 를
  넘는 창)과 RI_UNDER_REPORT 주입 배(10척)의 창(2,498행) 분포를 겹쳐 봤다:

| 창 통계 | 정상 유실 창 p1/p10/p50/p90/p99 | 주입 창 p1/p10/p50/p90/p99 | 갈림 | 문턱 |
|---|---|---|---|---|
| 지배 배수 몫(반올림 k≥2 중 최빈 k 의 비율) | 0.07/0.08/0.13/0.18/**0.25** | **0.32**/0.32/0.64/0.77/0.83 | 0.25~0.32 | `ri_slow_dom_share` **0.4** (갈림 위, 여유) |
| 창 평균 SNR | 5.8/6.5/11.2/16.2/**18.0** | 12.6/**26.6**/35.0/37.6/43.4 | 18~27 | `ri_slow_snr_min` **15** (p99 아래쪽 여유) |
| RSSI 잔차(거리 모델) | −9.3/−1.7/0.2/2.1/11.5 | −3.3/−1.8/0.2/2.0/3.2 | 겹침 | **쓰지 않음** (지시서 후보였으나 가르지 못함) |
| 간격/공칭 p10 | (정상 전체 창 p99 1.84) | 창 p10 1.01 · p50 1.82 | — | `ri_slow_p10` **1.5** = 동결 UNDER_FLOOR_RATIO |
| 격자 편차 중앙값 | — | 과소 보고 ≈0, RI_INTERVAL_BAD 0.30~0.45(생성기 주입 정의) | 0.2 | `ri_slow_grid_dev` **0.2** = 동결 grid_tol(SOTDMA ±0.2·NI) |

  왜 "지배 배수 몫"인가 — 설정이 느린 배는 간격이 늘 k×공칭(k 고정, 생성기도 2·3·4배)이라 반올림 배수 하나가 창을 지배하고, 유실은 1×·2×·3× 가 섞여
  어느 배수도 지배하지 못한다. 왜 SNR 인가 — 못 받은 배는 수신 한계라 SNR 이 낮다. 왜 격자 편차인가 — RI_INTERVAL_BAD 주입(k±0.3~0.45)도 "느린 보고"로
  보이는데 격자 밖이라 가른다(이 조건이 없으면 ds_008 에서 부적합 배 603행을 과소 보고로 집었다).
- 결과(룰만, 정답 RI_UNDER_REPORT, 수신소 1 VDM 위치 보고 행):

| | 정답 행 / 척 | 판정 | TP / FP / FN | 정밀 / 재현 / F1 | 적중 배 | 오탐 배 |
|---|---|---|---|---|---|---|
| ds_007 | 3,428 / 13 | 2,224 | 2,213 / 11 / 1,215 | 99.5 / 64.6 / **78.3** | 6 / 13 | 3 |
| ds_008 | 2,054 / 11 | 534 | 333 / 201 / 1,721 | 62.4 / 16.2 / **25.7** | 3 / 11 | 4 (RI_INTERVAL_BAD 배 198행) |
| (동결 RI_UNDER_REPORT) | 같음 | 0 | 0 / 0 / 전부 | — / 0 / 0 | 0 | 0 |

  놓친 배의 이유(오답 배를 직접 봄): ① 행 30 미만 배(ds_007 3척·ds_008 4척) — 창 60(최소 30)이 안 찬다(동결 룰도 표본 10 이 필요). ② SNR 중앙 4~9 dB
  (538005752·668116342·636019863·563158600·440148000) — 수신 한계라 §4-2 ④ 가 보수적으로 뺀다(지시서 "못 받은 것" 처리). ③ RI_INTERVAL_BAD 가 함께 주입된
  배·정박(nav 5) 배. ds_008 25.7 은 85 에 한참 못 미친다 — **지금은 "룰이 0 이던 자리에 근거 있는 룰을 둔 것"까지이고, 90 달성은 A2**(창 길이·SNR 문턱의
  valid 조정, 짧은 재적 배의 정답 정의 확인이 필요). 위협 배정은 5(㉡ 잘못된 설정) 잠정(`threats.PROVISIONAL_CODES`).
- 실해역 룰 양성(수신소 1, 14.5시간): (§4-2 실해역 값은 아래 §5 표)

### 4-3. 통신상태 대조 코드 (사용자 질문 4)

"예약(sub message)한 다음 슬롯을 실제로 썼는가"는 동결 룰베이스 `SLOT_NUM_MISMATCH`(time-out 2·4·6 의 슬롯 번호 ≠ 관측 슬롯)·`SLOT_CHAIN_BAD`(예고 슬롯
미점유 비율, 선박 단위)가 보던 것이다. 생성기 라벨 `SLOT_OFFSET_MISMATCH`(ds_007 15척·ds_008 12척)가 있으므로 **`SLOT_NUM_MISMATCH` 가 학습 목표로 들어갔다**
(§1 ㄱ). 룰을 새로 쓰지 않았고, 대신 그 물리량을 feature 로 넣었다: `promise_kept`(직전 프레임 예고대로 이 프레임에 쐈나)·`promise_err_slots`·
`promise_keep_rate_20`·`promise_kept_next`(▶ 후행)·`slot_num_mismatch`·`slot_num_delta`·`slot_num_mismatch_rate`·`to_chain_err`(time-out 감소 오차)·
`to_reinit_bad`. 2시간 스모크에서 정상 배의 예고 이행 비율은 0.68(유실 때문에 1 이 아니다), SLOT_OFFSET_MISMATCH 배의 `slot_num_mismatch` 평균 1.00 vs 정상 0.07.

## 5. 검증 (지시서 §5)

### 5-1. 29코드 ds_008 F1 표 — 룰 · XGBoost · kNN × 버전 G/R (평가표 B+F 무리 204,564행·321척, 정답 = 생성기 정답)

열 뜻 — "옛(65·손)" = 10-06 model_compare(a33700b, 65 feature·손 목록·19코드) · "손(100표)" = 같은 손 목록을 **새 표(100 feature·hold 정책·Table 1)** 로 학습 ·
"SHAP" = 전부 넣고 거른 핵심(설정의 selection, 지금 `models_G|R`). kNN 은 36개 그대로라 "지금" 하나. 룰 = 위협 엔진(19+1)·동결 룰베이스(9). 룰베이스 코드는 hold 정책대로(아래 표).

| 코드 | 정답 행 | 룰 | G xgb 옛(65·손) | G xgb 손(100표) | G xgb SHAP | G kNN 옛 | G kNN 지금 | R xgb 옛 | R xgb 손 | R xgb SHAP | R kNN 옛 | R kNN 지금 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `UNAUTH_BASE_STATION` | 763 | 100.0 | 96.8 | 96.8 | 96.8 | 100.0 | 100.0 | 96.8 | 96.8 | 96.8 | 100.0 | 100.0 |
| `SPOOF_BASE_STATION` | 301 | 100.0 | 100.0 | 100.0 | 100.0 | 76.6 | 76.6 | 100.0 | 100.0 | 100.0 | 76.6 | 76.6 |
| `SLOT_FLOOD` | 10,849 | 89.1 | 99.2 | 99.0 | 99.7 | 69.1 | 69.1 | 89.2 | 89.2 | 88.4 | 62.1 | 68.7 |
| `GHOST_FLEET` | 644 | 89.0 | 불가 | 불가 | 불가 | 불가 | 불가 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `INTERROGATION_FLOOD` | 2,376 | 94.5 | 89.2 | 95.3 | 97.9 | 99.9 | 99.9 | 88.0 | 90.4 | 86.1 | 98.8 | 99.3 |
| `SPOOF_POSITION_RSSI` | 789 | 94.3 | 58.7 | 78.2 | 69.8 | 88.1 | 94.7 | 75.3 | 87.7 | 97.9 | 85.0 | 94.4 |
| `SPOOF_STATIC_DATA` | 2,004 | 100.0 | 64.2 | 52.0 | 47.8 | 84.0 | 52.0 | 64.2 | 52.0 | 47.8 | 84.0 | 52.0 |
| `ON_LAND` | 5,614 | 98.5 | 90.6 | 91.5 | 94.0 | 97.9 | 96.5 | 89.6 | 93.1 | 93.1 | 97.5 | 96.4 |
| `SLOT_RESELECT_OUT_OF_SI` | 1,796 | 94.8 | 95.4 | 73.9 | 0.5 | 16.1 | 13.0 | 96.6 | 96.5 | 19.9 | 15.5 | 15.8 |
| `SLOT_SYNC_OFFSET_DIST` | 15,730 | 98.9 | 68.2 | 96.9 | 1.4 | 44.4 | 46.8 | 99.3 | 99.3 | 99.3 | 45.4 | 53.2 |
| `TIMEOUT_DIST_BAD` | 465 | 49.1 | 53.8 | 54.9 | 54.4 | 32.1 | 31.0 | 49.1 | 49.1 | 49.1 | 34.7 | 35.0 |
| `RI_DIST_BAD` | 24,883 | 89.7 | 89.5 | 89.4 | 58.2 | 31.4 | 32.9 | 85.3 | 85.0 | 75.3 | 46.5 | 32.3 |
| `SPOOF_BASE_STATION:FOREIGN` | 187 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_ASSIGNMENT` | 834 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_CHANNEL_MGMT` | 769 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `UNAUTH_RESERVATION` | 1,096 | 100.0 | 98.5 | 98.5 | 100.0 | 100.0 | 100.0 | 98.5 | 98.5 | 100.0 | 100.0 | 100.0 |
| `SPOOF_CLONE` | 924 | 86.1 | 54.1 | 54.1 | 44.4 | 49.6 | 49.4 | 54.1 | 54.1 | 44.4 | 50.7 | 51.4 |
| `SPOOF_TELEPORT` | 246 | 64.1 | 72.9 | 32.7 | 0.7 | 89.4 | 77.6 | 53.9 | 64.4 | 83.7 | 91.1 | 87.7 |
| `CH_ALTERNATION_FAIL` | 1,478 | 70.0 | 84.8 | 52.9 | 1.4 | 22.1 | 51.0 | 69.2 | 70.0 | 70.3 | 25.1 | 61.8 |
| `RI_DIST_SLOW` | 1,784 | 28.7 | 불가 | 49.4 | 55.2 | 불가 | 2.6 | 불가 | 47.4 | 65.5 | 불가 | 2.5 |
| `RI_TOO_FAST` | 24,812 | 11.8 | 불가 | 93.6 | 58.2 | 불가 | 32.9 | 불가 | 3.5 | 16.3 | 불가 | 0.6 |
| `RI_INTERVAL_BAD` | 3,837 | 0.0 | 불가 | 6.5 | 12.3 | 불가 | 11.7 | 불가 | 9.9 | 0.1 | 불가 | 0.0 |
| `RI_UNDER_REPORT` | 1,784 | 0.0 | 불가 | 53.6 | 55.2 | 불가 | 2.6 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `SLOT_NUM_MISMATCH` | 2,684 | 56.2 | 불가 | 50.1 | 67.6 | 불가 | 45.5 | 불가 | 35.0 | 35.0 | 불가 | 32.5 |
| `SLOT_NUM_OFFSET_SYNC` | 6,312 | 95.5 | 불가 | 99.3 | 1.4 | 불가 | 46.8 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `TIMEOUT_NOT_DECREMENTED` | 0 | — | 불가 | 62.8 | 97.9 | 불가 | 64.8 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 0 | — | 불가 | 54.9 | 54.4 | 불가 | 31.0 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `INTRUSION_OFFENSE` | 222 | 0.0 | 불가 | 0.8 | 0.0 | 불가 | 0.0 | 불가 | 불가 | 불가 | 불가 | 불가 |
| `FATDMA_INTRUSION` | 498 | 0.0 | 불가 | 22.0 | 1.0 | 불가 | 0.6 | 불가 | 0.5 | 0.7 | 불가 | 0.2 |
| **G 평균(19코드, 학습된 것만)** | | | 84.2 (18) | 81.4 (18) | 64.8 (18) | 72.3 (18) | 71.7 (18) | | | | | |
| **R 평균(19코드)** | | | | | | | | 83.8 (18) | 84.8 (18) | 80.7 (18) | 72.9 (18) | 73.6 (18) |
| **G xgb 평균(룰베이스 9코드)** | | | — | 49.3 (9) | 38.7 (9) | | | | | | | |

룰베이스 9코드의 hold 나란히 (룰·R 은 hold 제외가 기본, G 는 포함이 기본 — 괄호 안이 다른 쪽):

| 코드 | hold 행(평가표) | 룰 제외(포함) | G xgb 포함(제외) | G kNN 포함(제외) | R xgb 제외(포함) |
|---|---|---|---|---|---|
| `RI_TOO_FAST` | 114 | 11.8 (불가) | 58.2 (불가) | 32.9 (불가) | 16.3 (불가) |
| `RI_INTERVAL_BAD` | 114 | 0.0 (불가) | 12.3 (불가) | 11.7 (불가) | 0.1 (불가) |
| `RI_UNDER_REPORT` | 114 | 0.0 (불가) | 55.2 (불가) | 2.6 (불가) | 불가 |
| `SLOT_NUM_MISMATCH` | 162,724 | 56.2 (불가) | 67.6 (불가) | 45.5 (불가) | 35.0 (불가) |
| `SLOT_NUM_OFFSET_SYNC` | 162,724 | 95.5 (불가) | 1.4 (불가) | 46.8 (불가) | 불가 |
| `TIMEOUT_NOT_DECREMENTED` | 162,724 | — (불가) | 97.9 (불가) | 64.8 (불가) | 불가 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 162,724 | — (불가) | 54.4 (불가) | 31.0 (불가) | 불가 |
| `INTRUSION_OFFENSE` | 256 | 0.0 (불가) | 0.0 (불가) | 0.0 (불가) | 불가 |
| `FATDMA_INTRUSION` | 256 | 0.0 (불가) | 1.0 (불가) | 0.6 (불가) | 0.7 (불가) |

- **재현(지시서 §5 둘째)**: 옛 표(65 feature·19코드)와 옛 설정을 **새 코드 경로**(train_ml·train_knn·compare_models)로 돌려 a33700b `model_compare.json` 과 대조 — 114행(19코드 × 룰·xgb·knn × G/R)
  tp/fp/fn/tn **불일치 0**(`scratch/repro`, 임시 모델 폴더). 28→29코드 확장·hold 정책·selection 코드가 기존 19코드 경로를 건드리지 않았다. 예측(`predict_ml --verify`)도 새 model_compare 와 58행 완전 일치(G·R).
- **feature 전부+SHAP 의 효과 — 솔직한 결과**: 19코드 평균 G xgb 84.2(옛) → 81.4(손 목록·새 표) → **64.8(SHAP 핵심)**, R xgb 83.8 → 84.8 → 80.7. SHAP 핵심이 크게 떨어진 코드는 SLOT_RESELECT_OUT_OF_SI 95→0.5,
  SLOT_SYNC_OFFSET_DIST 68→1.4, SPOOF_TELEPORT 73→0.7, CH_ALTERNATION_FAIL 85→1.4, RI_DIST_BAD 90→58. 원인은 §2-2 의 발견 그대로다 — ds_007 valid(같은 벌의 다른 배)에서는 배 단위 상수
  (`residency_min`·`rssi_resid_n_24h`·`mmsi_chA_share`·`dist_site_km`)가 주입 배를 외우는 데 가장 잘 들어 SHAP 상위에 오르고, ds_008(B 무리 = 다른 배)에서는 그 축이 무의미해진다. 손 목록은 "그 코드의 물리량"만 담아
  외우기가 적다. 새 표에서 손 목록이 옛보다 오른 코드: SPOOF_POSITION_RSSI 58.7→78.2, INTERROGATION_FLOOD 89→95, SLOT_SYNC_OFFSET_DIST 68→97(새 feature `slot_num_mismatch_rate` 등), RI_TOO_FAST(새) 93.6.
  **권고(A2)**: 후보에서 배 단위 상수 feature 를 빼거나(코드 정의에 꼭 필요한 `wl_*`·`mmsi_*_fmt` 류는 남김) 선택 기준을 valid 가 아니라 **벌이 다른 배**(ds_009·010 교차)로 바꿔야 "전부 넣고 거르기"가 손 목록을 이긴다.
  설정의 `selection` 은 그대로 두었고(지시서 산출물), `train_ml.py --no-selection` 으로 손 목록 학습을 바로 재현할 수 있다.
- 룰베이스 9코드(hold 정책 §6): 동결 룰 자체의 ds_008 F1 — RI_TOO_FAST 11.8(옛 2.7% 재현율과 같은 성질), RI_INTERVAL_BAD 0.0, RI_UNDER_REPORT 0.0, SLOT_NUM_MISMATCH 56.2, SLOT_NUM_OFFSET_SYNC 95.5(hold 제외),
  TIMEOUT 둘은 hold 제외 후 정답 0 (룰이 보류한 행에만 정답이 있음), INTRUSION_OFFENSE 0.0, FATDMA_INTRUSION 0.0(룰 3,562 판정 vs 정답 499 — 동결 룰은 Msg 20 offset 을 절대 슬롯으로 펼쳐 생성기(상대값)와 어긋남,
  §6). **동결본은 고치지 않고 값을 그대로 보고한다.** 분포 기반 짝: RI_DIST_BAD 89.7(↔RI_TOO_FAST), TIMEOUT_DIST_BAD 49.1(↔TIMEOUT_REINIT), SLOT_SYNC_OFFSET_DIST 98.9(↔SLOT_NUM_OFFSET_SYNC), RI_DIST_SLOW 28.7(↔RI_UNDER_REPORT).
  ML 이 룰을 넘은 자리: TIMEOUT_NOT_DECREMENTED G xgb 97.9(룰 —), RI_TOO_FAST G xgb 손 93.6(룰 11.8), RI_UNDER_REPORT G xgb 55(룰 0), SLOT_NUM_MISMATCH 67.6(룰 56.2).

### 5-2. 불변·회귀

| 확인 | 결과 |
|---|---|
| 엔진 본체 | `git diff 773953c -- src/aisint/engines/knn src/aisint/core src/aisint/engines/rulebase src/aisint/engines/xgb src/aisint/contract.py tests/golden` = **0줄**. 위협 엔진 `engines/threat/rules.py` 만 §3·§4 범위(Table 1 공칭·RI_DIST_SLOW·THRESHOLDS 주석) |
| `homes/realsea` · `test_eval_log.jsonl` | 파일 목록·크기·mtime 불변(작업 전후 md5 같음) · `run_test_eval.py` 실행 안 함 |
| 동결본·생성기 저장소 | 읽기만(`AnomalyInjector.java`·`ReportIntervalTable.java` 확인) |
| 호스트·절대경로·비밀번호 | 추가 줄에 `192.168`·드라이브 경로·`/Users`·password 0건 |
| 정답지 조인 | ds_007·ds_008 표 100.00% · 룰이 본 위치 보고 행 100.00% |
| `y_rule__<룰코드>` ↔ score_rules 경로 | 같은 `rules_<벌>/events.parquet` 를 동결 `core/labels` 로 조인 — events 행 수(559,784 / 512,284)와 df 키 일치 100% |
| 19코드 재현 | 위 §5-1 (114행 불일치 0) |
| 콘솔 | 임시 :8799 로 node 검사 — `compare_render_check.js`(📊: 코드 수 = API 29, 룰베이스 9코드 행, hold 안내, F1 칸, 핵심 feature 표, 버전 R 따라 하기 표) · `risk_render_check.js`(🌊·📋 기존 검사) 결과는 §8 커밋 메시지 옆 |
| 룰엔진 캐시 | `src/aisint/data_cache` 의 git 추적 16개가 룰 실행으로 지워진 것을 백업에서 되돌림(커밋 변화 0) |

## 6. 임의로 정한 값과 근거

| 값 | 어디 | 근거 |
|---|---|---|
| **hold 정책** — 룰 채점·버전 R 은 hold 제외, 버전 G 는 hold 포함(제외 수치 나란히) | `train_ml`·`train_knn`·`compare_models` | **코디네이터 잠정 결정(`ask`, 2026-10-08) — CLAUDE.md 불변 규칙("hold 행은 해당 규칙군 코드의 학습·평가에서 제외")에 닿으므로 사용자 확정 필요.** 사정: R1-2 군 hold(`SLOT_UNVERIF_PENDING` 등 "다음 프레임을 못 들어 검증 보류")가 Msg 1·2 행의 약 85%(실해역 동결 산출도 351k/398k 로 같음)라 규칙대로면 TIMEOUT_NOT_DECREMENTED 정답 5,085→12행, TIMEOUT_REINIT_OUT_OF_RANGE 844→4행으로 학습·평가가 불가하다. hold 는 "룰 라벨을 믿을 수 없는 행"이지 정답이 없는 행이 아니라는 해석 |
| kNN 참조에서 hold 행 처리 | `train_knn.select_reference(held=)` | 버전 R 에서 hold 행은 그 코드의 양성으로 넣지 않고(라벨 0 = 증명 안 됨) 정상 표본으로는 남는다 — 공통 공간이라 행을 코드별로 뺄 수 없다. 임계는 hold 제외 valid 로 |
| 룰베이스 9코드의 `y_rule__` 조인 | `attach_rulebase` | 동결 `core/labels.attach_labels`·`attach_hold_flags` 를 그대로 호출(학습 라벨을 만들던 코드와 같은 코드라야 어긋나지 않는다 — `engines/rulebase/adapter.py` 의 정례). 이벤트 슬롯 float ↔ 표 Int64 는 float 으로 맞춤 |
| 선박 단위 4코드 참고 열 | `RULE_VESSEL_REF` | 그 배의 위치 보고(1·2·3) 행 전체 — 룰베이스 `_by_vessel` 정례와 같다. 학습 목표 아님 |
| SHAP 표본 60,000행 · cutoff 90/95/99 · 되돌림 0.5%p · 이상치 p0.1/p99.9 · kNN 상한 60 | `select_features.py` 상수 | 지시서 §2 값. 표본은 TreeSHAP 시간(전 행 20만 × 100 feature × 28코드)을 줄이려는 상한 — 비율 추정이라 표본으로 충분 |
| 이상치 절단 채택 = valid F1 이 **더 좋을 때만** | `select_features.py` | 지시서 "전/후 비교로 채택 여부" — 같으면 단순한 쪽(절단 없음) |
| cutoff 하나를 전 코드에 공통으로 | `select_features.py` | 지시서 "세 값을 비교해 고르고 표" — 코드마다 다른 cutoff 는 자유도가 늘어 valid 과적합. 코드별 되돌림이 보정 |
| feature 선택은 버전 G 로 | `select_features.py --target truth` 기본 | 두 버전이 같은 feature 를 쓴다는 원칙(10-01). 버전 R 비교표는 `feature_selection_R.json` 에 남김 |
| `turning` 정의 = 동결 룰베이스 `logic.enrich_vessel` 식(선수 30 s 원형 평균, 5°) | `ml_features._turning`·`rules._turning_flag` | 생성기(COG 5°/s)와 룰베이스가 이미 쓰는 두 정의 중 수신 측에서 재현 가능한 쪽(수신 행의 선수) |
| 새 창 길이 — 간격 통계 10·20·60, time-out 체인 40, 예고 이행 20 | `ml_features` | 동결 룰(UNDER_MIN_SAMPLES 10)·기존 feature(timeout_hi_40·ri_fast_rate_60)와 같은 길이를 맞춤. 숫자 자체의 근거는 없음 — SHAP 이 거른다 |
| RI_DIST_SLOW 네 문턱 | `THRESHOLDS["ri_slow_*"]` | §4-2 분포 측정(갈림 구간 안) + 동결 룰 상수(UNDER_FLOOR_RATIO 1.5·grid_tol 0.2) |
| Msg 20 예약 feature 의 offset 해석 = 송신 슬롯 기준 상대값 | `is_reserved_fatdma` | ITU-R M.1371 Msg 20 "offset number from the slot in which this message was transmitted"; 위협 엔진 `_m20_layout_key` 와 같다(동결 룰베이스 `fatdma_intrusions` 는 절대 슬롯으로 본다 — 동결이라 그대로). 정답 FATDMA 행 평균 0.73 vs 음성 0.002 로 확인 |
| 실해역 표에 룰베이스 9코드 없음 | `risk.load` 0 채움 + `absent_codes` | 실해역 DB 에 동결 룰베이스를 돌리지 않았다(지시서 범위 밖·메모리 18 GB). 콘솔 실해역은 20코드 |

## 7. 못 한 것 · 알아 둘 것

- **코드별 F1 ≥ 90 은 이 지시서의 목표가 아니다(A2)** — §5 표의 낮은 코드(SLOT_SYNC_OFFSET_DIST·CH_ALTERNATION_FAIL·INTRUSION_OFFENSE·RI_INTERVAL_BAD·RI_UNDER_REPORT/RI_DIST_SLOW·
  TIMEOUT_*)는 원인 후보만 적었다(배 수 5~8척·valid 분할 민감·배 암기 축·창이 안 차는 짧은 재적·hold).
- `run_threat.py`(엔진 조회 경로)에는 항해 상태 열이 없어 RI_DIST_BAD 의 정박 180 s 분기가 안 걸린다(변침은 걸림). 엔진 `threat/data.py` 가 수정 금지 범위라 그대로 두고,
  표를 만드는 경로(`build_ml_table`)만 부가 조회로 붙였다 — `score_threat_ds00x.json` 재채점은 안 했다.
- 실해역에 동결 룰베이스를 돌리지 않아 실해역 표·🌊 실해역에는 룰베이스 9코드가 없다(위 §6).
- 골든 테스트 본체는 이 PC 에 동결본이 없어 못 돌렸다 — 엔진 본체(knn·core·rulebase·xgb) diff 0 으로 대신(§5).
- 콘솔은 node 가짜 DOM 검사와 API 로만 확인했다(Chrome 확장이 이 PC 의 localhost 를 못 연다 — 10-08 앞 작업과 같음).
- 룰엔진이 `src/aisint/data_cache/*.parquet` 를 실행마다 지운다 — git 에 추적된 옛 캐시 16개가 지워져 작업 끝에 백업에서 되돌려 놓았다(커밋하지 않음). 동결 트랙 한계.
- 실해역에서도 R1-2 hold 가 85% 라는 사실은 동결 트랙 한계로 그대로 둔다(동결본은 못 고침).

## 8. 커밋

| 커밋 | 내용 |
|---|---|
| `06de510` | 1단계 — 코드 목록 한 곳·run_rules --out-dir·28코드 표(y_rule/hold)·feature 후보 100·select_features·audit_thresholds·RI_DIST_BAD Table 1·콘솔 29코드+feature 표·문서 뼈대 |
| (이 문서 커밋) | 2단계 — hold 정책(코디네이터 결정 C)·RI_DIST_SLOW 신설(29코드)·predict_ml verify hold·train_ml --no-selection·결과 표·문턱 감사 표·NEXT_SESSION |

node 검사(임시 :8799, 내림): `compare_render_check.js` 19항목 전부 통과(코드 29/29·룰베이스 9코드 행·hold 안내·F1 85/75칸·핵심 feature 표 135칸·▶·R 따라 하기 표) ·
`risk_render_check.js` 105항목 전부 통과(🌊·📋, ds_008 29코드·실해역 20코드+없는 9코드 0 채움).
