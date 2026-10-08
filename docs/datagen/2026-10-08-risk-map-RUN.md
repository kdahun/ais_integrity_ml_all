# 위험도 표출 1단계 — 다시 돌리는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-08-risk-map-spec-A.md` · 변경 정리 `docs/datagen/2026-10-08-risk-map-CHANGES.md`
- 앞 단계: `2026-10-01-model-compare-RUN.md`(ds_007 학습표·models_G/R·kNN 홈), `2026-10-06-knn-metric-compare-RUN.md`

## 무엇을 하나 (목적부터)

ds_008 에만 돌리던 19코드 모델(XGBoost·kNN, 버전 G·R)을 **부산 실해역**에도 돌리고, 그 결과를 판정 콘솔의
두 탭으로 본다 — **🌊 위험 해역**(수신 상태 지도 + 위반 지도 나란히, 칸×시간대 산점도, ML 결과 표)과
**📋 ML 결과**(위협 종별 집계). 그림·CSV 는 보고서에 들어가므로 다시 돌려도 같은 값이 나온다(표 mtime·커밋을 띠에 적는다).

학습은 하지 않는다. `models_G/R` 과 `homes/datagen_G/R` 은 10-06 하루치 그대로다.

## 0. 설정 — `.env.local` (처음 한 번)

```powershell
Copy-Item .env.example .env.local      # 이미 있으면 그대로
```

| 이름 | 무엇 | 비우면 |
|---|---|---|
| `AIS_REAL_DB_NAME` | 실해역 DB (기본 `ais_analysis_db`) | 기본값 |
| `AIS_DB_NAME` | 생성 데이터 DB (ds_008 위치 조인에 쓴다, `ais_datagen_s1`) | `ais_datagen_db` |
| `AISINT_TILE_URL` | 지도 배경 타일 서버 (사용자 PC 의 `localhost:8080/styles/dark-matter/{z}/{x}/{y}.png`) | 그 기본값. 꺼져 있으면 육지 격자만 회색 |
| `AISINT_TILE_URL_LIGHT` | 라이트 테마용 밝은 타일(같은 서버의 `positron`) | 다크 타일을 그대로 씀 |
| `AISINT_SNR_THRESHOLD_DB` · `_SRC` | "SNR 문턱 미만 비율" 층의 문턱(dB)과 출처 — **세트** | 비움 = "문턱 미정" (2026-10-08 결정) |

## 1. 실해역 19코드 표 — 32초

```powershell
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --real --name real --site 1
```

- DB 전체 구간(2026-06-09 17:56 ~ 07-31 09:35)을 읽어 룰 판정은 4수신소 전체(1,036,455행)에, feature 행은 **수신소 1 의 VDM**(808,487행)만.
- 정답지가 없다 — `y_truth__*` 열 없음, `truth_matched=False`, `grp`/`split`="real". 화이트리스트는 `config/base_station_whitelist_real.csv`.
- `output/datagen/ml_features_percode.json` 은 **덮어쓰지 않는다**(코드 정의와 다르면 멈춘다). 실행 후 md5 가 같은지 보면 된다.
- 결과 `output/datagen/ml_table_real.parquet` + `.meta.json`(행·선박·코드별 룰 양성·DB 행 수와의 차이 설명).
- 화면에서 확인할 것: `표 행 808,487 ↔ 엔진 종류 행 808,487 (차이 0)`, 코드별 룰 양성.

## 2. 예측 — 표마다 G·R (ds_008 10초/벌 · 실해역 40초/벌)

```powershell
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds008.parquet --version G --verify
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds008.parquet --version R --verify
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet  --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet  --version R
```

- `--verify`(정답 있는 표만): `model_compare.json` 의 같은 버전 kNN·XGB 행과 코드별 tp/fp/fn/tn 을 대조 — "불일치 0 — 완전 일치" 가 떠야 한다.
  불일치가 있으면 종료 코드 2.
- 결과 `output/datagen/pred_<x>_<v>.parquet`(행 = 표 행, `xgb_p__CODE`·`xgb__CODE`·`knn_p__CODE`·`knn__CODE`·`knn_unknown`) + `.meta.json`.

## 3. 지도용 표 — 벌마다 (ds_008 11초 · 실해역 26초, DB 위치 조인 포함)

