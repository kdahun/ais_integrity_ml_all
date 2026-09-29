# Msg 2(할당 모드 위치 보고) 지원 — 변경 정리 (2단계 ④)

- 날짜: 2026-09-29 · 담당: 개발자 A · 지시서: `docs/datagen/2026-09-29-msg2-support.md`
- 요지: Msg 2 는 Msg 1 과 필드가 완전히 같고 Message ID 만 2 인 SOTDMA 위치 보고다
  (ITU-R M.1371-5 §3.3.6). 적재·룰엔진·위협 엔진·학습표·엑셀·verify 가 Msg 2 를
  Msg 1 과 같은 SOTDMA 보고로 다룬다. **실해역 결과 불변** — 검증 §아래.

## 공통 설계: `ais_msg_2` 존재 분기

실해역 DB(`ais_analysis_db`)에는 `ais_msg_2` 테이블이 **없다**(실측에 Msg 2 가 한 건도
없어 원본 적재기가 만들지 않았고, 실해역 DB 는 손대지 않는다). 그래서 로드 SQL 에
`FROM ais_msg_2` 를 못 박으면 실해역 경로가 즉사한다. 모든 로드 지점이
`SELECT to_regclass('ais_msg_2')` 로 테이블 존재를 확인하고 **있을 때만** union 분기를
끼운다 — 실해역에서는 문자 그대로 기존과 같은 SQL 이 나가므로 판정 불변이 구조적으로
보장된다. 생성 DB 는 적재기(`CREATE TABLE IF NOT EXISTS`)가 테이블을 멱등으로 만든다.

