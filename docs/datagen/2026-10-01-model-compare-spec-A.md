# 룰·XGBoost·kNN 성능 비교 — 두 버전(생성기 정답 / 룰 판정) 학습 + 콘솔 탭 (개발자 A)

- 날짜: 2026-10-01
- 브랜치: `feat/datagen-viewer` 에 이어서 (HEAD 9de5c97)
- 담당: 개발자 A (ais_integrity_ml_all)
- 짝 작업: 개발자 B 가 ds_008(평가용)을 만든다(`integrity_msg_generator/docs/refactor/2026-10-01-ds008-spec-B.md`).
- 사용자 확인(2026-10-01, interview): 아래 §0~§1 이 사용자가 "네" 한 내용이다. 바꿔야 하면 코디네이터에게 묻는다.

## 0. 한 줄 목표

위협 엔진 19코드를 XGBoost·kNN 이 배우게 하고, **정답 종류가 다른 두 버전**으로 학습해, 판정 콘솔(:8765) PCA 화면에
**"모델 성능" 탭**을 붙여 두 버전 각각의 PCA 지도와 19코드별 룰·XGBoost·kNN 지표를 보여 준다.

## 1. 사용자가 확정한 것

| 항목 | 값 |
|---|---|
| 학습 데이터 | **ds_007 하나** (`ais_datagen_s1`, KST 2020-03-12 09:00 ~ 03-13 09:00, site 1) |
| 평가 데이터 | **ds_008 하나** (개발자 B 가 생성, KST 03-13 09:00 ~ 03-14 09:00). 학습에 절대 쓰지 않는다 |
| 학습 대상 코드 | 위협 엔진 **19코드** 전부 (`engines/threat/rules.py` `CODES`) |
| 버전 G | **생성기 정답**(`output/datagen/truth/ds_007.parquet` 의 `anomaly_types`, 별칭 적용)을 정답으로 학습 |
| 버전 R | **룰 판정**(위협 엔진이 ds_007 에 낸 19코드 판정)을 정답으로 학습 — 지금 `train_ml.py` 방식 |
| 채점 기준 | 두 버전 모두 ds_008 **생성기 정답**. 룰도 같은 기준으로 채점 |
| 룰 문턱 | 지금 값(9de5c97) **고정**. ds_008 을 보고 바꾸지 않는다 |
| feature | XGBoost = **코드마다 따로**, kNN = **19코드 공통 하나**. 두 버전은 같은 feature 를 쓴다(정답 종류만 다르게) |
| 지표 | 정확도·정밀도·재현율·F1 (메시지 단위, 수신 행 기준). 정확도는 참고용임을 화면에 적는다(위반이 드물어 늘 높음) |
| 실행 | 개발자는 코드·명령·작은 범위 동작 확인까지. **본 학습 4개(2버전×2모델)와 ds_008 평가는 사용자가 직접 돌린다** |

## 2. 할 일

### (a) feature 정의 — 문서 먼저
1. `docs/datagen/2026-10-01-model-features.md` 에 **코드별 feature 표**를 쓴다: XGBoost 19코드 각각의 feature 목록과 그
   feature 가 그 코드에 왜 필요한지 한 줄씩, kNN 공통 feature 목록. 지금 `build_ml_table.py` 의 feature 를 출발점으로,
   19코드 중 새 사칭·무허가 11라벨이 판정에 쓰는 물리량(같은 프레임 두 위치 거리, 앵커 거리, RSSI 잔차 창 평균, AIS↔ASM
   잔차 차, Msg 5 필드 변동 수·MID–호출부호 일치, 기지국 형식 MMSI·화이트리스트 여부, VDO 짝 유무, Msg 4 없는 Msg 20 등)을
   feature 로 옮긴다.
2. **금지 feature** (CLAUDE.md 불변 규칙): mmsi 자체, 룰엔진·위협 엔진 판정값(19코드 열·`ri_reason`·`is_violation` 등),
   정답지 열(`truth_*`·`anomaly_types`·`vessel_labels`·`vessel_profile`·`split`). `dt_next` 계열 전방 feature 는 합법이나
   문서에 "후행 증거 도착 후 확정"으로 표시. 금지 열이 feature 에 섞이면 실패하는 **검사 함수**를 만든다.

### (b) 학습표
3. `build_ml_table.py` 를 19코드·새 feature 로 확장: `--since/--until` 로 ds_007·ds_008 표를 따로 만든다
   (`output/datagen/ml_table_ds007.parquet`, `ml_table_ds008.parquet`). 정답 열 두 벌을 같이 둔다:
   `y_truth__<CODE>`(생성기 정답) · `y_rule__<CODE>`(위협 엔진 판정). 표의 키·행 수·코드별 양성 수를 출력.
4. 분할: ds_007 안에서 **MMSI 단위** train/valid(조기 종료·문턱 선택용). 같은 배가 둘에 동시에 있으면 안 된다.
   hold 행 규칙(해당 규칙군 코드의 학습·평가에서 제외)은 위협 엔진 코드에도 같은 뜻이 있으면 따르고, 없으면 없다고 적는다.

