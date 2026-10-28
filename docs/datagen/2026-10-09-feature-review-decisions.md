# 코드별 입력(feature) 리뷰 — 결정 기록 (2026-10-09, 사용자 리뷰 진행 중)

검토 자료: `output/datagen/ml_inputs_review_20261009.xlsx` (`scripts/datagen/export_ml_inputs_xlsx.py` 로 생성).
리뷰가 끝나면 이 문서를 지시서로 묶어 개발자에게 넘긴다. 아직 코드는 바꾸지 않았다.

## 1. UNAUTH_BASE_STATION · UNAUTH_ASSIGNMENT · UNAUTH_CHANNEL_MGMT → `UNAUTH_CONTROL_MSG` 로 합침

- **왜**: 셋의 판정 기준이 같다(선박 형식 MMSI + 기지국 전용 메시지 4/16/20/22/23). 나뉜 이유는 생성기 시나리오·효과 차이(Msg 16 은 배가 반응)였지 탐지 차이가 아니다.
  G1181 위협 1·영향 H 로 셋이 같아 등급도 안 바뀐다.
- 이름: `UNAUTH_CONTROL_MSG`(비인가 제어 메시지, 위협 1 "비인가 시그널링·제어"). 메시지 종류는 속성 열 `ctrl_msg_type`(4/16/20/22/23)으로 보존 —
  Msg 16 은 배를 움직이므로 2단계 승격 규칙에서 가중치 근거.
- ~~`UNAUTH_RESERVATION` 은 따로 둔다~~ → **§4 로 정정**: 패턴 속성으로 흡수.
- **룰 + ML 둘 다 만든다**(사용자 결정). 1순위 입력은 **VDO 대조** — 같은 MMSI·같은 메시지 종류의 VDO 가 ±10 ms 안에 있는가.
  지금의 `station_has_vdo`·`vdo_gap_ms` 를 하나의 3값 feature `vdo_match` 로: 1 짝 있음 / 0 그 국 VDO 는 있는데 짝 없음 / 결측 그 국 VDO 없음.
- ~~실해역은 VDO 가 없어 판정 대상이 아니다~~ → **§4 로 정정**: 선박 형식·목록 밖 판정은 VDO 가 필요 없어 실해역에서도 한다. "대조 불가"는 `SPOOF_BASE_STATION` 에만.
  실해역 사칭 판정에 쓰려면 운영국의 해안국 송신 로그 적재가 필요하다(별도 과제).
- 생성기는 다시 돌리지 않는다 — ml_all 쪽 라벨 별칭(세 라벨 → 한 코드)·`ml_codes()`·콘솔 집계만 고친다.

### 1-1. 후보 입력 목록 (○ 있음 · ＋ 신설) — `UNAUTH_CONTROL_MSG` 는 2·1 로 결정되고, 3~6 은 SPOOF_BASE_STATION 차례에 재사용

1. 송신 기록 대조: ＋`vdo_match`(3값) · ＋`vdo_payload_same`(짝 VDO 의 내용 일치: Msg 4 좌표·UTC, Msg 20 블록, Msg 16 대상, Msg 22 채널) · ○`wl_listed`·`wl_adjacent`
2. 송신 주체: ○`mmsi_ship_fmt`·`mmsi_base_fmt`·`mid_korea` · ＋`mmsi_sends_pos_reports`(같은 MMSI 가 Msg 1/2/3/5 도 내는가 — 진짜 배 오설정 vs 가짜 송신기)
3. 전파 물리: ○`rssi_resid`(등록 위치 기준)·`rssi_std_f20`·`dist_site_km` · ＋`snr_resid`·`snr_std_f20`(고정국은 안정)
4. Msg 4 내용(`ais_msg_4`: year~second·accuracy·epfd·raim·radio·sync_state): ＋`msg4_utc_diff_s`(UTC 필드 − 수신 시각, 진짜 국 ≤1 s) · ＋`msg4_sync_state`·`epfd`·`raim`·`accuracy`
   (생성기 가짜 국은 상수라 지금 벌에선 분별력 0, 실해역용) · ＋`msg4_on_land`(진짜 국은 육지) · ＋`msg4_interval_s`·`msg4_interval_cv`(기지국 보고 10 s) · ＋`msg4_slot_fixed`·`msg4_timeout`(`radio` 통신상태, FATDMA 슬롯 고정·7→0)
