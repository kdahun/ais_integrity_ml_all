# 위협 엔진 19코드 학습 feature 정의 (2026-10-01, 개발자 A)

- 지시서 `docs/datagen/2026-10-01-model-compare-spec-A.md` §2 (a)
- 원천 하나: `scripts/datagen/ml_features.py` — 아래 표는 `ml_features.py --doc` 출력을 그대로 붙인 것이고, 학습 코드가 읽는
  설정 `output/datagen/ml_features_percode.json` 도 같은 표에서 만들어진다(`ml_features.py` 실행 또는 `build_ml_table.py`
  가 자동으로 쓴다). **feature 를 바꾸려면 `ml_features.py` 를 고치고 이 문서의 표를 `--doc` 으로 다시 붙인다.**

## 0. 왜 새 표를 만드나 (목적부터)

판정 엔진(룰)이 낸 19코드를 XGBoost·kNN 이 **같은 물리량을 보고** 따라 배우게 하려는 것이다. 그런데 예전 학습표
(`build_ml_table.py` 의 core.build_features 52개 + 위협용 20여 개)는 **Msg 1·2·3 행만** 가진다. 위협 19코드 중
무허가 넷(Msg 4·16·20·22·23), 기지국 사칭 둘, 질의 폭주(Msg 6·7·10~13), 정적 정보(Msg 5)는 그 행에 아예 없다 — 배울
수가 없다. 그래서 새 표는 **위협 엔진이 판정하는 행 그대로**(수신소 1 의 VDM 메시지 전부)를 한 행 = 메시지 1건으로 쓴다.

출발점은 지금 `build_ml_table.py` 의 위협용 feature(`add_threat_features`)다 — 계산 본체를 `ml_features.legacy_threat_frame`
으로 옮겨 예전 표와 새 표가 같은 함수를 쓴다(예전 표 동작은 그대로). 거기에 새 사칭·무허가 11라벨이 판정에 쓰는 물리량을
더했다:

| 지시서가 든 물리량 | feature |
|---|---|
| 같은 프레임 두 위치 거리 | `frame_pos_spread_km`, `mmsi_split_run` |
| 앵커 거리 | `anchor_dist_km` (+ `step_km`·`implied_kn`) |
| RSSI 잔차 창 평균 | `rssi_resid`, `rssi_resid_mean_24h`·`_n_24h`·`_z_24h`, `rssi_resid_mean_1h` |
| Msg 5 필드 변동 수 · MID–호출부호 일치 | `static_name_n`·`static_dest_n`·`static_dims_n`, `callsign_foreign_kr`, `mid_korea` |
| 기지국 형식 MMSI · 화이트리스트 여부 | `mmsi_base_fmt`, `mmsi_ship_fmt`, `wl_listed`, `wl_adjacent`, `station_pos_km` |
| VDO 짝 유무 | `station_has_vdo`, `vdo_gap_ms` |
| Msg 4 없는 Msg 20 | `mmsi_n_msg4`, `mmsi_m20_frames`, `m20_layout_share` |
| AIS↔ASM 잔차 차 | **넣지 않음** — 이 물리량을 쓰는 라벨 `SPOOF_ASM_RSSI` 는 ASM 행에 붙는 asm 엔진 코드라 19코드(`threat/rules.py CODES`) 밖이다. 새 표는 AIS VDM 행이라 붙일 행이 없다 |

core.build_features 의 52개(슬롯 체인·침범·hold·보고주기 격자 등)는 **룰베이스 13코드용 축**이라 이번 19코드 표에는
넣지 않았다 — 그 계산은 Msg 1·3 전용 조회·DB 재조회가 따로 필요하고, 위협 19코드가 쓰는 축은 위 `legacy_threat_frame`
(분포 기반 time-out·동기 오프셋·재선택·보고 주기)에 이미 있다.

## 1. 두 모델의 feature 원칙

- **XGBoost = 코드마다 따로.** 코드마다 결정 축이 다르다(보고 주기는 간격, 복제는 같은 프레임 두 자리, 무허가는 메시지
  종류×MMSI 형식). 한 모델에 다 넣으면 드문 코드가 흔한 코드 축에 묻힌다 — 기존 XGBoost 트랙이 코드별 9종을 두는 이유와 같다.
  코드별 목록은 "룰이 그 코드를 판정할 때 보는 물리량 + 그 코드와 헷갈리는 이웃 라벨을 가르는 축"이다.
- **kNN = 19코드 공통 하나.** 지시서 결정. 거리 공간 하나에 19코드가 같이 산다. 축을 다 넣으면 무관 축이 거리를 희석한다
  (kNN 트랙 v3 실측: 40개 공간에서 SLOT 2종 F1 0.16/0.44) — 그래서 **코드별 핵심 축 하나씩 + 메시지 종류·형식**만 골랐다(36개).
  꼬리가 긴 양(†)은 log1p 로 저장해 거리가 소수 극단값에 끌려가지 않게 했다(트리는 단조 변환에 무관해 XGBoost 에는 영향 없음).
- **두 버전(G 생성기 정답 / R 룰 판정)은 같은 feature 를 쓴다** — 정답 종류만 다르다.

## 2. 금지 feature 와 검사 함수

CLAUDE.md 불변 규칙 그대로:

| 금지 | 열 |
|---|---|
| 식별자 | `mmsi` 자체 |
| 판정값 | 위협 엔진 19코드 열, 룰베이스 코드 열(RI_*·SLOT_*·TIMEOUT_*·CH_*·INTRUSION_*·FATDMA_*), `core.features.FEATURE_EXCLUDE`, `ri_reason`·`actual_gap`·`is_violation`·`chain_kind`, `verdict`, 모델 출력(`p_*`·`prob_*`·`over_*`) |
| 정답지 | `truth_*`, `anomaly_types`, `vessel_labels`, `vessel_profile`, `split`·`split_gen` |
| 정답 열 | `y_truth__*`, `y_rule__*` |
| 보류 표시 | `hold_*` |

