# 코드 재정의 1 — 29 → 15 코드 룰·라벨·feature — 변경 정리 (개발자 A1)

- 날짜: 2026-10-09 · 브랜치 `feat/datagen-viewer`(출발점 34e5993) · 지시서 `2026-10-09-code-redesign-spec-A1.md`
- 결정 문서(최우선) `2026-10-09-feature-review-decisions.md` §1~§7 · 실행 안내 `2026-10-09-code-redesign-RUN.md` · 커밋: §9

한 줄 요약 — 위협 엔진이 **15코드**(결정 문서 §7)와 코드별 **속성 열**(kind)을 내고, 생성기 정답지는 별칭 표 한 곳에서 15코드로
옮긴다. 동결 룰베이스 9코드는 학습 목표에서 빠져 참고 열로만 남는다. 문턱은 전부 출처 종류가 적혀 있고 **실해역 분포로 정한 값은 0**
(실해역에서 왔던 둘은 코디네이터 승인으로 설계값·논리로 바꿈). ds_008·ds_011(옛 벌, 별칭 적용)에서 15코드 룰 F1 과 실해역 결과를
§4·§5 에 적었다 — 옛 벌 정답지가 새 정의와 어긋나는 곳(§4-2)이 F1 을 깎는 가장 큰 이유이고, 그건 B 의 ds_012~015 에서 풀린다.

---

## 0. 코디네이터 `ask` 결정 (10건, 2026-10-09 오후)

| # | 물음 | 결정 |
|---|---|---|
| ① | SPOOF_POSITION_RSSI "자기 중앙값 뺀 뒤" — 생애 전체가 가짜인 배는 신호가 0 | **A(절대 잔차 24 h) ∪ B(자기 중앙값 뺀 1 h 국소)**. 보탬: 송신기 약함(TX_WEAK) 배도 24 h 평균 −8~−15 dB 라 겹침 → 잔차가 거리와 무관(기울기 ≈0)·일정(표준편차 작음)·음수면 TX_WEAK 후보로 넘기고 세기 사칭에서 뺀다. 기울기·표준편차 문턱은 잠정 설계값, feature(`resid_dist_slope`·`resid_std_24h`)로도 |
| ② | REPORT_RATE_SLOW 플래그는 위반 갈래(CONFIRMED·TX_WEAK)만 1, ENV_LOSS·UNKNOWN 은 slow_kind 열만 | 그대로 |
| ③ | "모든 행은 코드 하나" 는 가족 안에서만 배타, 가족 다른 코드는 공존 + 전역 우선순위 `code_primary` | 그대로. `code_primary` 를 콘솔·지도·채점 집계의 기본 열로 |
| ④ | `m20_rare_share` 0.01 은 실해역 분포 → 교체 | 승인: 그 국 Msg 20 ≥ 20건일 때 ≤ 2건만 나온 배치 = 불일치(창 = 벌 전체, 설계값) |
| ⑤ | `static_distinct_min` 4(실해역 최대 3) → 3(논리: 트랜스폰더 2대) | 승인(3). 보탬: **목적지는 가짓수 검사에서 뺀다**(항차마다 바뀌는 운영 정보) — 선명·치수만. 목적지 가짓수는 feature 로만 |
| ⑥ | 정지 신고(SOG 0.0) 배의 GNSS 요동·조류 이동이 ε 20 m 를 넘어 TELEPORT 오탐 | 0.05 kn 더하기 승인. "최근 실제 속도" 는 순환이라 **빼라** → 두 보고 SOG 모두 0.5 kn 미만이면 허용 거리 = 0.5 kn × Δt × 1.2 + max(ε, **300 m**)(묘박 선회 반경, 설계값). 'SOG 0 인데 움직임' 은 feature(`anchor_drift_m`) + NAV_INPUT 후보 메모 |
| ⑦ | ABSENT 글자대로(공칭 3배 안 수신 0건)면 정상 배 Msg 5 의 10% 가 걸림 | 승인: 송신 자체가 위치를 숨긴 경우만 — ① **60 분 창**(설계값)에 다른 메시지 ≥ 3건 들렸는데 유효 위치 보고 0건 ② 좌표 기본값(181/91) 행이 공칭 3배 넘게 이어진 구간 |
| ⑧ | FAST/OFFGRID — "자기 공칭 격자 밖 ≥ 0.5" 창을 비정상으로, 행마다 다른 표 주기면 FAST·아니면 OFFGRID | 승인(정의상 맞음). 옛 벌 0.2~0.27배 주입은 표 밖이라 OFFGRID 로 떨어져 옛 벌 F1 이 낮다 — ds_012~015 는 B 가 '한 단계 빠름' 을 절반 넣는다 |
| ⑨ | NOT_DECREMENTED 쌍의 두 행 / REINIT 창 방식 | NOT_DECREMENTED 는 **틀린 값을 실은 둘째 행부터만**(B 가 ds_012~ 정답지를 그렇게 바꿈; 옛 벌은 별칭 단계에서 앞 행 라벨 떼기). REINIT 은 **직접 관측**(time-out 0 뒤 예고 슬롯 행의 time-out ∉ 3~7, heard_next) 1순위 + 창 방식(≥3 비율 < 1/4, 논리 하한) 보완 — kind 같고 근거 열(`slot_timeout_basis` direct/window) |
| ⑩ | UTC_SYNC_OFFSET 배 단위 · RESELECT 창 안 t0 전부 | 승인 |

## 1. 15코드 정의 · 속성 · 우선순위 (`engines/threat/rules.py`)