5. 슬롯·예약: ＋`slot_in_own_m20`(자기 예약 슬롯 안 송신인가) · ＋`m20_reserved_slots_total`(4블록 합, U4 는 200슬롯급) · ＋`m20_overlaps_station_reservation` · ○`m20_layout_share`·`mmsi_n_msg4`·`mmsi_m20_frames`
6. Msg 16/22/23 내용(`ais_msg_16` mmsi1·mmsi2·offset, `ais_msg_22/23`): ＋`msg16_target_seen`·`msg16_target_dist_km` · ＋`msg16_reacted`(대상 배의 Msg 2·슬롯 변경 반응 — 탐지보다 영향·승격용) · ＋`msg22_channel_std`·`msg22_region_covers_site`

## 2. 보고주기 가족 — SLOT_FLOOD · INTERROGATION_FLOOD · GHOST_FLEET · RI_DIST_BAD · RI_TOO_FAST · RI_INTERVAL_BAD · RI_UNDER_REPORT · RI_DIST_SLOW

사용자 정의(2026-10-09): 이 가족은 슬롯 예약 준수(SLOT_NUM_MISMATCH 계열)보다 느슨한 **"보고주기 표(Table 1)를 지키는가"** 다. 두 층으로 가른다.
경계 = **Table 1 의 가장 빠른 주기 2 s**: 간격 ≥ 2 s 면 표에 있는 주기(설정 오류, 위협 5·L), 2 s 미만이면 표에 없는 보고율(DOS, 위협 2·H).

| 새 코드 | 합치는 것 | 정의 | 우선순위 |
|---|---|---|---|
| `SLOT_FLOOD` | 그대로 | 위치 보고 간격 < 2 s 지속 **또는** 프레임당 점유 > Rr 30. SOG·상태 무관(25 kn 배의 2 s 는 정상, 1 s 는 홍수; 정박 배의 2 s 는 홍수가 아니라 과속) | 1 |
| `INTERROGATION_FLOOD` | 그대로 | 한 국이 프레임당 질의 상한 초과. **응답 행(피해자 국) 라벨은 뺀다** | 1 |
| `REPORT_RATE_FAST` | RI_TOO_FAST + RI_DIST_BAD(같은 라벨) | 간격이 **자기 상태 공칭이 아닌 다른 Table 1 주기(±20%)에 맞음**이 창에서 지속 — 지금 "공칭×0.5 미만"은 두 단계 이상 빠름만 잡고 10→6 s, 6→3⅓ s 를 놓친다 | 2 |
| `REPORT_INTERVAL_OFFGRID` | RI_INTERVAL_BAD | 간격이 어떤 표 주기의 정수배에도 안 맞음(±20%, 180 s 는 ±3 s) | 3 |
| `REPORT_RATE_SLOW` | RI_UNDER_REPORT + RI_DIST_SLOW(같은 라벨) | 격자 위 정수배 k≥2 이고 아래 4갈래 중 "과소 보고 확정" | 4 |
| `GHOST_FLEET` | **제거** | 가짜 배 무더기는 "한 송신기에서 여러 MMSI"라는 스푸핑 증거(SPOOF_POSITION_RSSI 집단판)로 잡는다. 지금 기준(프레임당 새 MMSI>8·재적≤20분)은 출항 무리·어선단·덕팅·수신기 재기동과 구분 불가. 생성기도 유령의 RSSI 를 각 가짜 위치 기준으로 내서 단일 송신기 지문이 없다 | — |

- 룰은 분포 기반(위협 엔진) 쪽을 정식으로, 동결 룰의 행 단위 판정은 참고 열로만(동결은 홍수 제외·창 판정을 못 넣는다).
- 예외(위반 아님): 변침 중 3⅓·2 s, 유실로 늘어난 정수배 간격, Msg 16 할당 구간(`ais_msg_16` 창), segment 경계.
- 공통 입력 축(5코드 공유): `dt_prev`·`dt_next`·`nominal_t1`·`nominal_ratio_t1`·`k_multiple`·`grid_dev_norm`·`ri_fast_rate_60`·`ri_slow_rate_60`·`ri_p10_ratio_10`·`dt_cv_20`·`slots_in_frame`·`frame_load`·`frame_n_reports`·`query_in_frame`·`snr`·`status`·`turning` + 기본값 플래그 4개(§3).

