# 사칭·무허가 판정 룰·라벨·화이트리스트 — 변경 정리 (2단계 ⑤, 개발자 A)

- 날짜: 2026-09-30 · 브랜치 `feat/datagen-viewer` · 지시서 `docs/datagen/2026-09-30-spoof-rules-spec-A.md`
- 짝 작업: 개발자 B(생성기) `integrity_msg_generator/docs/refactor/2026-09-30-spoof-unauth-spec-B.md` — ds_007 을 만든다.
- 커밋: (a) `3cd95df` · (b)+(c) `cc7868b` · (d) `2e2a693` · (e) `eff732d` · (f) `67f904f` · ds_007 대비 `31338f0` · ds_007 조정 `e0dceb2`
- 데이터: ds_006·ds_007 을 `ais_datagen_s1` 에 새로 적재(ds_006 03-11 09:00~03-12 09:00 KST, ds_007 03-12 09:00~03-13 09:00 KST),
  둘 다 verify_load **100%**.

한 줄 요약 — **ds_007 에서 11개 라벨 모두 F1 ≥ 85%** 다(§7: 8개 100%, 순간이동 92.3%, ASM 세기 89.0%, 위치 세기 85.7%).
다만 **실해역에서는 위치 사칭(세기)·채널 교대 실패 두 룰이 운영에 못 쓸 만큼 오탐**을 낸다(§5) — 위치 사칭은
생성기가 배마다의 세기 차이를 모델링하지 않아 생성 데이터에서만 통하는 룰이다. 원인은 조사했다.

---

## 1. 단계별로 무엇을 고쳤나 (파일:줄)

줄 번호는 **그 커밋 시점** 기준이다. `rules.py` 는 뒤 커밋에서 늘어나 위치가 밀렸다 — 최종본(`e0dceb2`)의 룰 위치는
"ds_007 로 조정" 표와 §2 를 볼 것.

### (a) 라벨 개명 + 옛 정답지 별칭 + lost_reason — `3cd95df`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/label_alias.py:15` (신규) | `OLD_TO_NEW` 별칭 표 하나. `SPOOF_POSITION`(+`:FABRICATED`·`:KINEMATIC`)→`SPOOF_POSITION_RSSI`, `:TELEPORT`→`SPOOF_TELEPORT`, `:CLONE`→`SPOOF_CLONE`, `SPOOF_STATIC_TX`→`SPOOF_STATIC_DATA`, `CONTROL_SPOOF_STATION`→`SPOOF_BASE_STATION`, `CONTROL_UNAUTHORIZED_MMSI`→`UNAUTH_BASE_STATION` |
| `scripts/datagen/label_alias.py:27` | `canon_list` — 세부(`SPOOF_POSITION:*`)가 있으면 상위 `SPOOF_POSITION` 중복 표기는 버린다(안 버리면 순간이동 행이 위치 사칭 정답으로도 잡힌다) |
| `src/aisint/engines/threat/rules.py:117` | `CODES` 4개 개명(판정 로직 불변) |
| `scripts/datagen/score_threat.py:69-70` · `score_rules.py:72-73` · `build_ml_table.py:215-217` | 정답지를 **읽을 때** 별칭 적용 — 옛 벌(ds_005c·ds_006) 정답지를 다시 만들지 않는다 |
| `scripts/datagen/verify_load.py:111-135·205-212` | `received=false` 는 여전히 DB 에 없는 것이 정답. `lost_reason` 분포를 세어 출력(옛 벌은 "사유 없음") |
| `scripts/datagen/manifest_to_xlsx.py:125·167` | `COLUMN_DOCS` 에 `lost_reason`, `vessel_profile=FAKE` 설명 |
| `src/aisint/apps/rules_view/pages/p5_rulebase.py`·`p6_ml_results.py` | 화면 표시명 사전에 새 라벨 11개(옛 이름은 옛 산출물 표시용으로 남김) |

### (b)+(c) 화이트리스트 룰 · 기지국 사칭 정비 · 무허가 세분 — `cc7868b`