## 커밋 (a) 적재기

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/parse_by_type.py:60-70` | `_SOTDMA_POS` 공용 스키마 신설, `TYPE_SCHEMAS[2] = TYPE_SCHEMAS[1]` (sync_state·slot_timeout·sub_message 포함). 타입 테이블 21개가 됨 |
| `scripts/datagen/parse_by_type.py:264` | `parse_comm_state()` — msg_type 2 를 1 과 같은 SOTDMA 19비트로 분해 |
| `scripts/datagen/parse_by_type.py:299` | comm state 파싱 대상 `(1, 3, 4, 9, 11, 18)` → `(1, 2, 3, 4, 9, 11, 18)` |
| `scripts/datagen/load_ais_raw.py:342` | 주석만(테이블 20→21개). `create_tables()`/`create_view()` 는 TYPE_SCHEMAS 에서 조립하므로 코드 변경 없이 `ais_msg_2` 생성·v_vsi 포함이 자동 |
| `scripts/datagen/schema.py:18` | 주석만(21개). **`ais_msg_2` DDL 은 여기 없다** — 타입별 테이블 DDL 은 원래 전부 `parse_by_type.py` 가 스키마 정의에서 조립한다(지시서의 "schema.py 에 테이블"은 이 구조로 충족) |

## 커밋 (b) 룰엔진 · 위협 엔진 · core · 학습표

| 파일:줄 | 내용 |
|---|---|
| `src/aisint/engines/rulebase/data.py:56-99` | `_MSG2_EXISTS_SQL`·`_LOAD_MSG2_BRANCH`·`_has_msg2()`·`_load_sql()`·`_FINGERPRINT_SQL_MSG2` — 존재 분기 + Msg 2 포함 캐시 지문. `run_rules.narrow()` 의 `_LOAD_SQL` 패치와 호환(WHERE 절만 건드리므로 분기 삽입 지점 불변) |
| `src/aisint/engines/rulebase/data.py:194-196` | `_cache_key()` 가 존재 여부에 맞는 지문 SQL 선택 |
| `src/aisint/engines/rulebase/data.py:317` | `_precompute()` 가 `_load_sql(conn)` 사용 |
| `src/aisint/engines/rulebase/data.py:459-468` | `predict_reservations()` — Type 1 → Type 1/2 |
| `src/aisint/engines/rulebase/logic.py:34-42` | `LOGIC_VERSION` 12→13 (Msg 2 를 SOTDMA 로 취급 — 같은 지문에서 다른 결과가 나올 수 있어 캐시를 가른다) |
| `src/aisint/engines/rulebase/logic.py:228` | `_enrich_slot_chain` t1_mask: `msg_type ∈ {1,2}` |
| `src/aisint/engines/rulebase/logic.py:323` | `build_loss_layer` 필터 `{1,2}` |
| `src/aisint/engines/rulebase/logic.py:383` | `detect_intrusions` 필터 `{1,2}` |
| `src/aisint/engines/rulebase/rules.py:38` | `_occupancy` 필터 `{1,2}` (선착순·FATDMA 침범의 점유표) |
| `src/aisint/engines/rulebase/queries.py:347-350` | `load_dynamic_positions` — 존재 분기로 ais_msg_2 포함(신호 모델 화면) |
| `src/aisint/core/ingest.py:50-83` | `MSG2_EXISTS_SQL`·`LOAD_MSG2_BRANCH`·`load_sql(conn)` — 존재 분기. `LOAD_SQL` 상수는 기존 그대로 두어 실해역 경로 불변 |
| `src/aisint/engines/threat/data.py:81-100` | `_MSG2_BRANCH` + `load()` 존재 분기 |
| `src/aisint/engines/threat/rules.py` | 위치 보고 선택 `(1,3)` → `(1,2,3)` : `_by_vessel:111`, `ghost_fleet:211`, `spoof_position:245`, `spoof_static_tx:281·297`, `on_land_rule:312`, `ri_dist_bad:439`. SOTDMA comm state 규칙 `msg_type==1` → `∈{1,2}` : `slot_reselect_out_of_si:343·347`, `slot_sync_offset_dist:375`, `timeout_dist_bad:410`. `CODES`·`BASE_ONLY_MSG` 등 라벨 정의는 불변 |
| `scripts/datagen/build_ml_table.py:44·126-127` | `ingest.load_sql(conn)` 사용 (Msg 2 행이 학습표에 들어옴) |
| `scripts/datagen/build_ml_table.py:263-264·301` | 위협용 feature 의 SOTDMA 스트림(`timeout_hi_40`·`resel_hidev_rate`)이 msg 1·2 를 봄 — 규칙과 같은 전제 유지 |

**msg_type 은 feature 가 아니다** — `core/features.py` 의 `FEATURE_COLS` 에 없고
`META_COLS` 에만 있다(원-핫 없음). 따라서 `output/datagen/ml_features.json` 재생성이
필요 없고, 기존 학습 모델과 feature 스키마가 그대로 호환된다. Msg 2 행은 Msg 1 행과
같은 feature 축으로 들어온다.

**`LABEL_EXCLUDE` 영향 없음** — 룰·위협 코드 목록이 그대로라 라벨 스키마 불변.

## 커밋 (c) 엑셀 · verify · 뷰어

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/manifest_to_xlsx.py:258` | **변경 없음** — `SOTDMA_TYPES = {1, 2, 4, 11}` 에 2 가 이미 있었고, 시트는 msg_type 에서 자동 생성(`AIS_02`). 시험 manifest 로 동작 확인만 했다(§검증) |
| `scripts/datagen/verify_load.py:66-73` | `MSG2_EXISTS_SQL`·`MSG2_BRANCH` — 존재 분기로 AIS 대조 union 에 Msg 2 포함 |
| `scripts/datagen/verify_load.py:129` | 정답지 필터 `msg_type ∈ (1, 2, 3)` |
| `scripts/datagen/verify_load.py:205·212-224` | 존재 확인 + SQL 조립, 출력 문구 "Msg 1·2·3" |
| `src/aisint/apps/datagen_view/data.py:256-276` | 뷰어(지시서 외 보강): `_has_msg2()` 존재 분기로 `_pos_union()`·`_radio_union()` 에 ais_msg_2 포함 — ds_006 의 Msg 2 행이 좌표·comm state 까지 화면에 나온다. `SOTDMA_MSG_TYPES` 에는 2 가 이미 있었다 |
| `src/aisint/apps/datagen_view/data.py:488-489·1189-1190` | 두 조회가 위 함수를 쓰도록 교체 |