검사 함수 `ml_features.check_features(cols)` — 금지 열이 있거나 **사전(아래 표)에 없는 열**이 섞이면 `ValueError` 로 멈춘다.
불리는 곳: 설정 파일 쓰기·읽기(`write_config`·`load_config`), feature 계산 끝(`compute`), XGBoost 코드별 학습 직전(`train_ml.py`),
kNN 참조 지도 만들기 직전(`train_knn.py`). 설정 JSON 을 손으로 고쳐 금지 열을 넣어도 읽는 순간 걸린다.

MMSI 에서 유도한 **형식**(`mmsi_ship_fmt`·`mmsi_base_fmt`·`mid_korea`)과 화이트리스트 소속(`wl_listed`·`wl_adjacent`)은
식별자가 아니라 범주라 쓴다 — 같은 형식의 MMSI 는 수만 개이고, 무허가·기지국 사칭의 **정의**가 바로 이 형식이다.
룰 판정을 피해 가려고 이것을 빼면 무허가 넷은 배울 축이 없다.

**전방 feature** — `dt_next`(▶) 하나. 다음 위치 보고가 도착한 뒤에야 값이 정해지므로 이 feature 를 쓰는 판정(XGBoost
`RI_DIST_BAD`)은 **실시간 즉시 판정이 아니라 후행 증거 도착 후 확정**이다(판정 지연 B팔, CLAUDE.md). kNN 공통에는 넣지 않았다.

### 2-1. 기지국 MMSI 값은 feature 가 아니다 (코디네이터 규칙, 2026-10-01)

`SPOOF_BASE_STATION:FOREIGN`(U0-b)의 MMSI 8개는 화이트리스트 고정 목록이라 ds_007·ds_008 에서 **같은 값**이다.
MMSI 값을 feature 로 주면 모델이 "이 번호면 답"을 외운다. 그래서 MMSI 는 값 그대로 어디에도 넣지 않고
(`mmsi` 는 금지 목록), **파생값만** 쓴다 — 형식(`mmsi_base_fmt`·`mmsi_ship_fmt`·`mid_korea`)과 화이트리스트
소속(`wl_listed`·`wl_adjacent`)·등록 좌표와의 거리(`station_pos_km`). 이 값들은 같은 성질의 국이면 번호가 달라도 같다.

### 2-2. 배 무리 A/B/F — 같은 배가 학습·평가에 함께 들어가지 않게 (코디네이터 규칙, 2026-10-01)

ds_007 과 ds_008 은 **실제 배 492척이 전부 같다** — 생성기가 같은 실해역 항적 파일(`seeds/busan_tracks.jsonl`)을 매번
재생하므로 궤적까지 같다. "ds_007 로 학습 → ds_008 로 평가"를 그대로 하면 같은 배·같은 궤적이 학습과 평가에 다 들어가
CLAUDE.md 불변 규칙("분할은 MMSI 단위")을 어긴다.

| 무리 | 무엇 | 학습표 (ds_007) | 평가표 (ds_008) |
|---|---|---|---|
| A | 두 벌에 함께 나오는 MMSI 의 절반 | 씀 (train/valid 를 이 안에서 MMSI 단위로) | 뺌 |
| B | 그 나머지 절반 | 뺌 | 씀 |
| F | 한 벌에만 나오는 MMSI (가짜 선박·사칭 송신기 등 — 두 벌 겹침 0) | 씀 | 씀 |

- 나누는 곳: `build_ml_table.mmsi_groups()` — 두 벌 정답지(`truth/ds_007.parquet`·`ds_008.parquet`)를 함께 읽어 정한다.
- 해시(md5) 순서라 실행할 때마다 같다. **희귀한 라벨부터** 그 라벨이 붙은 MMSI 를 A·B 에 번갈아 넣는다 — 라벨은
  `anomaly_types` ∪ `vessel_labels`(피해·당사자 표시 포함)라 사칭 대상 배(복제·순간이동·ASM 사칭의 X)도 양쪽에 고루 간다.
- 룰 판정은 무리를 나누기 **전**, 구간 전체 행에서 한다(룰은 배 단위 이력을 본다). 표에는 남기는 무리의 행만 들어간다.
- 무리별 코드 양성 수는 `build_ml_table.py` 출력과 `ml_table_<name>.meta.json` 의
  `positives_truth_by_group_before_filter` 에 남는다.
- 룰도 같은 평가표 행(ds_008 B+F)으로 채점한다 — 셋이 같은 시험지를 본다.

## 3. hold 행 규칙

hold(보류) 행 제외 규칙은 **룰베이스 규칙군(R1~R5)의 `hold_*` 열**에 대한 것이다. 위협 엔진 19코드에는 보류라는 판정
상태가 없다(판정은 0/1 뿐이고 `hold_*` 에 해당하는 열을 내지 않는다). 그래서 이번 표·학습·채점에는 **hold 제외가 없다**.
`hold_*` 열은 표에 넣지 않으며, 들어오면 금지 검사가 막는다.

## 4. 정답 열

| 열 | 뜻 |
|---|---|
| `y_truth__<CODE>` | 생성기 정답 — 그 행 `anomaly_types`(별칭 `label_alias.canon_str` 적용) 에 그 코드의 기준 이름이 **정확히** 있으면 1. 코드→기준 이름은 `score_threat.CODE_TO_CRITERION`(예: `TIMEOUT_DIST_BAD`→`TIMEOUT_OUT_OF_RANGE`, `RI_DIST_BAD`→`RI_TOO_FAST`). 피해·당사자 표시(`vessel_labels`)는 안 본다 — `score_threat` 와 같은 기준 |
| `y_rule__<CODE>` | 위협 엔진 판정 — 같은 구간 전체(전 수신소)에 `rules.detect_all` 을 돌린 값(=`run_threat.py --since --until` 과 같은 입력) |

## 5. 2026-10-08 ML 통합 — 28코드 · 후보 100개 · SHAP 으로 거르기 (갱신)