### 2-1. 과소 보고(`REPORT_RATE_SLOW`) 4갈래 — 거리 문턱은 쓰지 않는다

값: 신호 여유 M = 행 RSSI − 같은 수신소·채널·프레임 잡음층(다른 배들 RSSI−SNR 중앙값) · 습성 p10 = 같은 공칭 상태에서 이 배 간격 비율의 p10(표본 ≥10) · 창 = 최근 60건.

| 결과 | 조건 | 처리 |
|---|---|---|
| 환경성 유실 | M < 10 dB 이고 같은 칸·시간의 다른 배도 낮음 | 위반 아님 — 지도 환경 지표 |
| 송신기 약함 | 이 배의 평균 잔차가 같은 칸·시간 다른 배 분포에서 **2.5 SE 이상** 낮고, 위치를 바꿔도 지속 (계류 탱커 1 W 저출력은 예외) | 위협 5 ㉠ 오작동 장비. **통계 기준(사용자 결정) — 절대 dB 문턱·수신소 캘리브레이션 없음**. 최소 표본 수만 설계값 |
| 과소 보고 확정 | M ≥ 10 dB 이고 p10 ≥ 1.5 | 위협 5 ㉡ 설정 |
| 미상 | M ≥ 10 dB 인데 p10 < 1.5, 또는 잡음층·표본 없음 | 보류 → R1-3 침범 대조 |

- **네 갈래는 코드 하나 `REPORT_RATE_SLOW` 의 속성 열 `slow_kind`(환경성 유실 / 송신기 약함 / 과소 보고 확정 / 미상)** 로 둔다(사용자 결정 2026-10-09) — 같은 입력(간격·공칭·신호 여유·잔차)으로 한 모델이 함께 본다.
  "위반"은 과소 보고 확정(㉡)과 송신기 약함(㉠)뿐이고, 환경성 유실·미상은 위반이 아니다(지도 환경 지표·보류). 채점도 갈래별로 낸다.
- 근거 등급: M≥10 dB = 동결 룰 설계값(표준 조항 미확인 — "Table 7 D/U 10 dB" 라던 코디네이터 발언은 검색으로 확인 안 돼 철회) · p10≥1.5 = 논리(유실은 최소 간격을 안 늘림, 격자 1·2배의 중간) ·
  지배 배수 몫 0.4·창 SNR 15 는 **생성 데이터 분포라 룰 조건에서 뺀다**(ML 입력으로만).
- 채점은 "판정 가능한 창"(환경성 유실·미상이 아닌 창)만. 라벨은 그대로 두고 채점 범위만 좁힌다 — 생성기 수정 없음. 생성 데이터 과소 보고 주입 배 36척 중 SNR 낮은 18척은 환경성 유실로 빠진다.
- 기대 세기는 수신소 자체 적합 거리 모델(`rssi.py`)을 쓴다(안테나·케이블·지형이 수신소마다 달라 표준이 값을 줄 수 없음). ITU-R P.1546 곡선은 참조선. 162 MHz 해안국 RSSI-거리 논문은 못 찾음(해상 2.4/2 GHz two-ray·round-earth 연구만).
- 실해역 측정(참고, 문턱 근거 아님): 100행 이상 447척 중 24 h 잔차 중앙값 ≤−6 dB 93척·≤−10 dB 40척·≥+6 dB 93척 — 배 단위 편차가 흔함.

## 3. 항해 입력 이상 `NAV_INPUT_INVALID` 신설 (코드 하나, 종류는 속성 열) — 위협 5 ㉡ 잘못된 설정·설치

