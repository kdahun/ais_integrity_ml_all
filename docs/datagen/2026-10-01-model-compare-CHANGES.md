# 룰·XGBoost·kNN 두 버전 비교 + 콘솔 "모델 성능" 탭 — 변경 정리 (개발자 A)

- 날짜: 2026-10-01 · 브랜치 `feat/datagen-viewer` · 지시서 `docs/datagen/2026-10-01-model-compare-spec-A.md`
- 함께: feature 정의 `docs/datagen/2026-10-01-model-features.md` · 실행 순서 `docs/datagen/2026-10-01-model-compare-RUN.md`
- 커밋: (a)(b) `7b9b371` · 배 무리 A/B/F `26e5e87` · (c) `474dee4` · (d) `f012d80` · (e) `83e5389` · (f) `3df29fe` ·
  feature 문서 보강 `97e1dc6` · 실행 안내·이 문서 (마지막 커밋)

한 줄 요약 — 위협 엔진 19코드를 XGBoost(코드별 feature)·kNN(공통 feature)이 **생성기 정답(G)** 과 **룰 판정(R)** 두 버전으로
배우고, ds_008 생성기 정답으로 룰과 함께 채점해 콘솔 탭에 보여 주는 길을 끝까지 깔았다. 2시간 스모크로 전 과정(표 → 4모델
→ 채점 → 탭 API)이 52초에 끝까지 도는 것을 확인했고, **본 학습(24시간)과 ds_008 본 평가는 돌리지 않았다**(사용자 몫).

---

## 1. 단계별로 무엇을 어떻게 했나 (파일:줄)

### (a) feature 정의 — `7b9b371`, 보강 `97e1dc6`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/ml_features.py:46` `FEATURES` | feature 65개 사전(묶음·뜻, † log1p, ▶ 전방) |
| `ml_features.py:128` `XGB_PER_CODE` | 19코드 각각의 feature 목록 + 그 코드에 왜 필요한지 한 줄씩 |
| `ml_features.py:305` `KNN_COMMON` | kNN 19코드 공통 36개 |
| `ml_features.py:316-350` `FORBIDDEN_*`·`check_features` | 금지 검사 — 금지 열 또는 사전 밖 열이면 `ValueError` |
| `ml_features.py:352-379` | 설정 `output/datagen/ml_features_percode.json` 쓰기·읽기(읽을 때 다시 검사) |
| `ml_features.py:381` `doc_tables` | 문서 표 = `--doc` 출력(문서·설정·학습이 한 원천) |
| `ml_features.py:434` `legacy_threat_frame` | 예전 `build_ml_table.add_threat_features` 계산 본체를 주석째 옮김 — 예전 표 출력 동일(아래 §4) |
| `ml_features.py:559` `compute` | 수신소 1 VDM 전 메시지 행의 feature 계산 |
| `docs/datagen/2026-10-01-model-features.md` | 목적·원칙·금지·전방 표시·hold·정답 열 + 코디네이터 규칙 2개(기지국 MMSI 값 금지, 배 무리 A/B/F) + 표 |

### (b) 학습표 — `7b9b371`, `26e5e87`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/build_ml_table.py:286` `load_window` | threat 조회 SQL 을 바깥에서 구간으로 감싸 읽음(엔진 `data.py` 무변경). 하루 표 32초 |
| `build_ml_table.py:321` `truth_labels` | `y_truth__<CODE>` — `score_threat.CODE_TO_CRITERION`·별칭·정확 일치 |
| `build_ml_table.py:348` `mmsi_groups` | 두 벌 공유 MMSI 를 A/B 로(해시 순서·희귀 라벨 층화), 한 벌에만 있으면 F |
| `build_ml_table.py:406` `split_mmsi` | A+F 안에서 MMSI 단위 train/valid(기본 valid 25%), G·R 라벨을 함께 층으로 써 두 버전이 같은 분할 |
| `build_ml_table.py:430` `main_threat19` | `--name/--truth/--role/--group-runs/--keep-groups/--valid-share`. 룰 판정은 무리 나누기 전 구간 전체(전 수신소·VDO)에 `detect_all`. 키·행 수·무리별·코드별 양성 수 출력, `.meta.json` |
| `build_ml_table.py:222` `add_threat_features` | 본체를 `legacy_threat_frame` 호출로 — `--name` 없이 부르면 예전 표 그대로 |