| # | 코드 | 룰 정의(한 줄) | 속성 열 | 위협 |
|---|---|---|---|---|
| 1 | `UNAUTH_CONTROL_MSG` | 기지국 전용 메시지(4/16/20/22/23)의 주체가 선박 형식 MMSI 이거나 등록 목록 밖·관할 밖 국 — 결정적. 실해역도 판정 | `sender_kind`{SHIP_MMSI, UNLISTED_STATION} · `ctrl_msg_type` · `ctrl_pattern`{RESERVATION_SQUAT: Msg 4 없이 Msg 20 ≥ 3 프레임} | 1 제어(H) |
| 2 | `SPOOF_BASE_STATION` | 등록 국(adjacent=1) MMSI 의 VDM 이 ① VDO 짝 없음 ② Msg 4 좌표 ≥ 2 km ③ Msg 20 드문 배치. VDO 없는 국은 `VDO_NA`(대조 불가, 위반 아님) | `sbs_basis`{VDO, POS, M20 조합, VDO_NA} | 3 스푸핑(M) |
| 3 | `SLOT_FLOOD` | 위치 보고 간격 < 2 s 비율 ≥ 0.5(60건 창) **또는** 프레임당 위치 보고 > Rr 30 — SOG·상태 무관 | — | 2 DOS(H) |
| 4 | `INTERROGATION_FLOOD` | 한 국의 프레임당 질의(6/10/12/15) > 2 — 질의 행만 | — | 2 DOS(H) |
| 5 | `REPORT_RATE_FAST` | 자기 공칭 격자 밖(dt ≥ 2 s) 비율 ≥ 0.5 인 창에서, 간격이 자기 공칭보다 빠른 **다른 Table 1 주기**(±20%)에 맞는 행 | — | 5 ㉡(L) |
| 6 | `REPORT_INTERVAL_OFFGRID` | 같은 창에서 어느 표 주기에도 안 맞는 행(±20%, 180 s 는 ±3 s) | — | 5 ㉡(L) |
| 7 | `REPORT_RATE_SLOW` | 격자 위 정수배 k ≥ 2 비율 ≥ 0.5 인 창 → ENV_LOSS(M < 10 dB 이고 같은 칸·시간 다른 배도 < 10) / TX_WEAK(칸·시간 다른 배 대비 2.5 SE 낮음, 칸 2곳 이상) / CONFIRMED(M ≥ 10, p10 ≥ 1.5) / UNKNOWN. 플래그는 CONFIRMED·TX_WEAK 만 | `slow_kind` | 5 ㉡/㉠(L) |
| 8 | `NAV_INPUT_INVALID` | POS_DEFAULT(181/91) / SOG_NA(102.3) / STATUS_UNDEFINED(15) / STATUS_STUCK(0 인데 SOG < 0.5) 가 연속 ≥ 10 분·≥ 10 건 | `nav_input_kind` | 5 ㉡(L) |
| 9 | `SPOOF_POSITION_RSSI` | 모든 메시지 (보간) 위치 잔차 — (A) 24 h 절대 \|m\| ≥ 4 dB·2.5 SE·n ≥ 25 ∪ (B) 자기 중앙값 뺀 1 h 국소. ABSENT(⑦) 확정. 송신기 약함 후보 제외 | `pos_kind`{REPORT, INTERP, ABSENT} · `group_kind`(feature 만) | 3 스푸핑(M) |
| 10 | `SPOOF_POSITION_JUMP` | 앵커(원래 궤적)에서 실제 거리 > v_max × Δt × 1.2 + ε(20/100 m, 정지 신고 300 m) 인 행. CLONE(먼·가까운 행이 한 프레임에 함께 ≥ 3 연속) / TELEPORT(그 밖, 복귀 없이 30 분 넘으면 항적 불연속 — 라벨 없음) / FROZEN(SOG ≥ 2 kn 인데 이동 < SOG×Δt×0.3 − ε, 10건 연속) | `jump_kind` | 3 스푸핑(M) |
| 11 | `SPOOF_STATIC_DATA` | (i) 한국 MID + 외국 ITU 접두 호출부호 (ii) 선명·치수 24 h 가짓수 ≥ 3 (목적지 제외) | — | 3 스푸핑(M) |
| 12 | `ON_LAND` | 격자 밖 좌표가 그 배 좌표의 60% 넘게 (스푸핑 판정 배 제외) | — | 3 잠정 |
| 13 | `CH_ALTERNATION_FAIL` | 유실 없는 쌍(간격 = 공칭 ±20%)이 같은 채널 — 배 단위 쌍 ≥ 20·비율 ≥ 0.3 이면 그 쌍의 두 행. Msg 22 단일 채널 지정 면제 | — | 3 잠정 |
| 14 | `SLOT_MAP_VIOLATION` | UTC_SYNC_OFFSET(배 단위: 2·4·6 슬롯 번호 불일치가 37.5 배수인 비율 ≥ 0.3, n ≥ 20 → 위치 보고 전부) > NUM_MISMATCH(행) > OFFSET_NOT_KEPT(예고 자리 NS+k·NI 에 안 옴, 예고 10건 창 미이행 ≥ 0.5, 다음 프레임에 배는 들림) > RESELECT_OUT_OF_SI(\|offset − 2250\| > 0.2·NI 비율 ≥ 0.25, t0 16건 창의 t0 행) > INTRUSION_VESSEL(남이 time-out T 로 선언한 자리) > INTRUSION_FATDMA(정식 국 Msg 20 예약, 상대 offset·timeout 분) | `slot_map_kind` | 5 ㉠(L) |
| 15 | `SLOT_TIMEOUT_BAD` | NOT_DECREMENTED(같은 슬롯 다음 프레임 time-out ≠ −1, 틀린 값 행만) · REINIT_OUT_OF_RANGE(direct: 예고 슬롯 행 time-out ∉ 3~7 / window: 40건 창 ≥3 비율 < 1/4 의 ≤2 행) | `slot_timeout_kind` · `slot_timeout_basis` | 5 ㉠(L) |

- **우선순위(배타)**: 가족 안에서만 — 보고주기 SLOT_FLOOD > INTERROGATION_FLOOD > FAST > OFFGRID > SLOW · 기지국 메시지 UNAUTH_CONTROL_MSG > SPOOF_BASE_STATION ·
  스푸핑: 점프 행은 세기 판정에서 뺌, 스푸핑 판정 배는 ON_LAND 에서 뺌, 홍수 배는 이력 규칙 전부에서 뺌 · kind 는 코드 안에서 배타(표의 순서).
  가족이 다른 코드는 한 행에 공존하고 **`code_primary`**(영향 H → M → L, 같은 등급 안 §7 순서: UNAUTH_CONTROL_MSG, SLOT_FLOOD, INTERROGATION_FLOOD,
  SPOOF_BASE_STATION, SPOOF_POSITION_JUMP, SPOOF_POSITION_RSSI, SPOOF_STATIC_DATA, ON_LAND, CH_ALTERNATION_FAIL, SLOT_MAP_VIOLATION, SLOT_TIMEOUT_BAD,
  REPORT_RATE_FAST, REPORT_INTERVAL_OFFGRID, REPORT_RATE_SLOW, NAV_INPUT_INVALID)가 한 행의 대표 코드다(코디네이터 ③).
- `detect_all` 순서(오염 제거): 홍수 → 기지국 메시지(주체 → 사칭) → 점프 → 세기(점프 행·홍수 배 제외) → 정적 정보 → 육지 → 보고주기 가족(Msg 2 할당 구간·그 다음 행·30 분 넘는 공백은 증거에서 뺌) → 항해 입력 → 채널 교대 → 슬롯 점유표 → time-out.
- 반환 표 = 15 bool 열 + 속성 12열(`ATTR_COLS`) + `code_primary`. `adapter.py`(판정 계약)는 그대로 — 15코드 bool 만 읽는다.
- `SPOOF_ASM_RSSI` 는 코드 목록에서 빠졌다(SPOOF_POSITION_RSSI 에 흡수). asm 엔진 본체는 그대로이고 `rules.spoof_asm_rssi` 함수도 남겨 asm 엔진이 부른다(새 홍수·점프 함수로 오염 제거). ASM 행은 위협 표에 없어 흡수는 별칭(`SPOOF_ASM_RSSI → SPOOF_POSITION_RSSI(pos_kind=INTERP)`)과 코드 목록에서만 — asm 엔진 표에서의 채점은 다음 과제.
- `GHOST_FLEET` 제거 — 옛 벌에서는 제외 집합(그 배의 행을 학습표·채점에서 뺀다): ds_008 644행·60척, ds_011 1,184행·109척.

## 2. 별칭 · 위협 배정 · 학습 목표

- `scripts/datagen/label_alias.py` `LABEL_TO_CODE`: 결정 문서 §7 "옛 코드" 열 그대로 + B 신설 라벨 선반영(TX_WEAK · NAV_INPUT_INVALID:* · POSITION_ABSENT · POSITION_FROZEN · SLOT_OFFSET_NOT_KEPT).
  한 행에 같은 코드 kind 둘이면 `KIND_PRIORITY`. `SPOOF_BASE_STATION|…:FOREIGN` 은 FOREIGN → UNAUTH_CONTROL_MSG(UNLISTED_STATION) 만.