- 보고주기는 **장비가 보고한 status·SOG 로 판정**한다(트랜스폰더는 자기 입력값으로 Table 1 을 적용 — 상태 0 정박 배의 10 s 는 장비로서 규정 동작). 대신 입력 자체가 실제와 다른 것을 이 코드로 잡는다.
- 종류(`nav_input_kind`): ① 상태 0(항행 중)인데 SOG<0.5 지속 ② 상태 15(미정의) 지속 ③ SOG 미상(102.3) 지속 ④ 좌표 기본값(181/91) 지속. "지속"의 창·비율은 설계값으로 두고 CHANGES 에 표기.
- 실해역 부산 16 h(위치 보고 772,415행·634척): ① 43.6% 행 · ② 18.9% 행·82척 · ③ 3.9% 행·10척 — 실해역에서 가장 흔한 위반이 될 것.
- 기본값일 때 공칭: SOG 미상 → 10 s(지금 룰 둘 다; 표준 조항 미확인) · 선수 511 → 침로(SOG>2 kn)로 변침 판정 · 상태 15 → 항행 중 · SOG·좌표 둘 다 기본값 → 보고주기 판정 불가.
- ML 입력에 기본값 플래그 `sog_na`·`hdg_na`·`status_undefined`·`pos_default` 추가(전 코드 공통).

## 4. 기지국 메시지 주체 검증 — SPOOF_BASE_STATION · :FOREIGN · UNAUTH_RESERVATION 을 §1 과 함께 **넷 → 둘** (사용자 확정 2026-10-09 ①~④)

넷은 "기지국 전용 메시지(4/16/20/22/23)를 보낸 주체가 정당한가"의 네 답이고, 주체를 아는 방법만 다르다.

| 새 코드 | 뜻 | 들어오는 것 | 성격 | 위협 |
|---|---|---|---|---|
| `UNAUTH_CONTROL_MSG` | 주체가 정당하지 않음을 **MMSI·등록 목록만으로** 아는 경우 | U1·U2·U3(§1) + **UNAUTH_RESERVATION**(패턴) + **SPOOF_BASE_STATION:FOREIGN**(미등록·관할 밖 국) | 결정적 — 룰로 끝남(ML 도 만들되 기대값은 룰과 같음) | 1 제어(H). 예약 점거 패턴은 위배 기준 §4 승격 규칙으로 **위협 2 DOS** 로 올림(승격 규칙은 명세만 있고 구현 전 — 2단계) |
| `SPOOF_BASE_STATION` | **등록된 정식 국 MMSI** 를 쓴 사칭 | 그대로(FOREIGN 분리) | 증거 기반 — ML 중심: 송신기록(VDO 대조·내용 일치)·세기(RSSI·SNR 잔차·안정성)·내용(Msg 4 좌표·UTC 차·예약 배치·슬롯 고정) = §1-1 의 3~6 | 3 스푸핑(M) |

- `UNAUTH_CONTROL_MSG` 속성 열: `sender_kind`{SHIP_MMSI, UNLISTED_STATION} · `ctrl_msg_type`{4,16,20,22,23} · `ctrl_pattern`{RESERVATION_SQUAT(Msg 4 없이 Msg 20 반복·예약 폭), …}.
- **실해역**: `UNAUTH_CONTROL_MSG` 는 VDO 없이 판정 가능 → 실해역에서도 판정·표시. "대조 불가(VDO 없음)"는 `SPOOF_BASE_STATION` 에만 (§1 의 실해역 결정 정정).
- 관할 밖 국 전제("전파가 안 닿는다")는 실해역 덕팅으로 깨질 수 있다 — 코드는 유지하되 세기·SNR 을 보조 근거로 같이 기록.
- ds_011 에서 18.4 였던 것은 `SPOOF_BASE_STATION`(정식 국 일부 행 사칭) — 합치기로 안 풀리고 행 단위 feature(§1-1 3~6)가 배 상수를 이기게 하는 ML 입력 설계로 푼다.
- 생성기 라벨: SPOOF_BASE_STATION|SPOOF_BASE_STATION:FOREIGN 행 → UNAUTH_CONTROL_MSG(UNLISTED_STATION), UNAUTH_RESERVATION → UNAUTH_CONTROL_MSG(RESERVATION_SQUAT). 별칭으로 처리, 재생성 없음.

## 5. 선박 사칭·채널 (사용자 확정 2026-10-09)