- 코드 목록의 한 곳: `src/aisint/risk/threats.py` `ml_codes()` = 위협 엔진 19 + 동결 룰베이스 EVENT9(생성기 라벨이 있는 9개).
  `ml_features.CODES`·학습·채점·예측·위험 해역 표·콘솔이 전부 이 함수를 읽는다.
- 정답 열: `y_truth__<코드>` 28개(기준 이름 표 `ml_features.TRUTH_CRITERION` — 룰베이스 9코드는 `score_rules.CRITERION_TO_CODES` 의 역방향,
  예 TIMEOUT_REINIT_OUT_OF_RANGE ↔ TIMEOUT_OUT_OF_RANGE · SLOT_NUM_MISMATCH ↔ SLOT_OFFSET_MISMATCH · INTRUSION_OFFENSE ↔ SLOT_INTRUSION_VESSEL ·
  FATDMA_INTRUSION ↔ SLOT_INTRUSION_FATDMA). `y_rule__<룰코드>` 는 **동결 룰베이스 엔진** 판정(`run_rules.py --out-dir` 산출을
  동결 `core/labels.attach_labels` 로 조인 — 학습 라벨을 만들던 코드 그대로). 참고 열(학습 목표 아님): `y_rule__SLOT_CHAIN_BAD`·
  `INTRUSION_HABITUAL`·`CH_NO_ALTERNATION`·`CH_SINGLE_CHANNEL`(선박 단위 판정을 그 배의 위치 보고 행에 전개).
- **hold 행 규칙(§3 갱신)**: 룰베이스 코드에는 보류가 있다. 표에 `hold_R1-1`·`hold_R1-2`·`hold_R1-3`(·`hold_R5`) 열이 붙고(동결
  `core/labels.attach_hold_flags`), 그 규칙군 코드의 XGBoost 학습·valid, kNN 임계·채점에서 그 행을 뺀다(행 전체 제외 금지 — 다른
  코드는 그대로 본다). kNN 참조에는 그 행이 "그 코드 0" 으로 남는다(공통 공간이라 행을 코드별로 뺄 수 없다 — 임의 결정, CHANGES §6).
- **feature 후보 100개** — 아래 사전. 새 35개는 룰베이스 9코드가 보는 물리량(Table 1 전체 공칭 주기·time-out 감소 오차·예고 슬롯
  이행·슬롯 번호 일치·남의 점유/예약 슬롯)과 사용자 질문 4("다음 슬롯을 예고대로 썼는가" = `promise_kept`·`promise_kept_next`▶),
  SNR 잔차, 위치 꺾임. `status`(항해 상태)와 Msg 20 timeout 은 위협 엔진 조회에 없어 `build_ml_table.load_window` 가 부가 조회로 붙인다
  (엔진 `data.py` 무변경).
- **거르기**: `select_features.py` 가 코드마다 전부 넣고 학습 → XGBoost `pred_contribs`(TreeSHAP) 평균 |기여| 비율 → 누적 cutoff(90/95/99
  를 valid F1 로 비교해 하나) → 핵심만 학습 → 0.5%p 넘게 떨어지면 되돌림 → 이상치 절단(정상 배 p0.1/p99.9) 전/후 → 설정 JSON 의
  `selection` 블록. 아래 "XGBoost — 코드별 feature" 표는 **손으로 고른 기본 목록**(선택 전)이고, 실제 학습 목록은 설정 JSON
  `selection.per_code[코드].kept` 와 콘솔 📊 탭의 "핵심 feature 상위 5 + SHAP 몫" 표, CHANGES §2 에 있다.
- 전방 feature: `dt_next`·`promise_kept_next` 둘(▶) — 다음 보고·다음 프레임이 도착한 뒤 확정(후행 판정).

### feature 사전 († log1p 저장 · ▶ 전방 = 후행 증거 도착 후 확정)