```powershell
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_008
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset real
```

- 표와 **같은 SQL·같은 키**로 DB 메시지 표에서 lat·lon 을 붙인다. 화면에 `키 조인 100.00% (RSSI 검산 불일치 0)` 가 떠야 한다.
- `lat·lon 붙은 행` 은 전체 92%(Msg 5·20·질의는 좌표가 없다), 위치 메시지 기준 ds_008 100% · 실해역 96.1%.
- 결과 `output/datagen/risk_map_<x>.parquet` + `.meta.json`. 격자 칸은 넣지 않는다(화면에서 격자가 바뀐다).

## 4. 콘솔

```powershell
.\run_console.ps1                       # http://localhost:8765 → 🌊 위험 해역 · 📋 ML 결과
# 바로 열기:  http://localhost:8765/#risk   ·  #risk?dataset=real   ·  #summary?dataset=real
```

- 지도용 표가 없으면 탭이 위 1~3 명령을 그대로 보여 준다. 표를 다시 만들면 서버를 내리지 않아도 mtime 으로 다시 읽는다.
- 확인 표시(맞음/틀림/보류)는 `output/datagen/risk_review.jsonl` 에 append-only 로 쌓인다(git 밖). 지우려면 "×"(clear 줄이 추가된다).
- 종료는 Ctrl+C. 백그라운드에 남는 것 없다.

## 5. 확인 (서버를 띄운 채)

```powershell
node tests\datagen_view\risk_render_check.js http://localhost:8765     # 가짜 DOM 으로 두 탭 렌더 + 숫자 대조 (브라우저 없이)
```

전부 통과면 `전부 통과`. 실제 화면 그림은 `output/datagen/screenshots/`(헤드리스 Chrome, CHANGES §6).

## 소요 시간 (이 PC)

| 단계 | 시간 |
|---|---|
| 실해역 표 | 32초 (조회 19 · 룰 5.5 · feature 6.3) |
| 예측 ds_008 G/R | 각 10초 (XGB 1 · kNN 9) |
| 예측 실해역 G/R | 각 40초 (XGB 2 · kNN 36) |
| 지도용 표 ds_008 / 실해역 | 11초 / 26초 |
| 콘솔 집계 응답(실해역 1 km 전체 합산, 첫 요청) | 0.10~0.15초 (캐시 후 0) |
| 표(§e) 첫 요청(실해역, 긴 표 만들기) | 0.5~0.6초 (캐시 후 0.05) |

## 6. 후속(2026-10-08 저녁) — 칸 진하기 · 배 점 · 분 단위 창 · 원인 나누기

변경 정리 `2026-10-08-risk-map-2-CHANGES.md`. 지도용 표를 **다시 만들어야** SNR 잔차(`snr_resid`) 열이 생긴다(없으면 화면이 그 층을 비워 둔다):

```powershell
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset real      # 27초 — "SNR 잔차: … 정상 배(213척) -1.00 dB" 줄과 거리 구간별 표가 뜬다
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_008    # 12초
.\run_console.ps1                                                               # 🌊 위험 해역 → 시간 모드 "분" 단추
```

- 분 모드: 데이터·수신소·날짜마다 배×분 요약표(`/api/risk_minutes`, 실해역 1.6 MB GZip)를 한 번 받고 슬라이더는 브라우저가 집계한다(서버 요청 0). 바로 열기 `http://localhost:8765/#risk?dataset=real&mode=min&win=10&minute=432&ships=1&alpha=0.55`.
- 검사(서버를 띄운 채): `node tests\datagen_view\risk_render_check.js http://localhost:8765` (후속 항목 포함 — 브라우저 창 집계 = `/api/risk_window` 오차 0, 집계 시간, 배 점, 원인 패널) · `.\venv\Scripts\python.exe tests\datagen_view\cause_share_check.py`(설명 몫 합성) · `.\venv\Scripts\python.exe tests\datagen_view\minute_vs_hour_check.py --dataset real`(시간 vs 분 창 차이 표, 서버 불필요).
- 소요: 요약표 첫 요청 1.2초(실해역, 캐시 후 0.4) · 원인 나누기 0.4초 · 분 슬라이더 다시 그리기 10분 창 ≈2 ms / 60분 ≈9 ms.