### 5-1. `CH_ALTERNATION_FAIL` — "6 프레임 연속" 을 "유실 없는 연속 쌍" 으로
- 지금 6 프레임은 측정값(ds_006 F1 최대·4 는 실해역 240척) — 실해역에 기댄 문턱이라 원칙 위반.
- 새 정의: 연속 두 보고의 간격이 공칭(±20%)과 같으면 사이에 놓친 송신이 없다 → 규격상 채널이 달라야 하므로 **같은 채널이면 그 쌍은 확정 위반**. 간격이 공칭의 2배 이상인 쌍(놓친 보고 있음)은 증거에서 뺀다.
  배 단위: 유실 없는 쌍 ≥ 20 중 같은 채널 비율 ≥ 0.3(동결 R5 기본값 — 설계값이나 수신 유실과 무관). 예외: Msg 22 로 한 채널 지정받은 배(수신된 Msg 22 로 면제).
- 라벨은 같은 채널 쌍의 두 행.

### 5-2. `SPOOF_POSITION_RSSI` — 모든 메시지로 확장(SPOOF_ASM_RSSI 흡수)
- 모든 메시지에 **보간 위치 → 기대 세기 → 잔차** 를 붙인다. 위치 보고(1/2/3)는 자기 좌표, 그 밖(5·6·8·12·ASM…)은 앞뒤 위치 보고의 시간 보간. 속성 `pos_kind`: 위치 보고 / 보간 / 위치 미확인.
- 판정은 메시지 단위로 라벨하되 근거는 **그 메시지 주변 창의 배 단위 평균 잔차 유의성**(행당 σ≈10 dB — 지금 룰의 4 dB·2.5 SE·최소 행 수 유지; 그 배의 평소 잔차 중앙값을 뺀 뒤).
- **위치 미확인 = 선박 형식 MMSI 가 공칭 주기 3배(정박 9분) 동안 위치 보고 0건인데 다른 메시지를 냄 → 스푸핑 확정**(사용자 결정). "3배"는 설계값으로 표기. 기지국(4)·AtoN(21)·Class B(18/19)·항공기(9)는 동적 메시지 종류가 달라 각자 종류로 본다.
- 유령 집단판: 같은 칸·시간에 여러 MMSI 의 잔차가 한 값으로 같음(단일 송신기) → 속성 `group_kind`. 생성기 유령은 세기를 각 가짜 위치 기준으로 내므로 지금 벌에선 학습 불가 — 생성기 과제.

### 5-3. `SPOOF_STATIC_DATA` · `ON_LAND` — 그대로.

### 5-4. `SPOOF_CLONE` + `SPOOF_TELEPORT` → `SPOOF_POSITION_JUMP`
- 정의: 같은 MMSI 의 연속 두 보고(좌표 있는 것끼리) 사이 **실제 이동 거리 > 허용 거리** 면 위반.
  `허용 거리 = v_max × Δt × 1.2 + ε_pos` — v_max = 두 보고 SOG 중 큰 값, 1.2 = 속도 변화·0.1 kn 반올림 여유(설계값), ε_pos = 두 점 모두 정확도 플래그 1(DGNSS <10 m, M.1371 규격 비트)이면 20 m, 아니면 100 m(설계값).
  속도 비(실제/SOG)로 하지 않는 이유: 10 s 간격에서 GNSS 오차 30 m 가 6 kn 으로 환산돼 정박 배까지 걸림(옛 운동학 룰 오탐 72%).
- 속성 `jump_kind`: 복제(두 자리 교대) / 순간이동(튀고 복귀) / 위치 고정(SOG ≥ 2 kn 인데 이동 거리 < SOG×Δt×0.3 − ε_pos 가 연속). 라벨은 원래 궤적(사건 전 이력과 이어지는 쪽, 앵커)에서 벗어난 행에만 — 복제에서 진짜 배 행까지 걸리지 않게.
- 홍수 배는 프레임당 한 점으로 줄여 본다(기존 처방).
- **결측**: 좌표 없음(181/91) → 그 보고는 건너뛰고 다음 좌표 있는 보고와 짝(Δt 가 늘면 허용도 늘어 안전; 전부 없으면 판정 불가). SOG 없음(102.3) → ① 짝의 다른 쪽 SOG ② 그 배 최근 10분 실제 속도 중앙값 ③ 60 kn(상한, 오탐 없음·작은 점프는 놓침). 정확도 플래그 없음 → 100 m.
  결측 보고 자체는 `NAV_INPUT_INVALID` 가 센다. ML 입력은 결측 그대로 + 플래그(`sog_na`·`pos_default`).