### (c) XGBoost 두 버전
5. `train_ml.py` 에 `--target truth|rule` 과 `--out` 을 받게 한다. 코드마다 모델 1개, 코드별 feature 목록은 (a) 문서를
   그대로 읽는 설정 파일(`output/datagen/ml_features_percode.json`)에서. 산출물: `output/datagen/models_G/`·`models_R/`.
   양성이 너무 적어 학습 불가한 코드는 건너뛰고 이유를 기록한다(표에는 "학습 불가"로).

### (d) kNN 두 버전
6. 생성 데이터용 kNN **홈을 새로** 만든다: `output/knn/homes/datagen_G`, `datagen_R`. **`homes/realsea`·
   `output/knn/test_eval_log.jsonl` 은 절대 건드리지 않는다.** 엔진 본체(`engines/knn/*`)는 고치지 말고 홈 설정·adapter·
   스크립트로 19코드를 붙인다. 엔진 본체를 고쳐야만 된다면 코디네이터에게 먼저 묻는다(골든 테스트 영향).
7. 각 홈에서 PCA 지도 데이터(`run_cluster.py` 가 만드는 `dossiers.json` 의 `map`)가 생기게 한다 — 점 색은 그 버전 kNN 의
   ds_008 판정.

### (e) 채점
8. `scripts/datagen/compare_models.py`(신규): ds_008 에서 룰·XGBoost·kNN 을 버전마다 채점해
   `output/datagen/model_compare.json` 하나로 낸다. 구조: `{version: G|R, model: rule|xgb|knn, code, n_true, n_pred, tp, fp, fn, tn,
   accuracy, precision, recall, f1}`. 룰 행은 두 버전에 같은 값으로 들어간다. 생성 시각·학습/평가 데이터 구간·커밋 해시를
   메타로 넣는다.

### (f) 콘솔 탭
9. `src/aisint/apps/console` 에 **"모델 성능" 탭**: 버전 G/R 전환, 버전마다 (1) PCA 지도 — 기존 지도 그리기 코드를 재사용해
   해당 홈의 지도를 그린다 (2) 19코드 × (룰·XGBoost·kNN) × 4지표 표, F1 이 가장 높은 칸 강조, "학습 불가" 표시,
   정확도 참고용 안내. API 는 `GET /api/compare?version=G|R`, `GET /api/map?home=datagen_G|datagen_R&method=pca` 처럼
   기존 지도 API 에 홈 선택을 더한다. **기존 탭·실해역 지도 동작은 바뀌면 안 된다.**
10. `model_compare.json` 이나 홈이 없으면 탭이 "아직 학습·평가 전 — 아래 명령을 실행하세요"와 명령을 보여 준다.

### (g) 실행 안내
11. `docs/datagen/2026-10-01-model-compare-RUN.md`: 사용자가 직접 칠 명령을 순서대로(ds_008 적재 → 학습표 두 개 → XGBoost
    G·R → kNN G·R → 채점 → 콘솔 띄우기), 각 명령이 하는 일 한 줄·예상 시간·결과 파일. Windows 기준 명령
    (`./venv/Scripts/python.exe`, `AIS_DB_HOST=192.168.50.9` — WSL Postgres 가 localhost 를 가로채는 문제 우회).

## 3. 검증 = 완료 조건 (개발자가 직접 확인)

- 금지 feature 검사 통과(두 버전·두 모델).
- **작은 범위 스모크**: ds_007 2시간·ds_008 2시간 구간으로 전 과정(표 → 4모델 → 채점 → 탭)을 끝까지 돌려 탭에 숫자가
  뜨는 것을 확인(스크린샷 대신 API 응답 JSON 일부를 보고에). 본 학습(24시간)은 돌리지 않는다 — 사용자 몫.
- 스모크 결과가 상식에 맞는지: 룰 F1 이 9de5c97 의 ds_007 값과 같은 급인지(ds_008 2시간이라 차이 허용), 버전 R XGBoost 가
  룰 판정을 잘 따라 하는지(룰 대비 일치율), 버전 G 의 양성 수가 정답지 양성 수와 맞는지.
- 기존 콘솔 기능 회귀 없음: 실해역 홈으로 `/api/state`·`/api/map` 응답이 변경 전과 같다.
- 골든 테스트는 이 PC 에서 불가(동결본 없음) — core·engines/knn·rulebase 본체 diff 0줄을 확인해 적는다.
- `output/knn/test_eval_log.jsonl` 해시 불변, `homes/realsea` 파일 mtime 불변.

## 4. 하지 않는 것

- 본 학습·ds_008 본 평가 실행(사용자 몫). 룰 문턱 변경. 생성기 저장소 수정.
- 실해역 kNN 홈·채점 원장·`run_test_eval.py`. 동결본 세 저장소(읽기만).
- `risk/score.py` 점수 구현, 배별 신호세기 편차.

## 5. 보고

단계마다 커밋하고 `send --type status` 한 줄. 마지막 `worker_done` 보고는 **사용자가 읽는다 — 한국어로**:
(1) 단계별로 무엇을 어떻게 했는지 파일:줄·커밋 (2) 코드별 feature 표 요약과 학습 불가 코드 (3) 스모크 결과 표 (4) 사용자가
칠 명령 요약 (5) 확인하지 못한 것과 임의로 정한 값. 같은 내용을 `docs/datagen/2026-10-01-model-compare-CHANGES.md` 에.
