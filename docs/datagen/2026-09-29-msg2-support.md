# Msg 2(할당 모드 위치 보고) 지원 — 작업 지시서 (2단계 ④, ml_all 쪽)

- 날짜: 2026-09-29
- 담당: 개발자 A (ais_integrity_ml_all, 브랜치 `feat/datagen-viewer`)
- 짝 작업: 생성기 쪽 `integrity_msg_generator/docs/refactor/2026-09-29-msg16-assigned-mode.md` (개발자 B). 생성기가 ds_006 부터
  Msg 2 를 내므로 그 전에 ml_all 이 Msg 2 를 받을 수 있어야 한다.

## 0. 한 줄 목표

Msg 2 는 Msg 1 과 **필드가 완전히 같고 Message ID 만 2** 인 위치 보고다(ITU-R M.1371-5 §3.3.6: 할당 모드에서 Class A 는
Msg 1 대신 Msg 2). 적재·룰엔진·엑셀이 Msg 2 를 Msg 1 과 같은 SOTDMA 위치 보고로 다루게 한다. **실해역 데이터(Msg 2 없음)의
결과는 바뀌면 안 된다** — 골든 테스트가 기준.

## 1. 할 일

1. **적재기** `scripts/datagen/parse_by_type.py`
   - `TYPE_SCHEMAS[2] = TYPE_SCHEMAS[1]` (sync_state·slot_timeout·sub_message 포함).
   - comm state 파싱 대상 `if msg_type in (1, 3, 4, 9, 11, 18) and "radio" in decoded` (:292 부근) 에 2 추가.
   - `schema.py` 에 `ais_msg_2` 테이블. 기존 DB(`ais_datagen_s1`)에 테이블이 없으면 만들고 있으면 그대로(멱등).
   - `load_ais_raw.py` 의 타입별 파싱 통계에 2 가 찍히는지 확인.
2. **룰엔진** `src/aisint/engines/rulebase/` — 위치 보고를 msg_type 1/3 으로 고르는 곳 전부(`data.py` 의 `_LOAD_SQL`,
   `enrich`, `logic.py` 의 SOTDMA/ITDMA 분기, `constants.py`)에 2 를 1 과 같은 SOTDMA 로 넣는다. `core/` 를 고치면 세 엔진에
   영향이 가므로 **골든 테스트 필수**: `./venv/Scripts/python.exe tests/golden/golden_check.py` 의 판정 해시가 불변.
3. **위협 엔진** `src/aisint/engines/threat/rules.py` — msg_type 2 를 1 과 같은 SOTDMA 보고로. 라벨 정의 `LABEL_EXCLUDE` 등에
   영향 없는지 확인.
4. **학습표** `scripts/datagen/build_ml_table.py` — msg_type 이 feature 라면 2 가 1 과 같은 취급인지(원-핫이면 새 열이 생김 →
   `output/datagen/ml_features.json` 재생성 필요 여부를 문서에 적는다).
5. **엑셀** `scripts/datagen/manifest_to_xlsx.py` — `SOTDMA_TYPES` 에 2 추가(`AIS_02` 시트는 자동). `COLUMN_DOCS` 는 그대로.
6. **verify_load.py** — AIS 대조가 Msg 1·3 만 보면 2 도 넣는다.
7. **할당 구간 인지(2차, 선택)** — Msg 16(`ais_msg_16`, dest_mmsi)을 받은 배는 이후 N프레임(4~7)이 할당 구간이다. 룰엔진이
   그 구간 끝의 ITDMA 재진입(Msg 3 + 새 NSS)을 "슬롯 재선택 위반"으로 잡지 않게 할 방법을 **설계만** 적는다(구현은 ds_006 을
   보고 결정).

## 2. 검증 = 완료 조건

- 골든 테스트 통과(실해역 판정 해시 불변).
- ds_005b 를 **임시 DB**(`AIS_DB_NAME=ais_datagen_tmp`, 끝나면 삭제)에 적재해 100% 일치 — Msg 2 가 없어도 회귀가 없음을 확인.
- Msg 2 가 든 작은 시험 manifest(개발자 A 가 Msg 1 행의 nmea 를 Msg 2 로 바꿔 만든 100행짜리)로 적재 → `ais_msg_2` 에 들어가고
  comm state 열이 채워짐 → 룰엔진이 그 행을 SOTDMA 보고로 판정(timeout 순환·RI 규칙 적용)함을 단위 테스트로.
- 엑셀 `AIS_02` 시트에 `ais_cs_*` 열이 채워짐.
- 커밋은 (a) 적재 (b) 룰·위협 엔진 + 골든 (c) 엑셀·verify 로 나누고, 변경 정리를 `docs/datagen/2026-09-29-msg2-CHANGES.md` 에
  파일:줄로 적는다.

## 3. 하지 않는 것

- `output/knn/test_eval_log.jsonl`(채점 원장)은 건드리지 않는다. `run_test_eval.py` 를 돌리지 않는다.
- kNN 트랙(`engines/knn`)은 이번 범위 밖(EVENT9 고정, 미결정 A10).
- 동결본 세 저장소는 읽기만.