- **결측이 이어질 때(사용자 질문 "계속 건너뛰기만?")** — 점프 판정만 멈추고 사실은 두 코드로 올라간다:
  ① 점프: 좌표 없는 상태가 공칭 3배를 넘으면 앵커를 버리고, 좌표가 다시 나오면 "재출현"(점프 아님). 그 구간은 **판정 불가**로 표시, 배 단위 판정 불가 비율을 센다.
  ② `SPOOF_POSITION_RSSI` 위치 미확인: 좌표 기본값(181/91)은 "위치 보고 없음"과 같다 → 공칭 3배 넘게 이어지면 **스푸핑 확정**(§5-2). 좌표를 비워 점프 판정을 피하는 배가 여기서 걸린다.
  ③ `NAV_INPUT_INVALID`: 좌표 기본값·SOG 미상 지속.
  SOG 만 없으면 좌표로 점프 판정은 계속된다(처음 10분만 60 kn 상한, 그 뒤 자기 항적 속도).

## 6. 슬롯·통신상태·침범 — 9코드 + 동결 hold 7 → 코드 둘 (사용자 확정 2026-10-09 ①②)

사용자 정의: time-out 계열에서 "다음 프레임에 그 배가 안 들림"은 대부분 환경 탓(못 받음)이므로 위반이 아니라 **과소 보고의 환경성 유실**로 보낸다.
침범 2개는 슬롯 번호 불일치와 한 묶음으로 — ① time-out 2·4·6 의 sub message 슬롯 번호 = VSI 실제 슬롯인가 ② time-out 0 이면 예고한 offset 자리에 다음 프레임에 실제로 왔는가 ③ 남이 예약한 자리를 썼는가.

| 새 코드 | 들어오는 것 | 속성 `kind` | 판정 전제 |
|---|---|---|---|
| `SLOT_MAP_VIOLATION` | SLOT_NUM_MISMATCH · SLOT_NUM_OFFSET_SYNC · SLOT_SYNC_OFFSET_DIST · SLOT_RESELECT_OUT_OF_SI · INTRUSION_OFFENSE · FATDMA_INTRUSION | NUM_MISMATCH(2·4·6 sub ≠ VSI) / UTC_SYNC_OFFSET(불일치 차가 늘 37.5 배수 = 장치 시계) / OFFSET_NOT_KEPT(time-out 0 뒤 offset 자리에 안 옴, 단 그 프레임에 배는 들림) / RESELECT_OUT_OF_SI / INTRUSION_VESSEL / INTRUSION_FATDMA | 입력 = 프레임×채널×슬롯 점유표 + 자기 통신상태. 우선순위: SLOT_FLOOD 배 제외 → UTC_SYNC_OFFSET(일정한 차가 설명하면) → NUM_MISMATCH |
| `SLOT_TIMEOUT_BAD` | TIMEOUT_NOT_DECREMENTED · TIMEOUT_REINIT_OUT_OF_RANGE · TIMEOUT_DIST_BAD | NOT_DECREMENTED(다음 프레임 같은 슬롯인데 −1 아님) / REINIT_OUT_OF_RANGE(새 슬롯 time-out ∉ 3~7; TIMEOUT_DIST_BAD 는 이것의 분포판, 같은 라벨) | **다음 프레임에 배가 들렸을 때만** 판정 |

- 재선택 허용: 규격 SI = NS ± 0.1·NI(M.1371 Annex 2 §3.3.1.2), **판정 허용은 ± 0.2·NI**(사용자 결정; 지금 룰 0.22·NI 와 사실상 같음). 근거 없던 절대 하한 30슬롯은 없앤다. offset 은 현재 슬롯 기준 상대값이라 NS 를 추정해 편차를 잰다(기존 방식).
- **환경성 유실로 보내는 것(위반 아님, `REPORT_RATE_SLOW` 의 `slow_kind`)**: 다음 프레임에 그 배가 안 들린 모든 경우 = 동결 hold 7개(SLOT_REPEAT_UNVERIFIED·FIRSTLOST, SLOT_SWITCH_UNVERIFIED·FIRSTLOST, SLOT_UNVERIF_NOISE·PENDING, SLOT_NUM_HOLD_SITE).
  → Msg 1·2 행 85% 가 hold 였던 문제는 "학습에서 뺀다/넣는다"가 아니라 **유실 갈래로 라벨**하는 것으로 푼다(hold 정책 결정 대체).