### (c) XGBoost 두 버전 — `474dee4`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/train_ml.py:169` `main_versioned` | `--target truth|rule` `--out`. 코드마다 모델 1개, 학습 직전 금지 검사, train 양성 `--min-pos`(기본 30) 미만은 "학습 불가"+이유, valid 양성 0이면 100라운드·임계 0.5 고정(기록). 산출 `models_G|R/<코드>.json`·`report.json`(커밋·표 메타 포함) |
| `train_ml.py:150` `safe_name` | `SPOOF_BASE_STATION:FOREIGN` → `SPOOF_BASE_STATION__FOREIGN.json`(Windows 파일 이름에 `:` 불가) |

### (d) kNN 두 버전 — `f012d80`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/train_knn.py:111` `train` | 홈 `output/knn/homes/datagen_G|R`. 같은 `Preprocessor`·`NearestNeighbors(k=7)`·거리 가중 투표. 참조 = 코드당 train 양성 ≤5천 ∪ 정상 ≤6만, 임계 = valid F1 최대, 게이트 = valid 정상 거리 p99. `reference.joblib` 형식은 엔진 그대로 |
| `train_knn.py:64` `load_engine` | 홈 경로로 `classify.Engine` 객체를 채움 — 판정은 엔진의 `judge` 그대로 |
| `train_knn.py:194` `build_map` | 평가표 판정 → Unknown DBSCAN(`cluster._auto_dbscan`) → `cluster._build_map` 그대로 → `data/dossiers/dossiers.json`(PCA·커널PCA·Isomap·t-SNE). 점 색 = 그 버전 kNN 의 ds_008 판정 |
| `train_knn.py:58` `home_dir` | 홈 이름은 `datagen_G`·`datagen_R` 만 허용 — 실해역 홈 보호 |

**엔진 본체를 고치지 않은 이유·방법**: `engines/knn` 의 학습 경로(`reference.build`·`percode`·`cluster.fill_warehouse`)는
EVENT9(룰베이스 9코드)를 곳곳에 박아 두었지만, 판정(`Engine.judge`)과 지도(`_build_map`)는 코드 목록을 `label_cols` 로만
본다. 그래서 학습 경로만 스크립트가 같은 방식으로 대신하고 나머지는 엔진 함수를 그대로 불렀다. 코디네이터에게 물을
일(엔진 수정)은 생기지 않았다.

### (e) 채점 — `83e5389`

| 파일:줄 | 내용 |
|---|---|
| `scripts/datagen/compare_models.py:102` `main` | 평가표에서 버전마다 룰·XGBoost·kNN → `{version, model, code, n_true, n_pred, tp, fp, fn, tn, accuracy, precision, recall, f1}` + `trained`·`reason`. 룰 행은 두 버전 같은 값. 메타: 생성 시각·학습/평가 구간·무리·커밋(+작업 중 변경 여부)·kNN Unknown 비율 |
| 같은 파일 | `fidelity` — 버전 R 예측 vs 룰 판정 F1·일치율 / `known_bad` — 생성기 `ds_008.known_bad_labels.json` 의 수신 행을 뺀 SPOOF_TELEPORT 참고 점수(코디네이터 요청) |

### (f) 콘솔 탭 — `3df29fe`