| feature | 묶음 | 뜻 |
|---|---|---|
| `mt_pos` | 메시지 | 위치 보고(Msg 1·2·3)인가 |
| `mt_static` | 메시지 | 정적 정보(Msg 5)인가 |
| `mt_4` | 메시지 | 기지국 보고(Msg 4)인가 |
| `mt_16` | 메시지 | 할당 명령(Msg 16)인가 |
| `mt_20` | 메시지 | 슬롯 예약(Msg 20)인가 |
| `mt_2223` | 메시지 | 채널 관리(Msg 22·23)인가 |
| `mt_query` | 메시지 | 질의(Msg 6·10·12·15)인가 |
| `mt_response` | 메시지 | 응답(Msg 7·11·13)인가 |
| `mmsi_ship_fmt` | 메시지 | MMSI 가 선박 형식(9자리, ≥1천만)인가 |
| `mmsi_base_fmt` | 메시지 | MMSI 가 기지국 형식(00+MID 201~775)인가 |
| `mid_korea` | 메시지 | MID 가 한국(440·441)인가 |
| `wl_listed` | 기지국 | 화이트리스트에 있는 MMSI 인가 |
| `wl_adjacent` | 기지국 | 화이트리스트 adjacent=1(관할 안) 국인가 |
| `station_pos_km` | 기지국 | † Msg 4 좌표와 화이트리스트 좌표의 거리(km) |
| `station_has_vdo` | 기지국 | 이 MMSI 의 VDO(유선 사본)가 구간에 한 건이라도 있나 |
| `vdo_gap_ms` | 기지국 | † 같은 국·같은 메시지 종류의 가장 가까운 VDO 와의 시각 차(ms, 상한 60,000). VDO 없는 국은 결측 |
| `m20_layout_share` | 기지국 | 이 Msg 20 의 예약 배치(펼친 절대 슬롯 집합)가 그 국 Msg 20 중 차지하는 비율 |
| `mmsi_n_msg4` | 기지국 | † 이 MMSI 가 구간에 낸 Msg 4 건수 |
| `mmsi_m20_frames` | 기지국 | † 이 MMSI 가 Msg 20 을 낸 프레임 수 |
| `slots_in_frame` | 점유 | † 이 국이 이 프레임에서 쓴 행 수(전 메시지) |
| `frame_load` | 점유 | † 이 프레임의 전체 행 수 |
| `query_in_frame` | 점유 | † 이 국이 이 프레임에서 보낸 질의 수 |
| `frame_query_max` | 점유 | † 이 프레임에서 한 국이 보낸 질의 수의 최댓값(응답 행이 공격 프레임에 있나) |
| `new_mmsi_in_frame` | 출현 | † 이 프레임에 처음 나타난 선박 MMSI 수 |
| `birth_crowd` | 출현 | † 이 배가 처음 나타난 프레임에 함께 처음 나타난 선박 수(관측 시작 프레임은 0) |
| `residency_min` | 출현 | † 이 MMSI 의 첫·끝 프레임 간격(분) |
| `frame_pos_spread_km` | 위치 | † 같은 MMSI·같은 프레임 위치 보고들의 최대 폭(km) — 두 자리 동시 송신 |
| `mmsi_split_run` | 위치 | † 폭 ≥20 km 인 프레임이 연속으로 이어진 최장 길이(이 MMSI) |
| `anchor_dist_km` | 위치 | † 원래 궤적 앵커(20 km 안 행만 앵커를 옮김)에서의 거리(km) |
| `step_km` | 위치 | † 같은 MMSI 직전 위치 보고와의 거리(km) |
| `implied_kn` | 위치 | † 직전 위치 보고에서 여기까지의 함축 속도(kn, 간격 ≥1 s) |
| `dist_site_km` | 위치 | † 신고 위치에서 수신소 1 까지 거리(km) |
| `on_land_cell` | 위치 | 좌표가 항행 격자 밖(육지)인가 |
| `on_land_rate` | 위치 | 이 MMSI 좌표 중 격자 밖 비율 |
| `rssi` | 세기 | 관측 RSSI(dBm) |
| `snr` | 세기 | 관측 SNR |
| `rssi_resid` | 세기 | 관측 RSSI − 기대 RSSI(신고 위치, 수신소 1 구간 중앙값 거리 모델) |
| `rssi_resid_mean_24h` | 세기 | MMSI 별 24시간 중심창 평균 잔차 |
| `rssi_resid_n_24h` | 세기 | † 그 창의 행 수 |
| `rssi_resid_z_24h` | 세기 | 그 창 평균 잔차 / SE(σ=10 dB/√n) — 유의성 |
| `rssi_resid_mean_1h` | 세기 | MMSI 별 1시간 중심창 평균 잔차(국소) |
| `rssi_std_f20` | 세기 | 프레임 단위 RSSI 20프레임 이동 표준편차(기존) |
| `rssi_dev` | 세기 | RSSI − 100행 이동평균(기존) |
| `has_msg5` | 정적 | 이 MMSI 의 Msg 5 가 구간에 있나 |
| `callsign_foreign_kr` | 정적 | 한국 MID 인데 호출부호가 외국 ITU 접두(정규형 4~7자)인 Msg 5 가 있나 — MID–호출부호 일치 |
| `static_name_n` | 정적 | 24시간 칸 안 선명 가짓수의 최댓값 |
| `static_dest_n` | 정적 | 24시간 칸 안 목적지 가짓수의 최댓값 |
| `static_dims_n` | 정적 | 24시간 칸 안 치수 가짓수의 최댓값 |
| `frame_nch` | 채널 | 이 MMSI 가 이 프레임에서 쓴 채널 수(1·2) |
| `frame_n_reports` | 채널 | 이 MMSI 의 이 프레임 위치 보고 수 |
| `single_ch_run` | 채널 | † 같은 한 채널만 쓴 프레임이 끊김 없이 이어진 길이(이 프레임 포함, 두 채널이면 0) |
| `mmsi_chA_share` | 채널 | 이 MMSI 위치 보고 중 A 채널 비율 |
| `slot_timeout` | 통신상태 | slot time-out(0~7) |
| `sub_message` | 통신상태 | sub message(슬롯 번호·offset·UTC — time-out 에 따라 뜻이 다름) |
| `timeout_hi_40` | 통신상태 | time-out ≥3 비율, msg 1·2·비홍수 스트림 40건 중심창(기존) |
| `timeout_hi_all` | 통신상태 | time-out ≥3 비율, 그 배 전체(기존) |
| `sync_mult_dev` | 통신상태 | (슬롯−sub message) 가 37.5 배수에서 벗어난 정도(time-out 2·4·6 행, 기존) |
| `sync_mult_k` | 통신상태 | 그 배수 k(시계 오차 초, 기존) |
| `sync_mult_rate` | 통신상태 | 그 배의 37.5 배수 비율(기존) |
| `resel_hidev_rate` | 통신상태 | time-out 0 행 재선택 고편차 비율, 16건 중심창(기존) |
| `speed` | 주기 | SOG(kn, 102.3=미상은 결측) |
| `dt_prev` | 주기 | † 직전 위치 보고와의 간격(s) |
| `dt_next` | 주기 | ▶ † 다음 위치 보고까지 간격(s) — 후행 증거 도착 후 확정 |
| `nominal_ratio` | 주기 | 직전 간격 / SOG 공칭 주기(10·6·2 s) |
| `ri_fast_rate_60` | 주기 | 공칭 절반 미만 간격 비율, 60건 중심창(기존) |
| `status` | 주기 | 항해 상태(Msg 1·2·3 nav status 0~15; 1 정박·5 계류) |
| `turning` | 주기 | 변침 중인가 — 선수(없으면 침로) 30 s 원형 평균에서 5° 넘게 벗어남(동결 룰베이스 logic 과 같은 식) |
| `nominal_t1` | 주기 | Table 1 공칭 주기(s) — 정박·계류 ≤3 kn 180, 그 외 SOG 구간 10·6·2, 변침 3⅓·2 |
| `nominal_ratio_t1` | 주기 | 직전 간격 / Table 1 공칭 주기(항해 상태·변침 반영) |
| `k_multiple` | 주기 | 직전 간격이 공칭의 몇 배인가(반올림) — 1 정상, ≥2 유실 또는 과소 보고 |
| `grid_dev_norm` | 주기 | |직전 간격 − k·공칭| / 공칭 — 정수배 격자에서 벗어난 정도(RI_INTERVAL_BAD 의 축) |
| `dt_med_10` | 주기 | † 최근 10개 간격의 중앙값(s) |
| `dt_p10_10` | 주기 | † 최근 10개 간격의 p10(s) |
| `dt_p90_10` | 주기 | † 최근 10개 간격의 p90(s) |
| `ri_p10_ratio_10` | 주기 | 최근 10개 간격의 p10 / 공칭 — 동결 RI_UNDER_REPORT 와 같은 정의(≥1.5 면 습성적 저율), 단 feature |
| `ri_slow_rate_60` | 주기 | 공칭×1.5 를 넘는 간격 비율, 60건 중심창 — 과속 비율의 짝 |
| `dt_cv_20` | 주기 | 최근 20개 간격의 변동계수(표준편차/평균) — 유실(들쭉날쭉)과 과소 보고 설정(일정)을 가른다 |
| `to_chain_err` | 통신상태 | 같은 (채널, 슬롯)의 직전 사용 대비 time-out 감소 오차 = (이전−현재) − 지난 프레임 수 (0 정상, 재초기화 제외) |
| `to_chain_err_rate_40` | 통신상태 | 그 오차가 0 이 아닌 비율, Msg 1·2 40건 중심창 |
| `to_reinit_bad` | 통신상태 | 재초기화(time-out 이 이전보다 큼)인데 값이 3~7 밖인가(재초기화 행만, 그 외 결측) |
| `promise_kept` | 통신상태 | 직전 프레임의 예고(time-out 0 의 slot offset)대로 이 프레임에 쐈는가 — 예고가 있던 배의 행만, 그 외 결측 |
| `promise_err_slots` | 통신상태 | † 예고 슬롯과 실제 슬롯의 차(슬롯, 절댓값) |
| `promise_keep_rate_20` | 통신상태 | 예고 이행 비율, 그 배의 최근 20건 예고 중심창 |
| `promise_kept_next` | 통신상태 | ▶ 이 행이 예고한 다음 슬롯을 다음 프레임에 실제로 썼는가(예고 행만) — 다음 프레임 도착 후 확정 |
| `slot_num_mismatch` | 통신상태 | time-out 2·4·6 행에서 sub message(슬롯 번호) ≠ 실제 슬롯인가(그 행만, 그 외 결측) |
| `slot_num_delta` | 통신상태 | † 그 차이의 절댓값(슬롯) |
| `slot_num_mismatch_rate` | 통신상태 | 그 배의 time-out 2·4·6 행 중 불일치 비율 |
| `resel_dev_ni` | 통신상태 | time-out 0 행의 재선택 편차 |offset − 2250| / NI(그 배 프레임당 슬롯 수로 추정) — 연속값 |
| `slot_occupancy_n` | 점유 | † 같은 (프레임, 채널, 슬롯)에서 들린 서로 다른 국 수(수신소 1) |
| `slot_owned_by_other` | 점유 | 다른 배가 앞 프레임에 time-out T 로 점유를 선언한 (채널, 슬롯)을 그 T 프레임 안에 썼는가 |
| `owned_dist_km` | 점유 | † 그 점유 선언 배와의 거리(km, 가장 가까운 것) |
| `slot_promised_by_other` | 점유 | 다른 배가 직전 프레임에 예고(time-out 0)한 (채널, 슬롯)인가 |
| `is_reserved_fatdma` | 점유 | 기지국 Msg 20 이 예약한 (채널, 슬롯, 프레임)인가 — 예약 offset 은 Msg 20 송신 슬롯 기준 상대값, timeout 분 동안 유효 |
| `frame_rssi_spread` | 위치 | 같은 MMSI·같은 프레임 위치 보고들의 RSSI 최대−최소(dB) — 두 자리 송신기는 세기도 갈린다 |
| `heading_rate` | 위치 | † 직전 위치 보고 대비 선수(없으면 침로) 변화율(°/s) |
| `track_bend_deg` | 위치 | 직전 두 변위 벡터 사이 꺾임각(°) |
| `snr_resid` | 세기 | 관측 SNR − 기대 SNR(신고 위치, 수신소 구간 중앙값 거리 모델) |
| `snr_resid_mean_1h` | 세기 | MMSI 별 1시간 중심창 평균 SNR 잔차 |
| `snr_resid_mean_24h` | 세기 | MMSI 별 24시간 중심창 평균 SNR 잔차 |
| `single_ch_run_share` | 채널 | 한 채널만 쓴 프레임 연속 길이 / 그 배가 들린 프레임 수 — 비율형 |