- 없애는 것: SLOT_CHAIN_BAD(선박 통계 — 내용이 "확인 못 한 비율"이라 유실·송신기 약함과 같음), INTRUSION_HABITUAL·VICTIM·SUSPECT·REUSE_LIKELY·TIE·LATE_RESERVER(참고 열로만).
- 한계(기록): INTRUSION_VESSEL 은 피해자의 앞 프레임 예약 선언을 수신소가 들어야 성립 — 수신소 1곳에선 10%(ds_011 F1 2.9) → 수신소 2곳 이상 필요. INTRUSION_FATDMA 는 위협 엔진 해석(송신 슬롯 기준 상대 offset·정식 국 Msg 20 만)으로 하고, 운영국 예약 원장을 받으면 그것을 쓴다(동결 룰의 절대 슬롯 해석·오탐 9,573행은 버림).
- 라벨 같은 쌍 2개(SLOT_SYNC_OFFSET_DIST=SLOT_NUM_OFFSET_SYNC, TIMEOUT_DIST_BAD=TIMEOUT_REINIT) 해소.

## 7. 새 코드 목록 — 29 → 15 (리뷰 완료 2026-10-09)

| # | 새 코드 | 옛 코드 | 위협(영향) | 성격 | 속성 열 | 실해역 |
|---|---|---|---|---|---|---|
| 1 | `UNAUTH_CONTROL_MSG` | UNAUTH_BASE_STATION·UNAUTH_ASSIGNMENT·UNAUTH_CHANNEL_MGMT·UNAUTH_RESERVATION·SPOOF_BASE_STATION:FOREIGN | 1 제어(H), 예약 점거 패턴은 승격 규칙으로 2 DOS | 결정적(룰) + ML | `sender_kind`·`ctrl_msg_type`·`ctrl_pattern` | 가능 |
| 2 | `SPOOF_BASE_STATION` | SPOOF_BASE_STATION | 3 스푸핑(M) | 증거 기반 ML(VDO·RSSI·SNR·내용) | 근거별 | VDO 없음 → 대조 불가(세기·내용만) |
| 3 | `SLOT_FLOOD` | SLOT_FLOOD | 2 DOS(H) | 룰(간격 <2 s 지속 또는 프레임당 >Rr 30) + ML | — | 가능 |
| 4 | `INTERROGATION_FLOOD` | INTERROGATION_FLOOD(응답 행 라벨 제거) | 2 DOS(H) | 룰 + ML | — | 가능 |
| 5 | `REPORT_RATE_FAST` | RI_TOO_FAST·RI_DIST_BAD | 5 ㉡ 설정(L) | 룰(다른 Table 1 주기에 맞음, 창) + ML | — | 가능 |
| 6 | `REPORT_INTERVAL_OFFGRID` | RI_INTERVAL_BAD | 5 ㉡(L) | 룰 + ML | — | 가능 |
| 7 | `REPORT_RATE_SLOW` | RI_UNDER_REPORT·RI_DIST_SLOW + 동결 hold 10개(R1-1 3·R1-2 7) | 5 ㉡ 확정 / 5 ㉠ 송신기 약함(L); 환경성 유실·미상은 위반 아님 | 룰(4갈래) + ML | `slow_kind` | 가능(환경 지표 포함) |
| 8 | `NAV_INPUT_INVALID` | (신설) | 5 ㉡(L) | 룰 + ML | `nav_input_kind` | 가능(가장 흔할 것) |
| 9 | `SPOOF_POSITION_RSSI` | SPOOF_POSITION_RSSI·SPOOF_ASM_RSSI(asm 엔진)·(GHOST_FLEET 집단판) | 3 스푸핑(M) | 모든 메시지 잔차, 창 유의성 + ML | `pos_kind`·`group_kind` | 가능 |
| 10 | `SPOOF_POSITION_JUMP` | SPOOF_CLONE·SPOOF_TELEPORT | 3 스푸핑(M) | 룰(허용 거리식) + ML | `jump_kind` | 가능 |
| 11 | `SPOOF_STATIC_DATA` | 그대로 | 3 스푸핑(M) | 룰 + ML | — | 가능 |
| 12 | `ON_LAND` | 그대로 | 3 (2026-10-12 확정) | 룰 + ML | — | 가능 |
| 13 | `CH_ALTERNATION_FAIL` | CH_ALTERNATION_FAIL·동결 CH_NO_ALTERNATION·CH_SINGLE_CHANNEL(참고) | **5 ㉠ 오작동(L)** (2026-10-12 확정, 3(잠정)에서 이동) | 룰(유실 없는 쌍) + ML | — | 가능 |
| 14 | `SLOT_MAP_VIOLATION` | SLOT_NUM_MISMATCH·SLOT_NUM_OFFSET_SYNC·SLOT_SYNC_OFFSET_DIST·SLOT_RESELECT_OUT_OF_SI·INTRUSION_OFFENSE·FATDMA_INTRUSION | 5 ㉠ 오작동(L) | 룰 + ML | `kind` 6종 | 가능(선박 침범은 수신소 1곳 한계) |
| 15 | `SLOT_TIMEOUT_BAD` | TIMEOUT_NOT_DECREMENTED·TIMEOUT_REINIT_OUT_OF_RANGE·TIMEOUT_DIST_BAD | 5 ㉠(L) | 룰(다음 프레임 들린 때만) + ML | `kind` 2종 | 가능 |
| — | (제거) | GHOST_FLEET · SLOT_CHAIN_BAD · INTRUSION_HABITUAL 등 선박 통계 | | | | |

