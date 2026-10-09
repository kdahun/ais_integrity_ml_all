# 코드 재정의 1 — 29 → 15 코드 룰·라벨·feature (개발자 A1) — 초안

- 날짜: 2026-10-09. 출발점: 34e5993. 담당: 개발자 A1 (ml_all).
- **먼저 읽을 것**: `docs/datagen/2026-10-09-feature-review-decisions.md` §1~§7 (사용자가 29코드를 하나하나 리뷰해 확정한 결정 — 이 지시서는 그 문서의 구현 지시다. 정의가 어긋나면 결정 문서가 우선).
  검토 자료: `output/datagen/ml_inputs_review_20261009.xlsx`(코드별 입력·룰 판정 방식).
- 짝 작업: 개발자 B 가 ds_012~015 를 만든다(`integrity_msg_generator/docs/refactor/2026-10-09-ds012-015-spec-B.md`). A1 은 B 를 기다리지 않고 **ds_007~011 로 연기 검사**하며 진행하고, A2 가 ds_012~015 로 재학습한다.

## 0. 완료 기준

- 위협 엔진(`src/aisint/engines/threat/rules.py`)이 **15코드**(§7 표)를 내고, 옛 29코드 이름은 어디에도 남지 않는다(별칭 표 한 곳 제외).
- 모든 행은 코드 하나만 갖는다(우선순위 §7). 코드별 속성 열(`sender_kind`·`ctrl_msg_type`·`ctrl_pattern`·`slow_kind`·`nav_input_kind`·`pos_kind`·`group_kind`·`jump_kind`·`kind`)이 판정 표에 같이 나온다.
- 문턱 전 항목이 §3 표 형식(값·출처 종류·근거)으로 CHANGES 에 있고, "실해역을 보고 정한 값"은 0 이다(통계 기준·규격·논리·설계값만).
- ds_008·ds_011(옛 벌, 별칭 적용)에서 15코드 룰 F1 표 + 실해역에 돌린 결과(코드별 배·행 수)가 CHANGES 에.

## 1. 할 일 (순서대로, 단계마다 커밋 + status)

### (a) 코드 목록·별칭·위협 배정
1. `src/aisint/risk/threats.py`: `ml_codes()` 가 15코드를 내게. 위협 배정은 §7 표(1·2·3·5; ON_LAND·CH_ALTERNATION_FAIL 은 3 잠정 유지). `PROVISIONAL_CODES` 갱신. `RULE_ML_CODES`(EVENT9)는 **학습 목표에서 뺀다** — 동결 룰 결과는 `y_rule__*` 참고 열로만.
2. `scripts/datagen/label_alias.py`: 생성기 라벨(옛 이름·B 의 새 라벨) → 새 코드 + 속성. 표는 §7 "옛 코드" 열 그대로. 예: `SPOOF_BASE_STATION|SPOOF_BASE_STATION:FOREIGN` → `UNAUTH_CONTROL_MSG(sender_kind=UNLISTED_STATION)`, `UNAUTH_RESERVATION` → `UNAUTH_CONTROL_MSG(ctrl_pattern=RESERVATION_SQUAT)`, `RI_TOO_FAST` → `REPORT_RATE_FAST`, `RI_UNDER_REPORT` → `REPORT_RATE_SLOW(slow_kind=CONFIRMED)`, `TX_WEAK` → `REPORT_RATE_SLOW(slow_kind=TX_WEAK)`, `SPOOF_CLONE`/`SPOOF_TELEPORT`/`POSITION_FROZEN` → `SPOOF_POSITION_JUMP(jump_kind)`, `POSITION_ABSENT` → `SPOOF_POSITION_RSSI(pos_kind=ABSENT)`, `SLOT_OFFSET_MISMATCH`/`SLOT_SYNC_OFFSET`/`SLOT_INTRUSION_*` → `SLOT_MAP_VIOLATION(kind)`, `TIMEOUT_*` → `SLOT_TIMEOUT_BAD(kind)`, `GHOST_FLEET` → (옛 벌에서는) 제외 집합(학습·채점에서 그 배 행을 뺀다), `NAV_INPUT_INVALID:*` → 그대로.
   **환경성 유실 정답**: manifest 의 `received=false & lost_reason=WEAK` 로 "그 배·그 구간에 유실이 있었다"를 만들어 `REPORT_RATE_SLOW(slow_kind=ENV_LOSS)` 의 정답 창으로 쓴다(정확한 정의·창은 CHANGES 에 적고 코디네이터에 status).