### XGBoost — 코드별 feature

#### `UNAUTH_BASE_STATION` (8개)

| feature | 왜 필요한가 |
|---|---|
| `mt_4` | Msg 4 는 기지국만 낸다 — 선박 형식이 내면 무허가 |
| `mt_20` | Msg 20 도 기지국 전용 |
| `mt_16` | Msg 16 은 다른 라벨(할당) — 가르는 축 |
| `mt_2223` | Msg 22·23 은 다른 라벨(채널 관리) — 가르는 축 |
| `mmsi_ship_fmt` | 보낸 쪽이 선박 형식인가 — 무허가의 정의 |
| `mmsi_base_fmt` | 기지국 형식이면 정상 국(또는 사칭 쪽 라벨) |
| `mmsi_n_msg4` | Msg 4 를 낸 적이 있으면 예약 점거(U4)가 아니라 이쪽 |
| `mmsi_m20_frames` | Msg 20 반복 정도 — 예약 점거와 가르는 축 |

#### `SPOOF_BASE_STATION` (13개)

| feature | 왜 필요한가 |
|---|---|
| `mmsi_base_fmt` | 기지국 형식 MMSI 의 송신만 대상 |
| `mt_4` | 사칭 국이 내는 메시지 종류 |
| `mt_20` | 사칭 국이 내는 메시지 종류 |
| `mt_2223` | 사칭 국이 내는 메시지 종류 |
| `mt_16` | 사칭 국이 내는 메시지 종류 |
| `wl_listed` | 목록 밖 국은 상위 라벨(FOREIGN 포함) |
| `wl_adjacent` | 관할 밖 국(adjacent=0)도 상위 라벨 |
| `station_has_vdo` | VDO 로그가 있는 국만 VDO 대조가 성립 |
| `vdo_gap_ms` | VDO 짝이 없으면(시각 차 큼) 그 국이 실제로 쏜 게 아니다 |
| `station_pos_km` | Msg 4 좌표가 등록 좌표에서 벗어나면 재원 불일치 |
| `m20_layout_share` | 그 국이 안 쓰는 드문 예약 배치면 재원 불일치 |
| `rssi_resid` | 다른 자리에서 쏜 세기(룰은 기본 꺼짐 — ML 이 쓸 수 있나 본다) |
| `rssi_resid_mean_1h` | 같은 근거의 1시간 평균 |

