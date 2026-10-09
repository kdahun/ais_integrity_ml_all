# 코드 재정의 1 (29 → 15) — 실행 안내 (개발자 A1)

지시서 `2026-10-09-code-redesign-spec-A1.md` · 변경 정리 `2026-10-09-code-redesign-CHANGES.md`.
모든 명령은 저장소 루트, Windows 작업 PC 기준(`./venv/Scripts/python.exe`). DB 접속은 `.env.local`(README "설정").

## 0. 무엇이 어디에

| 것 | 파일 |
|---|---|
| 15코드 룰·속성 열·문턱 | `src/aisint/engines/threat/rules.py` (`CODES`·`ATTR_COLS`·`THRESHOLDS`·`detect_all`) |
| 위협 배정·잠정 코드·학습 코드 목록 | `src/aisint/risk/threats.py` (`ml_codes()` = 15코드, `PROVISIONAL_CODES` = ON_LAND·CH_ALTERNATION_FAIL) |
| 생성기 라벨 → 15코드+속성 별칭 | `scripts/datagen/label_alias.py` (`LABEL_TO_CODE`·`truth_frame`) — 옛 29코드 이름은 여기에만 |
| feature 사전·코드별 손 목록·kNN 공통 | `scripts/datagen/ml_features.py` (`FEATURES` 148 · `XGB_PER_CODE` 15 · `KNN_COMMON` 67) |
| 학습표(정답 15코드+속성 · 룰 15코드+속성 · code_primary · ENV_LOSS 정답 창 · 동결 룰베이스 참고 열) | `scripts/datagen/build_ml_table.py` |
| 채점(코드·kind 별 F1) | `scripts/datagen/score_threat.py --table ml_table_ds011` |
| 문턱 출처 감사 | `scripts/datagen/audit_thresholds.py` |

## 1. 생성 벌 표 만들기 (ds_008 · ds_011 — 옛 벌, 별칭 적용)

동결 룰베이스 산출(`output/datagen/rules_ds008`·`rules_ds011`)은 어젯밤 것을 그대로 쓴다(참고 열 `y_rule__<EVENT9>`·`hold_*`).
생성기 manifest(`../integrity_msg_generator/out/<벌>.manifest.jsonl.gz`)가 있으면 ENV_LOSS 정답 창(`truth_env_loss_n`)이 붙는다.

```powershell
./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --name ds008 --truth ds_008 --since "2020-03-13 09:00" --until "2020-03-14 09:00" --role eval --groups output/datagen/ship_groups.json
./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --name ds011 --truth ds_011 --since "2020-03-16 09:00" --until "2020-03-17 09:00" --role eval --groups output/datagen/ship_groups.json
```

표 한 벌 ≈ 5분(조회 30 s · 룰 70 s · feature 60 s · manifest 60 s). 산출 `output/datagen/ml_table_<이름>.parquet` + `.meta.json`
(meta 에 `truth_kinds`·`rule_kinds`·`excluded_ghost_rows`). `ml_features_percode.json` 은 15코드 정의로 새로 써진다 — 어젯밤 29코드
`selection` 블록은 코드 목록이 달라 버려진다(A2 가 다시 고른다).

학습표(ds_012~015, 개발자 B 산출)를 만들 때도 같은 명령에 `--role train` 과 그 벌의 구간·정답지 이름만 바꾼다.

## 2. 채점 — 코드·kind 별 F1

```powershell
./venv/Scripts/python.exe scripts/datagen/score_threat.py --table ml_table_ds008 --out output/datagen/score_threat_ds008.json
./venv/Scripts/python.exe scripts/datagen/score_threat.py --table ml_table_ds011 --out output/datagen/score_threat_ds011.json
```

kind 줄은 그 kind 로 판정·라벨된 행끼리. REPORT_RATE_SLOW 의 ENV_LOSS·UNKNOWN 은 위반이 아니라 kind 열끼리만 대조.
옛 벌 정답지는 읽을 때 두 가지를 보정한다(`build_ml_table.truth_labels`): TIMEOUT_NOT_DECREMENTED 의 쌍 앞 행(참값) 라벨 떼기 ·
INTERROGATION_FLOOD 의 응답 행 라벨 떼기 — 새 정의(결정 문서 §2·코디네이터 ⑨)에 맞춘 것이고 ds_012~ 는 B 가 생성기에서 그렇게 낸다.

## 3. 실해역 (부산 site 1, DB 전 기간)

```powershell
./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --real --name real --rules-dir output/datagen/rules_real
```

VDO 가 없어 `SPOOF_BASE_STATION` 은 "대조 불가"(`rule_sbs_basis = VDO_NA`)로만 표시된다(세기·내용 feature 는 계산). ais_msg_16·22 가
없어 Msg 16·22 feature 는 결측. 코드별 배·행 수는 stdout 과 meta(`positives_rule`·`mmsi_rule`·`rule_kinds`).

## 4. 문턱 감사

```powershell
./venv/Scripts/python.exe scripts/datagen/audit_thresholds.py --tables ds008,ds011
```

THRESHOLDS 와 출처 표(SOURCES)가 어긋나면 멈추고, 출처 종류에 "실해역" 이 있으면 종료코드 2. 표는 stdout 마크다운(CHANGES §문턱).

## 5. 불변 확인

```powershell
git diff --stat 34e5993 -- src/aisint/engines/knn src/aisint/core src/aisint/engines/rulebase src/aisint/engines/xgb homes/realsea output/knn/test_eval_log.jsonl
```
비어 있어야 한다. 골든 테스트 본체(`tests/golden/golden_check.py`)는 동결본 venv 가 mac 에만 있어 이 PC 에서는 못 돌린다 —
mac 에서 1회(이전 세션 정례).

## 6. A2 가 이어받을 것

- `ml_table_train` 은 ds_012~015 가 적재된 뒤 `build_ml_table --role train` 4벌 → `merge_ml_tables.py`. 학습 목표 = `cfg["codes"]` 15개,
  정답 `y_truth__<코드>`(속성 `truth_<kind>`), 룰 `y_rule__<코드>`(속성 `rule_<kind>`, `code_primary`). hold 행은 빼지 않는다(HOLD_GROUP 은
  참고 열 이름용으로만 남음 — compare_models·cv_eval 의 `MF.HOLD_GROUP.get(c)` 는 15코드에 대해 None).
- 갈래별 채점은 `score_threat.py --table` 의 kind 줄 방식(`truth_<kind>` ↔ 예측 kind)을 그대로 쓰면 된다.
- 콘솔(`apps/console/risk.py`)·위험 지도는 `ml_codes()` 15코드를 읽지만 예측 parquet(`pred_*`)·`risk_map_*` 는 아직 29코드 산출이다 —
  재예측 전까지 "없는 코드 0 채움" 경로로 뜬다.