### (b) 룰 — `engines/threat/rules.py` 에 15코드 (동결 `engines/rulebase/*` 수정 금지)
3. §1·§4 `UNAUTH_CONTROL_MSG`: 선박 형식 MMSI 또는 미등록·관할 밖 국의 Msg 4/16/20/22/23. 속성 셋. 예약 점거 패턴 판정(Msg 4 없이 Msg 20 반복·예약 폭) 포함. **실해역에서도 판정**.
4. §4 `SPOOF_BASE_STATION`: 등록 국 MMSI 만. 근거는 지금의 ①VDO ②좌표 ③Msg 20 배치 + `vdo_match` 3값. 실해역은 VDO 없음 → "대조 불가" 플래그(세기·내용 근거만 돌리고 결과에 표시).
5. §2 보고주기: `SLOT_FLOOD`(간격 < 2 s 지속 **또는** 프레임당 > Rr 30; SOG·상태 무관) · `INTERROGATION_FLOOD`(응답 행 라벨 없음 — 룰도 질의 행만) · `REPORT_RATE_FAST`(간격이 자기 공칭이 아닌 **다른 Table 1 주기** ±20% 에 맞음, 60건 창 비율) · `REPORT_INTERVAL_OFFGRID`(어느 정수배에도 안 맞음 ±20%, 180 s 는 ±3 s) · `REPORT_RATE_SLOW`(§2-1 4갈래: ENV_LOSS / TX_WEAK / CONFIRMED / UNKNOWN — 신호 여유 M = RSSI − 같은 수신소·채널·프레임 잡음층, p10 ≥ 1.5, TX_WEAK 는 같은 칸·시간 다른 배 대비 2.5 SE·지속, **절대 dB 문턱 없음**; 지배 배수 몫·SNR 15 는 룰 조건에서 뺀다). 우선순위 FLOOD > FAST > OFFGRID > SLOW. 예외: 변침, Msg 16 할당 창, segment 경계.
6. §3 `NAV_INPUT_INVALID`: 4종(status 0 & SOG<0.5 지속 / status 15 지속 / SOG 미상 지속 / 좌표 기본값 지속). "지속" 창·비율은 설계값으로 표기.
7. §5-2 `SPOOF_POSITION_RSSI`: **모든 메시지**에 보간 위치 → 잔차. asm 엔진의 `SPOOF_ASM_RSSI` 를 흡수(asm 엔진 본체는 두되 코드 목록에서 제거). `pos_kind` {REPORT, INTERP, ABSENT}; ABSENT = 선박 형식 MMSI 가 공칭 3배(정박 9분) 동안 위치 보고 0건(좌표 181/91 도 0건으로)인데 다른 메시지 송신 → **확정**. 창 유의성(4 dB·2.5 SE·최소 행 수, 배 평소 잔차 중앙값 제거) 유지. `group_kind`(같은 칸·시간 여러 MMSI 잔차 동일)는 feature 로 두고 룰 판정은 이번엔 안 함(생성 데이터에 지문 없음).
8. §5-4 `SPOOF_POSITION_JUMP`: `허용 거리 = v_max × Δt × 1.2 + ε_pos`(ε 20 m / 100 m, 정확도 플래그), 결측 규칙(좌표 없음 건너뜀·공칭 3배 넘으면 앵커 폐기·재출현; SOG 없음 → 짝 SOG → 최근 10분 실제 속도 중앙값 → 60 kn), `jump_kind` {CLONE, TELEPORT, FROZEN}. 라벨은 앵커에서 벗어난 행만. 홍수 배 프레임당 1점.
9. §5-1 `CH_ALTERNATION_FAIL`: 유실 없는 연속 쌍(간격 = 공칭 ±20%)만 증거, 같은 채널 쌍 = 위반, 배 단위 쌍 ≥ 20·비율 ≥ 0.3. Msg 22 단일 채널 지정 면제. 6 프레임 문턱 삭제.
10. §6 `SLOT_MAP_VIOLATION`(kind 6종: NUM_MISMATCH / UTC_SYNC_OFFSET / OFFSET_NOT_KEPT / RESELECT_OUT_OF_SI(± 0.2·NI, 절대 하한 30 삭제) / INTRUSION_VESSEL / INTRUSION_FATDMA — FATDMA 는 상대 offset·정식 국 Msg 20 만) · `SLOT_TIMEOUT_BAD`(kind 2종, **다음 프레임에 배가 들린 행만**). 다음 프레임에 안 들린 경우는 전부 `REPORT_RATE_SLOW(ENV_LOSS)` 후보로 넘긴다(위반 아님).
11. `SPOOF_STATIC_DATA`·`ON_LAND` 그대로(이름 유지). `detect_all` 실행 순서(오염 제거)를 새 코드에 맞춰 다시 적는다.