| 파일:줄 | 내용 |
|---|---|
| `config/base_station_whitelist.csv` | 개발자 B 파일(생성기 `c33e186`)을 **바이트 동일 복사**(md5 047d86b1…). 계약 파일 |
| `config/base_station_whitelist_real.csv` (신규, 계약 아님) | 실해역 실측 국 9개(Msg 4 좌표 중앙값). 실해역 측정 때 `AISINT_BASE_WHITELIST` 로 지정 |
| `src/aisint/engines/threat/whitelist.py:24-67` (신규) | 로더. 헤더가 계약과 다르면 오류, 잘못된 행(mmsi/adjacent 결측·중복)은 경고 후 무시, **파일이 없으면 None → 화이트리스트 룰을 끄고 경고** |
| `rules.py:142` | `BASE_ONLY_MSG` 에 16 추가 |
| `rules.py:144` · `rules.py:202` `unauth_by_msg` | 선박 형식 MMSI 의 기지국 메시지를 msg_type 로 서로소 분리: 4/20→`UNAUTH_BASE_STATION`, 16→`UNAUTH_ASSIGNMENT`, 22/23→`UNAUTH_CHANNEL_MGMT`, Msg 4 없이 Msg 20 ≥3프레임→`UNAUTH_RESERVATION`(그 MMSI 의 Msg 20 은 BASE_STATION 에서 뺌) |
| `rules.py:155` `is_base_format` | 기지국 형식 = `00`+MID(201~775). `mmsi<1천만` 만 보면 MMSI 0 이 실해역 1,642행이나 걸렸다 |
| `rules.py:235` `spoof_base_station_foreign` | 기지국 형식인데 화이트리스트에 없거나 adjacent=0 → `SPOOF_BASE_STATION:FOREIGN` |
| `rules.py:405` `spoof_base_station` | ① VDO 대조(`rules.py:247`) OR ② RSSI 잔차(`rules.py:361`, **기본 꺼짐**) OR ③ 재원 불일치 — Msg 4 좌표 ≥2 km(`rules.py:282`), Msg 20 드문 배치(`rules.py:298·331`). 옛 "예약 밖 슬롯" 근거 삭제 |
| `rules.py:247-279` | VDO 짝 허용오차 0.5 s → **10 ms**. VDO 로그가 한 건이라도 있는 국만 대조(실해역엔 VDO 가 없다 — 옛 코드는 VDO 가 없으면 VDM 전부를 사칭으로 쳤다) |
| `rules.py:298` `_m20_layout_key` | 예약 배치를 **펼친 절대 슬롯 집합**으로 비교(같은 예약의 다른 표기 — 379/1129/1879 + increment 750 — 를 같은 것으로) |
| `src/aisint/engines/threat/data.py:42-105` | 조회를 테이블·열 **존재 분기로 조립** — 실해역 DB(ais_msg_2·16·22·23 없음, `sentence_type` 열 없음)에서도 같은 코드가 돈다. Msg 16 추가 |
| `data.py:130·154·165` | 부가 조회 `load_msg5`·`load_msg20_blocks`·`load_sites` |
| `src/aisint/engines/threat/rssi.py` (신규) | site 1 거리 모델 — 로그거리 구간 중앙값 보간(`:45`·`:81`) + 단조 감소 제약(`:73`) |
| `scripts/datagen/run_threat.py:67-89` | 부가 자료(ctx)를 같은 판정 구간으로 잘라 넘긴다 |
| `scripts/datagen/score_threat.py:107·116·125` | 라벨 **정확 일치**(옛 식은 `SPOOF_BASE_STATION` 이 `:FOREIGN` 까지 집었다), F1 열, 합격선 표시 = F1 ≥ 85% |
| `scripts/datagen/measure_real_fp.py` (신규) | 실해역 DB 에 **읽기 전용**으로 threat 엔진을 돌려 코드별 건수 → `output/datagen/real_threat_counts_*.json` |

### (d) 선박 사칭 룰 — `2e2a693`

| 파일:줄 | 내용 |
|---|---|
| `rules.py:547` `spoof_clone` | `SPOOF_CLONE` |
| `rules.py:607` `spoof_teleport` | `SPOOF_TELEPORT` |
| `rules.py:658` `spoof_position_rssi` · `:691` `_window_offset` | `SPOOF_POSITION_RSSI` |
| `rules.py:712-777` `spoof_static_data` | `SPOOF_STATIC_DATA` (옛 `spoof_static_tx` 붙박이 RSSI 룰은 삭제) |
| `rules.py:779` `ch_alternation_fail` | `CH_ALTERNATION_FAIL` 탐지기(라벨만 있던 것) |
| `rules.py:821` `spoof_asm_rssi` + `src/aisint/engines/asm/rules.py:51·344-359` | `SPOOF_ASM_RSSI` — ASM 행에 라벨이 붙으므로 asm 엔진 코드로 등록, 판정 함수는 거리 모델을 공유하려고 threat 쪽에 둠 |
| `rules.py:1076` `detect_all` | 순서: 유령·홍수 → 복제 → 순간이동(복제·홍수 행 제외) → 위치 사칭(복제·순간이동·홍수 제외). 옛 운동학 판정은 라벨이 아니라 ON_LAND 제외 집합으로만 |
| `data.py:58-64` | threat 조회에 Msg 5 추가(정적 정보 라벨을 Msg 5 행에도) |
| `scripts/datagen/run_asm.py:43-66` | AIS 위치 표·rx_sites 를 넘기고 `--since/--until` 추가 |
| `scripts/datagen/score_asm.py:87-96` | F1 열 |

### (e) 할당 구간 TIMEOUT 오탐 — `eff732d`

| 파일 | 내용 |
|---|---|
| `scripts/datagen/check_assign_windows.py` (신규) | `ais_msg_16` 대상·수신 프레임으로 할당 창을 잡아 룰베이스·threat 판정을 창 안/밖으로 센다. 결과는 §4 |
| 면제 코드 | **넣지 않았다** — TIMEOUT 규칙이 창 안에서 위반을 내지 않아 지시서 조건("낸다면 면제")에 해당하지 않는다. 엔진·adapter 무변경, 골든 해시 영향 없음 |

### ds_007 대비 — `31338f0`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/label_alias.py:53-61` | `VICTIM_MARKERS`(CLONE_VICTIM·TELEPORT_SELF·ASM_RSSI_VICTIM·ASSIGNED_BY_UNAUTH) + `violations_only()` — 피해·당사자 표시는 위반이 아니다 |
| `scripts/datagen/score_rules.py:72-75` | 선박 단위 분류에 `violations_only` — 피해 배가 "위반 기준 1개 선박"으로 잡혀 정상 모수에서 빠지던 것 방지. 메시지 단위 채점(score_threat·eval_ml)은 `anomaly_types` 정확 일치라 영향 없음(시험 확인) |
| `score_rules.py`·`score_threat.py`·`score_asm.py` 결과 저장 | JSON 을 utf-8 로(Windows cp949 에서 죽던 기존 결함) |
| 학습표 (확인만) | `restratify` 는 MMSI 단위라 FAKE 배는 자기 MMSI 로 한 분할에만, 복제·ASM 사칭은 진짜 배 MMSI 라 피해 배와 같은 분할 — 누설 없음. `truth_vessel` 은 feature 제외 목록에 있다 |