| 파일:줄 | 내용 |
|---|---|
| `src/aisint/apps/console/app.py:65-100` | `DATAGEN_HOMES`·`COMPARE_JSON`·`RUN_COMMANDS`(학습 전 화면에 보여 줄 명령)·홈 검증 |
| `app.py:128` `cluster_map` | `GET /api/map?home=datagen_G|R&method=…` — `home` 없으면 예전과 바이트 동일 |
| `app.py:159` `compare` | `GET /api/compare?version=G|R` — 없으면 `{"ready": false, "message": "아직 학습·평가 전 — 아래 명령을 실행하세요", "commands": […]}` |
| `static/index.html:478` `showCompare` · `:540` `drawCompareMap` | 위쪽 "📊 모델 성능" 단추. 버전 G/R 전환, 그 홈의 지도(기존 `drawMap`·`renderAxes` 재사용, 투영 4방식), 19코드 × 3모델 × (정확도*·정밀도·재현율·F1) 표, F1 최고 칸 강조, "학습 불가 — 이유", 정확도 참고용 안내, 버전 R 룰 따라 하기 표, 알려진 결함 참고 줄 |
| `static/index.html:270` | 실해역 지도로 돌아갈 때 탭의 범례 상태를 끌고 오지 않게(`CATON_SRC`) — 기존 동작 보존용 한 줄 |

### (g) 실행 안내

`docs/datagen/2026-10-01-model-compare-RUN.md` — 환경변수 → (적재 완료) → 표 두 개 → XGBoost G·R → kNN G·R → 채점 → 콘솔,
각 명령의 하는 일·시간·결과 파일, 2시간 맛보기.

### ds_008 적재 (코디네이터 '진행' 후)

`load_datagen.ps1 ds_008 -SkipGenVerify` — **관문 A(생성기 verify.py)를 건너뛰었다.** 이유: verify.py 가 1건 실패
("국마다 시점의 70% 이상이 |잔차| ≥ 4 dB — 미달 1국 {440101990: 0.4}"). 생성기 CHANGES 'ds_008(평가용)' 절에 알려진 한계
(440101990 순간이동 끝 Msg 5 의 묵은 라벨, 시드 유지 결정)로 기록된 것이라 코디네이터가 건너뛰기를 승인했다. 관문 B
(verify_load)는 그대로 — **AIS 507,949행·ASM 244,133행 100% 일치**. 유실 674,507행(WEAK 94.9%·DESTROYED 3.0%·CAPTURED 2.1%).
DB `ais_datagen_s1` 에 KST 03-13 09:00 ~ 03-14 09:00, ds_007 구간은 건드리지 않았다.

---

## 2. feature 표 요약 · 학습 불가 코드

- 사전 65개(묶음: 메시지 11 · 기지국 8 · 점유 4 · 출현 3 · 위치 8 · 세기 9 · 정적 5 · 채널 4 · 통신상태 8 · 주기 5).
- XGBoost 코드별 5~13개 — 무허가 넷은 메시지 종류 × MMSI 형식(+Msg 4 건수·Msg 20 프레임 수), 기지국 사칭은 VDO 시각 차·
  화이트리스트·등록 좌표 거리·예약 배치 비율, 복제·순간이동은 같은 프레임 폭·연속 갈라짐·앵커 거리·함축 속도, 위치 사칭은
  잔차 창 평균·유의성, 정적 정보는 MID–호출부호·필드 가짓수, 채널은 한 채널 연속 길이, 나머지 기존 분포 축. 전체 표는 feature 문서.
- kNN 공통 36개 — 코드별 핵심 축 하나씩 + 메시지 종류·형식. 전방 feature(`dt_next`)는 XGBoost `RI_DIST_BAD` 에만.
- **AIS↔ASM 잔차 차는 넣지 않았다** — 이 물리량의 라벨 `SPOOF_ASM_RSSI` 는 ASM 행 라벨이라 19코드 밖이다.
- **학습 불가가 확실한 코드: `GHOST_FLEET`** — ds_007 의 유령 선박 2,118행은 **전부 수신소 2** 에서만 들려 수신소 1 학습표 양성이
  0 이다. 그런데 ds_008 은 수신소 1 에 유령 선박이 들린다(2시간 조각만 198행) — 룰만 채점되고 ML 은 "학습 불가"로 남는다.