- 옛 벌 정답지 보정 2건(`build_ml_table.truth_labels`, 코디네이터 ⑨·결정 §2): TIMEOUT_NOT_DECREMENTED 쌍 앞 행(참값) 라벨 떼기(ds_008 5,620/11,092 · ds_011 3,909/7,262) ·
  INTERROGATION_FLOOD 응답 행 라벨 떼기(ds_008 1,165 · ds_011 2,245).
- **ENV_LOSS 정답 창**(지시서 (a)-2): manifest `received=false & lost_reason=WEAK` 인 위치 보고(같은 배·같은 수신소)가 **직전 수신 위치 보고와 이 행 사이에 1건 이상** 있으면
  이 행의 간격은 유실로 늘어난 것 → `truth_env_loss_n`(그 수) > 0 이고 다른 slow_kind 라벨이 없으면 `truth_slow_kind = ENV_LOSS`(플래그 0, 위반 아님).
  ds_008 B+F 표에서 86,089행(위치 보고의 35%) — 생성 벌의 유실이 그만큼 흔하다. 룰의 ENV_LOSS 는 "k ≥ 2 창" 안에서만 나오므로 둘의 입도가 다르다(§4-3).
- `risk/threats.py`: 위협 1 UNAUTH_CONTROL_MSG · 2 SLOT_FLOOD·INTERROGATION_FLOOD · 3 SPOOF_BASE_STATION·SPOOF_POSITION_RSSI·SPOOF_POSITION_JUMP·SPOOF_STATIC_DATA·ON_LAND(잠정)·CH_ALTERNATION_FAIL(잠정) ·
  5 REPORT_RATE_FAST·REPORT_INTERVAL_OFFGRID·REPORT_RATE_SLOW·NAV_INPUT_INVALID(㉡)·SLOT_MAP_VIOLATION·SLOT_TIMEOUT_BAD(㉠). `subthreat_of(code, kind)` — REPORT_RATE_SLOW 는 kind 로 ㉠/㉡.
  `ml_codes()` = 15코드. `RULE_ML_CODES = ()`, `REFERENCE_RULE_CODES = EVENT9`(참고 열). `PROVISIONAL_CODES` = {ON_LAND, CH_ALTERNATION_FAIL}.
- 옛 29코드 이름이 남은 곳: 별칭 표(허용) · rules_view 두 페이지의 한글 이름 사전(옛 산출물 표시용 블록, 15코드 블록을 위에 추가) · 계획표 스크립트 `export_ml_inputs_*.py`(사용자 검토용 기록, 29코드 표 전제라 지금 코드로는 안 돈다 — 기록으로만 둠) · `check_assign_windows.py`·`scripts/presentation/*`(옛 진단·발표 자료).

## 3. feature (`scripts/datagen/ml_features.py`) — 사전 148 · 코드별 손 목록 15 · kNN 67

- 신설 52 = 계획표 NEW 47 − `resid_diff_asm_ais`(ASM 행이 표에 없음) − `msg4_fields` + 네 열(`msg4_sync_state`·`msg4_epfd`·`msg4_raim`·`msg4_accuracy`) + 코디네이터 추가 3(`resid_dist_slope`·`resid_std_24h`·`anchor_drift_m`).
  계산은 룰과 **같은 함수**(`rate_inputs`·`jump_metrics`·`interp_positions`·`_noise_floor`·`_vdo_match`·`txweak_profile`·`promised_slots`)로 해 학습 축과 판정 축이 같다.
- 전역 제거 9: `residency_min`·`birth_crowd`·`new_mmsi_in_frame`(GHOST 제거·배 상수) · `station_has_vdo`·`vdo_gap_ms`(→ `vdo_match` 3값) · `single_ch_run`·`single_ch_run_share`(6 프레임 방식 폐기 → `pair_*`) · `mt_response`(응답 행 라벨 제거) · `timeout_hi_all`(배 상수).
- `XGB_PER_CODE` = 계획표 PLAN 그대로(위 차이만). `KNN_COMMON` = 계획표 KNN_PLAN(옛 60 − 6 + 13 = 67). `SHIP_LEVEL` 에 신설 중 배 상수 6개 추가.
- 금지 목록에 속성 열 12개·`code_primary`·`truth_exclude`·`rule_seen` 과 접두 `rule_`·`truth_` 추가 — 정답 유도 열은 feature 가 될 수 없다(`check_features` 가 멈춘다).
- 부가 조회(엔진 `data.py` 무변경, `build_ml_table.load_window`): 위치 보고 `accuracy`(ε_pos) · Msg 4 내용(VDM·VDO) · Msg 16 대상 · Msg 22 채널. 실해역 DB 엔 16·22 가 없어 그 feature 는 결측.
- `vdo_payload_same` 은 Msg 4(좌표·UTC)만 — Msg 20 블록·Msg 16·22 내용의 VDO 쪽 조회는 아직 없다(다음 과제, 결측으로 둠).
- 학습표(`build_ml_table --name`): 정답 `y_truth__<15코드>` + `truth_<속성>` + `truth_exclude` + `truth_env_loss_n` · 룰 `y_rule__<15코드>` + `rule_<속성>` + `code_primary` ·
  동결 룰베이스 참고 `y_rule__<EVENT9>`·`hold_*`(빼지 않는다) · feature 148. GHOST 배 행은 표에서 뺀다.

## 4. ds_008 · ds_011 룰 F1 (옛 벌, 별칭 적용, 평가 무리 B+F, 수신소 1 VDM 행)

### 4-1. 코드·kind 별

(표는 §4-1-표 — `score_threat.py --table` 출력 그대로. 아래 "§4-2" 가 낮은 코드의 이유.)