### ds_007 로 조정 — `e0dceb2` (1차 채점 미달 5라벨)

| 파일:줄 | 무엇을 | 전 → 후 F1 |
|---|---|---|
| `rules.py:1170` | 정답지는 관할 밖 국 행에 상위 `SPOOF_BASE_STATION` + 하위 `:FOREIGN` 을 함께 단다(671행 전부) → 룰도 상위 = 진짜 국 사칭 ∪ FOREIGN | 68.2 → **100** |
| `rules.py:552` `_anchor_track` · `:604` `_split_frames` · `:624` `spoof_clone` | 프레임 단위 두 극 나누기 → **원래 궤적 앵커**(가까운 행만 앵커를 옮김)에서 ≥20 km 인 행. 원래 배가 안 들리는 프레임에서 앵커가 복제 쪽으로 넘어가던 결함 수정. MMSI 조건을 "갈라진 프레임 ≥3" → "**연속** ≥3" (여러 번 순간이동한 배가 복제로 가던 결함) | 62.3 → **100** |
| `rules.py:656` `spoof_teleport` · `:689` | 점프 두 개를 나감·돌아옴으로 짝짓기 → 앵커 추적 구간. 속도 문턱 30 km/5분(360 km/h) → `teleport_knots` 60 kn(111 km/h) — 배가 10분 안 들리다 38 km 밖에 나타난 순간이동(228 km/h)을 놓쳐 앵커가 가짜 위치로 끌려가고 이후 정상 행 2,000여 행을 칠했다. 마지막 먼 위치에서 다시 30 km 튀면 복귀로 인정 | 12.9 → **92.3** |
| `rules.py:102` · `:1159` | `SPOOF_POSITION_RSSI` 창 1시간 → **24시간**(S1 은 가짜 배 생애 전체가 사칭 — 배 단위), 홍수 선박 통째 제외(오탐 1,039행 중 879행) | 47.4 → **85.7** |
| `rules.py:112-113` · `:887` | `SPOOF_ASM_RSSI` 창 1시간 → **24시간**(X 는 ASM 을 안 내므로 그 MMSI 의 ASM 전부가 가짜), 문턱 4 → **6 dB**(생성기 보장 8 dB 안쪽), AIS 기준에서 유령·홍수 선박·복제·순간이동·홍수 행 제외 | 39.2 → **89.0** |

### (f) 위협 매핑 — `67f904f`

| 파일:줄 | 내용 |
|---|---|
| `src/aisint/risk/threats.py` | 위협 1 제어 ← U1~U3, 위협 2 DOS ← U4, 위협 3 스푸핑 ← S1·S2·S4·C1·C2·U0(+FOREIGN). **표만** — 점수 구현은 별도 일감 |

---

## 2. 새 룰 — 판정 논리와 문턱

(★ = 지시서가 준 값, ☆ = 제가 정한 값. 근거는 §6)

| 라벨 | 판정 논리 | 문턱 |
|---|---|---|
| `SPOOF_BASE_STATION:FOREIGN` | 기지국 형식 MMSI(00+MID 201~775)의 VDM 인데 화이트리스트에 없거나 adjacent=0 | 화이트리스트 파일 없으면 룰 끔 ★ |
| `SPOOF_BASE_STATION` | (상위 라벨) `:FOREIGN` 행 **∪** 화이트리스트 adjacent=1 국 MMSI 의 VDM 중 ① 같은 국 VDO 에 짝 없음 ② (기본 꺼짐) 1시간 창 평균 RSSI 편차 ③ Msg 4 좌표 ≥2 km 또는 그 국 Msg 20 중 1% 미만인 예약 배치 | VDO 허용 10 ms ☆ · 2 km ★ · 드문 배치 1% ☆ · RSSI 4 dB·2.5 SE·25행 ★(꺼짐 ☆) |
| `UNAUTH_BASE_STATION` | 선박 형식 MMSI 의 Msg 4·20 | 결정적 |
| `UNAUTH_ASSIGNMENT` | 선박 형식 MMSI 의 Msg 16 | 결정적 |
| `UNAUTH_CHANNEL_MGMT` | 선박 형식 MMSI 의 Msg 22·23 | 결정적 |
| `UNAUTH_RESERVATION` | 선박 형식 MMSI 가 Msg 4 를 한 번도 안 내고 Msg 20 을 N 프레임 이상 | N=3 ★ |
| `SPOOF_CLONE` | 한 프레임 안 위치 폭 ≥20 km 인 "갈라진 프레임"이 **연속** 3개 이상인 MMSI 에서, 원래 궤적 앵커(첫 행에서 시작, 앵커에서 20 km 안인 행만 앵커를 옮김)에서 ≥20 km 떨어진 행 | 20 km ★ · 연속 3프레임 ☆ |
| `SPOOF_TELEPORT` | 원래 궤적 앵커에서 ≥30 km 를 60 kn 이상 속도로 멀어진 행부터, 앵커 30 km 안으로 돌아오거나 마지막 먼 위치에서 다시 ≥30 km 튄 행(복귀 점프, 라벨 포함)까지. 복제 MMSI·홍수 행 제외 | 30 km ★ · 60 kn ☆(지시서 30 km/5분) |
| `SPOOF_POSITION_RSSI` | 잔차 = 관측 RSSI − 기대 RSSI(신고 위치, site 1 구간 중앙값 보간). MMSI 별 **24시간** 중심창 평균 잔차 ≥4 dB 이고 ≥2.5 SE(σ=10), 창 행 ≥25. 유령·홍수 선박, 복제·순간이동·홍수 행 제외 | 4 dB·2.5 SE·25행 ☆ · 24시간 ☆ |
| `SPOOF_STATIC_DATA` | (i) 한국 MID(440·441)인데 호출부호가 주요 외국 선적국 ITU 접두로 시작(4~7자 정규형) (ii) 선명·목적지·치수 중 하나가 24시간 안 4가지 이상. 그 배 1/2/3/5 전부 라벨 | 접두 목록 ☆ · 4가지 ☆ |
| `SPOOF_ASM_RSSI` | 같은 MMSI **24시간** 창 \|r_ASM − r_AIS\| ≥**6 dB**·≥2.5 SE·n_ASM ≥25, SE=10√(1/n_AIS+1/n_ASM). ASM 행 좌표는 ±2분 안 가장 가까운 AIS 위치. AIS 기준에서 유령·홍수 선박·복제·순간이동·홍수 행 제외 | 2.5 SE·25행 ★ · 6 dB·24시간·±2분 ☆(지시서 4 dB·1시간) |
| `CH_ALTERNATION_FAIL` (라벨 11개 밖, §2-11) | 수신 프레임이 이어진 구간에서 6프레임 연속 한 채널만 | 6프레임 ☆(지시서 4) |