- 그 밖에 24시간 표에서 학습 불가가 될 코드는 본 실행에서 정해진다(기준: train 양성 < 30행). ds_007 하루 전체(무리 나누기 전)
  양성은 가장 적은 `SPOOF_TELEPORT` 580행·`SPOOF_BASE_STATION:FOREIGN` 671행 수준이라 A+F 로 줄어도 30행은 넘을 것으로 본다.

## 3. 스모크 결과 (ds_007 03-12 09:00~11:00 학습 · ds_008 03-13 09:00~11:00 평가, `--min-pos 10`)

전 과정 52초. 정답지 조인 100%(두 표). 표: 학습 21,219행(A+F, MMSI train 80·valid 28), 평가 17,089행(B+F, MMSI 128).
2시간 조각은 코드마다 배가 1~3척이라 **점수는 의미가 없고 경로 확인용**이다.

| 코드 | 평가 정답 행 | 룰 F1 | G xgb | G knn | R xgb | R knn |
|---|---|---|---|---|---|---|
| UNAUTH_BASE_STATION | 130 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| UNAUTH_ASSIGNMENT | 68 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| UNAUTH_CHANNEL_MGMT | 3 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| GHOST_FLEET | 198 | 88.8 | 학습 불가 | 학습 불가 | 학습 불가 | 학습 불가 |
| SPOOF_POSITION_RSSI | 132 | 90.5 | 학습 불가 | 학습 불가 | 학습 불가 | 학습 불가 |
| SLOT_RESELECT_OUT_OF_SI | 23 | 35.7 | 24.2 | 0.0 | 0.0 | 0.0 |
| SLOT_SYNC_OFFSET_DIST | 11 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| TIMEOUT_DIST_BAD | 8 | 0.0 | 0.1 | 0.0 | 0.0 | 0.0 |
| RI_DIST_BAD | 361 | 3.0 | 0.0 | 0.0 | 2.6 | 0.0 |
| CH_ALTERNATION_FAIL | 18 | 0.0 | 15.9 | 0.0 | 14.8 | 0.0 |
| (나머지 9코드) | 0 | — | — | — | — | — |

상식 점검:

- **룰 F1 이 9de5c97 와 같은 급인가** — ds_007 **하루 전체**로 새 표를 만들어 대조했다(검증용, 결과 파일은 지움). 사칭·무허가 10라벨(위협 엔진 쪽)은
  수신소 1 에만 있어 판정 수가 `score_threat_ds007.json`(전 수신소)과 **똑같고**(예: UNAUTH_BASE_STATION 773, SPOOF_CLONE 1,819,
  SPOOF_POSITION_RSSI 648) F1 도 같다(8개 100, SPOOF_POSITION_RSSI 85.7, SPOOF_TELEPORT 92.3). 수신소 2 에도 행이 있는 기존 코드는
  수신소 1 F1 이 9de5c97 전 수신소 값과 ±3.3%p 안(RI_DIST_BAD 91.5→90.7, ON_LAND 98.3→97.9, TIMEOUT_DIST_BAD 48.7→45.4,
  INTERROGATION_FLOOD 90.8→93.3).
  ds_008 2시간 조각의 낮은 RI_DIST_BAD(3%)는 조각 효과로 확인했다 — 정답 배 2척 중 413564860 은 73분에 93행만 들려(유실) 들린
  간격으로는 과속이 안 보이고(공칭 절반 미만 비율 0), 440014910 은 10:01 에 처음 들려 60건 중심창이 덜 찼다.
- **버전 R XGBoost 가 룰을 따라 하나** (평가 2시간, 예측 vs 룰 판정 F1): UNAUTH 셋 100 · RI_DIST_BAD **96.1**(kNN 77.3) ·
  INTERROGATION_FLOOD 0(룰 12행 vs 예측 3행 — 학습 조각에 배가 적다).