### (c) feature — `scripts/datagen/ml_features.py`
12. 사전에 추가: 기본값 플래그 4(`sog_na`·`hdg_na`·`status_undefined`·`pos_default`) · 신호 여유 `sig_margin_db` · `vdo_match`(3값, `station_has_vdo`·`vdo_gap_ms` 대체) · `vdo_payload_same` · `mmsi_sends_pos_reports` · `snr_resid`·`snr_std_f20` · Msg 4 내용(`msg4_utc_diff_s`·`msg4_on_land`·`msg4_interval_s`·`msg4_interval_cv`·`msg4_slot_fixed`·`msg4_timeout`) · `slot_in_own_m20`·`m20_reserved_slots_total`·`m20_overlaps_station_reservation` · `msg16_target_seen`·`msg16_target_dist_km`·`msg22_channel_std` · 보간 잔차(전 메시지) `rssi_resid_interp`·`pos_kind` · `jump_allowed_m`·`jump_actual_m`·`jump_ratio` · `pair_lossless`·`pair_same_ch`·`lossless_same_ch_rate` · `group_resid_spread`(같은 칸·시간 MMSI 간 잔차 표준편차).
13. `XGB_PER_CODE` 를 15코드로 다시 — **출발점은 `scripts/datagen/export_ml_inputs_plan_xlsx.py` 의 `PLAN`·`NEW`·`KNN_PLAN`**(사용자 검토용 표 `output/datagen/ml_inputs_plan_20261009.xlsx` 와 같은 원천: 코드별 손 목록·신설 feature 47개·제거 목록). 각 feature 에 "왜". 계획과 다르게 하면 CHANGES 에 이유. `SHIP_LEVEL`·금지 목록 갱신(속성 열·`y_rule__*`·`slow_kind` 등 정답 유도 열 금지).
14. `build_ml_table.py`: 정답 열이 코드 15 + 속성, hold 는 **빼지 않고** `REPORT_RATE_SLOW` 갈래 라벨로. 룰 판정도 같은 표에.

### (d) 문턱·검증·문서
15. `audit_thresholds.py` 를 새 문턱 목록으로(값·출처 종류·근거). "실해역 측정"으로 정한 값이 있으면 멈추고 코디네이터에 `ask`.
16. ds_008·ds_011(별칭 적용)에서 15코드 룰 F1 표(코드·kind 별). 실해역(부산 site 1, 전 기간) 15코드 룰 결과 — 코드별 배·행 수(SPOOF_BASE_STATION 은 "대조 불가"). 옛 결과(어젯밤 §4)와 나란히.
17. `2026-10-09-code-redesign-CHANGES.md`·`RUN.md`. 골든 테스트(`tests/golden`)·동결 엔진 diff 0 확인.

## 2. 불변·금지

- `engines/knn/*`·`core/*`·`engines/rulebase/*`·`engines/xgb/*` 수정 금지. `homes/realsea`·`output/knn/test_eval_log.jsonl` 불변, `run_test_eval.py` 금지. 생성기 저장소 금지(B 몫). 호스트·절대경로·비밀번호 0. `.claude/`·`data_cache`·`output/` 커밋 금지.
- 문턱을 실해역 분포로 정하지 않는다(통계 기준은 가능).

## 3. 보고

`worker_done` 은 사용자가 읽는다 — 한국어, 쉽게: (1) 15코드 정의·우선순위 표 (2) 문턱 표 (3) ds_008·ds_011 룰 F1(코드·kind) (4) 실해역 코드별 배·행 수 (5) 결정 문서와 다르게 한 것이 있으면 왜 (6) 못 한 것.