| 코드 | kind | ds_008 정답 | ds_008 룰 F1 (P/R) | ds_011 정답 | ds_011 룰 F1 (P/R) | 어젯밤 ds_011 29코드 룰 F1 |
|---|---|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` |  | 273 | **100.0** (100.0/100.0) | 11,912 | **100.0** (100.0/100.0) | UNAUTH_* 100 · FOREIGN 100 |
|  | sender_kind=SHIP_MMSI | — | — | 10,904 | **100.0** (100.0/100.0) |  |
|  | sender_kind=UNLISTED_STATION | 273 | **100.0** (100.0/100.0) | 1,008 | **100.0** (100.0/100.0) |  |
|  | ctrl_pattern=RESERVATION_SQUAT | — | — | 4,677 | **100.0** (100.0/100.0) |  |
| `SPOOF_BASE_STATION` |  | 520 | **100.0** (100.0/100.0) | 274 | **100.0** (100.0/100.0) | 100.0 |
| `SLOT_FLOOD` |  | 6,579 | **98.1** (96.2/100.0) | 40,005 | **99.4** (98.9/100.0) | 90.9 |
| `INTERROGATION_FLOOD` |  | 3,406 | **90.3** (100.0/82.3) | 7,919 | **92.7** (99.9/86.4) | 91.5 |
| `REPORT_RATE_FAST` |  | 38,925 | **43.0** (97.7/27.6) | 22,756 | **63.3** (92.6/48.0) | RI_DIST_BAD 93.5 · RI_TOO_FAST 3.7 |
| `REPORT_INTERVAL_OFFGRID` |  | 2,614 | **34.4** (24.0/60.5) | 2,205 | **21.9** (15.5/37.5) | RI_INTERVAL_BAD 0.0 |
| `REPORT_RATE_SLOW` |  | 546 | **17.6** (10.4/57.3) | 2,130 | **56.1** (51.4/61.8) | RI_DIST_SLOW 35.7 · RI_UNDER_REPORT 0.0 |
|  | slow_kind=CONFIRMED | 546 | **17.6** (10.4/57.3) | 2,130 | **56.1** (51.4/61.8) |  |
|  | slow_kind=ENV_LOSS | 86,089 | **0.0** (—/0.0) | 87,350 | **0.0** (70.0/0.0) |  |
|  | slow_kind=UNKNOWN | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
| `NAV_INPUT_INVALID` |  | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) | (신설) |
|  | nav_input_kind=STATUS_STUCK | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
|  | nav_input_kind=STATUS_UNDEFINED | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
| `SPOOF_POSITION_RSSI` |  | 0 | **0.0** (0.0/—) | 2,345 | **53.5** (61.3/47.5) | 76.9 |
|  | pos_kind=ABSENT | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
|  | pos_kind=INTERP | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
|  | pos_kind=REPORT | 0 | **0.0** (0.0/—) | 2,345 | **64.0** (98.1/47.5) |  |
| `SPOOF_POSITION_JUMP` |  | 1,851 | **42.7** (55.6/34.7) | 5,790 | **64.7** (51.7/86.5) | CLONE 84.6 · TELEPORT 84.2 |
|  | jump_kind=CLONE | 719 | **0.0** (—/0.0) | 4,278 | **53.4** (43.7/68.5) |  |
|  | jump_kind=FROZEN | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
|  | jump_kind=TELEPORT | 1,132 | **22.2** (22.9/21.6) | 1,512 | **62.0** (47.7/88.5) |  |
| `SPOOF_STATIC_DATA` |  | 0 | — (—/—) | 9,168 | **100.0** (100.0/100.0) | 98.6 |
| `ON_LAND` |  | 4,848 | **93.8** (99.8/88.4) | 6,402 | **94.2** (99.7/89.2) | 91.4 |
| `CH_ALTERNATION_FAIL` |  | 14,503 | **36.6** (70.2/24.7) | 5,414 | **46.8** (35.6/68.4) | 95.2 |
| `SLOT_MAP_VIOLATION` |  | 17,766 | **88.4** (83.3/94.2) | 7,991 | **66.7** (58.7/77.2) | SYNC_DIST 85.3 · NUM_MISMATCH 18.5 · RESELECT 98.5 · INTRUSION 0.0 · FATDMA 0.1 |
|  | slot_map_kind=INTRUSION_FATDMA | 415 | **47.3** (61.9/38.3) | 607 | **11.9** (17.9/8.9) |  |
|  | slot_map_kind=INTRUSION_VESSEL | 378 | **2.7** (3.0/2.4) | 705 | **2.7** (3.1/2.4) |  |
|  | slot_map_kind=NUM_MISMATCH | 1,086 | **99.3** (98.6/100.0) | 1,058 | **82.9** (84.5/81.3) |  |
|  | slot_map_kind=OFFSET_NOT_KEPT | 0 | **0.0** (0.0/—) | 0 | **0.0** (0.0/—) |  |
|  | slot_map_kind=RESELECT_OUT_OF_SI | 985 | **61.6** (100.0/44.5) | 1,352 | **81.4** (99.9/68.6) |  |
|  | slot_map_kind=UTC_SYNC_OFFSET | 14,902 | **98.8** (97.9/99.8) | 4,269 | **85.3** (86.0/84.6) |  |
| `SLOT_TIMEOUT_BAD` |  | 5,757 | **90.1** (82.6/99.2) | 4,275 | **58.4** (43.6/88.2) | TIMEOUT_DIST 51.2 · NOT_DEC — · REINIT 0.0 |
|  | slot_timeout_kind=NOT_DECREMENTED | 5,202 | **97.7** (95.5/100.0) | 2,173 | **62.7** (49.9/84.4) |  |
|  | slot_timeout_kind=REINIT_OUT_OF_RANGE | 555 | **50.2** (34.6/91.4) | 2,102 | **54.8** (39.0/92.2) |  |

굵은 글씨 = F1. 정답 0 인 kind(옛 벌에 라벨 없음: NAV_INPUT_INVALID·ABSENT·FROZEN·OFFSET_NOT_KEPT·ENV_LOSS 룰 쪽)는 판정 수만 뜻이 있다. ds_008 표 = 평가 무리 B+F 242척 245,308행 · ds_011 = 911척 289,824행(GHOST 배 제외 뒤).
코드·kind 전체 표는 `output/datagen/score_threat_ds008|ds011.json`.

### 4-2. 낮은 코드의 이유 (옛 벌 라벨과 새 정의의 차이가 대부분)

| 코드 | 이유 | 누가 푸나 |
|---|---|---|
| REPORT_RATE_FAST / OFFGRID | 옛 벌 RI_TOO_FAST 는 공칭의 0.2~0.4배(2~4 s) 주입 — 절반만 표 주기(2·3⅓ s)에 맞고 나머지는 표 밖이라 새 정의로는 OFFGRID. 가족 합집합(FAST ∪ OFFGRID vs RI_TOO_FAST ∪ RI_INTERVAL_BAD)은 §4-3 | B(ds_012~ '한 단계 빠름' 절반), 코디네이터 ⑧ |
| REPORT_RATE_SLOW | 정상 배(실해역 항적 재생, status 0·15) 가 10·20·30·60 s 간격으로 들리는 창에서 M ≥ 10 dB 인데 p10 ≥ 1.5 → CONFIRMED 오탐. 단일 수신소에선 "좋은 신호인데 빠진 것"(슬롯 충돌·CAPTURED/DESTROYED)을 설정 과소와 못 가른다. 옛 RI_DIST_SLOW 도 같은 자리(ds_011 35.7) | 수신소 2곳 / 생성기 유실 모델 |
| NAV_INPUT_INVALID | 옛 벌엔 라벨 없음. 생성 벌 정상 배의 status 0 & SOG < 0.5 지속(STATUS_STUCK)·status 15(UNDEFINED)가 흔하다(ds_011 1,154척 중 417척·146척) — 정의상 맞는 판정이고 실해역에서 가장 흔할 것(결정 §3) | B 라벨(ds_012~), 사용자 확인 |
| SPOOF_POSITION_RSSI | REPORT 60 대(ds_011 옛 76.9 → 송신기 약함 후보 분리·점프 행 제외로 재현율 ↓). ABSENT 1,220행(ds_011)은 옛 벌에 라벨 없음(Msg 5 만 1 시간 들린 배·질의 전용 가짜 배) | B(POSITION_ABSENT 라벨) |
| SPOOF_POSITION_JUMP | CLONE: 원래 송신기가 이 수신소에 안 들리고 복제만 들린 배(ds_008 636023083 283행)는 앵커 대조가 불가 → 미검출. TELEPORT: 옛 벌은 복귀 행도 라벨(새 정의는 벗어난 행만) · 실해역 항적 재생의 GPS 끊김(10 kn 배가 2분에 4 km)이 튀고 복귀 모양이라 오탐(ds_008 정상 배 48척 358행) · 과속 배(2 s 경계 걸침) 1척이 홍수 배로 제외돼 853행 미검출 | B(항적 결함), 수신소 2곳 |
| CH_ALTERNATION_FAIL | 옛 벌은 구간 전체 라벨, 새 정의는 **유실 없는 쌍**만(ds_008 정답 15,040행 중 쌍 3,060행) → 재현율 상한 ≈ 20%. 오탐은 주입 배(RI_TOO_FAST·SPOOF_STATIC_DATA·SLOT_SYNC) 가 채널 교대를 안 하는 생성기 부수 효과 | B(주입 배 채널 교대), 정의상 수용 |
| SLOT_MAP INTRUSION_* | 단일 수신소 — 피해자의 앞 프레임 선언을 못 들음(VESSEL 2~3), FATDMA 는 예약 창의 절반만 | 수신소 2곳 / 예약 원장 |
| SLOT_MAP OFFSET_NOT_KEPT | 옛 벌 라벨 없음. 생성기 정상 배의 예고 이행이 65% 뿐(예고 슬롯 ± NI 배수 허용 뒤) — 생성기 offset 의미 확인 필요 | B |
| SLOT_TIMEOUT REINIT | 창 방식(window) 정밀도 낮음 — 옛 벌 라벨이 체인 2→1→0 행 전부(1,585행 중 time-out 0·1 이 1,245) | B(ds_012~ 라벨 정의), kind 는 유지 |

### 4-3. 보조 수치

- **FAST ∪ OFFGRID 가족 합집합**(정답 RI_TOO_FAST ∪ RI_INTERVAL_BAD): ds_008 F1 58.8 (P 98.9 / R 41.8) — 과속 주입 중 2 s 미만(홍수 영역)과 공칭 180 s 배의 36~72 s 주입이 합집합에서도 빠진다.
- **룰 slow_kind ↔ manifest 유실(ds_008 위치 보고 행)**: 룰 CONFIRMED 행의 **87.6%** 가 "직전 보고와 사이에 WEAK 유실이 낀 간격"(2,641/3,015), UNKNOWN 68.3%, 판정 없음 32.0%.
  즉 생성 벌의 WEAK 유실은 신호 여유 M ≥ 10 dB 인 행에서도 흔히 일어나 M 으로는 못 가른다 — 룰의 ENV_LOSS 가 10행뿐인 이유. 정답 CONFIRMED(RI_UNDER_REPORT) 546행 중 룰 CONFIRMED 313 · UNKNOWN 8 · 없음 225.
- NAV_INPUT_INVALID: ds_008 B+F 242척 중 112척 129,516행(STATUS_STUCK 79,713 · STATUS_UNDEFINED 49,803) — 옛 벌 정답 없음.
- 동결 룰베이스 hold 참고 열(빼지 않음): ds_008 `hold_R1-1` 134 · `hold_R1-2` 197,274 · `hold_R1-3` 287행.

## 5. 실해역 (부산 site 1, DB 전 기간 2026-06-09 ~ 07-31) — 15코드 룰, 코드별 배·행

`build_ml_table.py --real --name real --rules-dir output/datagen/rules_real` — 조회 1,036,455행(site 1 VDM 808,487행 · 650척), 316초. VDO 없음(`sentence_type` 전부 VDM), ais_msg_16·22 없음.

| 코드 | 행 | 배 | kind(행) | 읽는 법 |
|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 0 | 0 | — | 실측 국 9곳이 전부 목록(adjacent=1)에 있고 선박 형식 MMSI 의 기지국 메시지 없음 |
| `SPOOF_BASE_STATION` | 0 | 0 | **대조 불가(VDO_NA) 7,045행 · 정식 국 6** | VDO 가 없어 ①은 불가, ②좌표·③배치 불일치 0. 실해역 사칭 판정엔 운영국 송신 로그 적재 필요(결정 §1) |
| `SLOT_FLOOD` | 31,231 | 12 | — | 옛 50 → 규격 30 으로 되돌려 12척(옛 11척·36,255행과 비슷) |
| `INTERROGATION_FLOOD` | 297 | 3 | — | 질의 행만 |
| `REPORT_RATE_FAST` | 12,103 | 87 | — | 옛 RI_DIST_BAD 129,756행·52척 → 표를 안 지키는 창 안에서 '다른 표 주기' 행만 |
| `REPORT_INTERVAL_OFFGRID` | 8,002 | 104 | — | 옛 동결 RI_INTERVAL_BAD 19,322행·399척 |
| `REPORT_RATE_SLOW` | 10,164 | 79 | CONFIRMED 9,565 · TX_WEAK 599 | 옛 RI_DIST_SLOW 4,278행·14척. ENV_LOSS 0·UNKNOWN 은 플래그 밖 |
| `NAV_INPUT_INVALID` | **466,937** | **256** | STATUS_STUCK 301,140 · STATUS_UNDEFINED 136,777 · POS_DEFAULT 28,989 · SOG_NA 31 | 결정 §3 예상대로 가장 흔하다(행의 58%, 배의 39%) |
| `SPOOF_POSITION_RSSI` | **487,756** | **418** | REPORT 439,548 · ABSENT 30,483 · INTERP 17,725 | ⚠ 옛 룰의 "정상 선박 396척" 문제 그대로 — 배별 세기 편차(배별 24 h 잔차 중앙값 p5 −13.5 / p95 +11.9 dB, 61% 의 배가 \|m\| ≥ 4) 를 절대 잔차(A 경로, 걸린 행의 72%)가 집는다. 생성 벌 가짜 배는 잔차가 거리에 강하게 따라가고(\|기울기\| 중앙 34 dB/decade) 실해역 배는 상수 편차가 아니라(상수 프로필 7%) 기울기·표준편차로도 못 가른다 → 실해역은 **B 경로(자기 중앙값 뺀 국소)만** 쓰거나 배별 기준선 보정이 필요(열린 결정, A2·사용자) |
| `SPOOF_POSITION_JUMP` | 275 | 19 | CLONE 180 · TELEPORT 95 | 옛 CLONE 0·TELEPORT 0(룰) |
| `SPOOF_STATIC_DATA` | 5,048 | 1 | — | 옛 2,052행·1척 → 가짓수 3·목적지 제외 뒤 같은 1척 |
| `ON_LAND` | 0 | 0 | — | 스푸핑 판정 배 제외(418척) 뒤 0 — 옛 0 |
| `CH_ALTERNATION_FAIL` | 0 | 0 | — | 유실 없는 쌍 ≥ 20 중 같은 채널 ≥ 0.3 인 배 없음 (옛 6 프레임 방식 9,492행·46척은 실해역 유실이 만든 것) |
| `SLOT_MAP_VIOLATION` | 213,446 | 453 | UTC_SYNC_OFFSET 184,576(110척) · NUM_MISMATCH 21,515(85척) · INTRUSION_VESSEL 3,087 · OFFSET_NOT_KEPT 2,005 · RESELECT 1,855 · INTRUSION_FATDMA 408 | UTC 110척 ≈ 옛 SLOT_SYNC_OFFSET_DIST 114척(배 단위). 실해역 2·4·6 행의 34% 가 37.5 배수 어긋남(k −2·−1 이 많음) — 수신기 시각축 문제 가능성, 기록 |
| `SLOT_TIMEOUT_BAD` | 1,013 | 159 | NOT_DECREMENTED 651 · REINIT 362 (direct 853 · window 160) | 옛 TIMEOUT_DIST_BAD 557행·3척 |

`code_primary` 분포: SPOOF_POSITION_RSSI 487,756 · NAV_INPUT_INVALID 78,478 · SLOT_MAP_VIOLATION 51,999 · SLOT_FLOOD 31,231 · SPOOF_STATIC_DATA 3,340 · OFFGRID 2,156 · SLOW 988 · FAST 761 · INTERROGATION 297 · JUMP 275 · TIMEOUT 63.
동결 룰베이스 참고: 이벤트 619,557 · hold R1-1 103,552 · R1-2 94,703 · R1-3 6,787행(빼지 않음). 표 `output/datagen/ml_table_real.parquet`(808,487 × 204), meta `ml_table_real.meta.json`.

(옛 29코드 결과는 어젯밤 CHANGES §7 표 — `RI_TOO_FAST`/`RI_DIST_BAD` 237·52척 → REPORT_RATE_FAST/OFFGRID, `RI_DIST_SLOW` 14척 → REPORT_RATE_SLOW 등으로 읽는다.)

## 6. 문턱 — 값 · 출처 종류 · 근거 (`audit_thresholds.py` 출력)

실해역 분포로 정한 값 **0** (출처 종류 집계는 표 아래). 옛 값 중 실해역에서 온 둘: `m20_rare_share`(실해역 4310704 배치 분포) → `m20_rare_max_count` 2 (설계값, ④) ·
`static_distinct_min` 4(실해역 최대 3) → 3 (논리, ⑤) · `slot_flood_per_frame` 50(실측 오탐 완화) → 30(규격 Rr) · `ch_fail_frames` 6(실해역 240척) → 삭제(쌍 방식).

| 문턱 | 값 | 출처 종류 | 근거 | feature(배 통계) | ds 정상 배 p50/p99 | ds 주입 배 p1/p50 | 실해역 p50/p99(참고) | 갈림 구간 | 판단 |
| `sync_unit` | 37.5 | 규격 | ITU-R M.1371-6 §3.3.7.2.2 — 1 프레임 60 s = 2250 슬롯 → 1 s = 37.5 슬롯 | – | – | – | – | – | – |
| `sync_unit_tol` | 4.0 | 설계값 | 배수 허용 4 슬롯 ≈ 0.107 s (규격에 허용오차 없음) | `sync_mult_dev` row | 0 / 0 | 0 / 0 | 0 / 17.5 | 18 ~ 0 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `slot_flood_per_frame` | 30 | 규격 | Rr = 2250 / Table 1 최단 주기 2 s = 30 (옛 50 은 실측 오탐 완화 — 되돌림) | `slots_in_frame` max | 5 / 15 | 52 / 142 | 7 / 31 | 15 ~ 52 | 유지 — 갈림 구간 안 |
| `flood_dt_s` | 2.0 | 규격 | Table 1 가장 빠른 주기 2 s = 표에 있는 주기 / 없는 보고율의 경계 (결정 문서 §2) | `dt_prev` min | 8.17 / 459 | 0.02 / 0.02 | 8.11 / 1.57e+03 | 0.02 ~ 0.11 | 검토 — 갈림 구간 밖 |
| `table1_periods` | (180.0, 10.0, 6.0, 3.3333333333333335, 2.0) | 규격 | ITU-R M.1371-6 Table 1 Class A 보고주기 180·10·6·3⅓·2 s | – | – | – | – | – | – |
| `timeout_reinit_range` | (3, 7) | 규격 | §3.3.7.3.2 / Table 16 — 새 슬롯 time-out 초기값 3~7 | – | – | – | – | – | – |
| `timeout_window` | 40 | 설계값 | SOTDMA 행 40건 중심창 | – | – | – | – | – | – |
| `timeout_hi_min_share` | 0.25 | 논리 | 건강한 국은 체인마다 3~7 로 시작 → 가장 짧은 체인(3,2,1,0)도 ≥3 이 1/4. 이 미만이면 재초기화 < 3 (코디네이터 ⑨) | `timeout_hi_40` min | 0.36 / 0.565 | 0 / 0.275 | 0.325 / 0.613 | 1 ~ 0.25 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `reselect_dev_rel` | 0.2 | 규격 | 사용자 결정(2026-10-09): 판정 허용 ±0.2·NI (규격 SI ±0.1·NI 의 2배 여유, 절대 하한 30 삭제) | `resel_dev_ni` p90 | 0.0491 / 0.118 | 0.00924 / 0.049 | 0.0923 / 6 | 0.118 ~ 0.00924 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `grid_dev` | 0.2 | 설계값 | 정수배 격자 허용 ±20% — SOTDMA 선택구간 ±0.2·NI 와 같은 비율, 동결 룰베이스 grid_tol 과 같은 값 | `grid_dev_norm` p50 | 0.056 / 0.263 | 0.000656 / 0.101 | 0.0587 / 0.26 | 0.263 ~ 0.000656 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `grid_dev_180_s` | 3.0 | 설계값 | 180 s 주기는 ±3 s 절대 허용 (결정 문서 §2 — 20% 면 36 s 로 너무 느슨) | – | – | – | – | – | – |
| `rssi_resid_se` | 2.5 | 통계 | 표준오차 2.5배 ≈ 양측 1.2% 유의 수준 (행 σ≈10 dB, rssi.NOISE_STD_DB) | – | – | – | – | – | – |
| `ri_slow_p10` | 1.5 | 논리 | 유실은 최소 간격을 안 늘린다 → 창 p10 ≥ 1.5 (격자 1·2배의 중간). 동결 RI_UNDER_REPORT 와 같은 전제 | `ri_p10_ratio_10` p90 | 1.11 / 6.52 | 0.134 / 2.86 | 1 / 15.6 | 6.52 ~ 0.134 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `txweak_se` | 2.5 | 통계 | 같은 칸·시간 다른 배 대비 2.5 SE (사용자 결정 — 절대 dB 문턱·수신소 캘리브레이션 없음) | `ship_resid_z` min | -1.16 / 1.32 | -55.6 / -0.727 | – | 0.359 ~ -6.88 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `flood_window` | 60 | 설계값 | 위치 보고 60건 중심창 (ri_window 와 같은 값 — 공칭 10 s × 60 = 10 분) | – | – | – | – | – | – |
| `flood_rate` | 0.5 | 설계값 | 창 안 비율 0.5 = '절반 넘게' | `dt_lt2_rate_60` max | 0 / 0.0333 | 0.87 / 1 | – | 0.0333 ~ 0.87 | 유지 — 갈림 구간 안 |
| `interrogation_per_frame` | 2 | 설계값 | 정상 망은 프레임당 1회 남짓 — 한 국이 3회 이상이면 홍수 | `query_in_frame` max | 1 / 2 | 2.2 / 40 | 0 / 1 | 2 ~ 2.2 | 검토 — 갈림 구간 밖 |
| `ri_window` | 60 | 설계값 | 60건 = 공칭 10 s × 60 = 10 분 창 | – | – | – | – | – | – |
| `ri_rate` | 0.5 | 설계값 | 창 안 비율 0.5 = '절반 넘게 지속' | – | – | – | – | – | – |
| `segment_gap_s` | 1800.0 | 설계값 | 30 분 넘는 공백은 segment 경계 — 그 간격은 증거에서 뺀다 | – | – | – | – | – | – |
| `sig_margin_db` | 10.0 | 설계값 | 신호 여유 M ≥ 10 dB — 동결 룰 설계값(표준 조항 미확인; 'Table 7 D/U 10 dB' 발언은 철회됨) | `sig_margin_db` p10 | 14 / 30.8 | 2.74 / 13.1 | – | 29.8 ~ 3.86 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `sig_margin_min_n` | 3 | 설계값 | 잡음층 중앙값에 필요한 최소 행 3 | – | – | – | – | – | – |
| `txweak_min_n` | 25 | 설계값 | 칸·시간 안 이 배 행 ≥ 25 (pos_rssi_min_n 과 같은 값) | – | – | – | – | – | – |
| `txweak_min_cells` | 2 | 설계값 | '위치를 바꿔도 지속' = 서로 다른 칸 2곳 이상 | – | – | – | – | – | – |
| `cell_deg` | 0.01 | 설계값 | 칸 0.01° ≈ 1 km (build_risk_map 과 같은 격자) | – | – | – | – | – | – |
| `nav_run_min` | 10.0 | 설계값 | 항해 입력 이상 '지속' = 연속 10 분 이상 | `status_stuck_run` max | 0 / 1.04e+03 | 정답 배 없음 | – | – | 측정 불가 |
| `nav_run_reports` | 10 | 설계값 | …이고 연속 보고 10 건 이상 | – | – | – | – | – | – |
| `pos_absent_factor` | 3.0 | 설계값 | 위치 미확인 = 공칭 3배(정박 9 분) — 결정 문서 §5-2 사용자 결정 | `pos_absent_run` max | 0 / 132 | 0 / 0 | – | 132 ~ 0 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `interp_max_gap_s` | 600.0 | 설계값 | 보간에 쓰는 앞뒤 위치 보고 최대 10 분 | – | – | – | – | – | – |
| `absent_window_s` | 3600.0 | 설계값 | 위치 미확인 ① 창 60 분 — 공칭 3배짜리 짧은 창은 수신 유실과 구분 불가(코디네이터 ⑦) | – | – | – | – | – | – |
| `absent_min_msgs` | 3 | 설계값 | 그 창에 다른 메시지 ≥ 3건 들렸는데 유효 위치 보고 0건 | – | – | – | – | – | – |
| `rssi_resid_db` | 4.0 | 생성측정 | ds_007 위치 사칭 창 비교 F1 (2026-09-30) — 4 dB 유지 | `rssi_resid_mean_24h` absmax | 1.23 / 8.98 | 0.747 / 6.2 | 5.8 / 23.5 | 8.98 ~ 0.747 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `pos_rssi_window` | 24h | 생성측정 | ds_007 F1: 60분 75.9 · 2h 78.2 · 4h 83.0 · 24h 85.7 | – | – | – | – | – | – |
| `pos_rssi_local_window` | 1h | 설계값 | 자기 중앙값을 뺀 국소 창 1 h (진짜 배의 사칭 구간) | – | – | – | – | – | – |
| `pos_rssi_min_n` | 25 | 설계값 | 창 안 최소 25 행 | – | – | – | – | – | – |
| `txweak_slope_db` | 5.0 | 설계값 | 잠정(코디네이터 2026-10-09 ①): 잔차~log10(거리) 기울기 |b| ≤ 5 dB/decade 면 거리와 무관. ds_012 TX_WEAK 주입 배로 확인 | `resid_dist_slope` absmax | 3.91 / 79.4 | 14.3 / 34.4 | – | 79.4 ~ 14.3 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `txweak_resid_std_db` | 12.0 | 설계값 | 잠정: 24 h 창 잔차 표준편차 ≤ 12 dB 면 일정(행 σ≈10) | `resid_std_24h` max | 9.49 / 11.2 | 5.2 / 8.13 | – | 11.2 ~ 5.2 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `jump_speed_margin` | 1.2 | 설계값 | 허용 거리 = v_max × Δt × 1.2 — 속도 변화 여유 (결정 문서 §5-4) | `jump_ratio` max | 0.465 / 8.04 | 0.0797 / 279 | – | 8.04 ~ 0.0797 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `jump_eps_dgnss_m` | 20.0 | 규격 | 정확도 비트 1 = DGNSS <10 m (M.1371) → ε 20 m 설계값 | – | – | – | – | – | – |
| `jump_eps_m` | 100.0 | 설계값 | 그 밖 ε 100 m | – | – | – | – | – | – |
| `jump_sog_cap_kn` | 60.0 | 설계값 | SOG 를 알 수 없을 때 상한 60 kn (오탐 없음·작은 점프는 놓침) | – | – | – | – | – | – |
| `jump_sog_recent_s` | 600.0 | 설계값 | …그 전에 쓰는 최근 10 분 실제 속도 중앙값(앵커 일치 구간만) | – | – | – | – | – | – |
| `jump_stopped_kn` | 0.5 | 설계값 | 두 보고 SOG 모두 0.5 kn 미만 = 정지 신고 → 허용 속도 0.5 kn (코디네이터 ⑥) | – | – | – | – | – | – |
| `jump_anchor_swing_m` | 300.0 | 설계값 | 정지 신고 배 ε 하한 300 m = 묘박 선회 반경(체인 길이 = 수심 5~7배, 수심 20~50 m) — 코디네이터 ⑥ | – | – | – | – | – | – |
| `jump_episode_max_s` | 1800.0 | 설계값 | 복귀 없이 30 분 넘으면 항적 불연속(재앵커) — segment 경계와 같은 값. ds_008 순간이동 구간 최장 27.5 분 | – | – | – | – | – | – |
| `frozen_factor` | 0.3 | 설계값 | 위치 고정 = 이동 < SOG×Δt×0.3 − ε (결정 문서 §5-4) | – | – | – | – | – | – |
| `frozen_min_sog_kn` | 2.0 | 설계값 | SOG ≥ 2 kn 일 때만 | – | – | – | – | – | – |
| `frozen_run` | 10 | 설계값 | 연속 10 건 | – | – | – | – | – | – |
| `clone_min_frames` | 3 | 생성측정 | 순간이동 출발·복귀는 떨어진 프레임 둘뿐 — 3 프레임 연속이면 복제 (ds_007) | `mmsi_split_run` max | 0 / 0 | 0 / 1 | 0 / 0 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `static_callsign_min` | 1 | 논리 | 국적 모순 호출부호 1건이면 모순(정의) | – | – | – | – | – | – |
| `static_change_window` | 24h | 설계값 | 24 시간 칸 | – | – | – | – | – | – |
| `static_distinct_min` | 3 | 논리 | 한 배는 트랜스폰더 2대까지 → 선명·치수 2가지까지 정상, 3 이상 모순. 목적지는 제외(항차마다 바뀜) — 코디네이터 ⑤ (옛 4 는 실해역 최대 3 → 폐기) | `static_name_n` max | 1 / 1 | 1 / 1 | 1 / 1 | 1 ~ 1 | 검토 — 갈림 구간 밖 |
| `ch_pair_min` | 20 | 설계값 | 유실 없는 쌍 ≥ 20 일 때만 배 단위 판정 (동결 R5 설계값) | – | – | – | – | – | – |
| `ch_same_share` | 0.3 | 설계값 | 같은 채널 쌍 비율 ≥ 0.3 (동결 R5 기본값 — 수신 유실과 무관) | `lossless_same_ch_rate` max | 0 / 0.0113 | 0 / 1 | – | 0.0113 ~ 0 | 두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단 |
| `land_ratio` | 0.6 | 생성측정 | fix_v5 진짜 육지 배 최소 52%, 조작 좌표 배는 그보다 낮다 → 0.6 | `on_land_rate` max | 0 / 0 | 0.275 / 1 | 0 / 1 | 0 ~ 0.275 | 검토 — 갈림 구간 밖 |
| `vdo_tol_s` | 0.01 | 생성측정 | ds_006 진짜 송신 VDM↔VDO 최대 4 ms, 사칭 최소 24 ms → 10 ms | – | – | – | – | – | – |
| `station_pos_km` | 2.0 | 설계값 | Msg 4 좌표 ↔ 등록 좌표 2 km | `station_pos_km` row | – | 2.45e-05 / 2.45e-05 | 0.0012 / 0.00618 | – | 측정 불가 |
| `m20_min_n` | 20 | 설계값 | 그 국 Msg 20 ≥ 20건일 때만 배치 대조 (코디네이터 ④) | – | – | – | – | – | – |
| `m20_rare_max_count` | 2 | 설계값 | 그 국에서 ≤ 2건만 나온 배치 = 드문 배치(사칭 행은 한두 건, 창 = 벌 전체) — 코디네이터 ④ (옛 1% 는 실해역 분포 → 폐기) | – | – | – | – | – | – |
| `reservation_min_frames` | 3 | 설계값 | Msg 4 없는 Msg 20 ≥ 3 프레임 반복 = 예약 점거 패턴 | `mmsi_m20_frames` max | 0 / 0 | 0 / 17 | 0 / 0 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `sync_min_msgs` | 20 | 설계값 | 동기 판정 최소 관측 20 | – | – | – | – | – | – |
| `sync_same_ratio` | 0.3 | 생성측정 | RESULTS §13 (정밀 99%) — 37.5 배수 비율 ≥ 0.3 | `sync_mult_rate` max | 0 / 0 | 0 / 0 | 0 / 1 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `reselect_window` | 16 | 설계값 | t0 이동창 16건 | – | – | – | – | – | – |
| `reselect_rate` | 0.25 | 생성측정 | RESULTS §13 (정밀 87%) — 고편차 비율 ≥ 0.25 | `resel_hidev_rate` max | 0 / 0 | 0 / 0 | 0 / 1 | 0 ~ 0 | 검토 — 갈림 구간 밖 |
| `promise_window` | 10 | 설계값 | 예고 10건 창 | – | – | – | – | – | – |
| `promise_fail_rate` | 0.5 | 설계값 | 창 안 미이행 비율 ≥ 0.5 | – | – | – | – | – | – |
| `ri_table1_status` | True | 규격 | M.1371-6 Table 1 정박·계류 ≤3 kn 3 분 | – | – | – | – | – | – |
| `ri_table1_turning` | True | 규격 | M.1371-6 Table 1 변침 3⅓·2 s | – | – | – | – | – | – |
| `asm_rssi_window` | 24h | 생성측정 | asm 엔진용 (코드 목록 밖) — ds_007 F1 1h 55.8 · 24h 73.0 | – | – | – | – | – | – |
| `asm_rssi_db` | 6.0 | 생성측정 | asm 엔진용 — ds_007 F1 4 dB 73.0 · 6 dB 89.0 · 8 dB 85.4 | – | – | – | – | – | – |
| `asm_rssi_se` | 2.5 | 통계 | rssi_resid_se 와 같다 | – | – | – | – | – | – |
| `asm_rssi_min_n` | 25 | 설계값 | 25행 | – | – | – | – | – | – |
| `asm_pos_tol` | 2min | 설계값 | ASM 행에 붙일 AIS 좌표의 최대 시각 차 2 분 | – | – | – | – | – | – |

출처 종류 집계: 규격 9 · 설계값 48 · 논리 4 · 통계 3 · 생성 데이터 측정 9 · 실해역 0. 그림 `output/datagen/threshold_audit/<문턱>.png`(실해역 분포는 참고로만 겹쳐 그림).

## 7. 결정 문서와 다르게 한 것 (전부 코디네이터 확인, §0)

1. SPOOF_POSITION_RSSI 중앙값 제거는 국소 창(B)에만, 절대 잔차(A)와 합집합 — ①.
2. REPORT_RATE_SLOW 플래그는 위반 갈래만 — ②.
3. 행 하나 코드 하나는 가족 안 배타 + `code_primary` — ③.
4. 정식 국 Msg 20 배치·정적 정보 가짓수 문턱 교체 — ④⑤.
5. 점프 허용 거리에 0.05 kn 반올림 반값·정지 신고 300 m — ⑥. 복귀 없이 30 분 넘는 먼 구간은 항적 불연속(라벨 없음) — 순간이동 정의(튀고 복귀)에서 유도한 설계값.
6. ABSENT 는 60 분 창·다른 메시지 ≥ 3건 또는 좌표 기본값 구간 — ⑦.
7. FAST/OFFGRID 창 공유 — ⑧. Msg 16 할당 구간 = Msg 2 행(할당 모드 보고)과 그 다음 행으로 해석.
8. NOT_DECREMENTED 둘째 행부터·REINIT direct/window — ⑨. UTC_SYNC 배 단위·RESELECT 창 안 t0 전부 — ⑩.
9. SPOOF_BASE_STATION 룰에서 세기(RSSI) 근거는 빼고 feature 로만(결정 §1-1 3~6 은 ML 입력) — 옛 `station_rssi_enabled=False` 와 같은 결과.

## 8. 불변 · 못 한 것

- 동결 엔진 `engines/knn·core·rulebase·xgb`, `homes/realsea`, `output/knn/test_eval_log.jsonl` diff 0 (`git diff --stat 34e5993 -- …` 빈 출력). `run_test_eval.py` 안 돌림. 생성기 저장소 수정 0(읽기만: manifest).
- 골든 테스트 본체는 동결본 venv 가 mac 에만 있어 이 PC 에서 못 돌렸다(이전 세션 정례 — mac 에서 1회).
- 못 한 것: ① `vdo_payload_same` 의 Msg 20·16·22 내용 대조(VDO 쪽 내용 조회 없음) ② `resid_diff_asm_ais`(ASM 표) ③ `group_kind` 룰 판정(결정대로 feature 만) ④ 콘솔·지도의 예측 parquet 은 29코드 산출 그대로(A2 재예측 전까지 "없는 코드 0 채움") ⑤ 계획표 스크립트(`export_ml_inputs_*.py`)는 29코드 전제라 지금 코드로는 안 돈다(기록용).
- 백그라운드에 남긴 것 없음. `output/`·`data_cache`·`.claude/` 커밋 안 함.

## 9. 커밋

| 커밋 | 내용 |
|---|---|
| 34325aa | (a)(b) 위협 엔진 15코드 룰·속성·code_primary · 별칭 표 · threats.py |
| fd13f2d | (c)(d) feature 148·손 목록·kNN · 학습표 15코드+속성+ENV_LOSS · 채점기·문턱 감사 · 문서 |
| (이 커밋) | CHANGES §5 실해역 표·§9 · 속성 문자열 통일 |

`output/`·`data_cache`·`.claude/` 는 커밋하지 않았다. 생성 벌 표 `ml_table_ds008|ds011.parquet`(B+F)·실해역 표·채점 json·문턱 감사는 `output/datagen/`.