#### `SLOT_FLOOD` (5개)

| feature | 왜 필요한가 |
|---|---|
| `slots_in_frame` | 한 국이 한 프레임에 상한 넘게 점유 — 정의 그 자체 |
| `frame_load` | 프레임 전체 부하 — 홍수 프레임의 맥락 |
| `mt_pos` | 홍수는 위치 보고 연사 |
| `mmsi_ship_fmt` | 선박 형식 국의 연사 |
| `dt_prev` | 초 단위 연사 간격 |

#### `GHOST_FLEET` (7개)

| feature | 왜 필요한가 |
|---|---|
| `new_mmsi_in_frame` | 새 MMSI 무더기 출현 프레임 |
| `birth_crowd` | 이 배가 무리와 함께 태어났나 |
| `residency_min` | 가짜 배는 몇 분 떠 있다 사라진다 |
| `mt_pos` | 유령은 위치 보고 |
| `mmsi_ship_fmt` | 선박 형식 |
| `rssi_resid_mean_24h` | 한 송신기에서 나온 가짜 배 무리의 세기 |
| `on_land_rate` | 가짜 궤적은 물리와 안 맞는다 |

#### `INTERROGATION_FLOOD` (5개)

| feature | 왜 필요한가 |
|---|---|
| `mt_query` | 질의 메시지 |
| `mt_response` | 공격이 태운 응답 슬롯도 라벨 |
| `query_in_frame` | 한 국이 한 프레임에 보낸 질의 수 — 정의 |
| `frame_query_max` | 응답 행이 공격 프레임에 있나 |
| `frame_load` | 프레임 부하 맥락 |

#### `SPOOF_POSITION_RSSI` (11개)

| feature | 왜 필요한가 |
|---|---|
| `rssi` | 관측 세기 |
| `rssi_resid` | 신고 위치로 기대한 세기와의 차 — 행 하나(σ≈10 dB) |
| `rssi_resid_mean_24h` | 배 단위 평균 잔차 — 룰의 판정 축 |
| `rssi_resid_n_24h` | 평균이 몇 행에서 나왔나 |
| `rssi_resid_z_24h` | 평균 잔차의 유의성 |
| `rssi_resid_mean_1h` | 국소 평균(가림 구역 흔들림과 가르기) |
| `dist_site_km` | 거리 모델의 입력 — 거리에 따라 잔차 분포가 다르다 |
| `slots_in_frame` | 홍수 선박은 세기 흐름이 뒤틀려 룰이 제외 |
| `mt_pos` | 위치 보고 행만 |
| `mmsi_ship_fmt` | 선박만 |
| `anchor_dist_km` | 순간이동·복제 행은 다른 라벨의 몫 |

#### `SPOOF_STATIC_DATA` (9개)

| feature | 왜 필요한가 |
|---|---|
| `callsign_foreign_kr` | 한국 MID–외국 호출부호 — (i) 국적 모순 |
| `mid_korea` | MID 가 한국인가 |
| `static_name_n` | 선명 가짓수 — (ii) 정적 정보 변동 |
| `static_dest_n` | 목적지 가짓수 |
| `static_dims_n` | 치수 가짓수 |
| `has_msg5` | Msg 5 가 있어야 판정 가능 |
| `mt_pos` | 라벨은 위치 보고에도 붙는다 |
| `mt_static` | 라벨은 Msg 5 에도 붙는다 |
| `mmsi_ship_fmt` | 선박만 |

#### `ON_LAND` (7개)

| feature | 왜 필요한가 |
|---|---|
| `on_land_cell` | 이 좌표가 격자 밖인가 |
| `on_land_rate` | 그 배 좌표의 격자 밖 비율 — 룰의 판정 축 |
| `mt_pos` | 위치 보고만 |
| `speed` | 육상 송신기는 정지 |
| `implied_kn` | 조작 좌표(사칭)의 격자 밖 이탈은 육지 송신이 아니다 |
| `anchor_dist_km` | 같은 이유 — 사칭 행과 가르는 축 |
| `mmsi_split_run` | 같은 이유 — 복제 배와 가르는 축 |

#### `SLOT_RESELECT_OUT_OF_SI` (5개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | time-out 0 행이 재선택 행 |
| `sub_message` | time-out 0 이면 slot offset — 재선택 편차 |
| `resel_hidev_rate` | SI 밖 재선택 비율 — 룰의 판정 축 |
| `mt_pos` | SOTDMA 위치 보고만 |
| `slots_in_frame` | 홍수 연사 맥락 |

#### `SLOT_SYNC_OFFSET_DIST` (6개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | time-out 2·4·6 행만 sub message 가 슬롯 번호 |
| `sub_message` | 예고 슬롯 |
| `sync_mult_dev` | 차이가 37.5 배수인가 — 시계 오차의 지문 |
| `sync_mult_k` | 몇 초 어긋났나 |
| `sync_mult_rate` | 그 배에서 배수 비율 — 룰의 판정 축 |
| `slots_in_frame` | 홍수 프레임은 룰이 제외 |