## 검증 (완료 조건 대조)

환경: 이 Windows PC. DB 는 로컬 postgis 컨테이너(Rancher Desktop) — 세션 시작 시
내려가 있어 **Rancher Desktop 을 켰고, 재시작 정책에 묶인 다른 컨테이너들(kafka·airflow·
spark 등)도 함께 올라왔다.** 검증 후 임시 DB 만 지웠고 컨테이너는 그대로 둔다.

1. **실해역 불변** — `tests/golden/golden_check.py` 는 이 PC 에서 돌 수 없다
   (동결본 3저장소·venv 가 macOS `~/dev` 에만 있음). 또한 통합본 단독 프로브
   (`probe.py --flavor unified`)도 **변경 전 코드에서부터** `split_by_mmsi` 오류로
   실패한다(이 PC 의 kNN 산출물 문제, 이번 변경과 무관 — git stash 로 변경 전/후 모두
   동일 오류 확인). 대신 두 가지로 대체 검증했다:
   - **실해역 DB 재계산 대조**: 새 코드로 `ais_analysis_db`(지문 993,290행,
     2026-07-31)를 로드→enrich→유실→침범까지 다시 계산해 기존 v12 캐시 parquet 과
     전 열 대조 — `enriched` 989,129행×30열, `losses` 63,648행×7열, `intrusions`
     17,345행×16열 **완전 일치**. (캐시 디렉터리는 읽기만 했다)
   - **kNN 경로 비접촉**: `engines/knn` 은 `core.config/codes/preprocess/splits` 만
     임포트하며 이번 변경 파일(core/ingest 등)을 쓰지 않는다. v8 판정 코드는 한 줄도
     안 바뀌었다. **mac 에서 `golden_check.py` 를 한 번 돌려 주는 것을 권장**한다.
2. **ds_005b 임시 DB 적재** — `ais_datagen_tmp` 에 48파일 적재: 파싱 699,376행
   실패 0, 타입 합계 ✓ 일치. `verify_load.py ds_005b` — AIS 570,586행·ASM 288,292행
   **100.000% 일치** (어긋남 0). 검증 후 `DROP DATABASE ais_datagen_tmp`.
3. **Msg 2 100행 시험 manifest** — ds_005b 의 선박 440197030(부산, Msg 1 최다)의
   앞 100행을 Msg 2 로 변환(payload 첫 글자 1→2 + 체크섬 재계산, 시각 +3일 이동해
   원본과 프레임 비충돌). 적재 결과:
   - `ais_msg_2` 100행, sync_state·slot_timeout·sub_message·radio 100% 충전,
     원본 `ais_msg_1` 행과 radio·comm state·좌표 **100행 전부 동일**(SQL 조인 대조).
   - `verify_load.py msg2t` 100.000% 일치.
   - 룰엔진: `_load_sql` 로 읽어 enrich·classify — chain_kind repeat 90·switch 10,
     (마지막 프레임 제외) heard_next 75/75. **같은 100행을 Msg 1 로 두고 돌린 결과와
     판정 10개 컬럼(chain_* 6종 + ri_reason·ri_missed_count·slot_reason·is_violation)이
     100행 전부 일치** — "Msg 2 = Msg 1 과 동일 판정"의 직접 증명.
4. **엑셀** — 시험 manifest 로 `manifest_to_xlsx.py` 실행 → `AIS_02` 시트 100행,
   `ais_cs_kind`=SOTDMA·`ais_cs_sync`·`ais_cs_timeout`·`ais_cs_sub`(모두 100행 충전,
   출처 nmea) 확인.