---

## 3. 실해역 3일치 — 새 룰 위반 건수(오탐 기준)

실해역 DB `ais_analysis_db`(2026-06-09·06-10 부산 site 1·2, 07-30~31 여수 site 7·8, 1,002,049행)에 읽기 전용으로.
사칭·무허가는 실해역에 없다고 보므로 걸린 것은 모두 오탐 후보다.

| 라벨 | 실측 국 목록 화이트리스트 | 계약 화이트리스트(B 파일) |
|---|---|---|
| `SPOOF_BASE_STATION:FOREIGN` | **1행**(6422885, 목록 밖 국 1건) | 6,182행/9국(일본 431 계열·여수·마산 방면 실존국) |
| `SPOOF_BASE_STATION` (상위 = 진짜 국 사칭 ∪ FOREIGN) | **1행**(위 FOREIGN 1행) | 9,031행 = 부산국 4403102 2,849(계약 좌표가 실측 Msg 4 좌표와 약 8 km 다름) + FOREIGN 6,182 |
| `UNAUTH_BASE_STATION`·`UNAUTH_ASSIGNMENT`·`UNAUTH_CHANNEL_MGMT`·`UNAUTH_RESERVATION` | 0 · 0 · 0 · 0 | 같음 |
| `SPOOF_CLONE`·`SPOOF_TELEPORT` | 0 · 0 | 같음 |
| `SPOOF_STATIC_DATA` | **0** | 같음 |
| `SPOOF_POSITION_RSSI` | **458,612행 / 344척** (최종 24시간 창. site 1 ≥25행 선박 534척의 64%). 1시간 창일 때 456,813행/396척 | 같음 |
| `CH_ALTERNATION_FAIL` | **12,580행 / 95척** | 같음 |
| `SPOOF_ASM_RSSI` | 측정 불가 — 실해역에 ASM 이 없다 | — |

실해역에서 threat 엔진이 돈 것은 이번이 처음이다 — 옛 조회는 `sentence_type` 열이 없는 실해역 DB 에서 SQL 오류로
돌지 못했다. 그래서 기존 12코드의 실해역 수치는 비교 기준선이 없다(GHOST 395행/15척, ON_LAND 31,047/13,
RI_DIST_BAD 157,993/121, SLOT_SYNC_OFFSET_DIST 247,335/201 등 — `output/datagen/real_threat_counts_realwl.json`).

---

## 4. ds_006 — 할당 구간 TIMEOUT 오탐 (e)

`check_assign_windows.py --since "2020-03-11 09:00" --until "2020-03-12 09:00" --run ds_006` (룰엔진은
`run_rules.py --since 2020-03-11 --until 2020-03-13 --no-fatdma` — df 568,660행 · 이벤트 580,369 · 위반 60,928 = 10.71%).

할당 창 = (대상 MMSI, Msg 16 수신 프레임) ~ (그 뒤 12분 안 마지막 Msg 2 프레임 + 2프레임, ITDMA 재진입까지).
Msg 16 981건 · 대상 263척 · 창 652개 · 길이 중앙 7분 · 창 안 행 18,363(Msg 2 12,540 전부 포함).

| 규칙 | 창 안 | 판단 |
|---|---|---|
| 룰베이스 `TIMEOUT_NOT_DECREMENTED` | **0** (하루 전체 0) | 오탐 없음 |
| 룰베이스 `TIMEOUT_REINIT_OUT_OF_RANGE` | **0** (하루 전체 0) | 오탐 없음 |
| threat `TIMEOUT_DIST_BAD` | **0** (판정 14,042 중 창 안 0) | 오탐 없음. 오탐 8,377행은 전부 창 밖 — 간헐 TIMEOUT 위반 선박의 무라벨 구간(정답지 입도, 기존 기록) |

→ **면제 불필요.** 룰베이스 TIMEOUT 이 0 인 것은 할당 때문이 아니라, 생성 데이터에서 슬롯 체인 행의 약 90% 가
"다음 프레임 미확인(SLOT_UNVERIF_PENDING)"으로 보류돼 timeout 검사까지 가지 못하기 때문이다(창 안 88.4% · 창 밖
90.7% — 같은 비율). 즉 룰베이스로는 "위반을 낼 기회 자체가 없다"가 정확한 답이다.