#### `TIMEOUT_DIST_BAD` (5개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | 라벨은 time-out ≤2 행에 |
| `timeout_hi_40` | time-out ≥3 비율 창 — 룰의 판정 축 |
| `timeout_hi_all` | 그 배 전체 비율 |
| `slots_in_frame` | 홍수 프레임은 룰이 제외 |
| `mt_pos` | SOTDMA 위치 보고만 |

#### `RI_DIST_BAD` (6개)

| feature | 왜 필요한가 |
|---|---|
| `speed` | 공칭 주기를 정하는 SOG |
| `dt_prev` | 보고 간격 |
| `dt_next` | ▶ 다음 간격 — 판정 지연(B팔) |
| `nominal_ratio` | 간격 / 공칭 주기 |
| `ri_fast_rate_60` | 공칭 절반 미만 비율 창 — 룰의 판정 축 |
| `slots_in_frame` | 홍수 프레임은 룰이 제외 |

#### `SPOOF_BASE_STATION:FOREIGN` (7개)

| feature | 왜 필요한가 |
|---|---|
| `mmsi_base_fmt` | 기지국 형식 MMSI 인가 |
| `wl_listed` | 화이트리스트에 없으면 관할 밖 |
| `wl_adjacent` | adjacent=0 이면 관할 밖 |
| `mt_4` | 관할 밖 국이 내는 메시지 종류 |
| `mt_20` | 관할 밖 국이 내는 메시지 종류 |
| `mt_2223` | 관할 밖 국이 내는 메시지 종류 |
| `mt_16` | 관할 밖 국이 내는 메시지 종류 |

#### `UNAUTH_ASSIGNMENT` (6개)

| feature | 왜 필요한가 |
|---|---|
| `mt_16` | Msg 16 = 할당 명령, 기지국 전용 |
| `mt_4` | 다른 무허가 라벨과 가르는 축 |
| `mt_20` | 다른 무허가 라벨과 가르는 축 |
| `mt_2223` | 다른 무허가 라벨과 가르는 축 |
| `mmsi_ship_fmt` | 보낸 쪽이 선박 형식인가 |
| `mmsi_base_fmt` | 기지국 형식이면 정상 할당 |

#### `UNAUTH_CHANNEL_MGMT` (6개)

| feature | 왜 필요한가 |
|---|---|
| `mt_2223` | Msg 22·23 = 채널 관리, 기지국 전용 |
| `mt_4` | 다른 무허가 라벨과 가르는 축 |
| `mt_16` | 다른 무허가 라벨과 가르는 축 |
| `mt_20` | 다른 무허가 라벨과 가르는 축 |
| `mmsi_ship_fmt` | 보낸 쪽이 선박 형식인가 |
| `mmsi_base_fmt` | 기지국 형식이면 정상 채널 관리 |

#### `UNAUTH_RESERVATION` (6개)

| feature | 왜 필요한가 |
|---|---|
| `mt_20` | 예약 점거는 Msg 20 행에 붙는다 |
| `mt_4` | Msg 4 행은 이 라벨이 아니다 |
| `mmsi_ship_fmt` | 선박 형식 MMSI 의 기지국 메시지 |
| `mmsi_base_fmt` | 기지국 형식이면 정상 예약 |
| `mmsi_n_msg4` | Msg 4 를 한 번도 안 낸 MMSI 인가 — U4 의 정의 |
| `mmsi_m20_frames` | Msg 20 을 여러 프레임 되풀이했나 |

#### `SPOOF_CLONE` (7개)

| feature | 왜 필요한가 |
|---|---|
| `frame_pos_spread_km` | 같은 프레임 두 위치 거리 — 두 송신기 |
| `mmsi_split_run` | 갈라진 프레임이 연속인가 — 복제의 정의(순간이동은 떨어져 있다) |
| `anchor_dist_km` | 원래 궤적에서 먼 쪽이 복제 행 |
| `step_km` | 직전 보고와의 거리 |
| `implied_kn` | 두 궤적이 섞이면 함축 속도가 폭발 |
| `mt_pos` | 위치 보고만 |
| `rssi_resid` | 다른 자리 송신기의 세기 |

#### `SPOOF_TELEPORT` (8개)

| feature | 왜 필요한가 |
|---|---|
| `anchor_dist_km` | 원래 궤적 앵커에서의 거리 — 룰의 판정 축 |
| `step_km` | 튄 거리 |
| `implied_kn` | 배가 낼 수 없는 속도로 튀었나 |
| `frame_pos_spread_km` | 출발·복귀 프레임의 두 자리 |
| `mmsi_split_run` | 복제와 가르는 축(연속이면 복제) |
| `dt_prev` | 몇 분 안 들리다 나타났나 |
| `mt_pos` | 위치 보고만 |
| `slots_in_frame` | 홍수 프레임은 룰이 제외 |

#### `CH_ALTERNATION_FAIL` (6개)

| feature | 왜 필요한가 |
|---|---|
| `single_ch_run` | 한 채널만 쓴 프레임 연속 길이 — 룰의 판정 축 |
| `frame_nch` | 이 프레임에 두 채널이 다 보였나 |
| `frame_n_reports` | 보고가 적은 프레임은 우연히 한 채널(유실) |
| `mmsi_chA_share` | 배 전체로는 교대하나 |
| `mt_pos` | 위치 보고만 |
| `slots_in_frame` | 홍수 프레임은 룰이 제외 |

#### `RI_TOO_FAST` (9개)