- 라벨이 같은 쌍 4개가 전부 해소된다. 모든 행은 우선순위로 코드 하나만 갖는다(SLOT_FLOOD > 질의 홍수 > 과속 > 격자 밖 > 과소; 기지국 메시지는 주체 → 사칭 순; 슬롯은 홍수 배 제외 → UTC 동기 → 번호 불일치).
- 공통 추가 입력: 기본값 플래그 4(`sog_na`·`hdg_na`·`status_undefined`·`pos_default`) · 신호 여유 M · `vdo_match`(3값) · 보간 위치 잔차(전 메시지) · 허용 거리 대비 이동 거리 · 유실 없는 쌍 채널 일치.
- 생성기 재생성이 필요한 것: INTERROGATION_FLOOD 응답 행 라벨 제거 하나. (유령 단일 송신기 모델·환경 효과는 후속 과제.) 나머지는 ml_all 라벨 별칭·룰·feature 로 처리.
- 동결 룰베이스는 못 고치므로 `y_rule__*` 참고 열로 남기고, 정식 룰은 위협 엔진(`engines/threat/rules.py`)에 새 코드로 구현.

### 진행 상황 요약 (리뷰 중)
- 확정: §1·§4 기지국 메시지 주체(7코드 → 2) · §2 보고주기(8코드 → 5, GHOST_FLEET 제거) · §3 NAV_INPUT_INVALID 신설.
- 확정 추가: §5 선박 사칭·채널(SPOOF_POSITION_RSSI 확장·SPOOF_POSITION_JUMP·CH_ALTERNATION_FAIL 쌍 방식).
- 확정 추가: §6 슬롯·통신상태·침범(9코드 → SLOT_MAP_VIOLATION·SLOT_TIMEOUT_BAD, hold 7 → 환경성 유실).
- **29코드 전부 리뷰 완료.** 새 코드 목록은 §7.

## 8. 잠정 배정 확정 (2026-10-12)

- ON_LAND → 위협 3 스푸핑(M) 그대로(육지에서 선박 형식으로 송신 = 가짜 선박). CH_ALTERNATION_FAIL → 위협 5 ㉠ 오작동 장비(L)(송신부 한쪽 고장·오설정). `threats.py` PROVISIONAL_CODES 는 비었다 — 15코드 전부 확정.