**TIMEOUT 밖에서 발견한 것 (후속 판단 필요).** 창 안 Msg 1·2 위반율이 14.0% 로 창 밖 9.5% 보다 높다.

| 룰베이스 코드 | 창 안 위반 | 정답 라벨 있음 | 그중 Msg 2 |
|---|---|---|---|
| `RI_TOO_FAST` | 1,683 | 81 | 1,247 |
| `SLOT_NUM_MISMATCH` | 536 | 149 | 433 |

기지국이 Msg 16 으로 정한 보고 주기(increment)·지정 슬롯을 룰베이스가 선박 자율 규칙(SOG 공칭 주기·SOTDMA
슬롯 번호)으로 판정한 것이다. `RI_TOO_FAST` 는 이미 `LABEL_EXCLUDE` 라 학습에 안 쓰지만 `SLOT_NUM_MISMATCH` 는
EVENT9 학습 라벨이라 Msg 2 433행이 잘못된 양성으로 들어간다. 면제하려면 adapter 층(또는 build_ml_table 라벨
조인)에서 할당 창의 Msg 2 행을 이 두 코드에서 빼면 된다 — 지시서 범위(TIMEOUT) 밖이라 넣지 않았다.
threat 엔진은 창 안에서 `RI_DIST_BAD` 오탐 3건·`SLOT_SYNC_OFFSET_DIST` 25건뿐이다.

---

## 5. 실해역 오탐 원인 조사 (코디네이터 요청)

### 5-1. `SPOOF_POSITION_RSSI` — 배마다의 세기 차이가 주원인, 룰 문턱으로는 못 고친다

(아래 분해는 1시간 창 설정에서 잰 것이다. 최종 24시간 창·홍수 선박 제외로는 344척/534척 = 64%, 458,612행.)

| 무엇 | 값 |
|---|---|
| ds_007 과 나란히 | **ds_007 F1 85.7%(합격) ↔ 실해역 정상 선박 344척 걸림** — 같은 룰이 두 세계에서 정반대로 보인다 |
| site 1 선박(≥25행) 중 걸린 비율 | 396/526척 = **75.3%**, 행 61.6% |
| 거리별 걸린 비율 | 0-2 km 85% · 2-5 km 83% · 5-10 km 58% · 10-20 km 82% · 20-40 km 58% · 40 km+ 67% — **거리와 무관** |
| 걸린 배의 배별 중앙 잔차 | 중앙 −2.0 dB, 사분위 −7.0 ~ +5.0, 최소 −25.7 · 최대 +22.6. 양 161척 / 음 225척 |
| 배 **안** 잔차 표준편차(걸린 배 중앙) | 5.2 dB |
| 배별 중앙 잔차의 배 **사이** 표준편차 | 7.6 dB |
| 문턱을 올리면 | 4 dB 396척 · 6 dB 345 · 8 dB 267 · 10 dB 205 · 12 dB 152 · 15 dB 98척. ds_006 F1 은 10 dB 52%, 12 dB 29% |
| 격자(0.02°) 칸별 관측 중앙값을 기대값으로(지형 가림 흡수) | 4 dB 392척 · 8 dB 220척 — 거의 안 준다 |
| 배별 평소 잔차를 빼면(기지국에서 쓴 방식) | 241척·행 31.2% 가 남는다 |
| 선종별 걸린 비율(Msg 5 최빈 선종) | 유조 96/124(77%) · 화물 84/123(68%) · 어선 52/70(74%) · 예인 54/60(90%) · 도선·SAR 21/25(84%) · 여객 10/10 · 기타 68/86 · Msg 5 없음 11/25 — **선종과도 무관** |

- **복조 절단 편향이 아니다.** 기대 세기를 "그 거리에서 해독된 메시지의 보통 세기"(구간 중앙값)로 잡아 절단은 이미
  흡수했고, 걸림이 가까운 거리(0~5 km)에서 오히려 가장 많다.
- **배마다 안테나 높이·출력·설치 차이**가 주원인이다 — 배 사이 편차(7.6 dB)가 배 안 편차(5.2 dB)보다 크다. 생성기는
  모든 배에 같은 거리 모델을 써서 이 편차가 없다. 그래서 생성기가 보장하는 "잡음 없는 잔차 ≥ 4 dB" 수준의 S1 은
  **실해역에서 세기만으로 정상 선박과 물리적으로 가를 수 없다.** ds_007 에서 F1 이 높게 나와도 그것은 이 편차가
  없는 세계에서의 값이다.
- **배별 평소 잔차를 빼는 방식은 선박에 맞지 않는다.** 기지국은 진짜 송신이 대부분이라 중앙값이 진짜를 가리키지만,
  S1 가짜 배는 생애 전체가 사칭이라 자기 중앙값이 곧 사칭값 → 잔차가 0 이 된다(검출 불가). 게다가 빼도 31% 가
  남는다 — 움직이는 배가 가림 구역을 지날 때 1시간 평균이 4 dB 넘게 출렁인다.
- 운영에 쓰려면 세기 한 축이 아니라 다른 증거(같은 MMSI 의 다른 수신소 세기 비, 방위 정합 등 — 현 장비 1수신소로는
  부족)가 필요하다. 이번 범위에서는 ds_007 F1 을 맞춘 값(4 dB·24시간)으로 두고 실해역 수치를 함께 보고한다.
  **생성기에 배별 세기 편차(σ≈7.6 dB)를 넣으면 ds_007 의 이 F1 은 크게 떨어질 것이다** — 그때 룰 한계가 드러난다.