- **버전 G 양성 수 = 정답지 양성 수인가** — `y_truth__` 는 `score_threat` 와 같은 식(정확 일치·별칭)이고, ds_007 하루 표의 수신소 1
  정답 양성이 정답지와 같다(예: UNAUTH_BASE_STATION 773 = 773, SPOOF_CLONE 1,819 = 1,819).
- 탭 API 응답(스모크, 일부):

```json
GET /api/compare?version=G →
{"ready": true, "map_ready": true, "rows": [57개 = 19코드×3모델], "meta": {"eval": {"table": "ml_table_smoke008.parquet",
 "rows": 17089, "since": "2020-03-13 09:00", "until": "2020-03-13 11:00", "truth": "ds_008", "groups": ["B","F"]}, …}}
 {"version":"G","model":"knn","code":"UNAUTH_ASSIGNMENT","trained":true,"n_true":68,"n_pred":68,"tp":68,"fp":0,"fn":0,
  "tn":17021,"accuracy":1.0,"precision":1.0,"recall":1.0,"f1":1.0}
GET /api/compare?version=R → "fidelity": [24개] {"model":"xgb","code":"UNAUTH_BASE_STATION","f1_vs_rule":1.0,"agree_rate":1.0,…}
GET /api/map?home=datagen_G&method=pca → map.judged {"NORMAL":400,"UNAUTH_BASE_STATION":51,"UNAUTH_ASSIGNMENT":21,…}
GET /api/map?home=../realsea → 422 · GET /api/compare?version=X → 422
```

- 탭 그리기 함수(`compareTable`·`fidelityTable`·`knownBad`)를 Node 에서 위 응답으로 실행 — 두 버전 모두 예외·`undefined`·`NaN` 없음.
  지도 캔버스는 실제 브라우저로 못 봤다(§5).
- 스모크 산출물은 **output 에서 치웠다**(세션 임시 폴더로 옮김) — 탭이 "아직 학습·평가 전"에서 시작해 사용자가 직접 채우도록.
  RUN 문서 마지막 절의 명령 7개로 1분이면 다시 만든다.

## 4. 회귀·불변 확인

| 확인 | 결과 |
|---|---|
| 금지 feature 검사 | 설정·계산·학습 직전 모두 통과. 설정 JSON 에 `y_rule__SPOOF_CLONE`·`mmsi` 를 일부러 넣으면 `train_ml.py`·`train_knn.py` 둘 다 쓰기 전에 `ValueError` 로 멈춤(확인 후 원복) |
| 예전 학습표 경로 | 옮기기 전 `add_threat_features`(HEAD 판)와 옮긴 뒤를 같은 입력(36,549행)에 돌려 `assert_frame_equal` 통과 |
| 실해역 콘솔 | realsea 홈으로 띄워 `/api/state`·`/api/map`(pca·kpca·isomap·tsne) 응답이 변경 전과 **바이트 동일** |
| 채점 원장 | `output/knn/test_eval_log.jsonl` sha256 불변 |
| `homes/realsea` | 22개 파일 mtime·크기 불변 |
| 엔진 본체 | `git diff bd7f508 -- src/aisint/core src/aisint/engines/knn src/aisint/engines/rulebase src/aisint/engines/threat src/aisint/contract.py tests/golden` = **0줄** |
| 골든 테스트 | 이 PC 불가(동결본 없음) — 위 diff 0줄로 대신. mac 에서 `golden_check.py` 한 번 권장 |
| `run_test_eval.py` | 실행하지 않음 |

## 5. 확인하지 못한 것 · 임의로 정한 값

### 확인하지 못한 것

1. **본 학습(24시간 4모델)·ds_008 본 평가** — 지시대로 돌리지 않았다. 그래서 24시간 기준 학습 불가 코드·실제 F1·소요 시간은 모른다
   (RUN 문서의 kNN·채점 시간은 추정).
