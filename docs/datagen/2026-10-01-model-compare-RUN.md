# 룰·XGBoost·kNN 두 버전 비교 — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-01-model-compare-spec-A.md` §2 (g) · 변경 정리 `docs/datagen/2026-10-01-model-compare-CHANGES.md`
- feature 정의 `docs/datagen/2026-10-01-model-features.md`

## 무엇을 하나 (목적부터)

위협 엔진(룰) 19코드를 XGBoost·kNN 이 배우게 해서, **룰보다 잘하는지·룰을 얼마나 따라 하는지**를 같은 시험지로 잰다.

- **버전 G** — 생성기 정답(정답지)으로 배운다. "정답을 직접 배우면 룰보다 나은가?"
- **버전 R** — 룰 판정으로 배운다. 실해역에는 정답이 없으니 실제 운영은 이 방식이다. "룰을 얼마나 잘 따라 하나?"
- 시험지는 둘 다 **ds_008 의 생성기 정답**. 룰도 같은 시험지로 채점한다.
- 학습 = ds_007(03-12 09:00 ~ 03-13 09:00 KST), 평가 = ds_008(03-13 09:00 ~ 03-14 09:00). ds_008 은 학습에 절대 안 쓴다.
- 두 벌은 실제 배 492척이 같다(생성기가 같은 항적을 재생) → 그 배들을 A/B 무리로 나눠 **학습은 ds_007 의 A + 가짜 배,
  평가는 ds_008 의 B + 가짜 배**만 쓴다(같은 배가 학습·평가에 함께 들어가지 않게 — feature 문서 §2-2).

## 0. PowerShell 준비 (창 하나에서 한 번)

저장소 폴더(`C:\Develop\integrity_program\ais_integrity_ml_all`)에서:

```powershell
$env:AIS_DB_HOST='192.168.50.9'          # localhost 를 쓰면 WSL 안의 다른 Postgres 로 갈 수 있다
$env:AIS_DB_NAME='ais_datagen_s1'
$env:AISINT_SECRETS='C:/Develop/AIS_msg_analysis/dashboard/.streamlit/secrets.toml'
$env:AISINT_SEA_MASK='C:/Develop/integrity_program/integrity_msg_generator/seeds/sea_mask.json'   # ON_LAND 룰의 바다 격자
$env:PYTHONIOENCODING='utf-8'
```

`AISINT_SEA_MASK` 를 빠뜨리면 ① 에서 `sea_mask.json` 이 없다며 멈춘다(기본 경로가 mac 의 `~/dev/...` 다).

## 1. ds_008 적재 — **이미 했다** (2026-10-01, 개발자 A 가 스모크 때)

```powershell
.\load_datagen.ps1 ds_008 -SkipGenVerify      # 다시 할 필요 없다 — 이미 있으면 건너뛴다
```

- 하는 일: 생성기 산출물 → TXT → DB(`ais_datagen_s1`) 누적 적재 → 정답지와 행 단위 대조(verify_load).
- `-SkipGenVerify` 이유: 생성기 verify.py 가 1건 실패(위치 사칭 국 440101990 의 세기 잔차 비율 40% < 70%) — 생성기
  쪽에 알려진 한계로 기록된 것이라 코디네이터가 건너뛰기를 승인했다. DB 대조(관문 B)는 그대로 돈다.
- 결과: `output/datagen/truth/ds_008.parquet`(정답지), DB 에 03-13 09:00 ~ 03-14 09:00 행.

## 2. 학습표 두 개

| # | 명령 | 하는 일 | 시간(이 PC) | 결과 |
|---|---|---|---|---|
| 2-1 | `.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds007 --truth ds_007 --role train --since "2020-03-12 09:00" --until "2020-03-13 09:00"` | ds_007 하루를 읽어 룰 판정(19코드) + feature 65개 + 정답 두 벌(`y_truth__`·`y_rule__`), A+F 무리만 남겨 MMSI 단위 train/valid | 약 1분 | `output/datagen/ml_table_ds007.parquet` · `.meta.json` · `ml_features_percode.json` |
| 2-2 | `.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds008 --truth ds_008 --role eval --since "2020-03-13 09:00" --until "2020-03-14 09:00"` | ds_008 하루, B+F 무리만, 전부 평가용 | 약 1분 | `output/datagen/ml_table_ds008.parquet` · `.meta.json` |

화면에서 확인할 것: **정답지 조인 100.00%**, 무리별(A·B·F) 코드 양성 수, 분할의 MMSI 수.

## 3. XGBoost 두 버전

| # | 명령 | 하는 일 | 시간 | 결과 |
|---|---|---|---|---|
| 3-1 | `.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target truth` | 버전 G — 코드마다 모델 1개(코드별 feature), valid 로 조기 종료·임계 선택 | 수 분(추정) | `output/datagen/models_G/` (코드별 `.json` + `report.json`) |
| 3-2 | `.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target rule` | 버전 R — 같은 것을 룰 판정으로 | 수 분(추정) | `output/datagen/models_R/` |