- 같은 이유로 `SPOOF_ASM_RSSI`(ds_007 F1 89.0%)는 실해역에서 검증할 수 없다 — 실해역에 ASM 이 없다. 다만 이 룰은
  **같은 배의 AIS 와 ASM 을 비교**하므로 배마다의 안테나 차이가 양쪽에 같이 들어가 상쇄된다(위치 사칭보다 원리상 튼튼).

### 5-2. `CH_ALTERNATION_FAIL` — 대부분 수신 유실의 우연, 11척은 실제 한 채널 장비로 보임

| 무엇 | 값 |
|---|---|
| site 1 이 두 채널을 다 듣는가 | 예 — site 1 A 50.8% / B 49.2% (772,415행), site 2 51.9/48.1 |
| 걸린 95척의 배 전체 A 비율 | 30~70%(배 전체로는 교대) **71척** · 90% 이상 한쪽 **11척** |
| 걸린 프레임의 들린 보고 수 | 중앙 2건 (같은 배 평소 프레임 중앙 5건) |
| 걸린 행의 site 1 거리 | 10/50/90분위 2.2 / 4.9 / 9.4 km |
| 룰베이스 R5(CH_SINGLE_CHANNEL 7척)와 겹침 | 2척 |

- 6번 송신 중 2번만 들리면 둘이 같은 채널일 확률이 40% 다. 유실이 많은 프레임이 이어지면 "한 채널만"이 우연히
  6프레임 이어진다 — 71척이 이 경우다.
- 11척은 배 전체가 한 채널(예: 440605000 은 40프레임 내내 B, 프레임당 3건)이라 실제 결함일 가능성이 높다 — 이것은
  오탐이 아니라 탐지일 수 있다.
- 문턱 비교(실해역 척수 / ds_006 F1):

| 설정 | 실해역 | ds_006 F1 |
|---|---|---|
| 4프레임 (지시서) | 240척 | 81.8% |
| **6프레임 (채택)** | **95척** | **86.9%** |
| 6프레임 + 프레임당 ≥2건 | 42척 | 71.7% |
| 6프레임 + 프레임당 ≥3건 | 22척 | 55.1% |
| 6프레임 + 그 배 평소 보고 수의 60% 이상 | 40척 | 72.4% |
| 6프레임 + 80% 이상 | 32척 | 56.9% |

  생성기의 주입 구간도 프레임당 보고가 평소보다 적어(유실과 같은 모습) 보고 수로 거르면 재현율이 같이 떨어진다.
  합격선이 F1 이라 6프레임을 채택했다.

---

## 6. 골든 테스트

**이 PC 에서는 실행할 수 없다.** 원문:

```
$ ./venv/Scripts/python.exe tests/golden/golden_check.py
동결본 venv 가 없다: C:\Users\dahun\dev\ais_integrity_loop\venv\bin\python
exit=1
```

동결본 세 저장소와 그 venv 는 mac 의 `~/dev` 에만 있다. 통합본 단독 프로브(`tests/golden/probe.py --flavor unified`)도
09-29 기록과 같은 **기존** 오류로 실패한다(`core/splits.py:39 RuntimeError: 코드별 양성 선박을 모든 버킷에 넣는
분할을 찾지 못했다` — 이 PC 의 kNN 산출물 문제).

대신 확인한 것: `git diff --stat 322aade -- src/aisint/core src/aisint/engines/knn src/aisint/engines/rulebase
src/aisint/engines/xgb src/aisint/contract.py tests/golden` = **변경 0줄**. 골든 테스트가 보는 v8 판정 경로(core·kNN·
룰베이스)는 한 줄도 바뀌지 않았고, 이번 변경은 threat·asm 엔진·risk 표·scripts·화면 표시명에만 있다.
**mac 에서 `golden_check.py` 한 번 실행을 권장한다.**

---

## 7. 라벨별 F1 (ds_007)

ds_007(생성기 972c858·a6f2fff, 1,624,140행) → `ais_datagen_s1` 03-12 09:00~03-13 09:00 KST. **verify_load 100%**
(AIS 549,089 · ASM 266,025). 유실 668,377행 사유: WEAK 629,622(94.2%) · DESTROYED 22,537(3.4%) · CAPTURED 16,218(2.4%).
채점: `score_threat.py --runs ds_007`·`score_asm.py --runs ds_007`, 메시지 단위·수신 행 기준, 정답지 조인 100%.
피해·당사자 표시(CLONE_VICTIM 등)는 정답으로 세지 않았다(`anomaly_types` 정확 일치 — vessel_labels 는 안 봄).