부산물: `output/datagen/truth/ds_005b.parquet`(987,668행)가 이번 검증의 to_txt 실행으로
생겼다 — ds_005b 의 정식 정답지라 **남겨 둔다**(시험용 msg2t.parquet 은 지웠다).

## 남긴 것 / 하지 않은 것

- `output/knn/test_eval_log.jsonl` 은 건드리지 않았고 `run_test_eval.py` 도 돌리지
  않았다. 동결본 3저장소는 이 PC 에 없어 접근 자체가 없었다.
- kNN 트랙(`engines/knn`) 무변경 (EVENT9 고정, 미결정 A10 그대로).
- `LOGIC_VERSION` 13 이라 실해역 대시보드가 다음 실행에서 캐시를 한 번 재계산한다
  (결과는 위 1 에서 확인한 대로 동일).

## 할당 구간 인지 — 설계만 (지시서 §1-7, 구현은 ds_006 보고 결정)

문제: Msg 16 으로 할당된 배는 N프레임(4~7) 동안 지정 슬롯을 쓰다가, 구간이 끝나면
ITDMA(Msg 3 + 새 NSS)로 자율 모드에 재진입한다. 이 재진입 슬롯은 직전 NS 기준
SI(±0.1×NI) 밖일 수 있어, 지금의 `SLOT_RESELECT_OUT_OF_SI`(threat)와 룰베이스
`SLOT_SWITCH_*` 계열이 위반으로 오인할 수 있다.

설계(구현 없음):

1. **할당 구간 테이블** — `ais_msg_16` 에서 (dest_mmsi, 수신 frame, offset, increment)
   를 펼쳐 `assigned_windows[(mmsi, channel)] = [start_frame, end_frame]` 을 만든다.
   `end_frame` = 시작 + 할당 유지 프레임 수. 유지 수(4~7)는 규격상 수신국이 모르는
   값이므로 **ds_006 실측으로 캘리브레이션**한다(생성기 B 쪽이 쓰는 값 확인).
   증분 할당(increment>0)은 Msg 20 펼침(`fatdma_intrusions`)과 같은 방식으로 편다.
2. **위협 엔진(1차 적용 지점)** — `slot_reselect_out_of_si` 의 t0 스트림에서
   `end_frame ± 1` 프레임 안의 행을 창 통계에서 **제외**(drop 마스크, 홍수 프레임
   제외와 같은 정례). 동결 룰베이스는 손대지 않는다.
3. **룰베이스(2차, 필요 시)** — 동결 원칙에 따라 `logic.py` 는 그대로 두고,
   `rules.py` 의 refine 단계(`_refine_slot_codes`)에 `SLOT_ASSIGNED_EXIT_HOLD`
   보류 코드를 추가해 `SLOT_SWITCH_UNVERIFIED`/`SLOT_SWITCH_FIRSTLOST` 로 떨어진 행 중
   할당 구간 종료 직후 행을 재분류한다 — 위반 통계(SLOT_CHAIN_BAD)의 분자에서 빠진다.
4. **판정 순서** — 할당 구간 안의 Msg 2 는 슬롯 선택의 책임이 **기지국**에 있으므로,
   침범 판정(`intrusion_verdicts`)에서 할당 구간 점유는 '선착순' 대신 '할당 우선'으로
   보는 것이 맞다. 이것도 ds_006 의 실제 충돌 사례를 보고 결정한다.

측정 계획: ds_006 적재 후 (a) Msg 16 수신 → 해당 MMSI 의 Msg 2 첫 프레임 지연,
(b) 할당 유지 프레임 수 분포, (c) 구간 종료 후 첫 Msg 3 의 NSS 편차 분포를 뽑아
위 1 의 유지 수와 2 의 제외 창 폭을 정한다.