train 양성이 30행 미만인 코드는 "학습 불가"로 건너뛴다(`--min-pos` 로 바꿀 수 있다). GHOST_FLEET 은 학습 불가가
정상이다 — 유령 선박은 수신소 2 에서만 들려 수신소 1 표에는 양성이 0 이다.

## 4. kNN 두 버전 (+ 지도)

| # | 명령 | 하는 일 | 시간 | 결과 |
|---|---|---|---|---|
| 4-1 | `.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --eval-table output\datagen\ml_table_ds008.parquet` | 버전 G — 19코드 공통 공간의 참조 지도·임계·게이트, 이어서 ds_008 판정으로 PCA 등 지도 | 수 분(추정) | `output/knn/homes/datagen_G/` |
| 4-2 | `.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule --eval-table output\datagen\ml_table_ds008.parquet` | 버전 R | 수 분(추정) | `output/knn/homes/datagen_R/` |

실해역 홈(`output/knn/homes/realsea`)과 채점 원장(`output/knn/test_eval_log.jsonl`)은 건드리지 않는다.

## 5. 채점

```powershell
.\venv\Scripts\python.exe scripts\datagen\compare_models.py
```

- 하는 일: ds_008 표에서 룰·XGBoost·kNN 을 버전마다 생성기 정답으로 채점(정확도·정밀도·재현율·F1), 버전 R 의 룰 따라
  하기 F1, 생성기 알려진 라벨 결함 행을 뺀 SPOOF_TELEPORT 참고 점수.
- 시간: 수 분(추정 — kNN 판정이 대부분).
- 결과: `output/datagen/model_compare.json` — 화면에도 19코드 × (룰 F1 · G xgb · G knn · R xgb · R knn) 표가 찍힌다.

## 6. 콘솔 띄우기

```powershell
.\run_console.ps1                       # http://localhost:8765 → 위쪽 "📊 모델 성능"
# 실해역 홈으로 띄워도 같은 탭이 보인다:
.\run_console.ps1 -Port 8766 -KnnHome output\knn\homes\realsea
```

- 탭: 버전 G/R 단추 → 그 버전 kNN 지도(PCA·커널 PCA·Isomap·t-SNE) + 19코드 × 룰·XGBoost·kNN × 4지표 표.
  F1 이 가장 높은 칸이 칠해진다. 정확도는 참고용(위반이 드물어 늘 높다).
- Ctrl+C 로 내린다.
- 아직 4·5 를 안 했으면 탭이 "아직 학습·평가 전 — 아래 명령을 실행하세요" 와 명령을 보여 준다.

## 결과를 읽는 법

- **G 의 F1 > 룰 F1** 이면 정답을 직접 배운 모델이 룰보다 잘 잡는 코드다. 다만 생성 데이터에서만의 이야기다(실해역엔 정답이 없다).
- **R 의 "룰 따라 하기" F1** 이 높을수록 ML 이 룰을 잘 흉내 낸다. 그런데도 R 의 정답 F1 이 룰보다 높다면 룰의 경계를 매끄럽게
  다듬은 효과다.
- 코드별 양성이 몇백 행뿐인 코드(무허가·기지국 사칭 등)는 평가표에서 배가 몇 척뿐이라 한두 척에 점수가 크게 흔들린다.

## (선택) 먼저 2시간짜리로 맛보기 — 1분

본 학습 전에 전 과정이 도는지 빠르게 보고 싶으면 2시간 구간으로 같은 명령을 돌린다(개발자 스모크와 같다). 결과 파일 이름이
본 실행과 같으므로(`models_G` 등) 본 실행 때 덮어써진다. 2시간 조각은 코드마다 배가 1~3척뿐이라 **점수 자체는 의미가 없다**.

```powershell
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name smoke007 --truth ds_007 --role train --since "2020-03-12 09:00" --until "2020-03-12 11:00"
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name smoke008 --truth ds_008 --role eval  --since "2020-03-13 09:00" --until "2020-03-13 11:00"
.\venv\Scripts\python.exe scripts\datagen\train_ml.py  --target truth --table output\datagen\ml_table_smoke007.parquet --min-pos 10
.\venv\Scripts\python.exe scripts\datagen\train_ml.py  --target rule  --table output\datagen\ml_table_smoke007.parquet --min-pos 10
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --table output\datagen\ml_table_smoke007.parquet --eval-table output\datagen\ml_table_smoke008.parquet --min-pos 10
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --table output\datagen\ml_table_smoke007.parquet --eval-table output\datagen\ml_table_smoke008.parquet --min-pos 10
.\venv\Scripts\python.exe scripts\datagen\compare_models.py --eval-table output\datagen\ml_table_smoke008.parquet --train-table output\datagen\ml_table_smoke007.parquet
```

이 PC 실측: 위 7개 합계 **52초**, ds_007 하루 표 하나 **32초**. 하루치 학습·채점 시간은 재지 않았다(본 학습은 사용자 몫) —
kNN 은 참조 행(최대 약 15만)×판정 행(valid·평가 각 십여만)에 비례해 2시간 조각보다 수십 배 무거우므로 **kNN 한 버전에 수 분,
전체 합계 수십 분까지**를 잡아 둔다. XGBoost 는 코드당 수 초~수십 초.