| feature | 왜 필요한가 |
|---|---|
| `speed` | 공칭 주기를 정하는 SOG |
| `status` | 정박·계류면 공칭 180 s |
| `turning` | 변침 중이면 공칭이 3배 빨라진다(규정 동작) |
| `dt_prev` | 보고 간격 |
| `dt_next` | ▶ 다음 간격 — 판정 지연(B팔) |
| `nominal_ratio_t1` | 간격 / Table 1 공칭 |
| `ri_fast_rate_60` | 공칭 절반 미만 비율 창 |
| `dt_med_10` | 최근 간격 중앙값 |
| `slots_in_frame` | 홍수 연사와 가르는 축 |

#### `RI_INTERVAL_BAD` (8개)

| feature | 왜 필요한가 |
|---|---|
| `speed` | 공칭 주기를 정하는 SOG |
| `status` | 정박·계류면 공칭 180 s |
| `turning` | 변침 주기 격자(3⅓·2 s)와 가르는 축 |
| `dt_prev` | 보고 간격 |
| `nominal_ratio_t1` | 간격 / Table 1 공칭 |
| `grid_dev_norm` | 정수배 격자에서 벗어난 정도 — 룰의 판정 축 |
| `k_multiple` | 몇 배 격자 근처인가 |
| `dt_cv_20` | 격자 밖 간격이 일정하면 설정 |

#### `RI_UNDER_REPORT` (9개)

| feature | 왜 필요한가 |
|---|---|
| `speed` | 공칭 주기를 정하는 SOG |
| `status` | 정박·계류면 공칭 180 s |
| `dt_prev` | 보고 간격 |
| `nominal_ratio_t1` | 간격 / Table 1 공칭 |
| `ri_p10_ratio_10` | 최근 10개 p10 / 공칭 — 동결 룰과 같은 정의 |
| `ri_slow_rate_60` | 공칭×1.5 초과 비율 창 |
| `dt_cv_20` | 유실(들쭉날쭉)과 설정(일정)을 가른다 |
| `rssi_resid_mean_1h` | 세기가 약하면 유실 쪽 |
| `snr` | 잡음비가 낮으면 유실 쪽 |

#### `SLOT_NUM_MISMATCH` (8개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | 2·4·6 행만 sub message 가 슬롯 번호 |
| `sub_message` | 보고한 슬롯 |
| `slot_num_mismatch` | 보고 슬롯 ≠ 관측 슬롯 — 룰의 판정 축 |
| `slot_num_delta` | 차이 크기 |
| `slot_num_mismatch_rate` | 그 배의 불일치 비율 |
| `sync_mult_dev` | 37.5 배수면 동기 오프셋(다른 코드) |
| `promise_kept` | 예고 이행 여부 — 슬롯 체인 불량과 같은 계열 |
| `promise_err_slots` | 예고 슬롯과의 차 |

#### `SLOT_NUM_OFFSET_SYNC` (6개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | 2·4·6 행만 |
| `sub_message` | 보고한 슬롯 |
| `sync_mult_dev` | 차이가 37.5 배수인가 — 시계 오차의 지문 |
| `sync_mult_k` | 몇 초 어긋났나 |
| `sync_mult_rate` | 그 배의 배수 비율 — 룰의 판정 축(일정함) |
| `slot_num_mismatch_rate` | 불일치 비율 |

#### `TIMEOUT_NOT_DECREMENTED` (5개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | time-out 값 |
| `to_chain_err` | 같은 슬롯 직전 사용 대비 감소 오차 — 룰의 판정 축 |
| `to_chain_err_rate_40` | 그 오차 비율 창 |
| `timeout_hi_40` | time-out 분포(분포 기반 짝 코드의 축) |
| `mt_pos` | SOTDMA 위치 보고만 |

#### `TIMEOUT_REINIT_OUT_OF_RANGE` (5개)

| feature | 왜 필요한가 |
|---|---|
| `slot_timeout` | time-out 값 |
| `to_reinit_bad` | 재초기화 값이 3~7 밖 — 룰의 판정 축 |
| `to_chain_err_rate_40` | 체인 오차 비율 창 |
| `timeout_hi_40` | time-out ≥3 비율 창 |
| `timeout_hi_all` | 그 배 전체 비율 |

#### `INTRUSION_OFFENSE` (6개)

| feature | 왜 필요한가 |
|---|---|
| `slot_occupancy_n` | 같은 슬롯에서 들린 국 수 |
| `slot_owned_by_other` | 남이 점유 선언한 슬롯인가 — 룰의 판정 축 |
| `owned_dist_km` | 그 배와의 거리 — 근거리(≤15 km)는 서로 들린다 |
| `slot_promised_by_other` | 남이 예고한 슬롯인가 |
| `resel_dev_ni` | 재선택 편차 |
| `slot_timeout` | time-out 값 |

#### `FATDMA_INTRUSION` (5개)

| feature | 왜 필요한가 |
|---|---|
| `is_reserved_fatdma` | 기지국 Msg 20 예약 슬롯인가 — 룰의 판정 축 |
| `slot_occupancy_n` | 같은 슬롯에서 들린 국 수 |
| `slot_owned_by_other` | 선박 점유와 가르는 축 |
| `mt_pos` | 위치 보고만 |
| `slot_timeout` | time-out 값 |

### kNN — 28코드 공통 기본 (36개 — 선택 결과는 설정 JSON selection.knn)

`mt_pos`, `mt_static`, `mt_4`, `mt_16`, `mt_20`, `mt_2223`, `mt_query`, `mt_response`, `mmsi_ship_fmt`, `mmsi_base_fmt`, `wl_adjacent`, `station_has_vdo`, `vdo_gap_ms`, `mmsi_n_msg4`, `mmsi_m20_frames`, `slots_in_frame`, `query_in_frame`, `birth_crowd`, `residency_min`, `frame_pos_spread_km`, `mmsi_split_run`, `anchor_dist_km`, `implied_kn`, `on_land_rate`, `rssi_resid_mean_24h`, `rssi_resid_z_24h`, `callsign_foreign_kr`, `static_name_n`, `static_dest_n`, `static_dims_n`, `single_ch_run`, `timeout_hi_40`, `sync_mult_rate`, `resel_hidev_rate`, `ri_fast_rate_60`, `nominal_ratio`