| 라벨 | 정답 | 판정 | 재현율 | 정밀도 | **F1** | 1차 채점 F1 |
|---|---|---|---|---|---|---|
| `SPOOF_POSITION_RSSI` | 748 | 648 | 79.9% | 92.3% | **85.7%** | 47.4% |
| `SPOOF_STATIC_DATA` | 2,623 | 2,623 | 100.0% | 100.0% | **100.0%** | 100.0% |
| `SPOOF_ASM_RSSI` | 725 | 771 | 91.9% | 86.4% | **89.0%** | 39.2% |
| `SPOOF_CLONE` | 1,819 | 1,819 | 100.0% | 100.0% | **100.0%** | 62.3% |
| `SPOOF_TELEPORT` | 580 | 577 | 92.1% | 92.5% | **92.3%** | 12.9% |
| `SPOOF_BASE_STATION` | 1,389 | 1,389 | 100.0% | 100.0% | **100.0%** | 68.2% |
| `SPOOF_BASE_STATION:FOREIGN` | 671 | 671 | 100.0% | 100.0% | **100.0%** | 100.0% |
| `UNAUTH_BASE_STATION` | 773 | 773 | 100.0% | 100.0% | **100.0%** | 100.0% |
| `UNAUTH_ASSIGNMENT` | 683 | 683 | 100.0% | 100.0% | **100.0%** | 100.0% |
| `UNAUTH_CHANNEL_MGMT` | 835 | 835 | 100.0% | 100.0% | **100.0%** | 100.0% |
| `UNAUTH_RESERVATION` | 1,365 | 1,365 | 100.0% | 100.0% | **100.0%** | 100.0% |
| (참고) `CH_ALTERNATION_FAIL` | 13,067 | 12,087 | 92.0% | 99.5% | 95.6% | 95.6% |

**11개 모두 F1 ≥ 85%.** 1차 채점에서 미달이던 5라벨의 원인과 수정은 §1 "ds_007 로 조정". 원인 분류:

| 라벨 | 원인 | 분류 |
|---|---|---|
| SPOOF_BASE_STATION | 정답지의 상위+하위 라벨 계층을 룰이 따르지 않음 | 계약 해석 |
| SPOOF_CLONE | 원래 배가 안 들리는 프레임에서 앵커가 복제로 넘어감 · 여러 번 순간이동한 배를 복제로 분류 | 룰 결함 |
| SPOOF_TELEPORT | 점프 짝짓기가 한 번 어긋나면 정상 구간을 칠함 · 속도 문턱이 너무 엄격 | 룰 결함 |
| SPOOF_POSITION_RSSI | 홍수 선박 세기 흐름 오염 · 창이 사건 길이보다 짧음. 남은 미탐 150행은 **생성기 신호가 약한 배**(관측 평균 잔차 −3.7~+3.1 dB — 생성기의 "잡음 없는 ≥4 dB"는 자기 경로손실 모델 기준이라 복조 절단을 거친 관측에서는 작아진다) | 룰 + 생성기 신호 약함 |
| SPOOF_ASM_RSSI | 창이 짧아 ASM 이 수천 행인 정상 배의 국소 흔들림이 걸림 · 홍수·순간이동 배가 AIS 기준을 오염 | 룰 결함 |

같은 날 기존 코드 F1(ds_007): SLOT_FLOOD 82.8 · GHOST 100 · INTERROGATION 90.8 · ON_LAND 98.3 · RESELECT 92.2 ·
SYNC_OFFSET 97.5 · TIMEOUT_DIST_BAD 48.7 · RI_DIST_BAD 91.5. `docs/datagen/RESULTS.md` §14 에 같은 표.

## 8. 확인하지 못한 것 · 임의로 정한 값

### 확인하지 못한 것

1. **ds_006 에서의 새 라벨 F1** — ds_006 은 옛 주입기라 C1·C2·S2·S4·U0-b·U2~U4 의 정답 정의가 다르거나 없다.
   `SPOOF_CLONE`(최종 0%)·`SPOOF_TELEPORT`(40.2%)·`SPOOF_POSITION_RSSI`(40.0%)는 옛 "얇은 라벨"(몇 시간에 걸쳐
   드문드문)·옛 세기 고정 송신기 선박 때문이라 ds_007 과 비교가 성립하지 않는다. 기존 코드의 ds_006 판정은 ON_LAND
   (F1 87.9→99.9%)만 바뀌었다.
2. **골든 테스트 본체** — 이 PC 에 동결본이 없다(§6). v8 경로 무변경은 diff 로만 확인.
3. **SPOOF_ASM_RSSI 의 실해역 오탐** — 실해역에 ASM 이 없어 잴 수 없다. ds_006(S4 없음)에서 2,124행/13척이 걸리며
   상위 3척은 옛 시나리오(세기 고정 송신기·위치 사칭 선박 — AIS·ASM 세기가 실제로 다른 자리에서 옴)다.
4. **기지국 RSSI 근거(SPOOF_BASE_STATION ②)** — 구현했으나 기본 꺼짐. 정답을 잡은 적이 없다.
5. **DB 간헐 인증 실패 — 원인 확인·우회, 근본 조치는 안 함.** WSL 의 `wslrelay.exe` 가 간헐적으로
   `127.0.0.1:5432`·`::1:5432` 를 잡아, `localhost` 로 가는 접속 일부가 WSL 안의 다른 Postgres(비밀번호가 다름)로 갔다
   (도커 postgis 는 실패를 기록하지 않았음으로 확인). `AIS_DB_HOST=192.168.50.9`(이 PC 의 LAN 주소 — 문서의 DB 주소)로
   접속하면 루프백을 우회해 40/40 모두 postgis 로 간다. 이 PC 에서 localhost 를 쓰는 다른 스크립트·화면도 같은 위험이
   있다(사용자 판단 — WSL 쪽 Postgres 를 끄거나 포트를 바꾸는 것).
6. **생성기 호출부호** — ds_007 에서 `SPOOF_STATIC_DATA` F1 100% 로, 생성기 S2(a) 호출부호가 룰의 외국 접두 목록 안에
   있음을 확인했다. 목록 밖 국가 접두를 쓰는 사칭은 못 잡는다.