2. **탭 지도 캔버스의 실제 브라우저 표시** — 브라우저 자동화 창이 이 PC 의 127.0.0.1 서버에 닿지 않았다(오류 페이지). 지도는
   기존 `drawMap` 을 그대로 부르고 API 응답 형식이 실해역 지도와 같은 것까지만 확인했다.
3. **SPOOF_TELEPORT 알려진 결함 제외 점수** — 2시간 조각에 해당 행이 0 이라 계산 경로를 실데이터로 못 탔다.
4. **골든 테스트 본체** — 이 PC 에 동결본 없음.

### 임의로 정한 값

| 값 | 정한 것 | 근거 |
|---|---|---|
| 표의 행 | 수신소 1 **VDM 전 메시지**(Msg 1~23) | 19코드 절반이 Msg 1·2·3 밖에 붙는다. score_threat 의 "메시지 단위·수신 행" 과 같은 행 |
| core 52 feature | **넣지 않음** | 룰베이스 13코드용 축이고 Msg 1·3 전용 조회가 따로 필요. 위협 코드용 분포 축은 `legacy_threat_frame` 에 있다 |
| AIS↔ASM 잔차 차 | 넣지 않음 | 쓰는 라벨(SPOOF_ASM_RSSI)이 19코드 밖 |
| `y_rule__` 입력 | 구간 전체(전 수신소·VDO)에 `detect_all` | `run_threat.py --since --until` 과 같게 — 9de5c97 채점과 맞추려고 |
| feature 계산 범위 | 수신소 1 행만(VDO 짝만 전 수신소 VDO) | 수신소별 전파 환경이 다르다(`filter_sites` 주석) |
| MMSI 형식·화이트리스트 소속 | feature 로 씀 | 식별자가 아니라 범주. 무허가·기지국 사칭의 정의가 이것 |
| 거리 모델 적합 | 그 구간 선박 위치 보고 전부(유령 제외 없음) | 판정값(유령)으로 거르지 않으려고. 구간 중앙값이라 소수 가짜에 둔감 |
| valid 비율 | MMSI 25% | 지시서에 없음. 조기 종료·임계용 |
| 학습 불가 기준 | train 양성 < 30행 (XGBoost·kNN 같은 기준, `--min-pos`) | 지시서에 없음. 예전 표의 200 은 위협 코드에 과함 |
| valid 양성 0 | XGBoost 100라운드·임계 0.5 / kNN 임계 0.5 | 조기 종료·임계 선택 불가. report·thresholds 에 기록 |
| kNN 참조 | 코드당 양성 ≤5,000 · 정상 ≤60,000 · k=7 · 게이트 p99 | 실해역 kNN 설정(정상 6만·k=7·p99)을 따르고, 코드당 상한은 흔한 코드(RI 6만 행)가 참조를 독차지하지 않게 |
| kNN 공통 36개 | 코드별 핵심 축 하나씩 | 40개 공간에서 SLOT 실패(kNN v3 실측) |
| 배 무리 | md5 순서·희귀 라벨부터 A/B 번갈아, 라벨 = anomaly_types ∪ vessel_labels | 코디네이터 규칙 구현. 공유 493척 → A 239·B 254, 라벨마다 A·B 차 ≤3척 |
| ON_LAND 바다 격자 | `AISINT_SEA_MASK=…/integrity_msg_generator/seeds/sea_mask.json` | 기본 경로가 mac(`~/dev/ais_integrity_loop/…`)이라 이 PC 에서 룰이 멈춘다. 이 PC 에서 찾은 사본(다른 하나는 카카오톡 받은 파일). 9de5c97 채점 때 쓴 파일과 같은지는 확인 못 함 — 수신소 1 ON_LAND F1 97.9%(9de5c97 전 수신소 98.3%)로 같은 급 |
| 정확도 | 표에 싣되 "참고용" 표시 | 지시서 |