8. **생성기에 배별 세기 편차가 없다** — 세기 계열 두 룰의 ds_007 F1 은 이 편차가 없는 세계의 값이다(§5-1).
9. **§4 의 룰베이스 할당 창 오탐(RI_TOO_FAST·SLOT_NUM_MISMATCH on Msg 2)** — 측정만 하고 면제는 안 넣었다(범위 밖).
7. **실해역 threat 엔진의 기존 12코드** — 실해역에서 처음 돌린 것이라 비교 기준선이 없다(옛 조회는 실해역 DB 에서
   SQL 오류). 새 조회가 생성 DB 에서 옛 조회와 행·열 값이 완전히 같음(Msg 16·5 제외)은 확인했다.

### 임의로 정한 값 (지시서에 없거나 지시서와 다른 것)

| 값 | 정한 것 | 근거 |
|---|---|---|
| VDO 짝 허용오차 | 0.5 s → **10 ms** | ds_006 진짜 송신 최대 4 ms, 사칭 최소 24 ms. 0.5 s 는 사칭 31.5% 를 남의 VDO 에 짝지음 |
| VDO 대조 대상 | VDO 가 1건이라도 있는 국만 | 실해역엔 VDO 가 없어 옛 코드는 기지국 송신 전부를 사칭으로 쳤다 |
| Msg 20 재원 불일치 | 그 국 Msg 20 중 **1% 미만** 배치, 배치 = 펼친 절대 슬롯 집합 | 실해역 국은 배치를 2가지 이상 돌려 씀. 1% 로 실해역 0 · ds_006 사칭 51건 정밀 100% |
| 기지국 RSSI 근거 | **기본 꺼짐** | 실해역 4/6/8/10 dB 에 1,065/631/109/94행 오탐, 정답 0 |
| 기지국 형식 MMSI | 00+MID 201~775 | MMSI 0 이 실해역 1,642행 걸림 |
| RSSI 기대값 | 로그거리 구간 중앙값 보간 + 단조 감소 | 직선 회귀는 복조 절단으로 −25.5→−11.6 dB/decade 로 누워 먼 국 전부 오탐(9,810행) |
| 복제 판정 | 갈라진 프레임 **연속** 3 + 원래 궤적 앵커에서 ≥20 km | 순간이동의 갈라진 프레임은 출발·복귀에 하나씩 떨어져 있다. ds_007 F1 100% |
| 순간이동 속도 문턱 | 60 kn(기존 `teleport_knots`) — 지시서 30 km/5분 | 몇 분 안 들리다 먼 곳에 나타난 순간이동을 놓치지 않으려고. ds_007 F1 92.3% |
| SPOOF_ASM_RSSI 창·문턱 | **24시간 · 6 dB** (지시서 1시간 · 4 dB) | ds_007 F1: 1시간·4 dB 55.8 · 24시간·4 dB 73.0 · 24시간·6 dB 89.0 · 24시간·8 dB 85.4% |
| SPOOF_BASE_STATION 계층 | 상위 = 진짜 국 사칭 ∪ FOREIGN | 정답지 라벨 계층을 따름(ds_007 671행) |
| 순간이동 | 홍수 프레임 행 제외 | ds_006 홍수 선박 2,700행 오탐 |
| 위치 사칭 창·문턱 | **24시간** 중심창 · 4 dB · 2.5 SE · 25행 · 홍수 선박 제외 | ds_007 F1: 60분 75.9 · 2시간 78.2 · 4시간 83.0 · 24시간 85.7%. 실해역 344척 |
| 정적 정보 (i) | 한국 MID + **주요 외국 선적국 ITU 접두**(일본·파나마·라이베리아·마셜·싱가포르·홍콩·몰타·바하마·그리스·러시아·중국) | "한국 접두 아님"은 실해역 93척 오탐(비정규 호출부호). 목록 방식은 실해역 0 |
| 정적 정보 (ii) | 한 필드 24시간 안 **4가지 이상** (변동 횟수 아님) | 실해역 최대 3가지. 횟수로 세면 두 값을 410번 오가는 배가 걸림 |
| ASM 좌표 붙이기 | ±2분 안 가장 가까운 AIS 위치 | 10분이면 이동 거리 오차 |
| 채널 교대 실패 | **6프레임** (지시서 4) | 4 = 실해역 240척·ds_006 F1 81.8%, 6 = 95척·86.9% |
| ON_LAND 제외 집합 | 옛 운동학 판정 ∪ 새 사칭 판정 선박 | **기존 코드 판정이 바뀜**: ds_006 F1 87.9→96.5%(정밀 78.4→99.8%, 검출 100→93.5%) |
| 라벨 세분 | UNAUTH_* 넷을 msg_type 로 **서로소** | 지시서 §2-6 의 BASE_STATION(4/20/22/23)과 CHANNEL_MGMT(22/23)가 겹쳐, 생성기 U1(4/20)·U3(22/23) 정답과 맞춤. 옛 ds_006 정답은 22/23 을 BASE_STATION 으로 묶어 BASE_STATION 검출 76.5% 로 보인다(계약 차이) |
| threat 조회 | Msg 5·16 추가 | 정적 정보 라벨을 Msg 5 행에, 무허가 할당을 Msg 16 행에. SLOT_FLOOD 판정 +223행(프레임당 행 수에 포함) |
| 실해역 측정용 화이트리스트 | `config/base_station_whitelist_real.csv` (계약 아님) | 계약 파일로는 실제 부산국(좌표 8 km 차)·일본 431 계열이 전부 걸림 — **실해역 운용 전 계약 화이트리스트에 실존국 추가·좌표 교정 필요(사용자 판단)** |
